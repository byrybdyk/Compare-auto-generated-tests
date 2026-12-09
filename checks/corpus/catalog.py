"""Verify the corpus decision log and report active pair IDs by group."""

import argparse
import hashlib
import json
from pathlib import Path

from checks.corpus.manifest import load_manifest, validate_manifest


PURPOSES = {"technical": "synthetic", "pilot": "bugsinpy-pilot", "scientific": "bugsinpy-candidate"}
FIELDS = {
    "include": {"manifest"},
    "exclude": set(),
    "replace": {"manifest", "replaces"},
}


def validate_catalog(path, *, include_manifests=False):
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"schema_version", *PURPOSES} or data["schema_version"] != 1:
        raise ValueError("invalid corpus catalog version or group keys")
    seen = set()
    result = {}
    for group, purpose in PURPOSES.items():
        active = {}
        if not isinstance(data[group], list):
            raise ValueError(f"{group} must be a decision list")
        for event in data[group]:
            if not isinstance(event, dict) or not all(isinstance(event.get(key), str) and event[key].strip()
                                                      for key in ("action", "id", "reason")):
                raise ValueError(f"invalid decision in {group}")
            action, defect = event["action"], event["id"]
            if action not in FIELDS or set(event) != {"action", "id", "reason", *FIELDS[action]}:
                raise ValueError(f"invalid {action} fields for {defect}")
            if action in ("exclude", "replace"):
                removed = event["replaces"] if action == "replace" else defect
                if not isinstance(removed, str) or removed not in active:
                    raise ValueError(f"{removed} is not active in {group}")
                del active[removed]
            if action == "exclude":
                continue
            if defect in seen:
                raise ValueError(f"duplicate corpus ID: {defect}")
            if not isinstance(event["manifest"], str):
                raise ValueError(f"invalid manifest path for {defect}")
            manifest = (path.parent / event["manifest"]).resolve()
            if not manifest.is_relative_to(path.parent):
                raise ValueError(f"manifest path outside corpus root: {manifest}")
            pair = load_manifest(manifest)
            validate_manifest(manifest)
            if pair["id"] != defect or pair["purpose"] != purpose:
                raise ValueError(f"manifest ID or purpose mismatch for {defect} in {group}")
            active[defect] = {
                **pair, "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
            } if include_manifests else pair
            seen.add(defect)
        for defect, pair in active.items():
            if pair["status"] != "candidate" or "qa" not in pair:
                raise ValueError(f"active pair {defect} requires a candidate manifest and QA recipe")
            if group == "scientific" and "bugsinpy" not in pair:
                raise ValueError(f"scientific pair {defect} requires BugsInPy provenance")
        result[group] = active if include_manifests else list(active)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(validate_catalog(args.catalog), indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
