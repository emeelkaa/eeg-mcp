import warnings

warnings.filterwarnings("ignore", message="Channel names are not unique")

from server import DATA_DIR, _cache, _load, detect_anomalies

SEIZURES = {
    "chb01_03.edf": (2996, 3036),
    "chb01_04.edf": (1467, 1494),
    "chb01_15.edf": (1732, 1772),
    "chb01_16.edf": (1015, 1066),
    "chb01_18.edf": (1720, 1810),
    "chb01_01.edf": None,  # seizure-free
    "chb01_02.edf": None,  # seizure-free
}


def overlaps(seg, sz):
    return sz is not None and seg["start_s"] < sz[1] and seg["end_s"] > sz[0]


for fname, sz in SEIZURES.items():
    if not (DATA_DIR / fname).exists():
        continue
    raw = _load(fname)
    chans = raw.ch_names
    hours = raw.times[-1] / 3600
    hit, fa = 0, 0.0
    for ch in chans:
        segs = detect_anomalies(fname, ch)["segments"]
        hit += any(overlaps(s, sz) for s in segs)
        fa += sum(s["end_s"] - s["start_s"] for s in segs if not overlaps(s, sz))
    print(
        f"{fname}: seizure={'yes' if sz else 'no '}  "
        f"channels_hit={hit}/{len(chans)}  "
        f"false_alarm_s_per_hour={fa / len(chans) / hours:.0f}"
    )
    _cache.clear()  # free memory between files