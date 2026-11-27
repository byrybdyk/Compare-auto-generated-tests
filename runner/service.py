import asyncio
import json
from collections.abc import Callable
from hashlib import sha256
from time import monotonic
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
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
from contextlib import redirect_stdout

arguments = json.loads(sys.argv[1])
phase = sys.argv[2]
result_stream = sys.stdout
namespace = {}
try:
    with redirect_stdout(sys.stderr):
        try:
            exec(compile(sys.stdin.read(), "checks.py", "exec"), namespace)
        except SystemExit:
            raise ValueError("Generated module exited")
    oracle = namespace["oracle"]
    precondition = namespace.get("precondition")

    def check(example):
        with redirect_stdout(sys.stderr):
            if precondition is not None and not precondition(*example):
                return None
            try:
                result = oracle(*example)
            except SystemExit:
                raise ValueError("Oracle exited before a result")
        if not isinstance(result, bool):
            raise ValueError("Oracle must produce a Boolean")
        return result
    if phase in {"search", "explore"}:
        from hypothesis import Phase, find, settings
        from hypothesis.errors import NoSuchExample

        def fails(example):
            if not isinstance(example, list):
                raise ValueError("Strategy must produce an argument list")
            encoded = json.dumps(example, allow_nan=False)
            result = check(json.loads(encoded))
            if result is True:
                print("CHECK_COMPLETED", file=result_stream, flush=True)
            if result is False:
                print("COUNTEREXAMPLE " + encoded, file=result_stream, flush=True)
            return result is False

        try:
            with redirect_stdout(sys.stderr):
                strategy = namespace["strategy"]()
                find(strategy, fails, settings=settings(
                    database=None, deadline=None, phases=(Phase.generate, Phase.shrink)
                ))
        except NoSuchExample:
            sys.exit(0)
        sys.exit(10)
    result = check(arguments)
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
    phase: Literal["evaluate", "search", "recheck", "replay", "explore", "explore_recheck"] = "evaluate"
    arguments: list | None = None


async def collect_output(
    stream: asyncio.StreamReader, output: bytearray,
    candidate: Callable[[list], None] | None = None,
    check_completed: Callable[[], None] | None = None,
) -> None:
    pending = b""
    while chunk := await stream.read(8192):
        output.extend(chunk[:max(0, LOG_LIMIT - len(output))])
        if candidate is not None:
            lines = (pending + chunk).split(b"\n")
            pending = lines.pop()[-LOG_LIMIT:]
            for line in lines:
                if line == b"CHECK_COMPLETED" and check_completed is not None:
                    check_completed()
                if line.startswith(b"COUNTEREXAMPLE "):
                    try:
                        arguments = json.loads(line.removeprefix(b"COUNTEREXAMPLE "))
                    except ValueError:
                        continue
                    if isinstance(arguments, list):
                        if check_completed is not None:
                            check_completed()
                        candidate(arguments)


@app.post("/jobs")
async def submit(job: TestJob):
    return await execute(job)


@app.post("/jobs/search")
async def submit_search(job: TestJob):
    if job.phase not in {"search", "explore"}:
        raise HTTPException(status_code=422, detail="Search phase required")

    async def events():
        queue: asyncio.Queue = asyncio.Queue()

        async def run_search():
            try:
                result = await execute(job, lambda args: queue.put_nowait({"arguments": args}))
            except Exception:
                result = {"status": "INFRASTRUCTURE_ERROR", "logs": ""}
            queue.put_nowait({"result": result})

        task = asyncio.create_task(run_search())
        try:
            while True:
                event = await queue.get()
                yield json.dumps(event) + "\n"
                if "result" in event:
                    return
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(events(), media_type="application/x-ndjson")


async def execute(job: TestJob, on_candidate: Callable[[list], None] | None = None):
    candidates: dict[str, list] = {}
    completed_checks = 0
    searching = job.phase in {"search", "explore"}

    def count_completed() -> None:
        nonlocal completed_checks
        completed_checks += 1

    def remember(arguments: list) -> None:
        key = json.dumps(arguments, sort_keys=True)
        if key not in candidates:
            candidates[key] = arguments
            if on_candidate is not None:
                on_candidate(arguments)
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
        arguments = check["arguments"] if job.phase in {"evaluate", "search", "explore"} else job.arguments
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
    deadline = asyncio.get_running_loop().time() + job.budget
    output = bytearray()
    errors = bytearray()
    process = None
    drain = None
    execution_finished = False
    try:
        process = await asyncio.create_subprocess_exec(
            "docker", "start", "-ai", name,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        assert process.stdin is not None and process.stdout is not None and process.stderr is not None
        drain = asyncio.gather(
            collect_output(process.stdout, output, remember if searching else None, count_completed),
            collect_output(process.stderr, errors),
        )
        async with asyncio.timeout_at(deadline):
            process.stdin.write(program.encode())
            await process.stdin.drain()
            process.stdin.close()
            await asyncio.shield(drain)
            status = await process.wait()
        execution_finished = True
        duration = monotonic() - started
        inspect = await asyncio.create_subprocess_exec(
            "docker", "inspect", "--format", "{{.State.Status}} {{.State.OOMKilled}} {{.State.ExitCode}}", name,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            state, _ = await asyncio.wait_for(inspect.communicate(), 5)
        except TimeoutError:
            if inspect.returncode is None:
                inspect.kill()
                await inspect.communicate()
            raise
        if inspect.returncode != 0 or state.decode().strip() != f"exited false {status}":
            outcome, reason = "INFRASTRUCTURE_ERROR", "CONTAINER_FAILURE"
        elif status >= 128:
            outcome, reason = "INFRASTRUCTURE_ERROR", "PROCESS_TERMINATED"
        else:
            outcome, reason = ("PASS", "COMPLETED") if status == 0 else ("FAIL", "NONZERO_EXIT")
            if job.defect == "youtube-dl-1" and status not in {0, 10}:
                outcome, reason = "INCOMPATIBLE", "EXECUTION_ERROR"
    except TimeoutError:
        if execution_finished:
            outcome, reason = "INFRASTRUCTURE_ERROR", "DOCKER_INSPECT_TIMEOUT"
        else:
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
    return {"candidates": list(candidates.values()), "completed_checks": completed_checks, "status": outcome, "stop_reason": reason, "duration": duration,
            "container": name, "logs": stdout + stderr, "stdout": stdout, "stderr": stderr, "exit_code": status}
