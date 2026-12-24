import asyncio
import json
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from app.admission_fixtures import FIXTURES
from hashlib import sha256
from pathlib import Path
from time import monotonic, time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Path as PathParam, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.check_artifact import read_check
from app.fixture import BUGGY_CODE
from app.argument_wire import decode_call
from app.protocol_v2 import (ACCUMULATED_PROTOCOL, ACCUMULATED_MAX_ARTIFACT_BYTES,
                             PROTOCOL_ARTIFACTS, SUPPORTED_PROTOCOLS, TYPED_PROTOCOL,
                             VERSION, argument_pair, read_artifact)
from runner.check_trace import CheckTrace
from runner.observation_journal import ObservationJournal
from runner.deadline import WATCHDOG
from app.technical_execution import EARLY_RECHECK_V1, SCIENTIFIC_ORDERS, SCIENTIFIC_V1, SCIENTIFIC_V2

PYTHON_IMAGE = "python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258"
LOG_LIMIT = 32_768
INTERRUPTED: set[str] = set()
ACTIVE_RUNS: dict[str, int] = {}
JOURNAL_TASKS: set[asyncio.Task] = set()


@asynccontextmanager
async def lifespan(app):
    journal = ObservationJournal(Path("/observations/runner.sqlite"))
    for run_id in journal.abandoned_runs():
        await interrupt_run(RunControl(run_id=run_id))
    journal.interrupt_abandoned()
    app.state.journal = journal
    try:
        yield
    finally:
        tasks = list(JOURNAL_TASKS)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(lifespan=lifespan)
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
    defect: Literal["score-fixture", "youtube-dl-1", "synthetic-protocol", "synthetic-admission", "synthetic-typed",
                    "intervals", "reservations", "route_weight", "journal"]
    revision: Literal["buggy", "fixed"]
    environment: Literal["python-3.12", "python-3.7"]
    artifact_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    code: str = Field(min_length=1, max_length=ACCUMULATED_MAX_ARTIFACT_BYTES)
    budget: float = Field(gt=0, allow_inf_nan=False)
    phase: Literal["evaluate", "search", "recheck", "replay", "explore", "explore_recheck"] = "evaluate"
    arguments: list | None = None
    protocol: Literal['generation-2', 'generation-3', 'generation-4'] | None = None
    selection: dict | None = None
    hypothesis_seed: int = 0


class RunControl(BaseModel, extra='forbid'):
    run_id: str = Field(pattern=r'^[a-f0-9]{32}$')


class ObservedJob(TestJob):
    observation_deadline: float = Field(allow_inf_nan=False)
    execution_order: Literal[EARLY_RECHECK_V1, SCIENTIFIC_V1, SCIENTIFIC_V2] | None = None
    recheck_per_property: Literal[True] | None = None


async def docker_control(*arguments, deadline=None):
    command = await asyncio.create_subprocess_exec(
        'docker', *arguments,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    timeout = 5 if deadline is None else max(0.001, min(5, deadline - monotonic()))
    try:
        output, _ = await asyncio.wait_for(command.communicate(), timeout)
    except (TimeoutError, asyncio.CancelledError) as error:
        if command.returncode is None:
            try:
                command.kill()
            except ProcessLookupError:
                pass
        await asyncio.wait_for(command.communicate(), 2)
        if isinstance(error, TimeoutError):
            raise HTTPException(status_code=503, detail='Docker control deadline exceeded') from error
        raise
    return command.returncode, output


async def managed_containers(run_id, deadline=None):
    status, output = await docker_control('ps', '-aq', '--filter', 'label=benchmark.managed=v0.1',
                                          '--filter', 'label=benchmark.run_id=' + run_id, deadline=deadline)
    if status:
        raise HTTPException(status_code=503, detail='Runner cleanup query failed')
    return output.decode().split()


@app.post('/jobs/interrupt')
async def interrupt_run(control: RunControl):
    run_id = control.run_id
    INTERRUPTED.add(run_id)
    deadline = monotonic() + 20
    while monotonic() < deadline:
        containers = await managed_containers(run_id, deadline)
        if not ACTIVE_RUNS.get(run_id):
            if containers:
                status, _ = await docker_control('rm', '-f', *containers, deadline=deadline)
                if status:
                    raise HTTPException(status_code=503, detail='Runner cleanup failed')
            return {'status': 'interrupted', 'run_id': run_id}
        if containers:
            await docker_control('kill', *containers, deadline=deadline)
        await asyncio.sleep(0.05)
    raise HTTPException(status_code=503, detail='Runner interruption deadline exceeded')


async def collect_output(
    stream: asyncio.StreamReader, output: bytearray,
    candidate: Callable[[list | dict], Awaitable[None]] | None = None,
    check_completed: Callable[[], None] | None = None,
    protocol_event: Callable[[dict], Awaitable[None]] | None = None,
) -> None:
    pending = b""
    while chunk := await stream.read(8192):
        output.extend(chunk[:max(0, LOG_LIMIT - len(output))])
        if candidate is not None or protocol_event is not None:
            lines = (pending + chunk).split(b"\n")
            tail = lines.pop()
            pending = tail if protocol_event is not None and tail.startswith(b'BENCHMARK ') else tail[-LOG_LIMIT:]
            for line in lines:
                if protocol_event is not None:
                    if line.startswith(b'BENCHMARK '):
                        await protocol_event(json.loads(line.removeprefix(b'BENCHMARK ')))
                    continue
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
                        await candidate(arguments)


@app.post("/jobs")
async def submit(job: TestJob):
    return await execute(job)


PhaseId = Annotated[str, PathParam(pattern=r"^[a-f0-9]{32}$")]


@app.post("/observations/{phase_id}", status_code=202)
async def start_observed_phase(phase_id: PhaseId, job: ObservedJob):
    if job.protocol != ACCUMULATED_PROTOCOL or (
        job.phase not in {"search", "explore"} and job.execution_order not in SCIENTIFIC_ORDERS
    ):
        raise HTTPException(status_code=422, detail="Expected accumulated Search or Exploration")
    if job.recheck_per_property and (job.execution_order != SCIENTIFIC_V1 or job.phase != 'search'):
        raise HTTPException(status_code=422, detail="Per-property Recheck requires generation-4 Buggy Search")
    journal = app.state.journal
    try:
        exclude = {"recheck_per_property"} if job.recheck_per_property is None else set()
        if job.execution_order is None:
            exclude.add("execution_order")
        request = job.model_dump_json(exclude=exclude)
        started = journal.start(phase_id, job.run_id, sha256(request.encode()).hexdigest())
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if started:
        task = asyncio.create_task(run_observed_phase(journal, phase_id, job))
        JOURNAL_TASKS.add(task)
        task.add_done_callback(JOURNAL_TASKS.discard)
    return {"phase_id": phase_id}


async def run_observed_phase(journal, phase_id, job):
    batch = []
    last_write = monotonic()
    write_seconds = 0.0
    peak = 0

    async def flush():
        nonlocal last_write, write_seconds
        if batch:
            started = monotonic()
            writing = asyncio.create_task(asyncio.to_thread(journal.append, phase_id, list(batch)))
            try:
                await asyncio.shield(writing)
            except asyncio.CancelledError:
                await writing
                batch.clear()
                raise
            batch.clear()
            last_write = monotonic()
            write_seconds += last_write - started

    async def record(observation):
        nonlocal peak
        batch.append(observation)
        peak = max(peak, len(batch))
        if (len(batch) == 64 or monotonic() - last_write >= 0.1
                or "counterexample_id" in observation):
            await flush()

    try:
        remaining = min(job.budget, job.observation_deadline - time())
        if remaining <= 0:
            result = {"status": "TIMEOUT", "stop_reason": "BUDGET_EXHAUSTED",
                      "completed_checks": 0}
        else:
            result = await execute(job.model_copy(update={"budget": remaining}), record)
        await flush()
    except (Exception, asyncio.CancelledError) as error:
        try:
            await flush()
        except Exception:
            pass
        # A terminated producer cannot attest to the completeness of its committed prefix.
        result = {
            "status": "INFRASTRUCTURE_ERROR",
            "stop_reason": "RUNNER_INTERRUPTED" if isinstance(error, asyncio.CancelledError)
            else "OBSERVATION_JOURNAL_ERROR", "observation_delivery_incomplete": True,
        }
        if isinstance(error, HTTPException) and error.status_code == 422:
            result = {"status": "ARTIFACT_CONTRACT", "stop_reason": "ARTIFACT_CONTRACT",
                      "detail": error.detail, "completed_checks": 0}
        await asyncio.to_thread(journal.finish, phase_id, result)
        if isinstance(error, asyncio.CancelledError):
            raise
        return
    result.pop("candidates", None)
    result.update(event_queue_peak=peak, observation_journal_seconds=write_seconds)
    await asyncio.to_thread(journal.finish, phase_id, result)


@app.get("/observations/{phase_id}")
async def read_observed_phase(phase_id: PhaseId, after: Annotated[int, Query(ge=0)] = 0):
    try:
        return await asyncio.to_thread(app.state.journal.read, phase_id, after)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Unknown phase") from error


@app.delete("/observations/{phase_id}")
async def acknowledge_observed_phase(phase_id: PhaseId, sequence: Annotated[int, Query(ge=0)]):
    if not await asyncio.to_thread(app.state.journal.acknowledge, phase_id, sequence):
        raise HTTPException(status_code=409, detail="Phase is unfinished or acknowledgement is incomplete")
    return {"acknowledged": sequence}


@app.post("/jobs/search")
async def submit_search(job: TestJob):
    if job.phase not in {"search", "explore"} and job.protocol != ACCUMULATED_PROTOCOL:
        raise HTTPException(status_code=422, detail="Search phase required")

    async def events():
        queue: asyncio.Queue = asyncio.Queue(maxsize=256)
        queue_peak = 0

        async def send(arguments):
            nonlocal queue_peak
            await queue.put({"arguments": arguments})
            queue_peak = max(queue_peak, queue.qsize())

        async def run_search():
            try:
                result = await execute(job, send)
            except HTTPException as error:
                status = 'ARTIFACT_CONTRACT' if error.status_code == 422 else 'INFRASTRUCTURE_ERROR'
                result = {'status': status, 'stop_reason': status, 'detail': error.detail, 'completed_checks': 0}
            except Exception:
                result = {"status": "INFRASTRUCTURE_ERROR", "logs": ""}
            if job.protocol == ACCUMULATED_PROTOCOL:
                result['event_queue_peak'] = queue_peak
            await queue.put({"result": result})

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


async def execute(job: TestJob, on_candidate: Callable[[list | dict], Awaitable[None]] | None = None,
                  *, cutoff=None):
    if job.run_id in INTERRUPTED:
        return {'status': 'CANCELLED', 'logs': '', 'duration': 0, 'candidates': [], 'completed_checks': 0}
    ACTIVE_RUNS[job.run_id] = ACTIVE_RUNS.get(job.run_id, 0) + 1
    try:
        return await execute_active(job, on_candidate, cutoff=cutoff)
    finally:
        ACTIVE_RUNS[job.run_id] -= 1
        if not ACTIVE_RUNS[job.run_id]:
            del ACTIVE_RUNS[job.run_id]


async def execute_early_recheck(job, cutoff):
    try:
        return await execute(job, cutoff=cutoff)
    except HTTPException as error:
        if error.status_code != 503:
            raise
    except OSError:
        pass
    return {'status': 'INFRASTRUCTURE_ERROR', 'stop_reason': 'RECHECK_LAUNCH_FAILED',
            'completed_checks': 0}


async def execute_active(job: TestJob, on_candidate: Callable[[list | dict], Awaitable[None]] | None = None,
                         *, cutoff=None):
    accumulated = job.protocol == ACCUMULATED_PROTOCOL
    candidates: dict[str, list] = {}
    completed_checks = 0
    searching = job.phase in {"search", "explore"}
    order = getattr(job, 'execution_order', None)
    scientific = order in SCIENTIFIC_ORDERS
    early_recheck = (searching and order == EARLY_RECHECK_V1
                     or scientific and job.phase in {'evaluate', 'search', 'explore'})
    early_confirmed = False
    per_property = (order == SCIENTIFIC_V2 and job.revision == 'buggy' and job.phase == 'search'
                    or getattr(job, 'recheck_per_property', None))
    confirmed_properties = set()
    trace = None

    def count_completed() -> None:
        nonlocal completed_checks
        completed_checks += 1

    async def remember(arguments) -> None:
        key = json.dumps(arguments, sort_keys=job.protocol not in {TYPED_PROTOCOL, ACCUMULATED_PROTOCOL})
        if key not in candidates:
            candidates[key] = arguments
            if on_candidate is not None:
                await on_candidate(arguments)
    if sha256(job.code.encode()).hexdigest() != job.artifact_sha256:
        raise HTTPException(status_code=422, detail="Artifact checksum mismatch")
    if not accumulated and len(job.code) > 16_384:
        raise HTTPException(status_code=422, detail="Legacy job code exceeds character limit")
    if accumulated and job.defect != 'synthetic-typed' and job.defect not in FIXTURES and not (
        job.defect == 'youtube-dl-1' and scientific
    ):
        raise HTTPException(status_code=422, detail="Generation-4 currently accepts technical fixtures only")
    if (job.defect, job.revision, job.environment) == ("score-fixture", "buggy", "python-3.12"):
        image = PYTHON_IMAGE
        program = BUGGY_CODE + job.code
        command = ["-"]
    elif (job.defect == "youtube-dl-1" or job.defect in {'synthetic-protocol', 'synthetic-admission', 'synthetic-typed'}
          or (accumulated and job.defect in FIXTURES)
          and job.protocol in SUPPORTED_PROTOCOLS) and job.environment == "python-3.7":
        image_tag = {'youtube-dl-1': '', 'synthetic-protocol': 'synthetic-',
                     'synthetic-admission': 'admission-', 'synthetic-typed': 'typed-'}.get(
                         job.defect, f'generation-4-{job.defect}-') + job.revision
        image = f"compare-v01-evaluation:{image_tag}"
        program = job.code
        if job.protocol in SUPPORTED_PROTOCOLS:
            try:
                manifest = read_artifact(program)
                typed = job.protocol != VERSION
                if manifest['version'] != PROTOCOL_ARTIFACTS[job.protocol]:
                    raise ValueError('Artifact and execution protocol differ')
                if order == SCIENTIFIC_V2 and manifest['method'] != 'C':
                    raise ValueError('Scientific generation-4 v2 requires method C')
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
            trace = CheckTrace(len(manifest['checks']) if manifest['method'] == 'A' and job.phase == 'evaluate' else 0,
                               accumulated=accumulated)
            if accumulated and searching:
                trace.properties = {item['id']: {} for item in manifest['checks']}
            phases = {'evaluate', 'recheck'} if manifest['method'] == 'A' else {
                'search', 'explore', 'replay', 'recheck', 'explore_recheck',
            }
            selection_required = job.phase in {'replay', 'recheck', 'explore_recheck'}
            selection = job.selection
            revisions = {'search': 'buggy', 'replay': 'fixed', 'explore': 'fixed', 'explore_recheck': 'fixed'}
            try:
                if (job.phase not in phases or selection_required != (selection is not None)
                        or revisions.get(job.phase, job.revision) != job.revision or job.arguments is not None):
                    raise ValueError('Incompatible method, phase, revision or selection')
                if selection is not None:
                    if set(selection) != {'id', 'input'}:
                        raise ValueError('Invalid check selection')
                    check = next((check for check in manifest['checks'] if check['id'] == selection['id']), None)
                    if not check:
                        raise ValueError('Unknown check ID')
                    if typed:
                        decode_call(selection['input'])
                        selected_input = selection['input']
                    else:
                        selected_input = argument_pair(selection['input'])
                    if manifest['method'] == 'A':
                        original = {key: check[key] for key in ('args', 'kwargs')}
                        same = (json.dumps(selected_input) == json.dumps(original) if typed else selected_input == original)
                        if not same:
                            raise ValueError('A recheck differs from the original case')
            except (TypeError, ValueError) as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
            configuration = {'phase': job.phase, 'selection': selection, 'seed': job.hypothesis_seed,
                             'manifest': manifest}
            if early_recheck:
                configuration['early_recheck'] = True
            if per_property:
                configuration['recheck_per_property'] = True
            if scientific:
                configuration['scientific'] = True
            evaluator = Path(__file__).with_name('evaluator_v2.py').read_text(encoding='utf-8')
            if typed:
                wire = Path(__file__).resolve().parents[1] / 'app' / 'argument_wire.py'
                evaluator = wire.read_text(encoding='utf-8') + '\n' + evaluator
            if typed:
                program = json.dumps(configuration) + '\n' + (json.dumps(program) + '\n' if early_recheck else program)
                command = ["-c", evaluator]
            else:
                command = ["-c", evaluator, json.dumps(configuration)]
        else:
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
    creation_started = monotonic()
    budget = job.budget
    if accumulated:
        now = time()
        wall_deadline = min(now + budget, getattr(job, "observation_deadline", now + budget))
        if cutoff is None:
            cutoff = (creation_started + (wall_deadline - now), wall_deadline)
        deadline, wall_deadline = cutoff
        budget = deadline - creation_started
        if budget <= 0:
            return {"status": "TIMEOUT", "stop_reason": "BUDGET_EXHAUSTED", "completed_checks": 0}
        command = ["-c", WATCHDOG, str(wall_deadline), *command]
    create = await asyncio.create_subprocess_exec(
        "docker", "create", "-i", "--name", name, "--pull", "never",
        '--label', 'benchmark.managed=v0.1', '--label', 'benchmark.run_id=' + job.run_id,
        "--network", "none", "--read-only", "--user", "65534:65534",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--cpus", "0.5", "--memory", "128m", "--memory-swap", "128m",
        "--pids-limit", "32", "--log-driver", "none", "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=8m", image, "python", "-IBu", *command,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        remaining = max(0.001, budget - (monotonic() - creation_started))
        create_budget = min(10, remaining) if accumulated else 10
        if await asyncio.wait_for(asyncio.shield(create.wait()), create_budget) != 0:
            raise HTTPException(status_code=503, detail="Container creation failed")
    except BaseException as error:
        cleanup_started = monotonic()
        if create.returncode is None:
            try:
                await asyncio.wait_for(create.wait(), 5)
            except TimeoutError:
                create.kill()
                await asyncio.wait_for(create.wait(), 2)
        await docker_control('rm', '-f', name)
        if accumulated and isinstance(error, TimeoutError):
            finished = monotonic()
            return {'status': 'TIMEOUT' if remaining <= 10 else 'INFRASTRUCTURE_ERROR',
                    'stop_reason': 'CONTAINER_CREATE_TIMEOUT', 'duration': finished - creation_started,
                    'container_create_seconds': cleanup_started - creation_started,
                    'cleanup_seconds': finished - cleanup_started, 'candidates': [], 'completed_checks': 0}
        raise
    started = monotonic()
    if not accumulated:
        deadline = started + budget
    output = bytearray()
    errors = bytearray()
    process = None
    drain = None
    execution_finished = False
    observation_delivery_incomplete = False

    async def observe(event):
        nonlocal early_confirmed
        trace.observe(event, searching)
        if accumulated and event['type'] in {'result', 'fault'} and on_candidate is not None:
            await on_candidate({'check_result': event})
        if accumulated and event['type'] in {'property_progress', 'property_finished'} and on_candidate is not None:
            await on_candidate({'property_progress': {'id': event['id'], **trace.properties[event['id']]}})
        if (searching or scientific and job.phase == 'evaluate') and event['type'] == 'result' and event['status'] == 'FAIL':
            waiting = early_recheck and (event['id'] not in confirmed_properties if per_property
                                         else not early_confirmed)
            finding = {'id': event['id'], 'input': event['input']}
            if job.protocol in {TYPED_PROTOCOL, ACCUMULATED_PROTOCOL}:
                check = next(check for check in manifest['checks'] if check['id'] == event['id'])
                identity = json.dumps(finding, separators=(',', ':'), allow_nan=False)
                finding.update(counterexample_id=sha256((job.run_id + job.phase + identity).encode()).hexdigest(),
                               seed=job.hypothesis_seed, artifact_sha256=job.artifact_sha256,
                               preconditions=check['preconditions'], oracle=check['oracle'],
                               reason=event.get('failure_reason', 'ORACLE_REJECTED'), reproduction='NOT_RECHECKED')
            if accumulated:
                if identity in accumulated_findings:
                    trace.repeat_findings += 1
                    if searching:
                        trace.properties[event['id']]['repeat_findings'] = (
                            trace.properties[event['id']].get('repeat_findings', 0) + 1)
                else:
                    accumulated_findings.add(identity)
                    finding.update(seed=trace.properties.get(event['id'], {}).get('seed'), ordinal=len(accumulated_findings),
                                   elapsed_ms=round((monotonic() - creation_started) * 1000))
                    await remember(finding)
                    if waiting and monotonic() < deadline:
                        # The observed-phase callback commits the finding before
                        # the paused evaluator can receive its next instruction.
                        recheck = job.model_copy(update={
                            'phase': 'explore_recheck' if job.phase == 'explore' else 'recheck',
                            'selection': {'id': finding['id'], 'input': finding['input']},
                            'execution_order': order if scientific else None,
                            **({'recheck_per_property': None} if per_property else {}),
                        })
                        repeat = await execute_early_recheck(recheck, cutoff)
                        early_confirmed = repeat['status'] == 'FAIL' and repeat.get('completed_checks', 0) > 0
                        if per_property and early_confirmed:
                            confirmed_properties.add(event['id'])
                        await on_candidate({'counterexample_id': finding['counterexample_id'],
                                            'early_recheck': {'result': repeat,
                                                              'elapsed_ms': round((monotonic() - creation_started) * 1000)}})
                if waiting and monotonic() < deadline and process.returncode is None:
                    confirmed_now = event['id'] in confirmed_properties if per_property else early_confirmed
                    try:
                        process.stdin.write(b'1\n' if confirmed_now else b'0\n')
                        await process.stdin.drain()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
            else:
                await remember(finding)

    accumulated_findings = set()
    try:
        if job.run_id in INTERRUPTED:
            return {'status': 'CANCELLED', 'logs': '', 'duration': 0, 'candidates': [], 'completed_checks': 0}
        async with asyncio.timeout_at(deadline if accumulated else None):
            process = await asyncio.create_subprocess_exec(
                "docker", "start", "-ai", name,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        assert process.stdin is not None and process.stdout is not None and process.stderr is not None
        drain = asyncio.gather(
            collect_output(process.stdout, output, remember if searching else None, count_completed,
                           observe if trace is not None else None),
            collect_output(process.stderr, errors),
        )
        async with asyncio.timeout_at(deadline):
            process.stdin.write(program.encode())
            await process.stdin.drain()
            if not early_recheck:
                process.stdin.close()
            await asyncio.shield(drain)
            status = await process.wait()
        execution_finished = True
        duration = monotonic() - started
        async with asyncio.timeout_at(deadline if accumulated else None):
            inspect = await asyncio.create_subprocess_exec(
                "docker", "inspect", "--format", "{{.State.Status}} {{.State.OOMKilled}} {{.State.ExitCode}}", name,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
        try:
            remaining = max(0, deadline - monotonic()) if accumulated else 5
            state, _ = await asyncio.wait_for(inspect.communicate(), min(remaining, 5))
        except TimeoutError:
            if inspect.returncode is None:
                inspect.kill()
                await inspect.communicate()
            raise
        if accumulated and monotonic() >= deadline:
            raise TimeoutError
        if inspect.returncode != 0 or state.decode().strip() != f"exited false {status}":
            outcome, reason = "INFRASTRUCTURE_ERROR", "CONTAINER_FAILURE"
        elif accumulated and status == 124:
            outcome, reason = "TIMEOUT", "BUDGET_EXHAUSTED"
        elif status >= 128:
            outcome, reason = "INFRASTRUCTURE_ERROR", "PROCESS_TERMINATED"
        else:
            outcome, reason = ("PASS", "COMPLETED") if status == 0 else ("FAIL", "NONZERO_EXIT")
            if job.defect != "score-fixture" and status not in {0, 10}:
                outcome, reason = "INCOMPATIBLE", "EXECUTION_ERROR"
    except TimeoutError:
        if execution_finished and not accumulated:
            outcome, reason = "INFRASTRUCTURE_ERROR", "DOCKER_INSPECT_TIMEOUT"
        else:
            outcome, reason = "TIMEOUT", "BUDGET_EXHAUSTED"
            status = None
            duration = monotonic() - started
    finally:
        cleanup_started = monotonic()
        try:
            if process is not None and not execution_finished:
                # Stop the evaluator before draining its already-produced output.
                # Removing the container first can tear down the attach stream.
                await docker_control("kill", name)
            if drain is not None:
                try:
                    await asyncio.wait_for(drain, 15 if accumulated else 5)
                except TimeoutError:
                    if not accumulated:
                        raise
                    observation_delivery_incomplete = True
        finally:
            try:
                cleanup_status, _ = await docker_control("rm", "-f", name)
                if cleanup_status:
                    raise HTTPException(status_code=503, detail="Container cleanup failed")
            finally:
                if process is not None:
                    if process.returncode is None:
                        try:
                            process.kill()
                        except ProcessLookupError:
                            pass
                    await asyncio.wait_for(process.wait(), 5)

    stdout = output.decode("utf-8", errors="replace")
    stderr = errors.decode("utf-8", errors="replace")
    if job.run_id in INTERRUPTED and (status is None or status >= 128):
        outcome, reason = 'CANCELLED', 'CANCELLED'
    if observation_delivery_incomplete:
        if outcome != 'CANCELLED':
            outcome, reason = 'INFRASTRUCTURE_ERROR', 'OBSERVATION_DELIVERY_TIMEOUT'
        elif trace is not None:
            trace.counts['technical_errors'] += 1
    result = {"candidates": list(candidates.values()), "completed_checks": completed_checks, "status": outcome,
              "stop_reason": reason, "duration": duration, "container": name, "logs": stdout + stderr,
              "stdout": stdout, "stderr": stderr, "exit_code": status}
    if trace is not None:
        result.update(trace.summarize(outcome, reason, result['candidates']))
    if accumulated:
        result['duration'] = monotonic() - creation_started
        result['container_create_seconds'] = started - creation_started
        result['process_seconds'] = duration
        result['cleanup_seconds'] = monotonic() - cleanup_started
        if observation_delivery_incomplete:
            result['observation_delivery_incomplete'] = True
    return result
