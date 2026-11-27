import asyncio
import json
from hashlib import sha256
from time import monotonic
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.check_artifact import read_check
from app.fixture import BUGGY_CODE

app = FastAPI()
PYTHON_IMAGE = "python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258"
LOG_LIMIT = 32_768
PILOT_EVALUATOR = """
import json
import sys
import traceback

arguments = json.loads(sys.argv[1])
phase = sys.argv[2]
namespace = {}
try:
    exec(compile(sys.stdin.read(), "checks.py", "exec"), namespace)
    oracle = namespace["oracle"]
    if phase == "search":
        from hypothesis import Phase, find, settings
        from hypothesis.errors import NoSuchExample

        def fails(example):
            if not isinstance(example, list):
                raise ValueError("Strategy must produce an argument list")
            encoded = json.dumps(example, allow_nan=False)
            result = oracle(*example)
            if not isinstance(result, bool):
                raise ValueError("Oracle must produce a Boolean")
            if not result:
                print("COUNTEREXAMPLE " + encoded, flush=True)
            return not result

        try:
            find(namespace["strategy"](), fails, settings=settings(
                database=None, deadline=None, phases=(Phase.generate,)
            ))
        except NoSuchExample:
            sys.exit(0)
        sys.exit(10)
    result = oracle(*arguments)
except Exception:
    traceback.print_exc()
    sys.exit(11)
if result is False:
    sys.exit(10)
if result is not True:
    sys.exit(11)
print("Pilot check passed.")
"""


class TestJob(BaseModel, extra="forbid"):
    run_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    defect: Literal["score-fixture", "youtube-dl-1"]
    revision: Literal["buggy", "fixed"]
    environment: Literal["python-3.12", "python-3.7"]
    artifact_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    code: str = Field(min_length=1, max_length=16_384)
    budget: float = Field(gt=0, allow_inf_nan=False)
    phase: Literal["evaluate", "search", "recheck", "replay"] = "evaluate"
    arguments: list | None = None


async def collect_output(stream: asyncio.StreamReader, output: bytearray) -> None:
    while chunk := await stream.read(8192):
        output.extend(chunk[:max(0, LOG_LIMIT - len(output))])


@app.post("/jobs")
async def execute(job: TestJob):
    if sha256(job.code.encode()).hexdigest() != job.artifact_sha256:
        raise HTTPException(status_code=422, detail="Artifact checksum mismatch")
    if (job.defect, job.revision, job.environment) == ("score-fixture", "buggy", "python-3.12"):
        image = PYTHON_IMAGE
        program = BUGGY_CODE + job.code
        command = ["-"]
    elif job.defect == "youtube-dl-1" and job.environment == "python-3.7":
        image = f"compare-v01-evaluation:{job.revision}"
        program = job.code
        try:
            check = read_check(program)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        arguments = check["arguments"] if job.phase in {"evaluate", "search"} else job.arguments
        if arguments is None:
            raise HTTPException(status_code=422, detail="Replay requires arguments")
        command = ["-c", PILOT_EVALUATOR, json.dumps(arguments), job.phase]
    else:
        raise HTTPException(status_code=422, detail="Unsupported evaluation environment")
    name = f"compare-v01-{uuid4().hex}"
    create = await asyncio.create_subprocess_exec(
        "docker", "create", "-i", "--name", name, "--pull", "never",
        "--network", "none", "--read-only", "--user", "65534:65534",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--cpus", "0.5", "--memory", "128m", "--memory-swap", "128m",
        "--pids-limit", "32", "--log-driver", "none", "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=8m", image, "python", "-IBu", *command,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    if await asyncio.wait_for(create.wait(), 10) != 0:
        raise HTTPException(status_code=503, detail="Container creation failed")
    started = monotonic()
    output = bytearray()
    errors = bytearray()
    process = None
    drain = None
    try:
        process = await asyncio.create_subprocess_exec(
            "docker", "start", "-ai", name,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        assert process.stdin is not None and process.stdout is not None and process.stderr is not None
        drain = asyncio.gather(
            collect_output(process.stdout, output), collect_output(process.stderr, errors),
        )
        async with asyncio.timeout(job.budget):
            process.stdin.write(program.encode())
            await process.stdin.drain()
            process.stdin.close()
            await asyncio.shield(drain)
            status = await process.wait()
        duration = monotonic() - started
        inspect = await asyncio.create_subprocess_exec(
            "docker", "inspect", "--format", "{{.State.Status}} {{.State.OOMKilled}} {{.State.ExitCode}}", name,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        state, _ = await asyncio.wait_for(inspect.communicate(), 5)
        if inspect.returncode != 0 or state.decode().strip() != f"exited false {status}":
            outcome, reason = "INFRASTRUCTURE_ERROR", "CONTAINER_FAILURE"
        elif status >= 128:
            outcome, reason = "INFRASTRUCTURE_ERROR", "PROCESS_TERMINATED"
        else:
            outcome, reason = ("PASS", "COMPLETED") if status == 0 else ("FAIL", "NONZERO_EXIT")
            if job.defect == "youtube-dl-1" and status not in {0, 10}:
                outcome, reason = "INCOMPATIBLE", "EXECUTION_ERROR"
    except TimeoutError:
        outcome, reason = "TIMEOUT", "BUDGET_EXHAUSTED"
        status = None
        duration = monotonic() - started
    finally:
        cleanup = await asyncio.create_subprocess_exec(
            "docker", "rm", "-f", name,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            if await asyncio.wait_for(cleanup.wait(), 5) != 0:
                raise HTTPException(status_code=503, detail="Container cleanup failed")
        finally:
            if cleanup.returncode is None:
                cleanup.kill()
            if process is not None and process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            if drain is not None:
                await asyncio.wait_for(drain, 5)
            if process is not None:
                await asyncio.wait_for(process.wait(), 5)

    stdout = output.decode("utf-8", errors="replace")
    stderr = errors.decode("utf-8", errors="replace")
    candidate = None
    if job.phase == "search":
        for line in stdout.splitlines():
            if line.startswith("COUNTEREXAMPLE "):
                try:
                    candidate = json.loads(line.removeprefix("COUNTEREXAMPLE "))
                except ValueError:
                    continue
                if isinstance(candidate, list):
                    break
    return {"candidate": candidate, "status": outcome, "stop_reason": reason, "duration": duration,
            "container": name, "logs": stdout + stderr, "stdout": stdout, "stderr": stderr, "exit_code": status}
