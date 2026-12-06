"""EEG MCP server: lets an LLM explore EDF recordings through tools.

Run:  uv run server.py   (stdio transport, for Claude Desktop / Claude Code)
Data: put .edf files in ./data or set EEG_DATA_DIR.

NOTE: detect_anomalies is a simple heuristic for demo purposes,
not a clinical seizure detector.
"""
import io
import os
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mne
import numpy as np
from mcp.server.fastmcp import FastMCP, Image
from scipy import signal

mne.set_log_level("ERROR")

mcp = FastMCP("eeg-tools")
DATA_DIR = Path(os.environ.get("EEG_DATA_DIR", "./data")).resolve()
_cache: dict[str, mne.io.BaseRaw] = {}

BANDS = {
    "delta": (0.5, 4),
    "theta": (4, 8),
    "alpha": (8, 13),
    "beta": (13, 30),
    "gamma": (30, 45),
}


# ---------- helpers ----------
def _load(filename: str) -> mne.io.BaseRaw:
    path = (DATA_DIR / filename).resolve()
    if not path.is_relative_to(DATA_DIR):  # block path traversal
        raise ValueError("File must be inside the data directory")
    if not path.exists():
        raise FileNotFoundError(f"{filename} not found. Use list_recordings first.")
    if filename not in _cache:
        _cache[filename] = mne.io.read_raw_edf(path, preload=True, verbose=False)
    return _cache[filename]


def _segment(filename: str, channel: str, tmin: float, tmax: float | None):
    raw = _load(filename)
    if channel not in raw.ch_names:
        raise ValueError(f"Unknown channel '{channel}'. Available: {raw.ch_names}")
    sfreq = raw.info["sfreq"]
    tmax = raw.times[-1] if tmax is None else min(tmax, raw.times[-1])
    if tmin >= tmax:
        raise ValueError("tmin must be < tmax")
    start, stop = int(tmin * sfreq), int(tmax * sfreq)
    data = raw.get_data(picks=[channel], start=start, stop=stop)[0]
    return data * 1e6, sfreq  # volts -> microvolts


# ---------- tools ----------
@mcp.tool()
def list_recordings() -> list[str]:
    """List available EDF recordings in the data directory."""
    return sorted(p.name for p in DATA_DIR.glob("*.edf"))


@mcp.tool()
def load_edf(filename: str) -> dict:
    """Load an EDF file and return basic info: channels, sampling rate, duration."""
    raw = _load(filename)
    return {
        "filename": filename,
        "n_channels": len(raw.ch_names),
        "channels": raw.ch_names,
        "sampling_rate_hz": raw.info["sfreq"],
        "duration_s": round(float(raw.times[-1]), 2),
    }


@mcp.tool()
def compute_psd(
    filename: str, channel: str, tmin: float = 0.0, tmax: float | None = None
) -> dict:
    """Compute relative band power (delta/theta/alpha/beta/gamma) for one channel
    in the time window [tmin, tmax] seconds."""
    x, fs = _segment(filename, channel, tmin, tmax)
    freqs, psd = signal.welch(x, fs=fs, nperseg=int(min(len(x), 4 * fs)))
    total_mask = (freqs >= 0.5) & (freqs <= 45)
    total = np.trapezoid(psd[total_mask], freqs[total_mask])
    out = {}
    for name, (lo, hi) in BANDS.items():
        m = (freqs >= lo) & (freqs < hi)
        out[name] = round(float(np.trapezoid(psd[m], freqs[m]) / total), 4)
    return {"channel": channel, "window_s": [tmin, tmax], "relative_band_power": out}


@mcp.tool()
def detect_anomalies(
    filename: str,
    channel: str,
    window_s: float = 4.0,
    z_threshold: float = 3.5,
) -> dict:
    """Flag suspicious segments using line length (sum of |diff|) per window,
    scored with a robust z-score (median/MAD). Heuristic, not a clinical detector."""
    x, fs = _segment(filename, channel, 0.0, None)
    w = int(window_s * fs)
    n = len(x) // w
    if n < 3:
        raise ValueError("Recording too short for this window size")
    ll = np.array([np.abs(np.diff(x[i * w : (i + 1) * w])).sum() for i in range(n)])
    med = np.median(ll)
    mad = np.median(np.abs(ll - med)) or 1e-9
    z = 0.6745 * (ll - med) / mad
    flagged = np.where(z > z_threshold)[0]

    # merge consecutive windows into segments
    segments = []
    for idx in flagged:
        if segments and idx == segments[-1]["_last"] + 1:
            segments[-1]["_last"] = idx
            segments[-1]["max_z"] = max(segments[-1]["max_z"], float(z[idx]))
        else:
            segments.append({"_first": idx, "_last": idx, "max_z": float(z[idx])})
    result = [
        {
            "start_s": round(s["_first"] * window_s, 1),
            "end_s": round((s["_last"] + 1) * window_s, 1),
            "max_z": round(s["max_z"], 1),
        }
        for s in segments
    ]
    result.sort(key=lambda s: -s["max_z"])
    return {"channel": channel, "n_windows": n, "segments": result[:10]}


@mcp.tool()
def plot_spectrogram(
    filename: str,
    channel: str,
    tmin: float = 0.0,
    tmax: float | None = None,
    vmin: float | None = None,
    vmax: float | None = None,
) -> Image:
    """Plot a spectrogram (0.5-45 Hz) for one channel and return it as an image.
    Optional vmin/vmax (dB) fix the color scale so plots are comparable."""
    x, fs = _segment(filename, channel, tmin, tmax)
    f, t, Sxx = signal.spectrogram(
        x, fs=fs, nperseg=int(2 * fs), noverlap=int(1.5 * fs)
    )
    m = (f >= 0.5) & (f <= 45)
    db = 10 * np.log10(Sxx[m] + 1e-12)
    if vmin is None:
        vmin = float(np.percentile(db, 2))
    if vmax is None:
        vmax = float(np.percentile(db, 99))

    fig, ax = plt.subplots(figsize=(10, 4.5))
    mesh = ax.pcolormesh(
        t + tmin, f[m], db, shading="gouraud", cmap="magma", vmin=vmin, vmax=vmax
    )
    cbar = fig.colorbar(mesh, ax=ax, pad=0.02)
    cbar.set_label("Power (dB)", fontsize=11)
    ax.set_xlabel("Time (s)", fontsize=12)
    ax.set_ylabel("Frequency (Hz)", fontsize=12)
    ax.set_title(f"{channel} | {filename} | {t[0] + tmin:.0f}-{t[-1] + tmin:.0f} s", fontsize=13)
    fig.tight_layout()

    out_dir = Path(__file__).parent / "plots"
    out_dir.mkdir(exist_ok=True)
    fig.savefig(
        out_dir / f"{Path(filename).stem}_{channel}_{int(tmin)}.png",
        dpi=200, bbox_inches="tight",
    )
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return Image(data=buf.getvalue(), format="png")


if __name__ == "__main__":
    mcp.run()
