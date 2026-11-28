# v0.1


## v0.1 provider status

Mock is available for development and automated checks. Ollama is the recommended local provider with pinned qwen2.5-coder:3b Q4_K_M after the [technical pilot](checks/ollama/report.md) and [UI acceptance](checks/ollama/ui-report.md). Runtime quality limitations and all actual outcomes are retained in those records. Codex remains available through its isolated Ubuntu WSL2 service. Fresh interactive authorization from the UI is pending in [#9](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/9). See [HANDOFF](HANDOFF.md) and [Test Runner boundary](docs/adr/0004-isolated-test-runner.md).

## Local Ollama

On restart, saved quota waits continue. In-flight execution is not rerun
with a new timer; it is marked as an infrastructure interruption after
owned-resource cleanup, retaining known outcomes. See [recovery acceptance](checks/recovery/report.md).
When upgrading the protected Codex gateway use
`checks/codex/start-wsl-admission.ps1 -EnableCodex -RestartGateway`; existing
authorization and keys are retained.

For controlled error/quota checks select Mock and its scenario in the UI.
Quota recovers automatically with increasing probe intervals; other provider
errors offer an explicit retry using the remaining budget. These fixture
results are excluded from scientific statistics. See [quota acceptance](checks/quota/report.md).

Ollama now starts as an official pinned GPU service in Docker Compose.
Windows Ollama is not required. Models stay in `E:\Ollama\models` through
`OLLAMA_MODELS=/models` in the service; CUDA cache stays in `E:\Ollama\cuda-cache`.
No Ollama API port is published; Worker calls `http://ollama:11434` internally.
Follow [container setup and measured limitations](checks/ollama-container/README.md).

```powershell
./checks/ollama-container/start.ps1
# To preserve configured optional Codex, add -EnableCodex.
# First CUDA initialization on a clean cache: add -InitializeCudaCache.
node ui/ollama-container-test.mjs
```

On an already provisioned machine, `docker compose up -d --build` starts the
app and Ollama together. Initial empty CUDA cache can exceed the 120s experimental
budget: explicit one-time synthetic setup is documented separately, without
changing T or hiding G. Existing binaries/Windows results are retained; owned
Windows Ollama is stopped. Stop/start uses `docker compose stop/start ollama`.
Mock works when Ollama is unavailable. Second-machine #16 remains unchecked.

## Technical checks

Run the original BugsInPy regression and public interface checks with Docker
Desktop and Windows PowerShell from the repository root.

```powershell
./pilots/youtube-dl-1/check.ps1
```

Build and run the offline Codex App Server handshake using the isolated image.

```powershell
docker build -t compare-v01-admission checks/codex
docker run --rm --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=32m --cap-drop ALL --security-opt no-new-privileges --pids-limit 128 --memory 512m compare-v01-admission
```

The [pilot record](pilots/youtube-dl-1/README.md) and
[Codex check](checks/codex/README.md) contain the observed results.

## Method A with Mock

On Docker Desktop in Linux-container mode, prefetch the pinned runner
image, start the application, and open http://127.0.0.1:8000.

```powershell
docker pull python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258
docker compose up --build
```

**Run experiment** starts one Mock run on the controlled Buggy fixture.
The page displays the stage, remaining budget, generated checks, output
and recorded result. The run URL can be reopened. The SQLite volume
stores its events. Docker daemon access belongs exclusively to the
unpublished Test Runner service.

With the stack running, run the integration and browser checks.

```powershell
Get-Content tests/integration_api.py -Raw | docker compose exec -T web python -
Get-Content tests/integration_runner.py -Raw | docker compose exec -T runner python -
npm.cmd ci --prefix ui
node ui/browser-test.mjs
```

The browser check uses installed Microsoft Edge by default. Set
`BENCHMARK_BROWSER` to another installed Playwright browser channel.

## Method A on the BugsInPy pilot

Build the two evaluation images before starting Compose. They contain only
the corresponding original library code and Python runtime.

```powershell
foreach ($revision in 'buggy', 'fixed') {
    docker build --target "evaluation-$revision" -t "compare-v01-evaluation:$revision" pilots/youtube-dl-1
    if ($LASTEXITCODE) { throw "Build failed for $revision" }
}
docker compose up --build
```

**Run BugsInPy pilot** executes the generated check in independent Buggy and
Fixed containers. It shows the outcomes and D/F on the run page. The Mock ZIP
contains the initial configuration, input context, generated check, stage
events, outcomes, metrics, and versioned manifest. Mock outcomes are marked
as demonstration data.

Each pilot Mock artifact declares one check ID, its JSON arguments, and an
explicit empty precondition list because the selected target needs no setup.
The evaluator invokes the same oracle with the same arguments in both
revisions. The controller records a failed check before scheduling its
repeat or starting Fixed. An incompatible execution is reported separately
from an oracle rejection.

## Sequential run plan

Choose the per-stage budget, repeat count and Full, Short or Both before
starting. Defaults are 120 seconds and one repeat. The preview gives the
number of jobs and the upper bound for measured time. A single worker
takes jobs in saved order. Each job opens a new Mock process and uses its
own run ID, events and evaluation containers. Run buttons in the queue
open the selected result and ZIP.

## Method C search and Replay

Select C or A and C for the BugsInPy pilot. C runs Hypothesis 6.79.4 in
the Buggy container with the example database disabled. The check ID,
serializable arguments and artifact checksum accompany the first failure.
The controller saves it before attempting reproduction or Fixed Replay.
Replay uses the same artifact and input in a fresh Fixed container.
Without Exploration, a successful Replay leaves F as UNKNOWN.

## Fixed Exploration

Method C runs Exploration with the original Hypothesis strategy in the
remaining Fixed budget after Replay. If Replay has no inputs, Exploration
receives the full Fixed budget. The run page shows Replay and Exploration
separately. F is zero only after complete Fixed evaluation with a
substantive check; confirmed Fixed-only failures count toward F.

## Experiment navigation and history

The sidebar opens Experiments, New Experiment, Live Monitor and Reports.
Experiment history can reopen a running session or a completed report.
Copy settings restores a session's budget, repeats, methods and requirements.
The pilot preview shows the exact Buggy code and both requirement variants.
The theme preference stays in the current browser.

## Local Codex admission

Issue #2 locally admits the Ubuntu WSL2 Generation Service configuration
with Codex App Server 0.172.0 and gpt-6.2-sol. See the
[WSL installation, official login and verification guide](checks/codex/README.md).
After setup and login, run
`./checks/codex/start-wsl-admission.ps1` from PowerShell to start the
admission gateway and Docker Compose and check the connection from Worker.

The gateway remains an admission harness at this point. Issue #9 is
responsible for routing real A and C runs from the application. Docker
continues to host the other services and the isolated Buggy/Fixed runner.
The separate installation and smoke test on the second developer's machine
is an unchecked release criterion in Issue #16.

## Run with Codex

After staging the pinned WSL binaries, run
`./checks/codex/start-wsl-admission.ps1 -EnableCodex` in PowerShell.
This opts the Docker Worker into the authenticated WSL gateway. The Mock
setup still works through the base Compose file. Only the web/Worker
service receives the gateway client secret. Codex account credentials
stay in the private WSL state.

In New Experiment select Codex and choose **Check Codex connection**.
On a clean WSL login, choose **Sign in to ChatGPT** and complete the
official device flow, then check the connection again. The model is
always GPT-6.2 Sol. A fresh WSL home is expected to report AUTH_REQUIRED
while the gateway itself is reachable. Mock uses its own provider path.

To repeat the opt-in live A/C acceptance after login:

```powershell
Get-Content tests/integration_codex.py -Raw | docker compose exec -T web python -B -
```
## Session cancellation

Cancel session persists intent and stops active generation/execution and queued
runs. Partial reports/ZIP remain available. Cold-load cancellation uses process
and official abort-log evidence inside the Ollama container, shared read-only
with Worker. Missing or ambiguous proof keeps the queue blocked; inspect the
service logs and restore its observer before retrying cleanup.
See [acceptance and limitations](checks/cancellation/report.md).

## Session reports

The session comparison shows descriptive D/F bounds, defined estimates,
independent coverage and UNKNOWN. Mock results are labelled technical;
cancelled sessions are intermediate. Download session ZIP for primary data,
CSV, versions, artifacts and standalone analysis. Extract it and run
`python recompute.py` (Python 3.10+, standard library) to recompute saved
metrics without running generated tests or contacting a provider.
See [report acceptance](checks/reporting/report.md).

## Local acceptance and remaining gates

```powershell
./checks/acceptance/local.ps1
node ui/acceptance-ollama.mjs
./checks/acceptance/local.ps1 -Recovery
```

These commands run real local checks and save evidence. To require an actual
Codex credential exclusion check, first restore its optional protected connection
with `checks/codex/start-wsl-admission.ps1 -EnableCodex`, then run
`./checks/acceptance/local.ps1 -ProtectedExport`.

[Actual local results and limitations](checks/acceptance/report.md) include a
default generation failure and all 12 scheduled repeats; successful detection
is not assumed. #16 remains open for [second-computer acceptance](docs/second-machine-acceptance.md).
Fresh Codex UI login (#9) is separate. No main merge or release has occurred.

Container migration #20: [actual results](checks/ollama-container/report.md),
[Windows comparison](checks/ollama-container/comparison.md), [ADR0006](docs/adr/0006-containerized-ollama.md).
