"""Verify local BugsInPy candidate material and measure the Codex request envelope."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path, PurePosixPath

from jsonschema import Draft202012Validator

from app.codex_provider import MAX_GATEWAY_REQUEST_BYTES, versioned_requirements
from app.protocol_v2 import ACCUMULATED_ARTIFACT, ACCUMULATED_PROMPTS, Target, response_schema


SCHEMA = Path(__file__).with_name("manifest.schema.json")
DEFAULT_BUDGET_MS = 120000


def _read_file(root, reference):
    name = reference["path"]
    relative = PurePosixPath(name)
    if relative.is_absolute() or ":" in name or "\\" in name or ".." in relative.parts or name != relative.as_posix():
        raise ValueError(f"invalid relative path: {name}")
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"path must identify a file inside the manifest directory: {name}")
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != reference["sha256"]:
        raise ValueError(f"SHA-256 mismatch: {name}")
    return source


def _text(content, description):
    text = content.decode("utf-8")
    if not text.strip():
        raise ValueError(f"{description} must not be empty")
    return text


def load_manifest(path):
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    error = next(validator.iter_errors(data), None)
    if error is not None:
        raise ValueError(f"{error.json_path}: {error.message}")
    return data


def _validated_material(path):
    path = Path(path).resolve()
    data = load_manifest(path)
    Target(**data["interface"])
    if data["buggy"]["commit"] == data["fixed"]["commit"]:
        raise ValueError("the Buggy and Fixed revisions must be distinct")
    regression = data["regression"]
    if data["status"] == "candidate" and (regression["buggy"], regression["fixed"]) != ("FAIL", "PASS"):
        raise ValueError("candidate regression evidence must record Buggy FAIL and Fixed PASS")

    excluded_from_context = [
        regression["evidence"], data["context"]["review"], data["license"]["evidence"],
        *data.get("patches", []),
    ]
    if "source" in regression:
        excluded_from_context.append(regression["source"])
    if "qa" in data:
        recipe = data["qa"]["recipe"]
        excluded_from_context.append(recipe)
        recipe_text = _read_file(path.parent, recipe).decode("utf-8")
        for revision in ("buggy", "fixed"):
            entry = data[revision]
            if not any(line.split()[:2] == ["FROM", entry["image"]] for line in recipe_text.splitlines()):
                raise ValueError(f"{revision} base image does not match the QA recipe")
            if archive := entry.get("archive"):
                if entry["commit"] not in archive["url"] or not any(
                    line.startswith("ADD ")
                    and f"--checksum=sha256:{archive['sha256']} {archive['url']} " in line
                    for line in recipe_text.splitlines()
                ):
                    raise ValueError(f"{revision} archive does not match the QA recipe")
    sources = {}
    for revision in ("buggy", "fixed"):
        entry = data[revision]
        excluded_from_context.extend([entry["dependencies"], entry["environment"]])
        revision_paths = [reference["path"] for reference in entry["sources"]]
        if len(set(revision_paths)) != len(revision_paths):
            raise ValueError(f"duplicate {revision} source path")
        for reference in entry["sources"]:
            sources.setdefault(revision, {})[reference["path"]] = _read_file(path.parent, reference)
    for reference in excluded_from_context:
        _read_file(path.parent, reference)
    private_digests = {reference["sha256"] for reference in excluded_from_context}
    private_digests.update(hashlib.sha256(source).hexdigest() for source in sources.get("fixed", {}).values())
    if "archive_member" in regression:
        private_digests.add(regression["archive_member"]["sha256"])
    if "qa" in data:
        private_digests.add(data["qa"]["module_sha256"]["fixed"])
    revision_digests = {
        hashlib.sha256(source).hexdigest()
        for revision in sources.values() for source in revision.values()
    }

    context_sources = []
    for name in data["context"]["sources"]:
        if name not in sources["buggy"]:
            raise ValueError(f"context source is not an explicit Buggy snapshot: {name}")
        source = sources["buggy"][name]
        if hashlib.sha256(source).hexdigest() in private_digests:
            raise ValueError(f"context source duplicates Fixed or non-context evidence: {name}")
        context_sources.append(_text(source, name))
    context = "\n\n".join(context_sources)
    requirements = {
        variant: _text(_read_file(path.parent, reference), variant)
        for variant, reference in data["requirements"].items()
    }
    reviewed_digests = {hashlib.sha256(text.encode("utf-8")).hexdigest() for text in requirements.values()}
    if reviewed_digests & (private_digests | revision_digests):
        raise ValueError("requirements must not duplicate source or non-context evidence")
    if requirements["Full"] == requirements["Short"]:
        raise ValueError("Full and Short must be distinct requirements snapshots")
    return data, context, requirements


def validate_manifest(path):
    data, context, requirements = _validated_material(path)
    measurements = {}
    for method, prompt in ACCUMULATED_PROMPTS.items():
        schema = response_schema(method, ACCUMULATED_ARTIFACT)
        for variant, text in requirements.items():
            payload = {
                "generation_id": "0" * 32,
                "context": context,
                "requirements": versioned_requirements(prompt, data["interface"], text, schema),
                "budget_ms": DEFAULT_BUDGET_MS,
            }
            measurements[f"{method}/{variant}"] = len(json.dumps(payload).encode())
    oversized = [f"{key}={size}" for key, size in measurements.items() if size > MAX_GATEWAY_REQUEST_BYTES]
    if oversized:
        raise ValueError(f"gateway request exceeds {MAX_GATEWAY_REQUEST_BYTES} bytes: {', '.join(oversized)}")
    return {
        "id": data["id"], "purpose": data["purpose"], "status": data["status"],
        "context_utf8_bytes": len(context.encode()), "gateway_limit_bytes": MAX_GATEWAY_REQUEST_BYTES,
        "request_bytes": measurements,
    }


def model_input(path, variant):
    """Return only the checked public contract and the selected generation texts."""
    data, context, requirements = _validated_material(path)
    if data["status"] != "candidate":
        raise ValueError("excluded pairs cannot be exported")
    return {"target": data["interface"], "context": context, "requirements": requirements[variant]}


def inspect_local_images(path, docker_cli="docker"):
    """Find both pinned images and confirm their local platform. No pull or run."""
    data = load_manifest(path)
    result = {}
    for revision in ("buggy", "fixed"):
        entry = data[revision]
        output = subprocess.check_output([docker_cli, "image", "inspect", entry["image"]], text=True)
        image, = json.loads(output)
        actual = f"{image['Os']}/{image['Architecture']}"
        if actual != entry["platform"]:
            raise ValueError(f"{revision} platform mismatch: {actual} instead of {entry['platform']}")
        result[revision] = {"image": entry["image"], "platform": actual, "local_id": image["Id"]}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--check-images", action="store_true", help="inspect pinned images already present in Docker")
    parser.add_argument("--docker-cli", default="docker", help="Docker CLI executable for --check-images")
    args = parser.parse_args()
    try:
        report = validate_manifest(args.manifest)
        if args.check_images:
            report["local_images"] = inspect_local_images(args.manifest, args.docker_cli)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
