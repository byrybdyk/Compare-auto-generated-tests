import asyncio
import csv
import io
import json
import os
import sqlite3
import threading
import platform
from time import time
from time import monotonic
from contextlib import asynccontextmanager, closing, contextmanager, suppress
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPException as HTTPTransportError
from pathlib import Path
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from app import accumulated_fixture, admission_fixtures, experiment_summary, observation_delivery, run_queue, scientific_pdf
from app.check_artifact import read_check
from app.archive import RECOMPUTE_SCRIPT, TemporaryResponse, write_json_member, write_member
from app.report_events import ReportEvents, write_document
from app.pdf_evidence import prepare_pdf_run
from app.diagnostics_view import JOURNAL_STAGES, monitor_event, report_run
from app.execution_diagnostics import diagnostic_snapshot
from app.fixture import BUGGY_CODE, REQUIREMENTS
from app.method_a import Event, run_buggy, run_pair
from app.method_c import run_search_pair
from app.llm_provider import GenerationFailure, MockProvider
from app.ollama_provider import OllamaProvider, MODEL as OLLAMA_MODEL, DIGEST, VERSION, OPTIONS
from app import codex_provider, ollama_provider
from app.codex_provider import CodexProvider, MODEL as CODEX_MODEL
from app.reporting import build_report, VERSION as METRICS_VERSION
from app.pilot_targets import TARGETS
from app import protocol_v2
from app import protocol_v2
from app.protocol_v2 import ARTIFACT_VERSION, CLASSIFICATION_VERSION, PROMPT_VERSION, VERSION as GENERATION_PROTOCOL
from app.seed_plan import VERSION as SEED_VERSION
from app.versioned_run import run_versioned
from app.technical_execution import SCIENTIFIC_ORDERS, SCIENTIFIC_V1, SCIENTIFIC_V2
from app.accumulated_metrics import incomplete_delivery
from app.scientific_metrics import scientific_outcomes

DATABASE = Path("/data/runs.sqlite")
ACTIVE_GENERATIONS: dict[str, threading.Event] = {}
CANCELLATIONS: dict[str, asyncio.Task] = {}
ACTIVE_RUN_WORK: set[str] = set()
PROVIDER_PAUSE_REASONS = {
    'AUTH_REQUIRED', 'NETWORK_ERROR', 'UNKNOWN_PROVIDER_ERROR', 'SERVICE_UNAVAILABLE',
    'PROVIDER_UNAVAILABLE', 'PROVIDER_ERROR', 'PROVIDER_HTTP_ERROR', 'MODEL_MISSING',
    'MODEL_MISMATCH', 'VERSION_MISMATCH', 'RESOURCE_EXHAUSTED', 'RUNTIME_MISMATCH',
    'INVALID_READINESS', 'CACHE_RESET_UNCONFIRMED', 'LEGACY_PROTOCOL_REQUIRES_ORIGINAL_RUNTIME',
}


EXPERIMENT_TEMPERATURE = 0.2


def ollama_provenance(profile='experiment'):
    try:
        environment = json.loads(Path('/ollama-state/environment.json').read_text())
    except (OSError, ValueError):
        environment = {'os': 'not observed', 'gpu': 'not observed', 'driver': 'not observed', 'mode': 'GPU service unavailable'}
    parameters = {'temperature': 0 if profile == 'technical' else EXPERIMENT_TEMPERATURE,
                  'num_ctx': OPTIONS['num_ctx'], 'num_predict': OPTIONS['num_predict']}
    configuration_id = protocol_v2.content_hash({
        'model': OLLAMA_MODEL, 'digest': DIGEST, 'ollama_version': VERSION,
        'prompt_version': PROMPT_VERSION, 'schema_version': ARTIFACT_VERSION, 'parameters': parameters,
    })
    return {
        'provider': 'Ollama', 'model': OLLAMA_MODEL, 'digest': DIGEST,
        'quantization': 'Q4_K_M', 'parameters': parameters, 'configuration_id': configuration_id,
        'ollama_version': VERSION,
        'prompt_version': PROMPT_VERSION, 'schema_version': ARTIFACT_VERSION, 'protocol_version': GENERATION_PROTOCOL,
        'classification_version': CLASSIFICATION_VERSION, 'seed_plan_version': SEED_VERSION,
        'prompt_cache_policy': 'unload-confirmed-before-generation',
        'provider_implementation_sha256': sha256(Path(ollama_provider.__file__).read_bytes()).hexdigest(),
        'artifact_implementation_sha256': sha256(Path(protocol_v2.__file__).read_bytes()).hexdigest(),
        'evaluator_sha256': sha256(Path('/reproducibility/evaluator_v2.py').read_bytes()).hexdigest(),
        'artifact_implementation_sha256': sha256(Path(protocol_v2.__file__).read_bytes()).hexdigest(),
        'evaluator_sha256': sha256(Path('/reproducibility/evaluator_v2.py').read_bytes()).hexdigest(),
        'admitted_environment': environment,
        'deployment': {'runtime': 'Docker Compose Linux/amd64', 'image': ollama_provider.IMAGE,
            'route': ollama_provider.ORIGIN, 'models': 'E:/Ollama/models',
            'cuda_cache': 'E:/Ollama/cuda-cache; one-time synthetic setup recorded separately',
            'cleanup_observer_sha256': sha256(Path('/reproducibility/serve.sh').read_bytes()).hexdigest()},
    }


def codex_provenance(profile, *, admission=False, execution_order=None):
    return {
        'provider': 'Codex', 'model': CODEX_MODEL, 'profile': profile,
        'protocol_version': protocol_v2.TYPED_PROTOCOL, 'prompt_version': protocol_v2.TYPED_PROMPT,
        'artifact_schema_version': protocol_v2.TYPED_ARTIFACT, 'classification_version': protocol_v2.TYPED_EXECUTION,
        'argument_wire_sha256': sha256(Path('/reproducibility/argument_wire.py').read_bytes()).hexdigest(),
        'seed_plan_version': SEED_VERSION, 'parameters': {'transport': 'WSL2 App Server stdio via HTTPS',
            'model': CODEX_MODEL, 'thread': 'fresh ephemeral', 'output': 'JSON in structured answer'},
        'provider_implementation_sha256': sha256(Path(codex_provider.__file__).read_bytes()).hexdigest(),
        'artifact_implementation_sha256': sha256(Path(protocol_v2.__file__).read_bytes()).hexdigest(),
        'evaluator_sha256': sha256(Path('/reproducibility/evaluator_v2.py').read_bytes()).hexdigest(),
        **({'protocol_version': protocol_v2.ACCUMULATED_PROTOCOL,
            'prompt_version': protocol_v2.ACCUMULATED_PROMPT,
            'artifact_schema_version': protocol_v2.ACCUMULATED_ARTIFACT,
            'classification_version': execution_order or protocol_v2.ACCUMULATED_EXECUTION} if admission else {}),
    }


MANUAL_SCIENTIFIC_INTENT = 'generation-4-manual-scientific'
MANUAL_SCIENTIFIC_CONTROL_INTENT = 'generation-4-manual-scientific-control'
UI_DEMONSTRATION_INTENT = 'generation-4-ui-demonstration'


def ui_codex_enabled():
    return os.environ.get('BENCHMARK_CODEX_UI_DEMONSTRATION') == '1'


class RunSettings(BaseModel, extra="forbid"):
    provider: Literal["Mock", "Ollama", "Codex"] = "Mock"
    provenance: dict = Field(default_factory=dict)
    defect: Literal["score-fixture", "youtube-dl-1", "synthetic-typed",
                    "intervals", "reservations", "route_weight", "journal"] = "score-fixture"
    scenario: Literal["success", "invalid", "timeout", "fixed_false_positive", "quota_recover",
                      "network_error", "authorization_error", "unknown_error", "incomplete", "local_unavailable", "slow_execution", "slow_checks"] = "success"
    budget: float = Field(default=120, gt=0, allow_inf_nan=False)
    requirements: list[Literal["Full", "Short"]] = Field(default_factory=lambda: ["Full"], min_length=1, max_length=2)
    repeats: int = Field(default=1, ge=1)
    methods: list[Literal["A", "C"]] = Field(default_factory=lambda: ["A"], min_length=1, max_length=2)
    master_seed: int = Field(default=42, ge=0, le=2**31 - 1)
    queue_order: Literal['sequential', 'randomized'] = 'sequential'
    generation_profile: Literal['technical', 'pilot', 'experiment'] = 'experiment'
    execution_order: Literal[SCIENTIFIC_V1, SCIENTIFIC_V2] | None = None
    seeds: dict[str, int] = Field(default_factory=dict)
    repeat_index: int | None = None
    planned_position: int | None = None
    actual_position: int | None = None

    @field_validator("requirements", "methods")
    @classmethod
    def unique_requirements(cls, variants):
        if len(set(variants)) != len(variants):
            raise ValueError("Selected values must be distinct")
        return variants

    @model_validator(mode="after")
    def fixture_has_one_configuration(self):
        if self.execution_order == SCIENTIFIC_V2 and (
            'C' not in self.methods or self.generation_profile != 'technical'
            or (
                self.defect != 'youtube-dl-1'
                and not (self.provider == 'Codex' and self.defect in admission_fixtures.FIXTURES)
                and (self.methods != ['C'] or self.provider != 'Mock')
            )
        ):
            raise ValueError('Generation-4 v2 requires method C in the technical profile')
        if self.execution_order in SCIENTIFIC_ORDERS and self.defect == 'youtube-dl-1':
            if (self.provider not in {'Mock', 'Codex'} or self.generation_profile != 'technical'
                    or self.budget != 120 or self.scenario != 'success'):
                raise ValueError('The generation-4 UI demonstration requires technical Mock or Codex and T=120')
            return self
        if self.execution_order in SCIENTIFIC_ORDERS and (
            self.provider not in {'Mock', 'Codex'} or self.budget != 120
            or self.defect not in {'synthetic-typed', *admission_fixtures.FIXTURES}
            or self.provider == 'Codex' and self.defect not in admission_fixtures.FIXTURES
        ):
            raise ValueError('Scientific execution requires Mock or an allowlisted Codex technical fixture')
        if (self.execution_order in SCIENTIFIC_ORDERS and self.provider == 'Mock'
                and self.defect in admission_fixtures.FIXTURES):
            if self.generation_profile != 'technical' or self.scenario != 'success':
                raise ValueError('Archived scientific-profile verification requires technical Mock settings')
            return self
        if self.defect in admission_fixtures.FIXTURES:
            series = admission_fixtures.FIXTURES[self.defect]
            if (self.provider != 'Codex' or self.generation_profile != 'technical'
                    or self.budget != 120 or self.master_seed != admission_fixtures.SEEDS[series]
                    or self.queue_order != 'sequential' or self.repeats != 1
                    or self.scenario != 'success'):
                raise ValueError('Admission requires the frozen Codex technical matrix')
            return self
        if self.defect == 'synthetic-typed' and (
                self.provider != 'Mock' or self.generation_profile != 'technical'
                or self.scenario != 'success' or self.requirements != ['Full']):
            raise ValueError('Generation-4 synthetic fixture requires technical Mock and Full')
        if self.provider != "Mock" and (self.defect != "youtube-dl-1" or self.scenario != "success"):
            raise ValueError("Real providers require the BugsInPy pilot and no Mock scenario")
        if self.scenario == 'slow_execution' and self.defect != 'score-fixture':
            raise ValueError('Slow execution is a controlled fixture only')
        if self.scenario == 'slow_checks' and (self.defect != 'youtube-dl-1' or self.methods != ['A']):
            raise ValueError('Slow checks is a controlled Method A pilot fixture')
        if self.defect == "score-fixture" and (self.requirements != ["Full"] or self.repeats != 1 or self.methods != ["A"]):
            raise ValueError("The controlled fixture uses one Full run")
        return self


def save(run_id: str, event: Event, *, observation=False) -> None:
    if event['stage'] in {'generation', 'completed', 'phase_started', 'attempt_started'}:
        event = {**event, 'at': datetime.now(timezone.utc).isoformat()}
    with sqlite3.connect(DATABASE) as db:
        payload = json.dumps(event)
        if observation:
            db.execute("""INSERT INTO events (run_id, payload)
                          SELECT run_id, ? FROM jobs
                          WHERE run_id=? AND status IN ('RUNNING', 'CANCEL_REQUESTED')""", (payload, run_id))
        else:
            db.execute("INSERT INTO events (run_id, payload) VALUES (?, ?)", (run_id, payload))


def journal_event(candidate, phase, revision, digest):
    base = {'revision': revision, 'phase': phase, 'artifact_sha256': digest}
    if 'early_recheck' in candidate:
        return {**base, 'stage': 'early_recheck', 'counterexample_id': candidate['counterexample_id'],
                **candidate['early_recheck']}
    if 'check_result' in candidate:
        return {**base, 'stage': 'check_result', 'result': candidate['check_result']}
    if 'property_progress' in candidate:
        return {**base, 'stage': 'property_progress', 'property': candidate['property_progress']}
    return {**candidate, **base, 'stage': {'search': 'counterexample', 'explore': 'exploration_finding',
                                          'evaluate': 'finding'}[phase],
            'arguments': candidate['input']['args'], 'case_id': candidate['id'],
            'reason': candidate.get('reason', 'ORACLE_REJECTED'), 'detected_at': datetime.now(timezone.utc).isoformat()}


def run_fixture(
    run_id: str, settings: RunSettings, *,
    archived_artifact: tuple[str, float] | None = None,
) -> None:
    check = None
    evaluations: dict[str, int] = {}
    protocol = settings.provenance.get('protocol_version')
    versioned = protocol in protocol_v2.SUPPORTED_PROTOCOLS
    accumulated = protocol == protocol_v2.ACCUMULATED_PROTOCOL
    scientific = settings.execution_order in SCIENTIFIC_ORDERS
    if scientific and not (accumulated and (
        settings.provider == 'Mock' and (settings.defect in {'synthetic-typed', 'youtube-dl-1'} or archived_artifact is not None)
        or settings.defect == 'youtube-dl-1' and settings.provider == 'Codex'
        and settings.generation_profile == 'technical' and ui_codex_enabled()
        or settings.provider == 'Codex' and settings.defect in admission_fixtures.FIXTURES
        and settings.generation_profile == 'technical'
        and os.environ.get('BENCHMARK_MANUAL_SCIENTIFIC') == '1'
    )):
        raise ValueError('Scientific execution requires Mock or the enabled Codex technical route')

    def require_active():
        if run_queue.cancelled(DATABASE, run_id):
            raise GenerationFailure('CANCELLED')

    require_active()

    def invoke(context: dict[str, str], budget: float, cancel) -> tuple[str, float]:
        nonlocal check
        if settings.defect == "youtube-dl-1" or settings.scenario not in {'success', 'invalid', 'timeout', 'fixed_false_positive'}:
            save(run_id, {"stage": "generation_session", "session_id": uuid4().hex,
                          'at': datetime.now(timezone.utc).isoformat(),
                          'transport_version': settings.provider})
        publish_generation = lambda event: save(run_id, {"stage": "generation_event", "event": event})
        if settings.provider == 'Ollama':
            if not versioned:
                raise GenerationFailure('LEGACY_PROTOCOL_REQUIRES_ORIGINAL_RUNTIME')
            if settings.provenance != ollama_provenance(settings.generation_profile):
                raise GenerationFailure('MODEL_MISMATCH')
            code, used = OllamaProvider().generate(
                context, budget, settings.methods[0], publish_generation, cancel,
                seed=settings.seeds['llm'], temperature=settings.provenance['parameters']['temperature'])
        elif settings.provider == 'Codex':
            if not versioned:
                raise GenerationFailure('LEGACY_PROTOCOL_REQUIRES_ORIGINAL_RUNTIME')
            if settings.provenance != codex_provenance(
                    settings.generation_profile, admission=accumulated,
                    execution_order=settings.execution_order):
                raise GenerationFailure('MODEL_MISMATCH')
            code, used = CodexProvider().generate(
                context, budget, settings.methods[0], publish_generation, cancel, protocol=protocol)
        else:
            if accumulated:
                start = monotonic()
                code = (accumulated_fixture.pilot_artifact(settings.methods[0]) if settings.defect == 'youtube-dl-1'
                        else accumulated_fixture.artifact(settings.methods[0]))
                used = monotonic() - start
            else:
                provider = MockProvider(settings.scenario, run_queue.attempt_count(DATABASE, run_id))
                code, used = provider.generate(context, budget, settings.methods[0], publish_generation, cancel)
        if not versioned and settings.defect == "youtube-dl-1" and used < budget:
            try:
                check = read_check(code)
            except ValueError:
                return "assert (", used
            save(run_id, {"stage": "check", "check": check})
        return code, used

    def generate(context, budget):
        require_active()
        if archived_artifact is not None:
            code, historical_seconds = archived_artifact
            save(run_id, {'stage': 'artifact_saved', 'code': code,
                          'artifact_sha256': sha256(code.encode()).hexdigest(),
                          'generation_seconds': historical_seconds, 'technical_reexecution': True})
            return archived_artifact
        carried = run_queue.generation_spent(DATABASE, run_id)
        started = monotonic()
        cancel = threading.Event()
        ACTIVE_GENERATIONS[run_id] = cancel
        if run_queue.cancelled(DATABASE, run_id):
            cancel.set()
        if settings.provider == 'Codex' or settings.defect == 'youtube-dl-1' or settings.scenario not in {'success', 'invalid', 'timeout', 'fixed_false_positive'}:
            save(run_id, {'stage': 'attempt_started', 'attempt': run_queue.attempt_count(DATABASE, run_id),
                          **({'gateway_recovery_enabled': True, 'started_unix': time()} if settings.provider == 'Codex' else {}),
                          'generation_budget': max(0, budget - carried), 'carried_generation_seconds': carried})
        try:
            if carried >= budget:
                raise GenerationFailure('BUDGET_EXHAUSTED')
            code, used = invoke(context, budget - carried, cancel)
            save(run_id, {'stage': 'artifact_saved', 'code': code, 'artifact_sha256': sha256(code.encode()).hexdigest(),
                          'generation_seconds': used + carried})
            require_active()
            return code, used + carried
        except GenerationFailure as error:
            spent = carried + (monotonic() - started)
            error.generation_seconds = min(budget, spent) if settings.provider == 'Codex' else spent
            save(run_id, {'stage': 'generation_stopped', 'reason': error.code,
                          'generation_seconds': error.generation_seconds,
                          **({'evidence': error.evidence} if error.evidence else {}),
                          'at': datetime.now(timezone.utc).isoformat()})
            raise
        finally:
            ACTIVE_GENERATIONS.pop(run_id, None)

    def execute(
        revision: str, code: str, digest: str, budget: float,
        phase: str = "evaluate", arguments: list | dict | None = None,
    ) -> Event:
        require_active()
        if phase == 'evaluate':
            evaluations[revision] = evaluations.get(revision, 0) + 1
        recorded_phase = 'recheck' if phase == 'evaluate' and evaluations[revision] > 1 else phase
        recheck_mode = arguments.get('recheck_mode') if isinstance(arguments, dict) else None
        if recheck_mode:
            arguments = {key: value for key, value in arguments.items() if key != 'recheck_mode'}
        recheck_fields = {'recheck_mode': recheck_mode} if recheck_mode else {}
        streaming = accumulated or phase in {"search", "explore"}
        delivery_id = uuid4().hex if scientific or accumulated and phase in {"search", "explore"} else None
        findings = []
        early_rechecks = []
        request = Request(
            "http://runner:8000/jobs/search" if streaming else "http://runner:8000/jobs",
            data=json.dumps({
                "run_id": run_id, "defect": settings.defect, "revision": revision,
                "environment": "python-3.7" if settings.defect != "score-fixture" else "python-3.12",
                "code": code, "budget": budget, "artifact_sha256": digest,
                "phase": phase, "arguments": arguments if not versioned else None,
                **({'execution_order': settings.execution_order} if scientific else {}),
                **({'protocol': protocol, 'selection': arguments,
                    'hypothesis_seed': settings.seeds['hypothesis_search' if revision == 'buggy'
                                                      else 'hypothesis_explore']} if versioned else {}),
            }).encode(),
            headers={"Content-Type": "application/json"},
        )
        received_checks = 0
        if accumulated:
            save(run_id, {'stage': 'phase_started', 'revision': revision, 'phase': recorded_phase,
                          'artifact_sha256': digest, 'selection': arguments, 'budget': budget,
                          **recheck_fields,
                          **({'delivery_id': delivery_id, 'method': settings.methods[0]}
                             if delivery_id else {})}, observation=True)

        def phase_result(result):
            return {'stage': 'phase_result', 'revision': revision, 'phase': recorded_phase,
                    'method': settings.methods[0], 'budget': budget,
                    'artifact_sha256': digest, 'arguments': (
                        arguments.get('input', {}).get('args') if isinstance(arguments, dict)
                        else arguments if arguments is not None else check.get('arguments') if check else None),
                    **({'selection': arguments} if versioned else {}),
                    **recheck_fields,
                    **({'delivery_id': delivery_id} if delivery_id else {}), 'result': result}

        def retain_phase(result):
            save(run_id, phase_result(result), observation=accumulated)
            require_active()
            return result

        if delivery_id:
            def transform(candidate):
                nonlocal received_checks
                event = journal_event(candidate, phase, revision, digest)
                if event['stage'] == 'check_result':
                    received_checks += event['result']['status'] in {'PASS', 'FAIL'}
                elif event['stage'] in {'counterexample', 'exploration_finding', 'finding'}:
                    findings.append(candidate)
                elif event['stage'] == 'early_recheck':
                    early_rechecks.append({'counterexample_id': candidate['counterexample_id'],
                                           **candidate['early_recheck']})
                return event

            def summarize(result, written, transfer_seconds):
                incomplete = (result.get('observation_delivery_incomplete', False)
                              or result.get('completed_checks', 0) != received_checks
                              or result.get('counters', {}).get('counterexamples', 0) != len(findings)
                              or result.get('status') == 'INFRASTRUCTURE_ERROR')
                return phase_result({**result, 'candidates': findings, 'streamed': True,
                                     **({'early_rechecks': early_rechecks} if scientific else {}),
                                     'observation_delivery_incomplete': incomplete,
                                     'runner_observations': written, 'delivered_observations': written,
                                     'observation_transfer_seconds': transfer_seconds})

            try:
                result = observation_delivery.transfer(
                    DATABASE, run_id, delivery_id, transform, summarize,
                    submit=json.loads(request.data), allowance=budget + 25,
                )
            except (OSError, ValueError, HTTPTransportError):
                cursor, _ = observation_delivery.read_cursor(DATABASE, delivery_id)
                return retain_phase({'status': 'INFRASTRUCTURE_ERROR', 'stop_reason': 'OBSERVATION_DELIVERY_ERROR',
                                     'observation_delivery_incomplete': True, 'delivered_observations': cursor,
                                     'streamed': True})
            require_active()
            return result
        try:
            with urlopen(request, timeout=budget + 10) as response:
                if not streaming:
                    return retain_phase(json.load(response))
                for line in response:
                    update = json.loads(line)
                    if "result" in update:
                        result = {**update["result"], "candidates": findings, "streamed": True}
                        if accumulated and (result.get('completed_checks', 0) != received_checks
                                            or result.get('counters', {}).get('counterexamples', 0) != len(findings)
                                            or result.get('status') == 'INFRASTRUCTURE_ERROR'):
                            result.update(observation_delivery_incomplete=True)
                        return retain_phase(result)
                    candidate = update["arguments"]
                    if accumulated and 'check_result' in candidate:
                        save(run_id, {'stage': 'check_result', 'revision': revision, 'phase': recorded_phase,
                                      'artifact_sha256': digest, 'result': candidate['check_result']}, observation=True)
                        received_checks += candidate['check_result']['status'] in {'PASS', 'FAIL'}
                        continue
                    if accumulated and 'property_progress' in candidate:
                        save(run_id, {'stage': 'property_progress', 'revision': revision, 'phase': recorded_phase,
                                      'artifact_sha256': digest, 'property': candidate['property_progress']}, observation=True)
                        continue
                    findings.append(candidate)
                    evidence = {"stage": "counterexample" if phase == "search" else "exploration_finding",
                                "arguments": candidate['input']['args'] if versioned else candidate,
                                **({**candidate, 'case_id': candidate['id']} if versioned else {}),
                                "artifact_sha256": digest, "reason": "ORACLE_REJECTED",
                                "detected_at": datetime.now(timezone.utc).isoformat()}
                    if accumulated:
                        save(run_id, evidence, observation=True)
                    else:
                        publish(evidence)
        except HTTPError as error:
            if versioned and error.code == 422:
                return retain_phase({'status': 'ARTIFACT_CONTRACT', 'completed_checks': 0,
                                     'logs': error.read(4096).decode(errors='replace')})
        except (OSError, ValueError, HTTPTransportError):
            pass
        failure = {"status": "INFRASTRUCTURE_ERROR", "logs": ""}
        if accumulated:
            failure.update(observation_delivery_incomplete=True, completed_checks=received_checks)
        return retain_phase({**failure, "candidates": findings, "streamed": True} if streaming else failure)

    def summarize_evidence():
        with sqlite3.connect(DATABASE) as db:
            evidence = ReportEvents(db, run_id).for_report()
            return scientific_outcomes(evidence, settings.methods[0], incomplete=incomplete_delivery(evidence))

    def publish(event: Event) -> None:
        require_active()
        if check is not None and event["stage"] in {"finding", "counterexample", "exploration_finding", "recheck"}:
            event = {**event, "check": check}
        save(run_id, event)

    if accumulated and settings.defect != 'youtube-dl-1':
        if settings.defect in admission_fixtures.FIXTURES:
            context = admission_fixtures.context(settings.defect, settings.requirements[0])
        else:
            context = {'buggy_code': Path('/synthetic/measurements.py').read_text(encoding='utf-8'),
                       'requirements': accumulated_fixture.REQUIREMENTS,
                       'interface': vars(accumulated_fixture.TARGET)}
        publish({'stage': 'context', **context})
        run_versioned(settings.methods[0], context, settings.budget, generate, execute, publish,
                      protocol=protocol, execution_order=settings.execution_order,
                      summarize_evidence=summarize_evidence if scientific else None)
    elif settings.defect == "youtube-dl-1":
        buggy_code = Path("/pilot/buggy-context.txt").read_text(encoding="utf-8")
        requirements = (Path("/pilot") / f"{settings.requirements[0].lower()}.txt").read_text(encoding="utf-8")
        context = {"buggy_code": buggy_code, "requirements": requirements}
        if versioned:
            context['interface'] = TARGETS[settings.defect]
        publish({"stage": "context", **context})
        if versioned:
            run_versioned(settings.methods[0], context, settings.budget, generate, execute, publish, protocol=protocol,
                          execution_order=settings.execution_order,
                          summarize_evidence=summarize_evidence if scientific else None)
        elif settings.methods == ["C"]:
            def execute_phase(phase, code, digest, budget, arguments):
                revision = "fixed" if phase in {"replay", "explore", "explore_recheck"} else "buggy"
                return execute(revision, code, digest, budget, phase, arguments)

            run_search_pair(generate, execute_phase, buggy_code, requirements, settings.budget, publish, explore=True)
        else:
            run_pair(generate, execute, buggy_code, requirements, settings.budget, publish)
    else:
        def execute_buggy(code: str, budget: float) -> Event:
            return execute("buggy", code, sha256(code.encode()).hexdigest(), budget)

        run_buggy(generate, execute_buggy, BUGGY_CODE, REQUIREMENTS, settings.budget, publish)


async def queue_operation(operation, *arguments):
    while True:
        try:
            return await asyncio.to_thread(operation, *arguments)
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode not in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                raise
            await asyncio.sleep(0.2)


def record_generation_failure(run_id, reason):
    status = 'CANCELLED_DURING_EXECUTION' if reason == 'CANCELLED' else 'COMPLETED'
    save(run_id, {"stage": "completed", "reason": reason, 'status': status,
                  "metrics": {"D": 0 if reason in {"BUDGET_EXHAUSTED", "INVALID_RESULT",
                                                  "OUTPUT_LIMIT_EXCEEDED", "RESULT_TOO_LARGE",
                                                  "ARTIFACT_CONTRACT"} else "UNKNOWN", "F": "UNKNOWN"}})
    return status


async def process_queue() -> None:
    while True:
        job = await queue_operation(run_queue.claim, DATABASE)
        if job is None:
            await asyncio.sleep(0.1)
            continue
        run_id, configuration = job
        terminal_status = 'COMPLETED'
        ACTIVE_RUN_WORK.add(run_id)
        def tracked_run():
            try:
                run_fixture(run_id, RunSettings.model_validate(configuration))
            finally:
                ACTIVE_RUN_WORK.discard(run_id)
        try:
            await asyncio.to_thread(tracked_run)
        except GenerationFailure as error:
            if run_queue.cancelled(DATABASE, run_id):
                await queue_operation(run_queue.record_cancel_stop, DATABASE, run_id, error.code)
                continue
            if error.code == 'WAITING_FOR_QUOTA':
                await queue_operation(run_queue.wait_for_quota, DATABASE, run_id)
                continue
            if error.code == 'DISPATCH_UNCERTAIN' or error.evidence.get('dispatch') == 'not_sent':
                await queue_operation(run_queue.recover_gateway_attempt, DATABASE, run_id,
                                      error.generation_seconds, error.evidence)
                continue
            if error.code in PROVIDER_PAUSE_REASONS:
                await queue_operation(run_queue.pause, DATABASE, run_id, error.code, error.generation_seconds)
                continue
            terminal_status = await queue_operation(record_generation_failure, run_id, error.code)
        except Exception:
            if run_queue.cancelled(DATABASE, run_id):
                await queue_operation(run_queue.record_cancel_stop, DATABASE, run_id, 'INFRASTRUCTURE_ERROR')
                continue
            await queue_operation(save, run_id, {"stage": "completed", "reason": "INFRASTRUCTURE_ERROR"})
        await queue_operation(run_queue.finish, DATABASE, run_id, terminal_status)


def recover_codex_attempt(run_id, events):
    if events[0].get('provider') != 'Codex':
        return False
    attempt = run_queue.attempt_count(DATABASE, run_id)
    index = next((i for i in range(len(events) - 1, -1, -1)
                  if events[i]['stage'] == 'attempt_started'), None)
    if index is None or events[index]['attempt'] != attempt:
        # A Worker can exit after claiming the row and before opening the attempt.
        run_queue.requeue_unopened(DATABASE, run_id)
        return True
    started = events[index]
    current = events[index + 1:]
    if not started.get('gateway_recovery_enabled') or any(
        event['stage'] == 'artifact_saved' for event in current
    ):
        return False
    stopped = next((event for event in reversed(current) if event['stage'] == 'generation_stopped'), None)
    if stopped and stopped['reason'] == 'WAITING_FOR_QUOTA':
        run_queue.wait_for_quota(DATABASE, run_id)
        return True
    request = next((event['event'] for event in reversed(current)
                    if event.get('event', {}).get('type') == 'request'), None)
    evidence = dict(stopped.get('evidence', {})) if stopped else {}
    if stopped and evidence.get('dispatch') != 'not_sent' and stopped['reason'] != 'DISPATCH_UNCERTAIN':
        reason = stopped['reason']
        if reason in PROVIDER_PAUSE_REASONS and request is None:
            run_queue.pause(DATABASE, run_id, reason, stopped['generation_seconds'])
            return True
        if reason not in PROVIDER_PAUSE_REASONS:
            status = record_generation_failure(run_id, reason)
            run_queue.finish(DATABASE, run_id, status)
            return True
    if request is None:
        reservation = next((event['event']['id'] for event in current
                            if event.get('event', {}).get('type') == 'generation_reserved'), None)
        if reservation:
            evidence['id'] = reservation
        evidence.update(dispatch='not_sent', reason='REQUEST_NOT_RECORDED')
    if request is not None and evidence.get('dispatch') != 'not_sent':
        identifier = request['payload']['generation_id']
        try:
            state = CodexProvider().reconcile_generation(identifier, 12, wait=True)
        except GenerationFailure as error:
            state = {'state_error': error.code}
        evidence.update(id=identifier, state=state)
        if state.get('finished') and state.get('dispatch') == 'not_sent' and state.get('started') is False:
            evidence.update(dispatch='not_sent', reason=state['reason'])
    carried = started['carried_generation_seconds']
    if stopped:
        spent = stopped['generation_seconds']
    elif (request is not None and isinstance(evidence.get('state', {}).get('elapsed_seconds'), (int, float))
          and 'dispatch_unix' in request):
        spent = carried + max(0, request['dispatch_unix'] - started['started_unix']) + evidence['state']['elapsed_seconds']
        evidence['charge_source'] = 'gateway_elapsed'
    else:
        # Across process lifetimes the exact round trip is unavailable. Use the
        # bounded wall interval as a conservative charge, once per attempt.
        spent = carried + min(started['generation_budget'], max(0, time() - started['started_unix']))
        evidence['charge_source'] = 'bounded_wall_interval'
    if evidence.get('state', {}).get('finished') and evidence['state'].get('reason') == 'WAITING_FOR_QUOTA':
        save(run_id, {'stage': 'generation_stopped', 'reason': 'WAITING_FOR_QUOTA', 'evidence': evidence,
                      'generation_seconds': min(carried + started['generation_budget'], spent),
                      'at': datetime.now(timezone.utc).isoformat()})
        run_queue.wait_for_quota(DATABASE, run_id)
        return True
    run_queue.recover_gateway_attempt(DATABASE, run_id, spent, evidence)
    return True


@asynccontextmanager
async def lifespan(_app: FastAPI):
    for run_id in run_queue.pending_cancellations(DATABASE):
        await cleanup_cancelled_run(run_id)
    for run_id in run_queue.running_ids(DATABASE):
        events = read(run_id)['events']
        if events and events[-1]['stage'] == 'completed':
            continue
        if events and await asyncio.to_thread(recover_codex_attempt, run_id, events):
            continue
        recovery_started = monotonic()
        save(run_id, {'stage': 'recovery_started', 'at': datetime.now(timezone.utc).isoformat()})
        try:
            await stop_run_resources(run_id)
        except (GenerationFailure, OSError, HTTPTransportError, RuntimeError) as error:
            save(run_id, {'stage': 'recovery_cleanup_unconfirmed',
                          'reason': getattr(error, 'code', 'INFRASTRUCTURE_ERROR')})
        await asyncio.to_thread(recover_observations, run_id, events)
        save(run_id, {'stage': 'recovery_cleanup', 'recovery_seconds': monotonic() - recovery_started})
    run_queue.recover_interrupted(DATABASE)
    for session_id in run_queue.unfinished_codex_sessions(DATABASE):
        run_ids = run_queue.request_cancel(DATABASE, session_id, 'PROVIDER_OUT_OF_SCOPE')
        await cancel_session_resources(session_id, run_ids or [])
    worker = asyncio.create_task(process_queue())
    reconciliation = asyncio.create_task(reconcile_observations())
    _app.state.queue_worker = worker
    try:
        yield
    finally:
        worker.cancel()
        reconciliation.cancel()
        with suppress(asyncio.CancelledError):
            await worker
        with suppress(asyncio.CancelledError):
            await reconciliation


app = FastAPI(lifespan=lifespan)


def recover_observations(run_id, events):
    for event in events:
        phase_id = event.get('delivery_id')
        if event['stage'] != 'phase_started' or not phase_id:
            continue
        recover_observation(run_id, event)


def recover_observation(run_id, event):
    phase_id = event['delivery_id']
    phase, revision, digest = (event[key] for key in ('phase', 'revision', 'artifact_sha256'))

    def summarize(result, written, transfer_seconds):
        return {**event, 'stage': 'phase_result',
                'result': {**result, 'observation_delivery_incomplete': True, 'observation_recovered': True,
                           'runner_observations': written, 'delivered_observations': written,
                           'observation_transfer_seconds': transfer_seconds}}

    try:
        observation_delivery.transfer(
            DATABASE, run_id, phase_id,
            lambda observation: journal_event(observation, phase, revision, digest),
            summarize, allowance=6, recovered=True,
        )
    except HTTPError as error:
        if error.code == 404:
            # A request lost before submission has no Runner journal to reconcile.
            cursor, _, chain = observation_delivery.read_checkpoint(DATABASE, phase_id)
            observation_delivery.persist(DATABASE, run_id, phase_id, cursor, cursor, chain, [],
                                         finished=True, recovered=True)
    except (OSError, ValueError, HTTPTransportError):
        pass  # The committed cursor remains eligible for a later recovery.


def pending_terminal_observations():
    with sqlite3.connect(DATABASE) as db:
        return [(run_id, json.loads(payload)) for run_id, payload in db.execute("""
            SELECT event.run_id,event.payload FROM events AS event
            JOIN jobs ON event.run_id=jobs.run_id
            LEFT JOIN observation_imports AS imported
              ON imported.phase_id=json_extract(event.payload,'$.delivery_id')
            WHERE json_extract(event.payload,'$.stage')='phase_started'
              AND json_extract(event.payload,'$.delivery_id') IS NOT NULL
              AND jobs.status IN ('COMPLETED','CANCELLED_DURING_EXECUTION')
              AND COALESCE(imported.finished,0)=0 ORDER BY event.id
        """)]


async def reconcile_observations():
    while True:
        for run_id, event in await asyncio.to_thread(pending_terminal_observations):
            await asyncio.to_thread(recover_observation, run_id, event)
        await asyncio.to_thread(observation_delivery.retry_acknowledgements, DATABASE)
        await asyncio.sleep(5)


def interrupt_runner(run_id):
    request = Request('http://runner:8000/jobs/interrupt', data=json.dumps({'run_id': run_id}).encode(),
                      headers={'Content-Type': 'application/json'})
    with urlopen(request, timeout=25) as response:
        result = json.load(response)
    if result != {'status': 'interrupted', 'run_id': run_id}:
        raise RuntimeError('Runner did not confirm interruption')


async def stop_run_resources(run_id):
    started = monotonic()
    cancel = ACTIVE_GENERATIONS.get(run_id)
    if cancel:
        cancel.set()
    await asyncio.to_thread(interrupt_runner, run_id)
    deadline = monotonic() + 12
    while run_id in ACTIVE_GENERATIONS or run_id in ACTIVE_RUN_WORK:
        if monotonic() >= deadline:
            raise RuntimeError('Generation cleanup is unconfirmed')
        await asyncio.sleep(0.02)
    # Refresh after the producer finishes: cancellation can race publication of
    # its started/completed event. Never decide cleanup from the earlier snapshot.
    current_events = read(run_id)['events']
    current_session = max((index for index, event in enumerate(current_events)
                           if event['stage'] in {'attempt_started', 'generation_session'}), default=0)
    current_attempt = current_events[current_session:]
    if (current_events[0].get('provider') == 'Ollama' and any(event.get('event', {}).get('type') == 'started' for event in current_attempt)
            and not any(event.get('event', {}).get('type') == 'completed' for event in current_attempt)):
        # A replacement namespace after Provider returned cannot contain its
        # request, even if restart destroyed the original abort log.
        requested = next((event['at'] for event in current_events if event['stage'] == 'cancellation_requested'), current_attempt[0].get('at') if current_attempt else None)
        original = next((event['event'].get('service_instance') for event in current_attempt if event.get('event', {}).get('type') == 'started'), None)
        stopped = next((event.get('at') for event in reversed(current_attempt) if event['stage'] == 'generation_stopped'), None)
        probe = await asyncio.to_thread(OllamaProvider().confirm_idle, cancelled_after=requested,
                                       previous_instance=original, request_stopped_at=stopped)
        save(run_id, {'stage': 'provider_cleanup_probe', **probe})
    if current_events[0].get('provider') == 'Codex':
        reservation = next((event['event']['id'] for event in current_attempt
                            if event.get('event', {}).get('type') == 'generation_reserved'), None)
        if reservation and not any(event.get('event', {}).get('type') == 'completed' for event in current_attempt):
            await asyncio.to_thread(lambda: CodexProvider().interrupt_generation(reservation))
    return monotonic() - started


async def cleanup_cancelled_run(run_id):
    for attempt in range(3):
        pending = await queue_operation(run_queue.pending_cancellations, DATABASE)
        if run_id not in pending:
            return True
        started = monotonic()
        try:
            elapsed = await stop_run_resources(run_id)
            await queue_operation(run_queue.finalize_cancel, DATABASE, run_id, elapsed)
            return True
        except Exception as error:
            await queue_operation(run_queue.record_cancel_event, DATABASE, run_id, {
                'stage': 'cancellation_cleanup_failed', 'reason': 'CLEANUP_UNCONFIRMED',
                'cleanup_seconds': monotonic() - started,
                'provider_code': getattr(error.__cause__, 'code', getattr(error, 'code', 'INFRASTRUCTURE_ERROR')),
            })
            if not isinstance(error, GenerationFailure) or error.code != 'CANCELLATION_UNCONFIRMED' or attempt == 2:
                return False
            await asyncio.sleep(0.5 * 2 ** attempt)
    return False


async def cancel_session_resources(session_id, identifiers):
    try:
        for run_id in identifiers:
            await cleanup_cancelled_run(run_id)
    finally:
        if CANCELLATIONS.get(session_id) is asyncio.current_task():
            CANCELLATIONS.pop(session_id, None)


@app.post('/api/sessions/{session_id}/cancel', status_code=202)
async def cancel_session(session_id: str, x_benchmark_intent: str = Header(default='')):
    if x_benchmark_intent != 'cancel-session':
        raise HTTPException(status_code=403, detail='CANCEL_INTENT_REQUIRED')
    if session_id in CANCELLATIONS:
        return {'status': 'cancellation_requested'}
    try:
        identifiers = await queue_operation(run_queue.request_cancel, DATABASE, session_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail='Unknown session') from error
    if identifiers is None:
        raise HTTPException(status_code=409, detail='SESSION_ALREADY_COMPLETED')
    if session_id in CANCELLATIONS:
        return {'status': 'cancellation_requested'}
    CANCELLATIONS[session_id] = asyncio.create_task(cancel_session_resources(session_id, identifiers))
    return {'status': 'cancellation_requested'}


def provider_unavailability(provider):
    factories = {'Codex': CodexProvider, 'Ollama': OllamaProvider}
    if provider == 'Mock':
        return None
    try:
        factories[provider]().readiness()
    except GenerationFailure as error:
        return error.code
    return None


@app.get("/api/providers/codex")
def codex_status():
    reason = provider_unavailability('Codex')
    return {"ready": reason is None, "model": CODEX_MODEL, **({"reason": reason} if reason else {})}


@app.post("/api/providers/codex/login")
def codex_login(x_benchmark_intent: str = Header(default="")):
    if x_benchmark_intent != "chatgpt-device-login":
        raise HTTPException(status_code=403, detail="LOGIN_INTENT_REQUIRED")
    try:
        data = CodexProvider().begin_login()
    except GenerationFailure as error:
        raise HTTPException(status_code=503, detail=error.code) from error
    return Response(json.dumps(data), media_type="application/json",
                    headers={"Cache-Control": "no-store"})


@app.get('/api/providers/ollama')
def ollama_status():
    details = ollama_provenance()
    reason = provider_unavailability('Ollama')
    return {**details, 'ready': reason is None, **({'reason': reason} if reason else {})}


@app.post('/api/runs/{run_id}/cancel-generation', status_code=202)
async def cancel_generation(run_id: str, x_benchmark_intent: str = Header(default='')):
    if x_benchmark_intent != 'cancel-generation':
        raise HTTPException(status_code=403, detail='CANCEL_INTENT_REQUIRED')
    if run_id not in ACTIVE_GENERATIONS:
        raise HTTPException(status_code=409, detail='NO_ACTIVE_OLLAMA_GENERATION')
    with sqlite3.connect(DATABASE) as db:
        session_id = db.execute('SELECT session_id FROM jobs WHERE run_id=?', (run_id,)).fetchone()[0]
    return await cancel_session(session_id, 'cancel-session')


@app.post('/api/runs/{run_id}/resume-generation', status_code=202)
def resume_generation(run_id: str, x_benchmark_intent: str = Header(default='')):
    if x_benchmark_intent != 'resume-generation':
        raise HTTPException(status_code=403, detail='RESUME_INTENT_REQUIRED')
    if not run_queue.resume(DATABASE, run_id):
        with closing(sqlite3.connect(DATABASE)) as db:
            row = db.execute('SELECT dispatch_uncertain FROM jobs WHERE run_id=?', (run_id,)).fetchone()
        if row and row[0]:
            raise HTTPException(status_code=409, detail='DISPATCH_UNCERTAIN')
        raise HTTPException(status_code=409, detail='NOT_PAUSED')
    return {'status': 'queued_with_remaining_budget'}


@app.post("/api/runs", status_code=202)
def start(settings: RunSettings, x_benchmark_intent: str = Header(default='')):
    if app.state.queue_worker.done():
        raise HTTPException(status_code=503, detail="Queue worker unavailable")
    configuration = settings.model_dump()
    if settings.execution_order is None:
        configuration.pop('execution_order')
    admission = settings.defect in admission_fixtures.FIXTURES
    scientific = settings.execution_order in SCIENTIFIC_ORDERS
    demonstration = settings.defect == 'youtube-dl-1' and scientific
    if demonstration and (x_benchmark_intent != UI_DEMONSTRATION_INTENT
                          or settings.provider == 'Codex' and not ui_codex_enabled()):
        raise HTTPException(status_code=403, detail='UI_DEMONSTRATION_DISABLED')
    manual = scientific and settings.provider == 'Codex'
    if scientific and admission and not manual:
        raise HTTPException(status_code=403, detail='SCIENTIFIC_ARCHIVE_REEXECUTION_ONLY')
    if admission:
        manual_intent = (MANUAL_SCIENTIFIC_CONTROL_INTENT
                         if admission_fixtures.FIXTURES[settings.defect] == 'control'
                         else MANUAL_SCIENTIFIC_INTENT)
        if manual and (os.environ.get('BENCHMARK_MANUAL_SCIENTIFIC') != '1'
                       or x_benchmark_intent != manual_intent):
            raise HTTPException(status_code=403, detail='MANUAL_SCIENTIFIC_INTENT_REQUIRED')
        if not manual and x_benchmark_intent != 'generation-4-admission':
            raise HTTPException(status_code=403, detail='ADMISSION_INTENT_REQUIRED')
        if settings.methods != ['A', 'C'] or settings.requirements != ['Full', 'Short']:
            raise HTTPException(status_code=422, detail='ADMISSION_MATRIX_REQUIRED')
        admission_fixtures.load(settings.defect)
    if reason := provider_unavailability(settings.provider):
        raise HTTPException(status_code=503, detail=reason)
    if settings.provider == 'Codex':
        configuration['provenance'] = codex_provenance(
            settings.generation_profile, admission=admission or demonstration, execution_order=settings.execution_order,
        )
    elif settings.provider == 'Ollama':
        configuration['provenance'] = ollama_provenance(settings.generation_profile)
    elif settings.defect == 'synthetic-typed' or demonstration:
        configuration['provenance'] = accumulated_fixture.PROVENANCE
        if scientific:
            configuration['provenance'] = {**configuration['provenance'], 'classification_version': settings.execution_order}
    else:
        configuration['provenance'] = {}
    session_id, ids = run_queue.enqueue(DATABASE, configuration)
    return {"id": ids[0], "session_id": session_id, "run_ids": ids}


@app.get('/api/ui-demonstration')
def ui_demonstration():
    return {'codex_enabled': ui_codex_enabled(), 'execution_order': SCIENTIFIC_V2, 'method_a_execution_order': SCIENTIFIC_V1,
            'protocol_version': protocol_v2.ACCUMULATED_PROTOCOL, 'prompt_version': protocol_v2.ACCUMULATED_PROMPT,
            'artifact_schema_version': protocol_v2.ACCUMULATED_ARTIFACT}


@app.get("/api/sessions")
def experiment_history():
    return {"sessions": run_queue.history(DATABASE)}


@app.get("/api/pilot")
def pilot_inputs():
    return {
        "buggy": Path("/pilot/buggy-context.txt").read_text(encoding="utf-8"),
        "full": Path("/pilot/full.txt").read_text(encoding="utf-8"),
        "short": Path("/pilot/short.txt").read_text(encoding="utf-8"),
    }


@app.get("/api/sessions/{session_id}")
def session(session_id: str):
    runs = run_queue.read_session(DATABASE, session_id)
    if not runs:
        raise HTTPException(status_code=404, detail="Unknown session")
    return {"id": session_id, "runs": runs, 'summary': run_queue.session_summary(DATABASE, session_id)}


@contextmanager
def report_snapshot(session_id, compact=False, *, prepare_run=None):
    # Freeze primary state and events together, including a terminal event whose
    # queue status update has not yet committed. No generated code is executed.
    with closing(sqlite3.connect(DATABASE)) as db:
        db.execute('BEGIN')
        jobs = db.execute('SELECT run_id,number,settings,status,attempts FROM jobs WHERE session_id=? ORDER BY position', (session_id,)).fetchall()
        if not jobs:
            raise HTTPException(status_code=404, detail='Unknown session')
        cancellation = db.execute('SELECT cancel_requested_at,cancel_reason,cancel_finished_at FROM sessions WHERE session_id=?', (session_id,)).fetchone()
        records = [{'id': run_id, 'number': number, 'settings': json.loads(settings),
                    'status': status, 'attempts': attempts}
                   for run_id, number, settings, status, attempts in jobs]
        captured = time()
        report = build_report(
            ({**row, 'events': ReportEvents(db, row['id']).for_report()} for row in records),
            now=captured, include_events=False, prepare_run=report_run if compact else prepare_run,
        )
        summary = {'planned': len(records), 'started': sum(row['started'] for row in report['runs']),
            'completed': sum(row['status'] == 'COMPLETED' for row in records),
            'cancelled_before_start': sum(row['status'] == 'CANCELLED_BEFORE_START' for row in records),
            'cancelled_during_execution': sum(row['status'] == 'CANCELLED_DURING_EXECUTION' for row in records),
            'cancel_requested_at': cancellation[0], 'cancel_reason': cancellation[1], 'cancel_finished_at': cancellation[2]}
        summary['terminal'] = summary['completed'] + summary['cancelled_before_start'] + summary['cancelled_during_execution']
        summary['intermediate_denominator'] = summary['started'] or None
        summary['cancellation_seconds'] = ((datetime.fromisoformat(cancellation[2]) - datetime.fromisoformat(cancellation[0])).total_seconds() if cancellation[0] and cancellation[2] else None)
        yield {'id': session_id, 'captured_at': captured, 'summary': summary, 'records': records}, report, db


@app.get('/api/sessions/{session_id}/report')
def session_report(session_id: str, compact: bool = False):
    with report_snapshot(session_id, compact) as (primary, report, db):
        report.update(session_id=session_id, summary=primary['summary'], captured_at=primary['captured_at'])
        if compact:
            return report
        return TemporaryResponse(lambda output: write_document(output, report, 'runs', db), 'application/json')


@app.get('/api/sessions/{session_id}/export')
def export_session(session_id: str):
    with report_snapshot(session_id) as (primary, report, db):
        return TemporaryResponse(lambda output: write_session_zip(output, primary, report, db), 'application/zip',
                                 {'Content-Disposition': f'attachment; filename="{session_id}.zip"'})


@app.get('/api/sessions/{session_id}/pdf-evidence')
def pdf_evidence(session_id: str):
    with report_snapshot(session_id, prepare_run=prepare_pdf_run) as (primary, report, _):
        return {**report, 'session_id': session_id, 'captured_at': primary['captured_at']}


@app.get('/api/sessions/{session_id}/experiment-summary')
def session_experiment_summary(session_id: str, download: bool = False, format: Literal['html', 'pdf-data'] = 'html'):
    def prepare(run, events):
        experiment_summary.prepare_run(run, events, session_id)

    with report_snapshot(session_id, prepare_run=prepare) as (_, report, _):
        runs = report['runs']
        if not experiment_summary.supported(runs):
            raise HTTPException(status_code=409, detail='Select a completed generation-4 defect session.')
        defect = runs[0]['defect']
        fixture = None
        if defect in admission_fixtures.FIXTURES:
            try:
                fixture = admission_fixtures.load(defect)
            except (OSError, ValueError, KeyError):
                pass  # Historical sessions remain readable without the matching fixture.
        if format == 'pdf-data':
            return scientific_pdf.build_data(session_id, runs, fixture)
        html = experiment_summary.render(session_id, runs, fixture)
    headers = {'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'",
               'X-Content-Type-Options': 'nosniff'}
    if download:
        headers['Content-Disposition'] = 'attachment; filename="experiment-summary.html"'
    return Response(html, media_type='text/html', headers=headers)


def write_session_zip(archive, primary, report, db):
    session_id = primary['id']
    protocols = sorted({row['protocol_version'] for row in report['runs']})
    protocol = protocols[0] if len(protocols) == 1 else 'mixed'
    files = {}
    json_members = {}
    def add_json(name, value):
        json_members[name] = value
    add_json('session.json', {'id': session_id, 'summary': primary['summary'], 'runs': primary['records']})
    table = io.StringIO(newline='')
    writer = csv.writer(table)
    include_f_all = any('F_all' in row['metrics'] for row in report['runs'])
    writer.writerow(['run_id', 'provider', 'model', 'digest', 'defect', 'method', 'requirements', 'status', 'started', 'D', 'F',
                     *(['F_all'] if include_f_all else []), 'attempts', 'generation_seconds', 'phase_seconds',
                     'elapsed_seconds', 'quota_interruptions', 'quota_wait_seconds'])
    for row in report['runs']:
        writer.writerow([row[key] for key in ['id', 'provider', 'model', 'digest', 'defect', 'method', 'requirements', 'status', 'started']] +
                        [row['metrics']['D'], row['metrics']['F'], *([row['metrics'].get('F_all')] if include_f_all else []),
                         row['attempts'], row['generation_seconds'], row['phase_seconds'], row['elapsed_seconds'],
                         row['quota']['interruptions'], row['quota']['wait_seconds']])
    files['runs.csv'] = table.getvalue().encode()
    if protocol_v2.ACCUMULATED_PROTOCOL in protocols:
        table = io.StringIO(newline='')
        writer = csv.writer(table)
        writer.writerow(['run_id', 'revision', 'phase', 'property_id', 'status', 'duration_seconds', 'diagnostics'])
        for row in report['runs']:
            if row['protocol_version'] != protocol_v2.ACCUMULATED_PROTOCOL:
                continue
            for entry in row['phases']:
                result = entry['result']
                prefix = [row['id'], entry['revision'], entry['phase']]
                writer.writerow(prefix + ['', result['status'], result.get('duration'),
                                          json.dumps(result.get('counters', {}))])
                for key, counts in result.get('properties', {}).items():
                    writer.writerow(prefix + [key, counts['reason'], '', json.dumps(counts)])
        files['diagnostics.csv'] = table.getvalue().encode()
    # Standalone standard-library analysis of saved primary data. It never
    # imports or executes generated test artifacts or contacts a provider.
    for name in ['reporting', 'run_queue', 'method_a', 'protocol_v2', 'argument_wire', 'accumulated_metrics',
                 'execution_diagnostics',
                 'technical_execution', 'scientific_metrics']:
        files[f'analysis/app/{name}.py'] = Path(__file__).with_name(name + '.py').read_bytes()
    for path in Path(__file__).parent.glob('*.py'):
        files['source/app/' + path.name] = path.read_bytes()
    if protocol == protocol_v2.ACCUMULATED_PROTOCOL:
        if Path('/synthetic/measurements.py').exists():
            files['inputs/measurements.py'] = Path('/synthetic/measurements.py').read_bytes()
        for defect in {row['defect'] for row in report['runs']} & admission_fixtures.FIXTURES.keys():
            fixture = admission_fixtures.load(defect)
            add_json(f'inputs/{defect}.json', fixture)
    if protocol != protocol_v2.ACCUMULATED_PROTOCOL or any(row['defect'] == 'youtube-dl-1' for row in report['runs']):
        for path in Path('/pilot').glob('*.txt'):
            files['inputs/' + path.name] = path.read_bytes()
    files['analysis/app/__init__.py'] = b''
    files['recompute.py'] = RECOMPUTE_SCRIPT
    for path in Path('/reproducibility').glob('*'):
        if path.is_file():
            files['environment/' + path.name] = path.read_bytes()
    add_json('versions.json', {'application': '0.1', 'protocol': protocol, 'metrics': METRICS_VERSION,
        'python': platform.python_version(), 'analysis_runtime': 'Python >=3.10, standard library only',
        'source_sha256': {path.name: sha256(path.read_bytes()).hexdigest() for path in Path(__file__).parent.glob('*.py')},
        'provenance': {row['id']: row['settings'].get('provenance', {}) for row in report['runs']}})
    with ZipFile(archive, 'w', compression=ZIP_DEFLATED) as bundle:
        hashes = {'primary.json': write_member(bundle, 'primary.json',
                                               lambda output: write_document(output, primary, 'records', db)),
                  'metrics.json': write_member(bundle, 'metrics.json',
                                               lambda output: write_document(output, report, 'runs', db))}
        hashes.update((name, write_json_member(bundle, name, value)) for name, value in json_members.items())
        for row in report['runs']:
            events = ReportEvents(db, row['id'])
            prefix = 'runs/' + row['id'] + '/'
            name = prefix + 'events.json'
            hashes[name] = write_member(bundle, name, events.write_json)
            for index, content in events.artifacts():
                name = prefix + f'artifacts/{index}.py'
                bundle.writestr(name, content)
                hashes[name] = sha256(content).hexdigest()
        for name, content in files.items():
            bundle.writestr(name, content)
            hashes[name] = sha256(content).hexdigest()
        bundle.writestr('manifest.json', json.dumps({'format_version': 2, 'application_version': '0.1',
            'protocol_version': protocol, 'metrics_version': METRICS_VERSION, 'session_id': session_id,
            'summary': primary['summary'], 'scientific': bool(report['scientific_groups']),
            'intermediate': report['intermediate'], 'analysis': 'python recompute.py',
            **({'observation_delivery_incomplete': True}
               if any(row.get('observation_delivery_incomplete') for row in report['runs']) else {}),
            'files': hashes}))


@app.get("/api/runs/{run_id}")
def read(run_id: str):
    with sqlite3.connect(DATABASE) as db:
        records = db.execute("SELECT id, payload FROM events WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()
        entries = [{'id': row[0], 'event': json.loads(row[1])} for row in records]
        events = [entry['event'] for entry in entries]
    if not events:
        raise HTTPException(status_code=404, detail="Unknown run")
    return {"id": run_id, "events": events, 'entries': entries, 'cursor': entries[-1]['id']}


MONITOR_STAGE = "json_extract(payload, '$.stage')"
MONITOR_TIMELINE = f"{MONITOR_STAGE} <> 'check_result' AND {MONITOR_STAGE} <> 'property_progress'"


def is_terminal(db, run_id):
    return db.execute(f"SELECT 1 FROM events WHERE run_id=? AND {MONITOR_STAGE}='completed' LIMIT 1",
                      (run_id,)).fetchone() is not None


@app.get('/api/runs/{run_id}/monitor')
def monitor(run_id: str, compact: bool = False, diagnostics_only: bool = False):
    with sqlite3.connect(DATABASE) as db:
        db.execute('BEGIN')
        first = db.execute('SELECT id,payload FROM events WHERE run_id=? ORDER BY id LIMIT 1', (run_id,)).fetchone()
        if first is None:
            raise HTTPException(status_code=404, detail='Unknown run')
        last = db.execute('SELECT id FROM events WHERE run_id=? ORDER BY id DESC LIMIT 1', (run_id,)).fetchone()
        diagnostics = (diagnostic_snapshot(ReportEvents(db, run_id).for_report())
                       if compact or diagnostics_only else None)
        if diagnostics_only:
            return {'cursor': last[0], 'diagnostics': diagnostics}
        terminal = is_terminal(db, run_id)
        if compact and not terminal:
            job = db.execute('SELECT status FROM jobs WHERE run_id=?', (run_id,)).fetchone()
            terminal = bool(job and job[0] in {'COMPLETED', 'CANCELLED_DURING_EXECUTION', 'CANCELLED_BEFORE_START'})
        timeline = db.execute(f'''SELECT id,payload FROM events WHERE run_id=? AND {MONITOR_TIMELINE}
                                  ORDER BY id DESC LIMIT 50''', (run_id,)).fetchall()
        properties = db.execute(f'''SELECT id,payload FROM events WHERE id IN (
            SELECT max(id) FROM events WHERE run_id=?
            AND {MONITOR_STAGE} IN ('property_started','property_progress','property_finished')
            GROUP BY json_extract(payload,'$.revision'), json_extract(payload,'$.phase'),
                     json_extract(payload,'$.property.id')
        ) ORDER BY id''', (run_id,)).fetchall()
        markers = db.execute(f"""SELECT id,payload FROM events WHERE id IN (
            SELECT max(id) FROM events WHERE run_id=? AND {MONITOR_STAGE} IN
            ('generation','attempt_started','artifact_saved','generation_stopped','phase_started','phase_result','scientific_profile',
             'transfer_incompatible','technical_reexecution','outcome_checkpoint','provider_paused','gateway_recovery')
            GROUP BY {MONITOR_STAGE}, json_extract(payload,'$.revision')
        )""", (run_id,)).fetchall() if compact else []
    entries = dict([first, *timeline, *properties, *markers])
    return {'entries': [{'id': key, 'event': monitor_event(json.loads(value)) if compact else json.loads(value)}
                        for key, value in sorted(entries.items())],
            'cursor': last[0], 'terminal': terminal, **({'diagnostics': diagnostics} if compact else {})}


@app.get('/api/runs/{run_id}/evidence/{index}')
def event_evidence(run_id: str, index: int):
    if not 0 <= index <= 9223372036854775807:
        raise HTTPException(status_code=404, detail='Unknown evidence')
    with sqlite3.connect(DATABASE) as db:
        row = db.execute('SELECT payload FROM events WHERE run_id=? ORDER BY id LIMIT 1 OFFSET ?',
                         (run_id, index)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail='Unknown evidence')
    return json.loads(row[0])


@app.get('/api/runs/{run_id}/events')
def event_page(run_id: str, before: int | None = Query(default=None, gt=0, le=9223372036854775807),
               preview: bool = False, kind: Literal['all', 'findings', 'execution', 'generation'] = 'all'):
    with sqlite3.connect(DATABASE) as db:
        upper_bound = ' AND id < ?' if before is not None else ''
        parameters = (run_id, before) if before is not None else (run_id,)
        stages = JOURNAL_STAGES.get(kind)
        if stages:
            upper_bound += f" AND {MONITOR_STAGE} IN ({','.join('?' for _ in stages)})"
            parameters += stages
        fields = (f"id,{MONITOR_STAGE},json_extract(payload,'$.revision'),json_extract(payload,'$.phase'),"
                  "coalesce(json_extract(payload,'$.result.status'),json_extract(payload,'$.reproduction'),"
                  "json_extract(payload,'$.reason'))") if preview else 'id,payload'
        rows = db.execute(f'''SELECT {fields} FROM events WHERE run_id=?{upper_bound}
                              ORDER BY id DESC LIMIT 101''', parameters).fetchall()
    if preview:
        entries = [dict(id=id, stage=stage, revision=revision, phase=phase, status=status)
                   for id, stage, revision, phase, status in rows[:100]]
        return {'entries': entries, 'before': rows[99][0] if len(rows) > 100 else None}
    return {'entries': [{'id': row[0], 'event': json.loads(row[1])} for row in rows[:100]],
            'before': rows[99][0] if len(rows) > 100 else None}


@app.get('/api/runs/{run_id}/events/{event_id}')
def event_detail(run_id: str, event_id: int, preview: bool = False):
    if not 0 < event_id <= 9223372036854775807:
        raise HTTPException(status_code=404, detail='Unknown event')
    with sqlite3.connect(DATABASE) as db:
        fields = 'substr(payload,1,131072), length(payload)>131072' if preview else 'payload'
        row = db.execute(f'SELECT {fields} FROM events WHERE run_id=? AND id=?',
                         (run_id, event_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail='Unknown event')
    if preview:
        return {'text': row[0], 'truncated': bool(row[1])}
    return Response(row[0], media_type='application/json')


@app.get('/api/runs/{run_id}/stream')
async def stream(run_id: str, after: int = Query(default=0, ge=0), last_event_id: str = Header(default=''),
                 monitor_only: bool = False, compact: bool = False):
    def exists():
        with sqlite3.connect(DATABASE) as db:
            return db.execute('SELECT 1 FROM events WHERE run_id=? LIMIT 1', (run_id,)).fetchone() is not None

    if not await asyncio.to_thread(exists):
        raise HTTPException(status_code=404, detail='Unknown run')
    if last_event_id:
        try:
            position = int(last_event_id)
            if position < 0 or position > 9223372036854775807:
                raise ValueError()
            after = max(after, position)
        except ValueError as error:
            raise HTTPException(status_code=400, detail='INVALID_EVENT_CURSOR') from error
    if after > 9223372036854775807:
        raise HTTPException(status_code=400, detail='INVALID_EVENT_CURSOR')

    def batch(cursor):
        with sqlite3.connect(DATABASE) as db:
            db.execute('BEGIN')
            condition = f" AND {MONITOR_STAGE} <> 'check_result'" if monitor_only else ''
            rows = db.execute(f'''SELECT id,payload FROM events WHERE run_id=? AND id>?{condition}
                                  ORDER BY id LIMIT 500''', (run_id, cursor)).fetchall()
            terminal = is_terminal(db, run_id)
        return [{'id': row[0], 'event': monitor_event(json.loads(row[1])) if compact else json.loads(row[1])}
                for row in rows], terminal

    async def events():
        cursor = after
        heartbeat = monotonic()
        while True:
            entries, terminal = await asyncio.to_thread(batch, cursor)
            for entry in entries:
                yield f"id: {entry['id']}\ndata: {json.dumps(entry)}\n\n"
                cursor = entry['id']
            if terminal and len(entries) < 500:
                return
            if monotonic() - heartbeat >= 10:
                yield ': keep-alive\n\n'
                heartbeat = monotonic()
            if len(entries) < 500:
                await asyncio.sleep(0.1)
    return StreamingResponse(events(), media_type='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@app.get("/api/runs/{run_id}/export")
def export(run_id: str):
    report = read(run_id)
    events = report["events"]
    terminal = next((event for event in reversed(events) if event["stage"] == "completed"), {})
    if "metrics" not in terminal:
        raise HTTPException(status_code=409, detail="Pilot report is unavailable")
    archive = io.BytesIO()
    metrics = terminal["metrics"]
    provider = events[0].get("provider", "Mock")
    settings = events[0].get('settings', {})
    f_all = 'F_all' in metrics
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
        bundle.writestr("manifest.json", json.dumps({
            "format_version": 1, "application_version": "0.1",
            "protocol_version": events[0].get('settings', {}).get('provenance', {}).get('protocol_version', '0.1'),
            "run_id": run_id, "provider": provider,
            "scientific": provider != "Mock" and settings.get('generation_profile') not in {'technical', 'pilot'},
            "provenance": events[0].get('settings', {}).get('provenance', {}),
        }))
        bundle.writestr("events.json", json.dumps(events))
        bundle.writestr("metrics.json", json.dumps(metrics))
        diagnostics = diagnostic_snapshot(events)
        if diagnostics is not None:
            bundle.writestr('execution-diagnostics.json', json.dumps(diagnostics))
        checks = next((event["code"] for event in events if "code" in event), None)
        if checks is not None:
            bundle.writestr("checks.py", checks)
        table = io.StringIO(newline="")
        writer = csv.writer(table)
        writer.writerow(["run_id", "provider", "D", "F", *(["F_all"] if f_all else [])])
        writer.writerow([run_id, provider, metrics["D"], metrics["F"], *([metrics["F_all"]] if f_all else [])])
        bundle.writestr("runs.csv", table.getvalue())
    return Response(archive.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{run_id}.zip"'})


DATABASE.parent.mkdir(parents=True, exist_ok=True)
with sqlite3.connect(DATABASE) as db:
    db.execute("""CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, payload TEXT NOT NULL
    )""")

with sqlite3.connect(DATABASE) as db:
    db.execute("CREATE INDEX IF NOT EXISTS events_run_id ON events (run_id, id)")
    db.execute(f"CREATE INDEX IF NOT EXISTS events_monitor ON events(run_id,id) WHERE {MONITOR_STAGE} <> 'check_result'")
    db.execute(f"CREATE INDEX IF NOT EXISTS events_terminal ON events(run_id) WHERE {MONITOR_STAGE}='completed'")
    db.execute(f"""CREATE INDEX IF NOT EXISTS observation_phase_events ON events(run_id)
                   WHERE {MONITOR_STAGE}='phase_started' AND json_extract(payload,'$.delivery_id') IS NOT NULL""")
    db.execute(f"""CREATE INDEX IF NOT EXISTS events_properties ON events(run_id,id)
                   WHERE {MONITOR_STAGE} IN ('property_started','property_progress','property_finished')""")

run_queue.initialize(DATABASE)
observation_delivery.initialize(DATABASE)

app.mount("/", StaticFiles(directory="/ui", html=True), name="ui")
