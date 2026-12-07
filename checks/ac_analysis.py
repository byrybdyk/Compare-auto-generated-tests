"""Reproduce the preliminary A/C analysis from one row per planned repeat."""

import argparse
import csv
import hashlib
import json
import random
from collections import defaultdict
from itertools import chain
from pathlib import Path
from statistics import mean

CONDITIONS = (("A", "Full"), ("A", "Short"), ("C", "Full"), ("C", "Short"))
CONTRASTS = (
    (("C", "Full"), ("A", "Full")),
    (("C", "Short"), ("A", "Short")),
    (("A", "Full"), ("A", "Short")),
    (("C", "Full"), ("C", "Short")),
)
METRICS = ("D", "F")
UNKNOWN = "UNKNOWN"
DEFAULT_CORPUS = Path(__file__).resolve().parents[1] / "corpus.json"


def _scientific_rows(rows, corpus):
    from checks.corpus.catalog import validate_catalog

    allowed = set(validate_catalog(corpus)["scientific"])
    retained = []
    reasons = {"provider": 0, "profile": 0, "corpus": 0}
    for row in rows:
        if row.get("provider") not in ("Codex", "Ollama"):
            reasons["provider"] += 1
        elif row.get("generation_profile") != "experiment":
            reasons["profile"] += 1
        elif not isinstance(row.get("defect"), str) or row["defect"] not in allowed:
            reasons["corpus"] += 1
        else:
            retained.append(row)
    return retained, {
        "input_runs": len(rows), "eligible_runs": len(retained),
        "excluded_runs": len(rows) - len(retained),
        "exclusion_counts": reasons,
        "corpus_sha256": hashlib.sha256(Path(corpus).read_bytes()).hexdigest(),
    }


def _validate(rows, allow_incomplete):
    defects = {}
    classes = {}
    repeats_by_cell = defaultdict(set)
    if not rows:
        raise ValueError("the planned run table has no eligible rows")
    for row in rows:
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
    if not allow_incomplete:
        for defect in defects:
            expected = repeats_by_cell[defect, CONDITIONS[0]]
            if not expected or any(repeats_by_cell[defect, condition] != expected for condition in CONDITIONS):
                raise ValueError(f"incomplete planned design for {defect}; include UNKNOWN rows when necessary")
    groups = defaultdict(list)
    for defect in sorted(defects):
        groups[classes[defect]].append(defect)
    return defects, groups


def _bootstrap(values, draws, seed, confidence):
    if len(values) < 2:
        return None
    randomizer = random.Random(seed)
    estimates = [
        mean(randomizer.choices(values, k=len(values)))
        for _ in range(draws)
    ]
    estimates.sort()
    tail = (1 - confidence) / 2
    interval = []
    for probability in (tail, 1 - tail):
        rank = probability * (draws - 1)
        index = int(rank)
        fraction = rank - index
        interval.append(estimates[index] + fraction * (estimates[min(index + 1, draws - 1)] - estimates[index]))
    return interval


def _interval(values, draws, seed, confidence):
    interval = _bootstrap(values, draws, seed, confidence)
    result = {"bootstrap_interval": interval}
    if confidence == 0.95:
        result["interval95"] = interval
    return result


def _defect_rate(values):
    known = [value for value in values if value != UNKNOWN]
    return {
        "lower": sum(known) / len(values) if values else None,
        "defined": mean(known) if known else None,
        "upper": (sum(known) + len(values) - len(known)) / len(values) if values else None,
        "retained_runs": len(values),
        "defined_runs": len(known),
        "unknown_runs": len(values) - len(known),
    }


def _average(values):
    return mean(values) if values else None


def _condition(rows, metric, draws, seed, confidence, exclude_quota):
    per_defect = {
        defect: {
            **_defect_rate([
                row[metric] for row in repeated if not (exclude_quota and row["quota_affected"])
            ]),
            "planned_runs": len(repeated),
            "quota_affected_runs": sum(row["quota_affected"] for row in repeated),
        }
        for defect, repeated in rows.items()
    }
    estimates = {
        key: [rate[key] for rate in per_defect.values() if rate[key] is not None]
        for key in ("lower", "defined", "upper")
    }
    planned = sum(map(len, rows.values()))
    retained = sum(rate["retained_runs"] for rate in per_defect.values())
    defined_runs = sum(rate["defined_runs"] for rate in per_defect.values())
    return per_defect, {
        **{key: _average(values) for key, values in estimates.items()},
        **_interval(estimates["defined"], draws, seed, confidence),
        "planned_defects": len(per_defect),
        "observed_defects": sum(bool(repeated) for repeated in rows.values()),
        "missing_defects": sum(not repeated for repeated in rows.values()),
        "retained_defects": len(estimates["lower"]),
        "defined_defects": len(estimates["defined"]),
        "defined_defect_coverage": len(estimates["defined"]) / len(per_defect),
        "planned_runs": planned,
        "retained_runs": retained,
        "excluded_runs": planned - retained,
        "quota_affected_runs": sum(rate["quota_affected_runs"] for rate in per_defect.values()),
        "defined_runs": defined_runs,
        "defined_run_coverage": defined_runs / retained if retained else None,
        "unknown_runs": sum(rate["unknown_runs"] for rate in per_defect.values()),
    }


def _contrast(left, right, draws, seed, confidence):
    lower, defined, upper, zero, one = [], [], [], [], []
    for defect, a in left.items():
        b = right[defect]
        if a["lower"] is not None and b["lower"] is not None:
            lower.append(a["lower"] - b["upper"])
            upper.append(a["upper"] - b["lower"])
            zero.append(a["lower"] - b["lower"])
            one.append(a["upper"] - b["upper"])
        if a["defined"] is not None and b["defined"] is not None:
            defined.append(a["defined"] - b["defined"])
    return {
        "lower": _average(lower), "defined": _average(defined), "upper": _average(upper),
        "unknown_as_zero": _average(zero), "unknown_as_one": _average(one),
        **_interval(defined, draws, seed, confidence),
        "planned_defects": len(left), "bounded_defects": len(lower),
        "bounded_defect_coverage": len(lower) / len(left),
        "paired_defects": len(defined), "paired_defect_coverage": len(defined) / len(left),
    }


def _summarize(defects, draws, seed, confidence, exclude_quota=False):
    rows = {
        condition: {defect: cells.get(condition, []) for defect, cells in defects.items()}
        for condition in CONDITIONS
    }
    rates, conditions, per_defect = {}, {}, {}
    for condition, data in rows.items():
        label = "/".join(condition)
        rates[condition], conditions[label] = {}, {}
        for metric in METRICS:
            rates[condition][metric], conditions[label][metric] = _condition(
                data, metric, draws, seed, confidence, exclude_quota,
            )
        per_defect[label] = {
            defect: {metric: rates[condition][metric][defect] for metric in METRICS}
            for defect in defects
        }
    contrasts = {
        f"{'/'.join(left)}-{'/'.join(right)}": {
            metric: _contrast(rates[left][metric], rates[right][metric], draws, seed, confidence)
            for metric in METRICS
        }
        for left, right in CONTRASTS
    }
    return {"conditions": conditions, "contrasts": contrasts, "per_defect": per_defect}


def analyze(data, *, draws=10000, seed=74113, confidence=0.95, allow_incomplete=False, corpus=DEFAULT_CORPUS):
    if type(draws) is not int or draws < 2:
        raise ValueError("draws must be an integer of at least two")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    if type(confidence) not in (int, float) or not 0 < confidence < 1:
        raise ValueError("confidence must be strictly between zero and one")
    purpose = data["purpose"]
    if purpose not in ("synthetic", "scientific"):
        raise ValueError("the analysis accepts synthetic fixtures or a curated scientific cohort")
    rows = data["runs"]
    selection = None
    if purpose == "scientific":
        rows, selection = _scientific_rows(rows, corpus)
    defects, groups = _validate(rows, allow_incomplete)
    defects = dict(sorted(defects.items()))
    return {
        "purpose": purpose, "status": "preliminary", "draws": draws, "seed": seed,
        "confidence": confidence, "allow_incomplete": allow_incomplete, "selection": selection,
        "main": _summarize(defects, draws, seed, confidence),
        "excluding_quota": _summarize(defects, draws, seed, confidence, exclude_quota=True),
        "by_defect_class": {
            name: _summarize({defect: defects[defect] for defect in ids}, draws, seed, confidence)
            for name, ids in sorted(groups.items())
        },
    }


def _table(result):
    for analysis, summary in (
        ("main", result["main"]),
        ("excluding_quota", result["excluding_quota"]),
        *((f"class:{name}", summary) for name, summary in result["by_defect_class"].items()),
    ):
        entries = (
            (kind, label, None, metrics)
            for kind in ("conditions", "contrasts") for label, metrics in summary[kind].items()
        )
        defect_entries = (
            ("per_defect", label, defect, metrics)
            for label, defects in summary["per_defect"].items() for defect, metrics in defects.items()
        )
        for kind, label, defect, metrics in chain(entries, defect_entries):
            for metric, estimates in metrics.items():
                row = {
                    **{key: result[key] for key in ("purpose", "status", "draws", "seed", "confidence",
                                                   "allow_incomplete")},
                    "analysis": analysis, "kind": kind, "label": label, "defect": defect, "metric": metric,
                    **{key: value for key, value in estimates.items() if key not in ("interval95", "bootstrap_interval")},
                }
                row["input_sha256"] = result.get("input_sha256")
                row["corpus_sha256"] = (result["selection"] or {}).get("corpus_sha256")
                for key in ("bootstrap_interval", "interval95"):
                    if key in estimates:
                        row[f"{key}_low"], row[f"{key}_high"] = estimates[key] or (None, None)
                yield row


def _plot(result, path):
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(11, 4), layout="constrained")
    contrasts = result["main"]["contrasts"]
    for metric, axis in zip(METRICS, axes):
        for position, estimates in enumerate(contrasts.values()):
            entry = estimates[metric]
            if entry["lower"] is not None:
                axis.hlines(position, entry["lower"] * 100, entry["upper"] * 100, color="0.7", linewidth=5)
            if entry["bootstrap_interval"] is not None:
                axis.hlines(position, *(value * 100 for value in entry["bootstrap_interval"]), color="C0", linewidth=2)
            if entry["defined"] is not None:
                axis.plot(entry["defined"] * 100, position, "o", color="C0")
        axis.set(yticks=range(len(contrasts)), yticklabels=list(contrasts), xlabel="Percentage points", title=metric)
        axis.axvline(0, color="0.5", linestyle="--")
    fig.suptitle(f"{result['purpose'].capitalize()} cohort · A/C paired contrasts")
    fig.supxlabel(f"Gray: UNKNOWN bounds · Blue: defined estimate and {result['confidence']:.1%} bootstrap interval")
    fig.savefig(path)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--draws", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=74113)
    parser.add_argument("--confidence", type=float, default=0.95)
    parser.add_argument("--allow-incomplete", action="store_true", help="summarize the available cells of an incomplete design")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS, help="versioned corpus catalog for scientific input")
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--json", type=Path, help="write JSON here instead of stdout")
    parser.add_argument("--plot", type=Path, help="PNG/PDF path (requires matplotlib)")
    args = parser.parse_args()
    try:
        outputs = [path.resolve() for path in (args.csv, args.json, args.plot) if path]
        if len(set(outputs)) != len(outputs) or set(outputs) & {args.input.resolve(), args.corpus.resolve()}:
            raise ValueError("input, corpus and output paths must not overlap")
        source = args.input.read_bytes()
        result = analyze(json.loads(source.decode("utf-8")), draws=args.draws, seed=args.seed,
                         confidence=args.confidence, allow_incomplete=args.allow_incomplete, corpus=args.corpus)
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(1, f"{error}\n")
    result["input_sha256"] = hashlib.sha256(source).hexdigest()
    if args.csv:
        rows = list(_table(result))
        with args.csv.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(dict.fromkeys(key for row in rows for key in row)))
            writer.writeheader()
            writer.writerows(rows)
    if args.plot:
        _plot(result, args.plot)
    payload = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if args.json:
        args.json.write_text(payload, encoding="utf-8", newline="\n")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
