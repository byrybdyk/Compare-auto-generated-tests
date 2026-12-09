"""Analyze A/C outcomes from one row per planned repeat."""

import argparse
import csv
import hashlib
import json
import platform
import random
from collections import defaultdict
from itertools import chain
from pathlib import Path
from statistics import mean

from app.technical_execution import SCIENTIFIC_V1

CONDITIONS = (("A", "Full"), ("A", "Short"), ("C", "Full"), ("C", "Short"))
CONTRASTS = (
    (("C", "Full"), ("A", "Full")),
    (("C", "Short"), ("A", "Short")),
    (("A", "Full"), ("A", "Short")),
    (("C", "Full"), ("C", "Short")),
)
METRICS = ("D", "F")
PROTOCOL_METRICS = (*METRICS, "F_all")
REPEATS = 3
DEFECT_COUNT = 30
UNKNOWN = "UNKNOWN"
DEFAULT_CORPUS = Path(__file__).resolve().parents[1] / "corpus.json"


def _scientific_rows(rows, corpus, frozen_sha256, cohort_sha256):
    from checks.corpus.catalog import validate_catalog

    digest = hashlib.sha256(Path(corpus).read_bytes()).hexdigest()
    if not frozen_sha256 or digest != frozen_sha256 or cohort_sha256 != digest:
        raise ValueError("the cohort and catalog must match the independently supplied frozen corpus SHA-256")
    manifests = validate_catalog(corpus, include_manifests=True)["scientific"]
    classes = {defect: pair.get("defect_class") for defect, pair in manifests.items()}
    if len(classes) != DEFECT_COUNT or any(not name for name in classes.values()):
        raise ValueError("the frozen scientific cohort requires 30 classified defects")
    retained = []
    reasons = dict.fromkeys(("provider", "profile", "execution_order", "protocol_version", "corpus"), 0)
    for row in rows:
        if row.get("provider") not in ("Codex", "Ollama"):
            reasons["provider"] += 1
        elif row.get("generation_profile") != "experiment":
            reasons["profile"] += 1
        elif row.get("execution_order") != SCIENTIFIC_V1:
            reasons["execution_order"] += 1
        elif row.get("protocol_version") != "generation-4":
            reasons["protocol_version"] += 1
        elif not isinstance(row.get("defect"), str) or row["defect"] not in classes:
            reasons["corpus"] += 1
        else:
            if row.get("defect_manifest_sha256") != manifests[row["defect"]]["manifest_sha256"]:
                raise ValueError(f"run does not match the frozen pair manifest: {row['defect']}")
            retained.append(row)
    return retained, classes, {
        "input_runs": len(rows), "eligible_runs": len(retained),
        "excluded_runs": len(rows) - len(retained),
        "exclusion_counts": reasons,
        "corpus_sha256": digest,
    }


def _validate(rows, allow_incomplete, metrics=METRICS):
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
        for metric in metrics:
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
    return _percentile_interval(estimates, confidence)


def _percentile_interval(estimates, confidence):
    estimates.sort()
    draws = len(estimates)
    tail = (1 - confidence) / 2
    interval = []
    for probability in (tail, 1 - tail):
        rank = probability * (draws - 1)
        index = int(rank)
        fraction = rank - index
        interval.append(estimates[index] + fraction * (estimates[min(index + 1, draws - 1)] - estimates[index]))
    return interval


def _interval(values, draws, seed, confidence):
    interval = _bootstrap(values, draws, seed, confidence) if draws else None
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
        "confirmed_events": sum(known),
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
            "missing_runs": sum(row.get("missing", False) for row in repeated),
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
    quota_affected = sum(rate["quota_affected_runs"] for rate in per_defect.values())
    missing = sum(rate["missing_runs"] for rate in per_defect.values())
    return per_defect, {
        **{key: _average(values) for key, values in estimates.items()},
        **_interval(estimates["defined"], draws, seed, confidence),
        "planned_defects": len(per_defect),
        "observed_defects": sum(rate["planned_runs"] > rate["missing_runs"] for rate in per_defect.values()),
        "missing_defects": sum(rate["planned_runs"] == rate["missing_runs"] for rate in per_defect.values()),
        "empty_cells": len(per_defect) - len(estimates["lower"]),
        "retained_defects": len(estimates["lower"]),
        "defined_defects": len(estimates["defined"]),
        "defined_defect_coverage": len(estimates["defined"]) / len(per_defect),
        "planned_runs": planned,
        "missing_runs": missing,
        "retained_runs": retained,
        "excluded_runs": planned - retained,
        "quota_affected_runs": quota_affected,
        "quota_affected_run_share": quota_affected / (planned - missing) if planned > missing else None,
        "defined_runs": defined_runs,
        "confirmed_events": sum(rate["confirmed_events"] for rate in per_defect.values()),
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


def _summarize(defects, draws, seed, confidence, exclude_quota=False, metrics=METRICS):
    rows = {
        condition: {defect: cells.get(condition, []) for defect, cells in defects.items()}
        for condition in CONDITIONS
    }
    rates, conditions, per_defect = {}, {}, {}
    for condition, data in rows.items():
        label = "/".join(condition)
        rates[condition], conditions[label] = {}, {}
        for metric in metrics:
            rates[condition][metric], conditions[label][metric] = _condition(
                data, metric, draws, seed, confidence, exclude_quota,
            )
        per_defect[label] = {
            defect: {metric: rates[condition][metric][defect] for metric in metrics}
            for defect in defects
        }
    contrasts = {
        f"{'/'.join(left)}-{'/'.join(right)}": {
            metric: _contrast(rates[left][metric], rates[right][metric], draws, seed, confidence)
            for metric in metrics
        }
        for left, right in CONTRASTS
    }
    return {"conditions": conditions, "contrasts": contrasts, "per_defect": per_defect}


def _protocol_design(rows, classes):
    if not isinstance(classes, dict) or len(classes) != DEFECT_COUNT or any(
        not isinstance(defect, str) or not defect or not isinstance(name, str) or not name
        for defect, name in classes.items()
    ):
        raise ValueError("the protocol requires 30 canonical defects and their classes")
    if not rows:
        raise ValueError("the planned run table has no eligible rows")
    expected = {
        (defect, method, requirements, repeat)
        for defect in classes for method, requirements in CONDITIONS
        for repeat in range(1, REPEATS + 1)
    }
    observed = {}
    for row in rows:
        defect, method, requirements, repeat = key = (
            row["defect"], row["method"], row["requirements"], row["repeat"],
        )
        if type(repeat) is not int or key not in expected:
            raise ValueError(f"unexpected planned repeat: {key}")
        if key in observed:
            raise ValueError(f"duplicate planned repeat: {key}")
        if row.get("defect_class", classes[defect]) != classes[defect]:
            raise ValueError(f"defect class differs from the frozen design: {defect}")
        observed[key] = {**row, "defect_class": classes[defect], "missing": False}
    missing = sorted(expected - observed.keys())
    for defect, method, requirements, repeat in missing:
        observed[defect, method, requirements, repeat] = dict(
            defect=defect, defect_class=classes[defect], method=method, requirements=requirements,
            repeat=repeat, quota_affected=False, missing=True, **dict.fromkeys(PROTOCOL_METRICS, UNKNOWN),
        )
    return [observed[key] for key in sorted(expected)], {
        "planned_runs": len(expected), "observed_runs": len(rows),
        "missing_runs": len(missing), "missing_slots": missing,
    }


def _protocol_intervals(summary, defect_ids, draws, seed, confidence):
    # All primary cells have three planned repeats. Compute in integer units
    # of one repeat so exact threshold ties survive subtraction and averaging.
    by_condition = summary["per_defect"]
    denominator = REPEATS * len(defect_ids)
    randomizer = random.Random(seed)
    samples = [randomizer.choices(defect_ids, k=len(defect_ids)) for _ in range(draws)]

    def counts(condition, metric, bound):
        return {defect: round(by_condition[condition][defect][metric][bound] * REPEATS)
                for defect in defect_ids}

    def attach(entry, bound, values):
        entry[bound] = sum(values.values()) / denominator
        interval = _percentile_interval([sum(map(values.__getitem__, sample)) for sample in samples], confidence)
        entry[f"{bound}_interval95"] = [end / denominator for end in interval]
        entry[f"{bound}_interval_usable"] = len(set(values.values())) > 1 and interval[0] < interval[1]

    for condition, metrics in summary["conditions"].items():
        for metric, entry in metrics.items():
            for bound in ("lower", "upper"):
                attach(entry, bound, counts(condition, metric, bound))
    for left, right in CONTRASTS:
        left, right = "/".join(left), "/".join(right)
        for metric, entry in summary["contrasts"][f"{left}-{right}"].items():
            for bound, opposing in (("lower", "upper"), ("upper", "lower")):
                a, b = counts(left, metric, bound), counts(right, metric, opposing)
                attach(entry, bound, {defect: a[defect] - b[defect] for defect in defect_ids})


def _hypothesis(advantage, minimum, eligible, risk=None):
    risk_limit = 0.05
    met = advantage["lower"] >= minimum and (risk is None or risk["upper"] <= risk_limit)
    violated = advantage["upper"] < minimum or (risk is not None and risk["lower"] > risk_limit)
    supported = advantage["lower_interval_usable"] and advantage["lower_interval95"][0] >= minimum
    rejected = advantage["upper_interval_usable"] and advantage["upper_interval95"][1] < minimum
    if risk is not None:
        supported = (supported and risk["confirmed_events"] > 0 and risk["upper_interval_usable"]
                     and risk["upper_interval95"][1] <= risk_limit)
        rejected = rejected or (risk["lower_interval_usable"] and risk["lower_interval95"][0] > risk_limit)
    decision = "indeterminate"
    if eligible and met and supported:
        decision = "confirmed"
    elif eligible and rejected:
        decision = "not_confirmed"
    return {
        "minimum_advantage": minimum, "maximum_risk": risk_limit if risk is not None else None,
        "corpus_threshold_met": met, "violated_under_all_unknown_assignments": violated,
        "statistical_decision": decision,
    }


def _phase_coverage(rows):
    fields = ("saved", "selected", "completed", "omitted", "finding_properties",
              "replay_properties", "exploration_properties", "exploration_checks")
    records = [row["replay_coverage"] for row in rows if row.get("replay_coverage") is not None]
    totals = {"retained_runs": len(rows), "runs_with_coverage": len(records)}
    for field in fields:
        values = [record.get(field) for record in records if record.get(field) is not None]
        if any(type(value) is not int or value < 0 for value in values):
            raise ValueError(f"invalid Replay/Exploration count: {field}")
        totals[field] = sum(values) if values else None
        totals[f"{field}_reported_runs"] = len(values)
    for denominator in ("selected", "saved", "finding_properties"):
        numerator = "replay_properties" if denominator == "finding_properties" else "completed"
        paired = [record for record in records
                  if record.get(numerator) is not None and record.get(denominator) is not None]
        observed = sum(record[denominator] for record in paired)
        totals[f"{numerator}_per_{denominator}"] = (
            sum(record[numerator] for record in paired) / observed if observed else None
        )
        totals[f"{numerator}_per_{denominator}_reported_runs"] = len(paired)
    for phase in ("replay", "exploration"):
        flags = [row[f"{phase}_completed"] for row in rows if row.get(f"{phase}_completed") is not None]
        if any(type(flag) is not bool for flag in flags):
            raise ValueError(f"invalid {phase}_completed flag")
        totals[f"{phase}_completed_runs"] = sum(flags)
        totals[f"{phase}_completion_reported_runs"] = len(flags)
    return totals


def _analyze_protocol(data, draws, seed, confidence, corpus, frozen_sha256, allow_incomplete):
    if (draws, seed, confidence) != (10000, 74113, 0.95):
        raise ValueError("scientific-generation-4-v1 requires 10000 draws, seed 74113 and 95% confidence")
    status = data["session_status"]
    if status not in ("completed", "in_progress", "cancelled"):
        raise ValueError("invalid session_status")
    rows = data["runs"]
    selection = None
    if data["purpose"] == "scientific":
        rows, classes, selection = _scientific_rows(rows, corpus, frozen_sha256, data.get("corpus_sha256"))
    else:
        classes = data["defect_classes"]
    rows, matrix = _protocol_design(rows, classes)
    complete = status == "completed" and not matrix["missing_runs"]
    if not complete and not allow_incomplete:
        raise ValueError("incomplete protocol cohort; use --allow-incomplete for an interim report")
    defects, groups = _validate(rows, False, PROTOCOL_METRICS)

    def summarize(cohort, exclude_quota=False):
        summary = _summarize(cohort, 0, seed, confidence, exclude_quota, PROTOCOL_METRICS)
        summary["phase_coverage"] = {
            f"C/{requirements}": _phase_coverage([
                row for cells in cohort.values() for row in cells["C", requirements]
                if not row["missing"] and not (exclude_quota and row["quota_affected"])
            ])
            for requirements in ("Full", "Short")
        }
        return summary

    main = summarize(defects)
    _protocol_intervals(main, list(defects), draws, seed, confidence)
    risk = main["conditions"]["C/Full"]["F"]
    return {
        "purpose": data["purpose"], "status": "complete" if complete else "interim",
        "execution_order": SCIENTIFIC_V1, "session_status": status,
        "python_version": platform.python_version(),
        "draws": draws, "seed": seed, "confidence": confidence,
        "allow_incomplete": allow_incomplete, "selection": selection, "matrix": matrix,
        "main": main, "excluding_quota": summarize(defects, exclude_quota=True),
        "by_defect_class": {name: summarize({defect: defects[defect] for defect in ids})
                            for name, ids in sorted(groups.items())},
        "hypotheses": {
            "H1": _hypothesis(main["contrasts"]["C/Full-A/Full"]["D"], 0.10, complete, risk),
            "H2": _hypothesis(main["contrasts"]["A/Full-A/Short"]["D"], 0.05, complete),
        },
    }


def analyze(data, *, draws=10000, seed=74113, confidence=0.95, allow_incomplete=False,
            corpus=DEFAULT_CORPUS, frozen_sha256=None):
    if type(draws) is not int or draws < 2:
        raise ValueError("draws must be an integer of at least two")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    if type(confidence) not in (int, float) or not 0 < confidence < 1:
        raise ValueError("confidence must be strictly between zero and one")
    purpose = data["purpose"]
    if purpose not in ("synthetic", "scientific"):
        raise ValueError("the analysis accepts synthetic fixtures or a curated scientific cohort")
    if data.get("execution_order") == SCIENTIFIC_V1:
        return _analyze_protocol(data, draws, seed, confidence, corpus, frozen_sha256, allow_incomplete)
    if purpose == "scientific" or data.get("execution_order") is not None:
        raise ValueError("scientific analysis requires scientific-generation-4-v1")
    rows = data["runs"]
    defects, groups = _validate(rows, allow_incomplete)
    defects = dict(sorted(defects.items()))
    return {
        "purpose": purpose, "status": "preliminary", "draws": draws, "seed": seed,
        "confidence": confidence, "allow_incomplete": allow_incomplete, "selection": None,
        "main": _summarize(defects, draws, seed, confidence),
        "excluding_quota": _summarize(defects, draws, seed, confidence, exclude_quota=True),
        "by_defect_class": {
            name: _summarize({defect: defects[defect] for defect in ids}, draws, seed, confidence)
            for name, ids in sorted(groups.items())
        },
    }


def _table(result):
    metadata = {key: result[key] for key in ("purpose", "status", "draws", "seed", "confidence",
                                             "allow_incomplete")}
    metadata.update(input_sha256=result.get("input_sha256"),
                    corpus_sha256=(result["selection"] or {}).get("corpus_sha256"))
    if "execution_order" in result:
        metadata.update({key: result[key] for key in ("execution_order", "python_version", "session_status")})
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
        phase_entries = (
            ("phase_coverage", label, None, {"Replay/Exploration": coverage})
            for label, coverage in summary.get("phase_coverage", {}).items()
        )
        for kind, label, defect, metrics in chain(entries, defect_entries, phase_entries):
            for metric, estimates in metrics.items():
                row = {
                    **metadata,
                    "analysis": analysis, "kind": kind, "label": label, "defect": defect, "metric": metric,
                }
                for key, value in estimates.items():
                    if key in ("bootstrap_interval", "interval95", "lower_interval95", "upper_interval95"):
                        row[f"{key}_low"], row[f"{key}_high"] = value or (None, None)
                    else:
                        row[key] = value
                yield row
    for label, hypothesis in result.get("hypotheses", {}).items():
        yield {**metadata, "analysis": "main", "kind": "hypothesis", "label": label, **hypothesis}
    if matrix := result.get("matrix"):
        yield {**metadata, "analysis": "main", "kind": "matrix",
               **{key: value for key, value in matrix.items() if key != "missing_slots"}}
        for defect, method, requirements, repeat in matrix["missing_slots"]:
            yield {**metadata, "analysis": "main", "kind": "missing_slot",
                   "defect": defect, "label": f"{method}/{requirements}", "repeat": repeat}
    if selection := result["selection"]:
        yield {**metadata, "analysis": "main", "kind": "selection", **{
            key: value for key, value in selection.items() if key != "exclusion_counts"
        }}
        for label, count in selection["exclusion_counts"].items():
            yield {**metadata, "analysis": "main", "kind": "exclusion", "label": label, "excluded_runs": count}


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
    parser.add_argument("--frozen-corpus-sha256", help="independently recorded SHA-256 of the frozen catalog")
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
                         confidence=args.confidence, allow_incomplete=args.allow_incomplete, corpus=args.corpus,
                         frozen_sha256=args.frozen_corpus_sha256)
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
