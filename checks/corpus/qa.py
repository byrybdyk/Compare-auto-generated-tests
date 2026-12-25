"""Build and verify a checked pair using separate, networkless QA containers."""

import argparse
import json
import re
import subprocess
import uuid
from pathlib import Path

from checks.corpus.manifest import load_manifest, validate_manifest


def check_pair(path, docker_cli="docker"):
    path = Path(path).resolve()
    report = validate_manifest(path)
    data = load_manifest(path)
    if data["status"] != "candidate" or "qa" not in data:
        raise ValueError("QA requires a candidate with a checksummed container recipe")
    qa = data["qa"]
    regression = data["regression"]
    source = regression.get("archive_member", regression.get("source"))
    probe = Path(__file__).with_name("probe.py").read_text(encoding="utf-8")
    report["qa"] = {}
    for revision, expected in (("buggy", "FAIL"), ("fixed", "PASS")):
        entry = data[revision]
        image = subprocess.check_output([
            docker_cli, "build", "--quiet", "--platform", entry["platform"],
            "--file", qa["recipe"]["path"], "--target", f"regression-{revision}", ".",
        ], cwd=path.parent, text=True, timeout=600).strip()
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
            raise ValueError("Docker did not return an image ID")
        spec = json.dumps({
            "interface": data["interface"], "python": entry["python"], "test": qa["test"],
            "source": source, "module_sha256": qa["module_sha256"][revision], "expected": expected,
        })
        container = f"corpus-qa-{uuid.uuid4().hex}"
        try:
            output = subprocess.check_output([
                docker_cli, "run", "--rm", "--name", container, "--pull", "never",
                "--platform", entry["platform"], "--network", "none", "--read-only", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--pids-limit", "32", "--memory", "256m",
                "--user", "65534:65534", "--entrypoint", "python",
                image, "-B", "-c", probe, spec,
            ], text=True, timeout=60)
        except subprocess.TimeoutExpired:
            subprocess.run([docker_cli, "rm", "-f", container], check=False, capture_output=True, timeout=10)
            raise
        report["qa"][revision] = {"image_id": image, **json.loads(output)}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--docker-cli", default="docker")
    args = parser.parse_args()
    try:
        report = check_pair(args.manifest, args.docker_cli)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
