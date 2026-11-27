import asyncio
from hashlib import sha256
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.fixture import BUGGY_CODE

app = FastAPI()
PYTHON_IMAGE = "python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258"
LOG_LIMIT = 32_768


class BuggyJob(BaseModel, extra="forbid"):
    run_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    defect: Literal["score-fixture"]
    revision: Literal["buggy"]
    environment: Literal["python-3.12"]
    artifact_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    code: str = Field(min_length=1, max_length=16_384)
    budget: float = Field(gt=0, le=120)


async def collect_output(stream: asyncio.StreamReader, output: bytearray) -> None:
    while chunk := await stream.read(8192):
        output.extend(chunk[:max(0, LOG_LIMIT - len(output))])


@app.post("/fixture/buggy")
async def execute(job: BuggyJob):
    if sha256(job.code.encode()).hexdigest() != job.artifact_sha256:
        raise HTTPException(status_code=422, detail="Artifact checksum mismatch")
    name = f"compare-v01-{uuid4().hex}"
    create = await asyncio.create_subprocess_exec(
        "docker", "create", "-i", "--name", name, "--pull", "never",
        "--network", "none", "--read-only", "--user", "65534:65534",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--cpus", "0.5", "--memory", "128m", "--memory-swap", "128m",
        "--pids-limit", "32", "--log-driver", "none", "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=8m", PYTHON_IMAGE, "python", "-IBu", "-",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    if await create.wait() != 0:
        raise HTTPException(status_code=503, detail="Container creation failed")
    output = bytearray()
    process = None
    try:
        process = await asyncio.create_subprocess_exec(
            "docker", "start", "-ai", name,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        assert process.stdin is not None and process.stdout is not None
        async with asyncio.timeout(job.budget):
            process.stdin.write((BUGGY_CODE + job.code).encode())
            await process.stdin.drain()
            process.stdin.close()
            await collect_output(process.stdout, output)
            status = await process.wait()
    except TimeoutError:
        return {"status": "TIMEOUT", "logs": output.decode("utf-8", errors="replace")}
    finally:
        if process is not None and process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
        cleanup = await asyncio.create_subprocess_exec(
            "docker", "rm", "-f", name,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        if await cleanup.wait() != 0:
            raise HTTPException(status_code=503, detail="Container cleanup failed")

    if status == 125:
        raise HTTPException(status_code=503, detail="Container start failed")
    return {"status": "PASS" if status == 0 else "FAIL",
            "logs": output.decode("utf-8", errors="replace"), "exit_code": status}
