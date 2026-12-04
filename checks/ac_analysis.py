"""Reproduce the preliminary A/C analysis from one row per planned repeat."""

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean, quantiles


CONDITIONS = (("A", "Full"), ("A", "Short"), ("C", "Full"), ("C", "Short"))
CONTRASTS = (
    (("C", "Full"), ("A", "Full")),
    (("C", "Short"), ("A", "Short")),
    (("A", "Full"), ("A", "Short")),
    (("C", "Full"), ("C", "Short")),
)
METRICS = ("D", "F")
UNKNOWN = "UNKNOWN"


def _validate(data):
    if data["purpose"] not in ("synthetic", "scientific"):
        raise ValueError("the analysis accepts synthetic fixtures or a curated scientific cohort")
    defects = {}
    classes = {}
    repeats_by_cell = defaultdict(set)
    if not data["runs"]:
        raise ValueError("the planned run table is empty")
    for row in data["runs"]:
        defect = row["defect"]
        defect_class = row["defect_class"]
        repeat = row["repeat"]
        condition = (row["method"], row["requirements"])
        if not isinstance(defect, str) or not defect or not isinstance(defect_class, str) or not defect_class:
            raise ValueError("defect and defect_class must be nonempty strings")
        if condition not in CONDITIONS or type(repeat) is not int or repeat < 1:
            raise ValueError(f"invalid condition or repeat for {defect}")
        if type(row["quota_affected"]) is not bool:
            raise ValueError("quota_affected must be a boolean")
        for metric in METRICS:
            value = row[metric]
            if value != UNKNOWN and (type(value) is not int or value not in (0, 1)):
                raise ValueError(f"{metric} must be 0, 1 or UNKNOWN")
        if classes.setdefault(defect, defect_class) != defect_class:
            raise ValueError(f"conflicting classes for {defect}")
        repeats = repeats_by_cell[defect, condition]
        if repeat in repeats:
            raise ValueError(f"duplicate planned repeat for {defect}, {condition}, {repeat}")
        repeats.add(repeat)
        defects.setdefault(defect, defaultdict(list))[condition].append(row)
    for defect in defects:
        expected = repeats_by_cell[defect, CONDITIONS[0]]
        if not expected or any(repeats_by_cell[defect, condition] != expected for condition in CONDITIONS):
            raise ValueError(f"incomplete planned design for {defect}; include UNKNOWN rows when necessary")
    groups = defaultdict(list)
    for defect in sorted(defects):
        groups[classes[defect]].append(defect)
    return defects, groups


def _bootstrap(values, draws, seed):
    if len(values) < 2:
        return None
    randomizer = random.Random(seed)
    estimates = [
        mean(randomizer.choices(values, k=len(values)))
        for _ in range(draws)
    ]
    percentiles = quantiles(estimates, n=40, method="inclusive")
    return [percentiles[0], percentiles[-1]]


def _defect_rate(values):
    known = [value for value in values if value != UNKNOWN]
    return {
        "lower": sum(known) / len(values) if values else None,
        "defined": mean(known) if known else None,
        "upper": (sum(known) + len(values) - len(known)) / len(values) if values else None,
        "planned_runs": len(values),
        "defined_runs": len(known),
        "unknown_runs": len(values) - len(known),
    }


def _average(values):
    return mean(values) if values else None


def _condition(rows, metric, draws, seed, exclude_quota):
    per_defect = {
        defect: _defect_rate([
            row[metric] for row in repeated
            if not (exclude_quota and row["quota_affected"])
        ])
        for defect, repeated in rows.items()
    }
    estimates = {
        key: [rate[key] for rate in per_defect.values() if rate[key] is not None]
        for key in ("lower", "defined", "upper")
    }
    planned = sum(map(len, rows.values()))
    retained = sum(rate["planned_runs"] for rate in per_defect.values())
    return per_defect, {
        **{key: _average(values) for key, values in estimates.items()},
        "interval95": _bootstrap(estimates["defined"], draws, seed),
        "planned_defects": len(per_defect),
        "retained_defects": len(estimates["lower"]),
        "defined_defects": len(estimates["defined"]),
        "defined_defect_coverage": len(estimates["defined"]) / len(per_defect),
        "planned_runs": planned,
        "retained_runs": retained,
        "excluded_runs": planned - retained,
        "quota_affected_runs": sum(row["quota_affected"] for repeated in rows.values() for row in repeated),
        "defined_runs": sum(rate["defined_runs"] for rate in per_defect.values()),
        "unknown_runs": sum(rate["unknown_runs"] for rate in per_defect.values()),
    }


def _contrast(left, right, draws, seed):
    lower, defined, upper = [], [], []
    for defect, a in left.items():
        b = right[defect]
        if a["lower"] is not None and b["lower"] is not None:
            lower.append(a["lower"] - b["upper"])
            upper.append(a["upper"] - b["lower"])
        if a["defined"] is not None and b["defined"] is not None:
            defined.append(a["defined"] - b["defined"])
    return {
        "lower": _average(lower), "defined": _average(defined), "upper": _average(upper),
        "interval95": _bootstrap(defined, draws, seed),
        "planned_defects": len(left), "bounded_defects": len(lower),
        "paired_defects": len(defined), "paired_defect_coverage": len(defined) / len(left),
    }


def _summarize(defects, draws, seed, exclude_quota=False):
    rows = {
        condition: {defect: cells[condition] for defect, cells in defects.items()}
        for condition in CONDITIONS
    }
    rates, conditions = {}, {}
    for condition, data in rows.items():
        label = "/".join(condition)
        rates[condition], conditions[label] = {}, {}
        for metric in METRICS:
            rates[condition][metric], conditions[label][metric] = _condition(data, metric, draws, seed, exclude_quota)
    contrasts = {
        f"{'/'.join(left)}-{'/'.join(right)}": {
            metric: _contrast(rates[left][metric], rates[right][metric], draws, seed)
            for metric in METRICS
        }
        for left, right in CONTRASTS
    }
    return {"conditions": conditions, "contrasts": contrasts}


def analyze(data, *, draws=10000, seed=74113):
    if type(draws) is not int or draws < 2:
        raise ValueError("draws must be an integer of at least two")
    defects, groups = _validate(data)
    defects = dict(sorted(defects.items()))
    return {
        "purpose": data["purpose"], "status": "preliminary", "draws": draws, "seed": seed,
        "main": _summarize(defects, draws, seed),
        "excluding_quota": _summarize(defects, draws, seed, exclude_quota=True),
        "by_defect_class": {
            name: _summarize({defect: defects[defect] for defect in ids}, draws, seed)
            for name, ids in sorted(groups.items())
        },
        "proposed_targets": {
            "H1": {"D_C_Full_minus_A_Full_at_least": 0.10, "F_C_Full_at_most": 0.05},
            "H2": {"D_A_Full_minus_A_Short_at_least": 0.05},
        },
    }


def _table(result):
    for analysis, summary in (
        ("main", result["main"]),
        ("excluding_quota", result["excluding_quota"]),
        *((f"class:{name}", summary) for name, summary in result["by_defect_class"].items()),
    ):
        for kind, sections in summary.items():
            for label, metrics in sections.items():
                for metric, estimates in metrics.items():
                    yield {
                        "purpose": result["purpose"], "analysis": analysis, "kind": kind, "label": label,
                        "metric": metric, **{key: value for key, value in estimates.items() if key != "interval95"},
                        "interval95_low": (estimates["interval95"] or [None, None])[0],
                        "interval95_high": (estimates["interval95"] or [None, None])[1],
                    }


def _plot(result, path):
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(11, 4), layout="constrained")
    contrasts = result["main"]["contrasts"]
    for metric, axis in zip(METRICS, axes):
        for position, estimates in enumerate(contrasts.values()):
            entry = estimates[metric]
            if entry["lower"] is not None:
                axis.hlines(position, entry["lower"] * 100, entry["upper"] * 100, color="0.7", linewidth=5)
            if entry["interval95"] is not None:
                axis.hlines(position, *(value * 100 for value in entry["interval95"]), color="C0", linewidth=2)
            if entry["defined"] is not None:
                axis.plot(entry["defined"] * 100, position, "o", color="C0")
        axis.set(yticks=range(len(contrasts)), yticklabels=list(contrasts), xlabel="Percentage points", title=metric)
        axis.axvline(0, color="0.5", linestyle="--")
    fig.suptitle(f"{result['purpose'].capitalize()} cohort · A/C paired contrasts")
    fig.supxlabel("Gray: UNKNOWN bounds · Blue: defined estimate and 95% bootstrap interval")
    fig.savefig(path)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--draws", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=74113)
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--plot", type=Path, help="PNG/PDF path (requires matplotlib)")
    args = parser.parse_args()
    result = analyze(json.loads(args.input.read_text(encoding="utf-8")), draws=args.draws, seed=args.seed)
    if args.csv:
        rows = list(_table(result))
        with args.csv.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(dict.fromkeys(key for row in rows for key in row)))
            writer.writeheader()
            writer.writerows(rows)
    if args.plot:
        _plot(result, args.plot)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
