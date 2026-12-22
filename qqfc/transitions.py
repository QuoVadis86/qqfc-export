"""Compare observed state onsets with nearby key onsets in a single-player export."""

import argparse
import csv
from bisect import bisect_right
from pathlib import Path

WINDOW_MS = 100
PAIRS = (
    ("state_drifting", "key_drift"),
    ("boost_n2o", "key_prop1"),
    ("boost_mini", "key_mini"),
)
COLUMNS = (
    "signal",
    "last_zero_ms",
    "first_one_ms",
    "key",
    "key_dt_past_ms",
    "key_dt_future_ms",
    "status",
)


def _race(rows):
    return [r for r in rows if r["after_score"] == "0"]


def _rises(rows, field):
    for a, b in zip(rows, rows[1:]):
        if a[field] == "0" and b[field] == "1":
            yield int(a["time_ms"]), int(b["time_ms"])


def compare(frames, events):
    """Use only time_ms. Future observations serve offline diagnostics only."""
    frames, events = _race(frames), _race(events)
    if not frames or len({r["player"] for r in frames + events}) != 1:
        raise ValueError("Need one player's race snapshots")
    for rows in (frames, events):
        if any(int(a["time_ms"]) >= int(b["time_ms"]) for a, b in zip(rows, rows[1:])):
            raise ValueError("Need strictly increasing time_ms within each stream")

    # A missing snapshot breaks continuity for both keys and drift flags.
    segments = [[frames[0]]]
    for a, b in zip(frames, frames[1:]):
        if (int(b["seq"]) - int(a["seq"])) % 65536 != 1:
            segments.append([])
        segments[-1].append(b)
    starts = [int(group[0]["time_ms"]) for group in segments]
    result = []
    for signal, key in PAIRS:
        keys = [[t for _, t in _rises(group, key)] for group in segments]
        streams = segments if signal == "state_drifting" else [events]
        for stream in streams:
            for previous, t in _rises(stream, signal):
                i = bisect_right(starts, t) - 1
                past = future = None
                status = "outside_segment"
                if i >= 0 and t <= int(segments[i][-1]["time_ms"]):
                    times = keys[i]
                    j = bisect_right(times, t)
                    if j and times[j - 1] >= t - WINDOW_MS:
                        past = times[j - 1] - t
                    if j < len(times) and times[j] <= t + WINDOW_MS:
                        future = times[j] - t
                    status = "nearby" if past is not None or future is not None else "unmatched"
                result.append(dict(zip(COLUMNS, (signal, previous, t, key, past, future, status))))
    return sorted(result, key=lambda row: row["first_one_ms"])


def export_transitions(folder):
    def read(name):
        with (folder / name).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    events = read("events.csv") if (folder / "events.csv").exists() else []
    result = compare(read("frames.csv"), events)
    with (folder / "transitions.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    for folder in parser.parse_args().folders:
        records = export_transitions(folder)
        print(folder / "transitions.csv")
        for signal, key in PAIRS:
            rows = [r for r in records if r["signal"] == signal]
            past = sum(r["key_dt_past_ms"] is not None for r in rows)
            nearby = sum(r["status"] == "nearby" for r in rows)
            print(f"{signal} vs {key}: {len(rows)} onsets, {past} past or same, {nearby} nearby")
