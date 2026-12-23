"""Train drift, side drift and brake on the frozen V1 steering split."""

import argparse
import json
import statistics
from pathlib import Path

from qqfc.training import controls, train
from qqfc.viewer import load

BUTTONS = ("drift", "side_drift", "brake")
HELD = [train.FEATURES.index("current_" + k) for k in BUTTONS]
VERSION = "qqfc.cornering.v2"


def transition(row, key):
    """0 unchanged, 1 toggle, 2 toggle twice. Unknown labels are ignored."""
    fields = (key, "press_" + key, "release_" + key)
    if not all(row["target_mask"][k] for k in fields):
        return -1
    level, down, up = (row["target"][k] for k in fields)
    previous = row["inputs"]["current_" + key]
    if any(v not in (0, 1) for v in (level, down, up, previous)):
        raise ValueError("Non-binary action")
    if level != previous + down - up:
        raise ValueError("Inconsistent transition")
    return down + up


def network():
    from torch import nn

    # Two conditional classifiers per key: released at the current tick, or held.
    return nn.Sequential(
        nn.Flatten(),
        nn.Linear(train.HISTORY * len(train.FEATURES), 128),
        nn.ReLU(),
        nn.Dropout(0.2),
        nn.Linear(128, 64),
        nn.ReLU(),
        nn.Linear(64, len(BUTTONS) * 2 * 3),
        nn.Unflatten(1, (len(BUTTONS), 2, 3)),
    )


def logits(model, normalized, held):
    choices = held[:, :, None, None].expand(-1, -1, 1, 3)
    return model(normalized).gather(2, choices).squeeze(2)


def decode(scores, threshold):
    """Apply validation-selected probability cutoffs for each button."""
    probability = scores.softmax(-1)
    changes = probability[..., 1:]
    return (changes.sum(-1) >= threshold).long() * (1 + changes.argmax(-1))


def calibrate(scores, truth, held):
    import torch

    # Maximize mean press/release F1 on the validation race alone.
    # Both transitions contribute if a key is tapped within one tick.
    def edges(y):
        return torch.stack([(y == 2) | ((y == 1) & (held == i)) for i in (0, 1)])

    actual = edges(truth)
    best = torch.full((len(BUTTONS),), -1.0)
    threshold = torch.zeros_like(best)
    for cutoff in range(90, 4, -5):
        guess = edges(decode(scores, cutoff / 100)) & (truth >= 0)
        tp = (actual & guess).sum(1)
        f1 = (2 * tp / (actual.sum(1) + guess.sum(1)).clamp_min(1)).mean(0)
        threshold[f1 > best] = cutoff / 100
        best = torch.maximum(best, f1)
    return best.mean().item(), threshold


def load_policy(path):
    """Input is the same chronological batch as V1. Return direction and key changes."""
    import torch

    saved = torch.load(path, map_location="cpu", weights_only=True)
    if (saved["version"], saved["features"], saved["buttons"], saved["history"]) != (
        VERSION,
        train.FEATURES,
        BUTTONS,
        train.HISTORY,
    ):
        raise ValueError("Incompatible V2 model")
    steer, buttons = train.network(), network()
    steer.load_state_dict(saved["steering"])
    buttons.load_state_dict(saved["weights"])
    steer.eval()
    buttons.eval()

    @torch.no_grad()
    def predict(batch):
        x = torch.as_tensor(batch, dtype=torch.float32)
        if (
            x.ndim != 3
            or x.shape[1:] != (train.HISTORY, len(train.FEATURES))
            or not torch.isfinite(x).all()
        ):
            raise ValueError("Invalid V2 input")
        held = x[:, -1, HELD]
        if not ((held == 0) | (held == 1)).all():
            raise ValueError("Invalid current button")
        normalized = (x - saved["mean"]) / saved["scale"]
        changes = decode(logits(buttons, normalized, held.long()), saved["threshold"])
        return steer(normalized).argmax(1) - 1, changes

    return predict


def rates(tp, actual, predicted):
    return dict(
        hits=tp,
        actual=actual,
        predicted=predicted,
        false_positives=predicted - tp,
        precision=tp / predicted if predicted else None,
        recall=tp / actual if actual else None,
        f1=2 * tp / (actual + predicted) if actual + predicted else None,
    )


def match_events(actual, predicted):
    """Pair exact ticks first, then adjacent ticks one-to-one within a continuous race."""
    common = set(actual) & set(predicted)
    paired = {t: t for t in common}
    remaining = set(predicted) - common
    for t in sorted(set(actual) - common):
        for candidate in (t - controls.STEP_MS, t + controls.STEP_MS):
            if candidate in remaining:
                paired[t] = candidate
                remaining.remove(candidate)
                break
    return paired


def action_metrics(races, index):
    """Compare predicted edges to observed edges. Separate races and masked stretches."""
    totals = {k: [0, 0, 0] for k in ("level", "press", "release")}
    errors = {"press": [], "release": [], "duration": []}
    durations = 0
    for race in races:
        sections = []
        for row in race:
            tick, held, actual, guess = (
                row["tick"],
                row["held"][index],
                row["actual"][index + 1],
                row["ai"][index + 1],
            )
            if actual < 0:
                continue
            if (
                not sections
                or sections[-1][-1][0] + controls.STEP_MS != tick
                or sections[-1][-1][1] != row["segment"]
            ):
                sections.append([])
            sections[-1].append((tick, row["segment"], held, actual, guess))
        for section in sections:
            edges = {"press": ([], []), "release": ([], [])}
            for t, _, held, actual, guess in section:
                for side, n in enumerate((actual, guess)):
                    if n:
                        edges["release" if held else "press"][side].append(t)
                    if n == 2:
                        edges["press" if held else "release"][side].append(t)
                a, b = held ^ (actual == 1), held ^ (guess == 1)
                totals["level"][0] += a & b
                totals["level"][1] += a
                totals["level"][2] += b
            pairs = {}
            for key, (a, b) in edges.items():
                totals[key][0] += len(set(a) & set(b))
                totals[key][1] += len(a)
                totals[key][2] += len(b)
                pairs[key] = match_events(a, b)
                errors[key].extend(abs(t - p) for t, p in pairs[key].items())
            # Duration uses only complete, ordered cycles. A same-tick tap has unknown length.
            start = None
            for t, _, held, actual, _ in section:
                if actual:
                    for j in range(actual):
                        if held ^ j:
                            if start is not None and t > start:
                                durations += 1
                                a, b = pairs["press"].get(start), pairs["release"].get(t)
                                if a is not None and b is not None and b > a:
                                    errors["duration"].append(abs((b - a) - (t - start)))
                            start = None
                        else:
                            start = t
    result = {k: rates(*counts) for k, counts in totals.items()}
    for k, deltas in errors.items():
        result.setdefault(k, {})
        result[k].update(matched=len(deltas), mae_ms=statistics.mean(deltas) if deltas else None)
    result["duration"]["complete"] = durations
    return result


def evaluate(races):
    import torch

    rows = [r for race in races for r in race]
    prev = torch.tensor([r["previous"] + 1 for r in rows])
    target = torch.tensor([r["actual"][0] + 1 for r in rows])
    predicted = torch.tensor([r["ai"][0] + 1 for r in rows])
    return dict(
        direction=train.scores(prev, target, predicted),
        **{k: action_metrics(races, i) for i, k in enumerate(BUTTONS)},
    )


def prepare(root, v1):
    import torch

    split = load(v1 / "split.json")
    files = {r["file"] for part in split["parts"].values() for r in part}
    runs = train.cohort(root, tuple(split["group"]), files=files)
    data = {}
    for part, group in runs.items():
        if [r["digest"] for r in group] != [r["data_sha256"] for r in split["parts"][part]]:
            raise ValueError("V1 driver partition changed")
        for r, expected in zip(group, split["parts"][part], strict=True):
            obs = list(train.observations(r["samples"]))
            if (
                len(obs) != expected["windows"]
                or r["report"]["config_sha256"] != split["config_sha256"]
            ):
                raise ValueError("V1 observations changed")
            x, rows = zip(*obs)
            r["rows"] = rows
            r["x"] = torch.tensor(x, dtype=torch.float32)
            r["y"] = torch.tensor([[transition(row, key) for key in BUTTONS] for row in rows])
        x = torch.cat([r["x"] for r in group])
        data[part] = (x, x[:, -1, HELD].long(), torch.cat([r["y"] for r in group]))
    return split, runs, data


def fit(root, v1, out):
    import torch

    torch.set_num_threads(2)
    torch.manual_seed(train.SEED)
    torch.use_deterministic_algorithms(True)
    split, runs, data = prepare(root, v1)
    frozen = torch.load(v1 / "steering.pt", map_location="cpu", weights_only=True)
    if (
        frozen["features"] != train.FEATURES
        or frozen["labels"] != train.LABELS
        or frozen["history"] != train.HISTORY
        or frozen["schema"] != controls.SCHEMA
    ):
        raise ValueError("V1 input or steering schema changed")
    x, held, y = data["train"]
    vx, vheld, vy = data["validation"]
    mean, scale = frozen["mean"], frozen["scale"]
    expected_scale = x.std((0, 1))
    expected_scale[expected_scale < 1e-6] = 1
    if not torch.allclose(x.mean((0, 1)), mean) or not torch.allclose(expected_scale, scale):
        raise ValueError("Training observations no longer match V1 preprocessing")
    x, vx = (x - mean) / scale, (vx - mean) / scale
    model = network()
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.002)
    # Upweight rare transitions, with a cap on very small classes.
    counts = torch.stack([(y == c).sum(0) for c in range(3)], dim=1)
    weight = (counts[:, :1] / counts.clamp_min(1)).sqrt().clamp(1, 12)
    best = -1
    curve = []
    for epoch in range(1, train.EPOCHS + 1):
        model.train()
        for idx in torch.randperm(len(x)).split(128):
            optimizer.zero_grad()
            scores = logits(model, x[idx], held[idx])
            labels = y[idx]
            loss = torch.nn.functional.cross_entropy(
                scores.transpose(1, 2), labels, reduction="none", ignore_index=-1
            )
            (loss * weight.T[labels.clamp_min(0), torch.arange(len(BUTTONS))]).mean().backward()
            optimizer.step()
        model.eval()
        with torch.no_grad():
            scores = logits(model, vx, vheld)
            metric, threshold = calibrate(scores, vy, vheld)
            curve.append(metric)
            if metric > best:
                best = metric
                reference = decode(scores, threshold)
                checkpoint = dict(
                    version=VERSION,
                    features=train.FEATURES,
                    buttons=BUTTONS,
                    history=train.HISTORY,
                    epoch=epoch,
                    threshold=threshold,
                    weights={k: v.clone() for k, v in model.state_dict().items()},
                    mean=mean,
                    scale=scale,
                    steering=frozen["weights"],
                )
    out.mkdir(parents=True, exist_ok=False)
    torch.save(checkpoint, out / "cornering.pt")
    predict = load_policy(out / "cornering.pt")
    if not torch.equal(reference, predict(data["validation"][0])[1]):
        raise ValueError("V2 reload mismatch")
    result = dict(
        seed=train.SEED,
        torch_version=str(torch.__version__),
        windows={k: len(v[0]) for k, v in data.items()},
        buttons=BUTTONS,
        training_counts=counts.tolist(),
        best_epoch=checkpoint["epoch"],
        validation_f1=curve,
        thresholds=checkpoint["threshold"].tolist(),
        by_run={},
    )
    comparison = {}
    for part, group in runs.items():
        races = []
        for run in group:
            direction, changes = predict(run["x"])
            race = []
            for row, d, actual, guess in zip(
                run["rows"], direction.tolist(), run["y"].tolist(), changes.tolist(), strict=True
            ):
                race.append(
                    dict(
                        t=row["target_ms"],
                        tick=row["tick_ms"],
                        segment=row["segment"],
                        previous=row["inputs"]["current_direction"],
                        held=[row["inputs"]["current_" + k] for k in BUTTONS],
                        actual=[row["target"]["direction"], *actual],
                        ai=[d, *guess],
                    )
                )
            races.append(race)
            result["by_run"][run["report"]["file"]] = evaluate([race])
            comparison[run["source"]] = dict(part=part, rows=race)
        result[part] = evaluate(races)
    if result["test"]["direction"] != load(v1 / "metrics.json")["test"]["mlp"]:
        raise ValueError("V1 steering regression")
    for name, doc in (("metrics", result), ("split", split), ("comparison", comparison)):
        (out / (name + ".json")).write_text(
            json.dumps(doc, allow_nan=False, indent=None if name == "comparison" else 2),
            encoding="utf8",
        )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exports", type=Path, default=Path("exports"))
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    ai = args.exports / "ai"
    report = fit(args.exports, ai / "tiangong-steering-v1", args.out or ai / "tiangong-v2")
    print(json.dumps(report["test"], indent=2))
