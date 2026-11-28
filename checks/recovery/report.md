# #11 crash recovery acceptance

Startup preserves QUEUED, WAITING_FOR_QUOTA and PAUSED jobs and their
attempt counters/settings. A RUNNING job receives no new timer and is not
regenerated. Already persisted completion is finalized without repeating
work. Otherwise, recovery first confirms cleanup of generation/execution,
then records INFRASTRUCTURE_INTERRUPTED with known outcomes retained and
unknown outcomes explicit. There is no reliable resumable execution
checkpoint in v0.1, so in-flight evaluation is closed rather than replayed.

Phase results and outcome checkpoints are saved durably before subsequent
work. Method A uses the same extracted metric function in normal execution
and recovery. Recovery covers unstable Buggy repeats, known zero outcomes,
TIMEOUT search candidates, confirmed Replay and Fixed failures when the
remaining recheck budget is exhausted. Existing metric definitions were
not changed. Recovery/cleanup time is recorded separately from G/T.

Runner interruption is restricted to exact validated run IDs and benchmark
ownership labels. It blocks late starts, waits for active work to stop and
removes only matching containers. Docker control subprocesses have bounded
timeouts and are killed/reaped on timeout. Existing network-none, read-only,
unprivileged UID, resource/capability/pid/tmpfs restrictions are unchanged;
web still has no Docker socket.

Codex records its issued generation ID before consuming events. Completed
generation is not interrupted again. Otherwise, the client waits for
authenticated finished=true, not just cancellation acceptance or a terminal
event. After a gateway restart, only exact configured wrapper command,
UID and isolated process-group leaders can be reconciled; start ticks are
rechecked before signalling and group disappearance is confirmed. A
different current job is never stopped by unknown-ID reconciliation.
The fork/exec gap blocks a positive idle answer. Uncertain creation/current
job ownership fails closed; wait for the official deadline or reload only
the protected gateway, then restart web. Gateway reload preserves auth,
certificate and token. Fresh login and second-machine portability are not
inferred from these operations.

## Measured validation

`check.ps1` actually SIGKILLs/restarts web on controlled Mock boundaries:
quota wait, persisted artifact, persisted terminal result, and active
evaluation; the active case also restarts Runner. Saved tests are not
regenerated, completed outcomes are not repeated, and no evaluation
containers remain. Artifact/terminal boundary records are injected
deterministically into SQLite to test the exact commit gaps; active and
quota cases use real API/Runner execution. Results: results.json.

44 application unit tests, seven protected gateway contract tests, seven
Runner integration tests, seven API tests, active/scoped/pre-start Runner
control tests, Edge Mock A/C/Replay/Exploration and quota/residual-budget UI
passed. Gateway tests verify that orphan cleanup leaves an unrelated
process alive. The deployed protected WSL idle reconciliation and readiness
were checked without model generation or intentional quota consumption.
Standards/spec reviews fixed metric edges and process-cleanup confirmation.

Commands:

```powershell
./checks/codex/start-wsl-admission.ps1 -EnableCodex -RestartGateway
./checks/recovery/check.ps1
Get-Content tests/integration_runner_control.py -Raw | docker compose exec -T -e CHECK_ACTIVE_RUNNER=1 runner python -
```

The tests restart services; run them with no other experiments in progress.
Next: #12 full-session cancellation and #13 resumable SSE.
