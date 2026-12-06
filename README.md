
# eeg-mcp

An [MCP](https://modelcontextprotocol.io/) server that enables LLMs such as Claude to analyze EEG recordings through natural language. It provides tools to explore EDF files, inspect recording metadata, compute frequency band power, detect potentially anomalous segments, and visualize spectrograms.

The LLM decides which tools to call and can combine their outputs to investigate EEG recordings interactively.

> **Research prototype. Not a medical device and not intended for clinical diagnosis.** Anomaly detection is based on a simple signal-processing heuristic, not a trained seizure detection model.

## Demo

https://github.com/user-attachments/assets/d1eb2fbd-5480-487c-ba58-61b19113ff5a

## Example visualizations

**Seizure spectrogram**

![Seizure spectrogram of FP1-F7 in chb01_03.edf, 2900-3100 s](assets/spectrogram_seizure.png)

*FP1-F7, `chb01_03.edf`, 2900–3100 s. The annotated seizure begins at 2996 s. The spectrogram shows a reduction in 8–14 Hz activity, increased low-frequency (below 8 Hz) power, and elevated 30–45 Hz activity.*

**Baseline spectrogram**

![Seizure-free baseline spectrogram](assets/spectrogram_baseline.png)

*Seizure-free baseline for comparison.*

## Features

| Tool | Description |
|---|---|
| `list_recordings` | Lists available `.edf` recordings in the configured data directory. |
| `load_edf` | Retrieves recording metadata, including channels, sampling rate, and duration. |
| `compute_psd` | Computes relative frequency band power (delta, theta, alpha, beta, gamma) for a selected channel and time window. |
| `detect_anomalies` | Identifies potentially anomalous segments using windowed line length and robust z-scores (median/MAD), merging consecutive flagged windows. |
| `plot_spectrogram` | Generates a 0.5–45 Hz spectrogram with a colorbar, returns it to the model, and saves it to `plots/`. |

## Quick start

**Requirements:** Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/emeelkaa/eeg-mcp.git
cd eeg-mcp

uv sync
mkdir -p data
```

Place your `.edf` recordings in the `data/` directory (see [Data](#data)).

Start the MCP server with the MCP Inspector to explore and test its tools:

```bash
uv run mcp dev server.py
```

## Connecting to Claude Desktop

Add the following configuration to your `claude_desktop_config.json`. Replace the paths with their absolute locations, including the path to `uv` (find it using `which uv`).

```json
{
  "mcpServers": {
    "eeg": {
      "command": "/full/path/to/uv",
      "args": [
        "--directory",
        "/absolute/path/to/eeg-mcp",
        "run",
        "server.py"
      ],
      "env": {
        "EEG_DATA_DIR": "/absolute/path/to/eeg-mcp/data"
      }
    }
  }
}
```

Fully quit and reopen Claude Desktop to load the server.

**Example prompt:**

> What EEG recordings are available? Find the most suspicious segment on channel FP1-F7, plot its spectrogram, and compare its frequency band power with the first 30 seconds of the recording.

You can also register the server with Claude Code:

```bash
claude mcp add eeg -- uv --directory /absolute/path/to/eeg-mcp run server.py
```

## Data

This project uses the publicly available [CHB-MIT Scalp EEG Database](https://physionet.org/content/chbmit/1.0.0/) from PhysioNet.

Download the `.edf` recordings and corresponding seizure annotation files (e.g., `chb01-summary.txt`) into the `data/` directory.

**Note:** EEG recordings and annotation files are not included in this repository.

## Example analysis

The following results were obtained using `compute_psd` on `chb01_03.edf`, channel FP1-F7.

**Relative frequency band power**

| Band | Frequency range | Baseline (0–30 s) | Seizure (3000–3036 s) |
|---|---:|---:|---:|
| Delta | 0.5–4 Hz | 0.542 | 0.837 |
| Theta | 4–8 Hz | 0.168 | 0.080 |
| Alpha | 8–13 Hz | 0.231 | 0.007 |
| Beta | 13–30 Hz | 0.025 | 0.022 |
| Gamma | 30–45 Hz | 0.007 | 0.039 |

## Anomaly detection evaluation

The anomaly detection heuristic was evaluated on seven recordings from patient `chb01`, using a 4-second window and a robust z-score threshold of 3.5.

The evaluation included five recordings containing one annotated seizure each and two seizure-free recordings.

A seizure was counted as detected on a channel if at least one flagged segment overlapped the annotated seizure interval.

| Recording | Annotated seizure (s) | Channels detecting seizure | False alarms (s/h, mean per channel) |
|---|---:|---:|---:|
| `chb01_03` | 2996–3036 | 21/23 | 53 |
| `chb01_04` | 1467–1494 | 21/23 | 185 |
| `chb01_15` | 1732–1772 | 12/23 | 55 |
| `chb01_16` | 1015–1066 | 21/23 | 57 |
| `chb01_18` | 1720–1810 | 21/23 | 135 |
| `chb01_01` | None | N/A | 77 |
| `chb01_02` | None | N/A | 96 |

To reproduce the evaluation:

```bash
uv run eval.py
```

These results demonstrate that the heuristic can flag segments overlapping annotated seizures, but also produces false alarms. They should not be interpreted as clinical detection performance.

## Limitations

- **Heuristic-based detection:** The anomaly detector uses line length rather than a trained model. It responds to large or rapid signal changes, meaning artifacts such as movement, muscle activity, and electrode pops can also trigger detections.
- **Limited evaluation:** The evaluation covers only one patient, five seizure-containing recordings, and two seizure-free recordings. Generalization to other patients remains untested.
- **Qualitative model interpretation:** LLM-generated descriptions of spectrograms are approximate. In particular, image-based color interpretation can be unreliable. Quantitative conclusions should be based on `compute_psd` outputs and evaluation results.

## Troubleshooting

- **`FastMCP` import error:** The project pins `mcp<2` because the 2.x API renamed `FastMCP`.
- **Cryptography installation on Intel Macs:** Installation may fail if no prebuilt wheel is available for the newest release. Pinning an older version (e.g., `cryptography<45`) worked in testing.
- **Unexpected MCP protocol errors:** Avoid using `print()` in `server.py`. With stdio transport, standard output is reserved for protocol messages. Use `print(..., file=sys.stderr)` for debugging.

## Roadmap

This is an early prototype. Planned work includes more tools, more applications and a more capable pipeline:

**Detection**
- Multi-channel agreement to reduce false positives by requiring detections across several channels.
- Integration of pretrained or custom seizure detection models (exported to ONNX) as additional MCP tools.

**Preprocessing tools**
- Filtering (band-pass, notch) and re-referencing.
- Artifact handling, such as automated rejection or ICA-based cleaning.
- Epoching and channel-quality checks.

**More tools and applications**
- Additional analyses: connectivity, event-related potentials, sleep staging.
- Support for more formats and datasets beyond EDF and CHB-MIT.
- Reusable workflows that chain tools into reports.

**Evaluation and infrastructure**
- Evaluation across additional patients and recordings, with a stricter detection criterion.
- Migration to MCP 2.x and a possible TypeScript implementation.
