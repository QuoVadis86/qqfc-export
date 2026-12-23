"""Short-horizon planar response audit. This is not a game physics engine."""

import argparse
import json
import math
from pathlib import Path

from qqfc.viewer import load, rows

BUTTONS = ("left", "right", "drift", "side_drift", "brake", "mini", "prop1", "prop2")
FLAGS = ("drifting", "airborne", "mini", "n2o")
HORIZONS = (1, 8, 15, 30)


def angle(delta):
    return (delta + math.pi) % (2 * math.pi) - math.pi


def source_races(root):
    """Use only the matched cohort, preserving the previous whole-driver partition."""
    split = load(root / "ai/tiangong-steering-v1/split.json")
    pending = {r["data_sha256"]: part for part, group in split["parts"].items() for r in group}
    result = []
    for path in sorted((root / "uploads").glob("*/summary.json")):
        meta = load(path)
        part = pending.pop(meta["data_sha256"], None)
        if not part:
            continue
        frames = [r for r in rows(path.parent / "race_with_track.csv") if r["after_score"] == "0"]
        if meta.get("warning") or not meta["byte_exact"] or len(frames) != meta["race_frames"]:
            raise ValueError("Incomplete replay")
        result.append((part, frames))
    if pending:
        raise ValueError("Missing V1 source races")
    return result


def encode(frames):
    """Build state rows with only current and past measurements, in game units and radians."""
    import torch

    times, states, actions = [], [], []
    held = [0.0] * len(BUTTONS)
    for i, row in enumerate(frames):
        t = int(row["time_ms"])
        dt = (t - times[-1]) / 1000 if i else 0
        if i and (not 0 < dt <= 0.15 or (int(row["seq"]) - int(frames[i - 1]["seq"])) % 65536 != 1):
            raise ValueError("Discontinuous motion stream")
        vx, vz = float(row["vx"]), float(row["vz"])
        speed, course = math.hypot(vx, vz), math.atan2(vx, vz)
        yaw = math.radians(float(row["rot_y_deg"]))
        rates = [0.0, 0.0, 0.0]
        if i:
            last = states[-1]
            rates = [
                (speed - last[2]) / dt,
                angle(course - last[3]) / dt,
                angle(yaw - last[4]) / dt,
            ]
        keys = [int(row["key_" + k]) for k in BUTTONS]
        held = [min(d + dt, 1.0) if k else 0.0 for d, k in zip(held, keys, strict=True)]
        flags = [int(row["state_" + k]) for k in FLAGS]
        states.append([float(row["x"]), float(row["z"]), speed, course, yaw, *rates, *flags, *held])
        actions.append(keys)
        times.append(t)
    return torch.tensor(times), torch.tensor(states), torch.tensor(actions, dtype=torch.float32)


def network():
    from torch import nn

    return nn.Sequential(
        nn.Linear(10 + 2 * len(BUTTONS) + len(FLAGS), 96),
        nn.SiLU(),
        nn.Linear(96, 64),
        nn.SiLU(),
        nn.Linear(64, 3 + len(FLAGS)),
    )


def features(state, action, dt):
    import torch

    speed, course, yaw, acc, turn, spin = state[:, 2:8].unbind(1)
    slip = course - yaw
    # Absolute position, time since start and identifiers are deliberately excluded.
    motion = torch.stack(
        (
            speed / 100,
            slip.sin(),
            slip.cos(),
            (acc / 100).clamp(-3, 3),
            turn.clamp(-6, 6) / 3,
            spin.clamp(-6, 6) / 3,
            dt * 15,
            slip.sin().abs(),
            turn.abs().clamp_max(6) / 3,
            spin.abs().clamp_max(6) / 3,
        ),
        1,
    )
    return torch.cat((motion, state[:, 8:], action), 1)


def step(model, state, action, dt):
    """Advance without reading any destination-frame state. dt is in seconds."""
    import torch

    output = model(features(state, action, dt))
    acc, turn, spin = (output[:, :3] * state.new_tensor([100, 3, 3])).unbind(1)
    x, z, speed, course, yaw = state[:, :5].unbind(1)
    next_speed = (speed + acc * dt).clamp(0, 180)
    next_course = course + turn * dt
    dx = dt * (speed * course.sin() + next_speed * next_course.sin()) / 2
    dz = dt * (speed * course.cos() + next_speed * next_course.cos()) / 2
    motion = torch.stack(
        (x + dx, z + dz, next_speed, next_course, yaw + spin * dt, acc, turn, spin), 1
    )
    held = action * (state[:, 8 + len(FLAGS) :] + dt[:, None]).clamp_max(1)
    return torch.cat((motion, output[:, 3:].sigmoid(), held), 1)


def fit(races):
    import torch
    from torch.nn import functional as F

    torch.manual_seed(206)
    torch.set_num_threads(2)
    model = network()
    opt = torch.optim.AdamW(model.parameters(), lr=0.003)
    batches = {}
    for part in ("train", "validation"):
        pieces = []
        for subset, (t, s, a) in races:
            if subset != part:
                continue
            # Snapshot convention: apply the key sampled at interval end throughout the interval.
            inputs = features(s[1:-1], a[2:], (t[2:] - t[1:-1]) / 1000)
            target = s[2:, 5:8] / s.new_tensor([100, 3, 3])
            pieces.append((inputs, target, s[2:, 8 : 8 + len(FLAGS)]))
        batches[part] = tuple(torch.cat(xs) for xs in zip(*pieces))

    def loss(x, y, flags):
        prediction = model(x)
        return F.smooth_l1_loss(
            prediction[:, :3], y, beta=0.2
        ) + 0.15 * F.binary_cross_entropy_with_logits(prediction[:, 3:], flags)

    best = math.inf
    x, y, flags = batches["train"]
    for epoch in range(1, 41):
        for idx in torch.randperm(len(x)).split(256):
            opt.zero_grad()
            loss(x[idx], y[idx], flags[idx]).backward()
            opt.step()
        with torch.no_grad():
            value = loss(*batches["validation"]).item()
            if value < best:
                best = value
                saved = dict(
                    epoch=epoch,
                    weights={k: v.clone() for k, v in model.state_dict().items()},
                    buttons=BUTTONS,
                    flags=FLAGS,
                )
    return saved


def rollout_errors(model, race):
    """Evaluate all overlapping starts. Only actions and dt are supplied after reset."""
    import torch

    t, truth, actions = race
    starts = torch.arange(1, len(t) - max(HORIZONS))
    initial = truth[starts]
    state = initial.clone()
    speed, heading = initial[:, 2], initial[:, 3]
    velocity = torch.stack((speed * heading.sin(), speed * heading.cos()), 1)
    result = {}
    for i in range(1, max(HORIZONS) + 1):
        ids = starts + i
        dt = (t[ids] - t[ids - 1]) / 1000
        state = step(model, state, actions[ids], dt)
        if i in HORIZONS:
            elapsed = (t[ids] - t[starts]) / 1000
            target = truth[ids]
            straight = initial[:, :2] + elapsed[:, None] * velocity
            error = (state[:, :2] - target[:, :2]).norm(dim=1)
            yaw_error = (
                ((state[:, 4] - target[:, 4] + math.pi) % (2 * math.pi) - math.pi).abs().rad2deg()
            )
            result[i] = torch.stack(
                (
                    elapsed,
                    error,
                    (straight - target[:, :2]).norm(dim=1),
                    yaw_error,
                    (state[:, 2] - target[:, 2]).abs(),
                ),
                1,
            )
    return result


def release_counts(model, race):
    """Compare the state before and at a sampled key release, not the exact release time."""
    t, states, actions = race
    key = actions[:, BUTTONS.index("drift")]
    drift = states[:, 8 + FLAGS.index("drifting")]
    ids = ((key[:-1] == 1) & (key[1:] == 0)).nonzero().flatten() + 1
    dt = (t[ids] - t[ids - 1]) / 1000
    prediction = step(model, states[ids - 1], actions[ids], dt)
    active = drift[ids - 1].bool()
    stays = drift[ids].bool() & active
    predicted = prediction[:, 8 + FLAGS.index("drifting")] >= 0.5
    return dict(
        releases=len(ids),
        active_before=int(active.sum()),
        still_active=int(stays.sum()),
        predicted_still_correct=int((stays & predicted).sum()),
        predicted_exit_correct=int((active & ~stays & ~predicted).sum()),
    )


def drift_start(frames):
    return next(
        i
        for i, r in enumerate(frames)
        if i
        and int(r["point_id"]) == 39
        and r["key_drift"] == "1"
        and frames[i - 1]["key_drift"] == "0"
    )


def corner(frames):
    """Offline event audit of the same mapped bend on eight demonstrations."""
    i = drift_start(frames)
    end = next(j for j in range(i + 1, len(frames)) if frames[j]["key_drift"] == "0")
    exit_i = next(j for j in range(i + 1, len(frames)) if frames[j]["state_drifting"] == "0")

    def time(j):
        return int(frames[j]["time_ms"])

    j = next(j for j in range(1, len(frames)) if time(j) >= 5500)
    fraction = (5500 - time(j - 1)) / (time(j) - time(j - 1))
    xz = [
        float(frames[j - 1][k]) * (1 - fraction) + float(frames[j][k]) * fraction
        for k in ("x", "z")
    ]
    return dict(
        onset_ms=time(i),
        key_span_ms=time(end) - time(i),
        xz_at_5500=xz,
        drift_on_release=int(frames[end]["state_drifting"]),
        renewed_before_exit=any(r["key_drift"] == "1" for r in frames[end:exit_i]),
        drift_after_release_ms=time(exit_i) - time(end),
        entry_speed=float(frames[i - 1]["speed"]),
        lateral=float(frames[i]["lateral_right"]),
    )


def approach(remaining, forward_speed, delay):
    """Illustrate a single approach plane. No assumptions about optimal drift timing."""
    if not all(map(math.isfinite, (remaining, forward_speed, delay))) or delay < 0:
        raise ValueError("Invalid approach measurement")
    if remaining < 0 or forward_speed <= 0:
        return "replan"
    return "due" if remaining <= forward_speed * delay else "wait"


def duration_probe(model, race, i):
    """Vary only the drift hold in a hypothetical right turn, starting before onset."""
    import torch

    state = race[1][i - 1].repeat(2, 1)
    initial = state[0, 4].item()
    action = torch.zeros(2, len(BUTTONS))
    action[:, BUTTONS.index("right")] = 1
    durations = torch.tensor([2, 6])
    for tick in range(8):
        action[:, BUTTONS.index("drift")] = tick < durations
        state = step(model, state, action, torch.full((2,), 1 / 15))
    return dict(
        hold_seconds=(durations / 15).tolist(),
        elapsed_seconds=8 / 15,
        yaw_change_deg=(state[:, 4] - initial).rad2deg().tolist(),
        speed=state[:, 2].tolist(),
        xz_distance=float((state[0, :2] - state[1, :2]).norm()),
    )


def run(root, out):
    import torch

    sources = source_races(root)
    races = [(part, encode(fs)) for part, fs in sources]
    saved = fit(races)
    out.mkdir(parents=True, exist_ok=False)
    torch.save(saved, out / "response.pt")
    model = network()
    model.load_state_dict(
        torch.load(out / "response.pt", map_location="cpu", weights_only=True)["weights"]
    )
    model.eval()
    report = dict(epoch=saved["epoch"], corner_39=[dict(part=p, **corner(f)) for p, f in sources])
    points = [r["xz_at_5500"] for r in report["corner_39"]]
    report["max_separation_at_5500"] = max(math.dist(a, b) for a in points for b in points)
    report["synthetic_approach"] = [
        dict(remaining=d, forward_speed=v, delay=0.1, decision=approach(d, v, 0.1))
        for d, v in [(15, 100), (8, 100), (-5, 100), (8, 60)]
    ]
    with torch.no_grad():
        report["releases"] = [dict(part=p, **release_counts(model, r)) for p, r in races]
        report["synthetic_duration"] = next(
            duration_probe(model, r, drift_start(f))
            for (p, f), (_, r) in zip(sources, races, strict=True)
            if p == "validation"
        )
        errors = [rollout_errors(model, r) for part, r in races if part == "test"]
        report["test"] = {}
        for h in HORIZONS:
            values = torch.cat([e[h] for e in errors])
            report["test"][h] = dict(
                windows=len(values),
                **{
                    k: dict(median=float(col.median()), p90=float(col.quantile(0.9)))
                    for k, col in zip(
                        ("seconds", "xz_error", "inertia_xz_error", "yaw_error_deg", "speed_error"),
                        values.T,
                        strict=True,
                    )
                },
            )
    (out / "report.json").write_text(json.dumps(report, allow_nan=False, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exports", type=Path, default=Path("exports"))
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    print(json.dumps(run(args.exports, args.out), indent=2))
