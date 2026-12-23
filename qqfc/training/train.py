"""Offline steering imitation on one matched cohort of full, independent replays."""

import argparse
import json
import math
import random
from collections import defaultdict, deque
from pathlib import Path

from qqfc.training import baseline, controls, dataset
from qqfc.viewer import load

HISTORY = 5
SEED = 206
EPOCHS = 40
FEATURES = controls.INPUTS
LABELS = baseline.LABELS


def split_runs(records):
    """Keep player IDs in memory. Return stable, whole-player splits."""
    groups = defaultdict(list)
    seen = set()
    for record in records:
        if not record["player"]:
            raise ValueError("Unknown driver")
        if seen.intersection((record["digest"], record["signature"])):
            raise ValueError("Duplicate run or trace")
        seen.update((record["digest"], record["signature"]))
        groups[record["player"]].append(record)
    drivers = sorted(groups, key=lambda p: min(r["digest"] for r in groups[p]))
    if len(drivers) < 4:
        raise ValueError("Need at least four distinct drivers")
    random.Random(SEED).shuffle(drivers)
    subsets = {"train": drivers[:-3], "validation": drivers[-3:-2], "test": drivers[-2:]}
    return {
        part: [r for driver in players for r in groups[driver]] for part, players in subsets.items()
    }


def cohort(root, group, *, files=None):
    """Join the control files to verified source races by uncompressed content digest."""
    library = root / "ai/controls-v1"
    catalog = load(library / "summary.json")
    index = {}
    for row in catalog["runs"]:
        if files is not None and row["file"] not in files:
            continue
        if (row["map_id"], row["protocol"], *row["mode"], row["car_id"]) != group:
            continue
        doc = load(library / row["file"])
        report = doc["report"]
        if (
            doc["schema"] != controls.SCHEMA
            or tuple(doc["input_order"]) != FEATURES
            or report["step_ms"] != controls.STEP_MS
            or any(
                report[k] != row[k]
                for k in ("map_id", "protocol", "mode", "car_id", "config_sha256")
            )
            or report["ticks"] != len(doc["samples"])
            or doc["data_sha256"] in index
        ):
            raise ValueError("Incompatible or duplicate controls")
        index[doc["data_sha256"]] = (row, doc["samples"])
    if len({row["config_sha256"] for row, _ in index.values()}) != 1:
        raise ValueError("Expected one map configuration and a nonempty cohort")
    records = []
    for path in sorted(root.glob("uploads/*/summary.json")) + sorted(root.glob("*/summary.json")):
        meta = load(path)
        digest = meta.get("data_sha256")
        if digest not in index:
            continue
        run = dataset.inspect_run(path.parent)
        if (*run["group"], run["car"]) != group:
            raise ValueError("Source and control groups differ")
        row, samples = index.pop(digest)
        records.append(dict(**run, report=row, samples=samples, source=meta["source_sha256"]))
    if index:
        raise ValueError("No verified source for one or more controls")
    return split_runs(records)


def observations(samples):
    """Use current and preceding observations only. Never borrow history from another race."""
    history = deque(maxlen=HISTORY)
    last = None
    for row in samples:
        t = row["tick_ms"]
        if last != (row["segment"], t - controls.STEP_MS):
            history.clear()
        last = (row["segment"], t)
        if not all(row["input_mask"][k] for k in FEATURES):
            history.clear()
            continue
        values = tuple(row["inputs"][k] for k in FEATURES)
        if row["observed_ms"] > t or not all(map(math.isfinite, values)):
            raise ValueError("Invalid or future observation")
        history.append(values)
        if len(history) == HISTORY and row["target_mask"]["direction"]:
            if not t < row["target_ms"] <= t + controls.STEP_MS:
                raise ValueError("Target outside next decision interval")
            previous = row["inputs"]["current_direction"]
            target = row["target"]["direction"]
            if previous not in (-1, 0, 1) or target not in (-1, 0, 1):
                raise ValueError("Unexpected steering class")
            yield tuple(history), row


def windows(samples):
    for history, row in observations(samples):
        yield history, row["inputs"]["current_direction"] + 1, row["target"]["direction"] + 1


def network():
    from torch import nn

    return nn.Sequential(
        nn.Flatten(),
        nn.Linear(HISTORY * len(FEATURES), 96),
        nn.ReLU(),
        nn.Dropout(0.2),
        nn.Linear(96, 48),
        nn.ReLU(),
        nn.Linear(48, 3),
    )


def load_policy(path):
    """Return a CPU predictor for batches of five chronological input vectors."""
    import torch

    saved = torch.load(path, map_location="cpu", weights_only=True)
    if (saved["features"], saved["history"], saved["labels"], saved["schema"]) != (
        FEATURES,
        HISTORY,
        LABELS,
        controls.SCHEMA,
    ):
        raise ValueError("Incompatible steering model")
    model = network()
    model.load_state_dict(saved["weights"])
    model.eval()

    @torch.no_grad()
    def predict(batch):
        x = torch.as_tensor(batch, dtype=torch.float32)
        if x.ndim != 3 or x.shape[1:] != (HISTORY, len(FEATURES)) or not torch.isfinite(x).all():
            raise ValueError("Invalid steering input")
        return model((x - saved["mean"]) / saved["scale"]).argmax(1)

    return predict


def scores(previous, target, predictions):
    cases = [
        baseline.Sample(0, controls.STEP_MS, (), LABELS[a], LABELS[b])
        for a, b in zip(previous.tolist(), target.tolist(), strict=True)
    ]
    result = baseline.metrics(cases, [LABELS[i] for i in predictions.tolist()])
    result["windows"] = len(cases)
    return result


def train(root, group, out):
    import torch

    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    splits = cohort(root, group)
    manifest = {}
    batches = {}
    for part, runs in splits.items():
        manifest[part] = []
        tensors = []
        for r in runs:
            cases = list(windows(r["samples"]))
            if not cases:
                raise ValueError("Race has no usable history")
            x, prev, y = zip(*cases)
            tensors.append(
                (torch.tensor(x, dtype=torch.float32), torch.tensor(prev), torch.tensor(y))
            )
            manifest[part].append(
                dict(
                    file=r["report"]["file"],
                    data_sha256=r["digest"],
                    client=r["report"]["client"],
                    windows=len(cases),
                    press_windows=r["report"]["press_windows"],
                )
            )
        batches[part] = tuple(torch.cat(t) for t in zip(*tensors))
    out.mkdir(parents=True, exist_ok=False)
    manifest = dict(
        group=group,
        config_sha256=splits["train"][0]["report"]["config_sha256"],
        seed=SEED,
        parts=manifest,
    )
    (out / "split.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
    x, _, y = batches["train"]
    vx, _, vy = batches["validation"]
    if len(x) < 15:
        raise ValueError("Need at least 15 training windows for the neighbor baseline")
    mean, scale = x.mean((0, 1)), x.std((0, 1))
    scale[scale < 1e-6] = 1
    x, vx = (x - mean) / scale, (vx - mean) / scale
    model = network()
    opt = torch.optim.AdamW(model.parameters(), lr=0.002)
    loss = torch.nn.CrossEntropyLoss()
    best = math.inf
    chosen = 0
    reference = None
    curve = []
    for epoch in range(1, EPOCHS + 1):
        model.train()
        for idx in torch.randperm(len(x)).split(128):
            opt.zero_grad()
            loss(model(x[idx]), y[idx]).backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            logits = model(vx)
            value = loss(logits, vy).item()
            curve.append(dict(epoch=epoch, validation_loss=value))
            if value < best:
                best, chosen = value, epoch
                torch.save(
                    dict(
                        weights=model.state_dict(),
                        mean=mean,
                        scale=scale,
                        features=FEATURES,
                        labels=LABELS,
                        history=HISTORY,
                        schema=controls.SCHEMA,
                    ),
                    out / "steering.pt",
                )
                reference = logits.argmax(1)
    if reference is None:
        raise ValueError("No finite validation loss")
    predict = load_policy(out / "steering.pt")
    if not torch.equal(reference, predict(batches["validation"][0])):
        raise ValueError("Reloaded predictions differ")
    test, prev, target = batches["test"]
    guesses = predict(test)
    # Same training-only scaling and identical test windows for all three methods.
    knn = []
    for block in ((test - mean) / scale).split(128):
        distances = torch.cdist(block.flatten(1), x.flatten(1))
        indices = distances.topk(15, largest=False).indices
        knn.append(y[indices].mode(dim=1).values)
    methods = {"hold": prev, "knn15": torch.cat(knn), "mlp": guesses}
    result = dict(
        seed=SEED,
        torch_version=str(torch.__version__),
        best_epoch=chosen,
        curve=curve,
        windows={k: len(v[0]) for k, v in batches.items()},
        test={k: scores(prev, target, p) for k, p in methods.items()},
        by_run={},
    )
    start = 0
    for run in manifest["parts"]["test"]:
        end = start + run["windows"]
        result["by_run"][run["file"]] = {
            k: scores(prev[start:end], target[start:end], p[start:end]) for k, p in methods.items()
        }
        start = end
    (out / "metrics.json").write_text(
        json.dumps(result, indent=2, allow_nan=False), encoding="utf8"
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exports", type=Path, default=Path("exports"))
    parser.add_argument(
        "--group",
        type=int,
        nargs=6,
        default=[206, 15327, 0, 4, 45, 42070],
        metavar=("MAP", "PROTOCOL", "MATCH", "RACE", "MODE", "CAR"),
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = train(args.exports, tuple(args.group), args.out)
        print(json.dumps(result["test"], indent=2))
    except (ValueError, OSError, KeyError, ImportError) as error:
        parser.error(str(error))
