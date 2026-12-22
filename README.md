# v0.1

## Generation-4 development branch

The active research methods are A (LLM Only) and C (LLM + Hypothesis).
The preliminary A/C study design and hypotheses are documented in the [research protocol](docs/experiment-decisions.md).

The eight-request Codex technical series failed the evidence-integrity gate. Both ZIPs and their checksums are available for offline analysis. [Admission results and evidence](docs/generation-4-live-admission.md) · [Handoff](HANDOFF.md)

The `generation-4` branch supports technical Mock runs against a synthetic pair. Replay and Recheck use a fresh container per check. The stable generation-3 candidate for #31 remains on `integration/v0.1`. [Specification](docs/generation-4.md) · [Local checks](docs/generation-4-checks.md) · [Repeat measurements](docs/generation-4-followup.md) · [Prompts and schemas](docs/generation-4-provider.md) · [Admission plan](docs/generation-4-admission.md)

Codex and the typed A/C argument contract are documented in [ADR0010](docs/adr/0010-typed-arguments.md). Official ChatGPT UI login and technical quality admission are separate. Ollama configuration and generation-2 history remain available.


## v0.1 provider status

Mock is available for development and automated checks. Containerized Ollama and pinned qwen2.5-coder:3b Q4_K_M remain available. The [later configuration pilot](checks/ollama-config/report.md) admitted zero of five Ollama configurations. Codex CLI 0.172.0 with `gpt-6.2-sol` passed generation-3 technical and held-out control admission. [Results](docs/codex-typed-admission.md) · [Restart after a pause](HANDOFF.md) · [Reproducible evidence](checks/evidence/README.md)

## Codex in Ubuntu WSL2

[Clean installation and New Experiment settings (Russian)](docs/codex-ui-quickstart.md)

On a provisioned Windows machine with Docker Desktop, Ubuntu WSL2, Bubblewrap and the pinned Codex runtime, start the protected gateway and Compose overlay from the repository root.

```powershell
./checks/codex/start-wsl-admission.ps1 -Distribution Ubuntu -EnableCodex -PrepareLogin
```

In the UI at http://127.0.0.1:8000 choose **Codex** and **Check Codex connection**. If authorization is required, use **Sign in to ChatGPT** and confirm the device code on the official site, then check the connection again. The owner performs login. Compose attaches the secret only to the Worker. Base Compose starts without that overlay. [WSL2 prerequisites and diagnostics](checks/codex/README.md)

## Local Ollama

On restart, saved quota waits continue. In-flight execution is not rerun
with a new timer; it is marked as an infrastructure interruption after
owned-resource cleanup, retaining known outcomes. See [recovery acceptance](checks/recovery/report.md).

For controlled error/quota checks select Mock and its scenario in the UI.
Quota recovers automatically with increasing probe intervals; other provider
errors offer an explicit retry using the remaining budget. These fixture
results are excluded from scientific statistics. See [quota acceptance](checks/quota/report.md).

Ollama now starts as an official pinned GPU service in Docker Compose.
Windows Ollama is not required. The launcher creates `.local/ollama/models` and `.local/ollama/cuda-cache` in the checkout by default. Set `BENCHMARK_OLLAMA_MODELS_DIR` and `BENCHMARK_OLLAMA_CUDA_CACHE_DIR` in a local `.env` or PowerShell to reuse existing data or choose another disk.
No Ollama API port is published; Worker calls `http://ollama:11434` internally.
Follow [container setup and measured limitations](checks/ollama-container/README.md).

```powershell
./checks/ollama-container/start.ps1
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

#30 passed on `ef072f672bd44ebd7f55bce024f77e1e0ce38e4b` (15/15 Mock steps, 90/90 unit tests). For local checks without model generation, use the standard unit suite, the Mock and simulated Codex browser checks, and the archived evidence. The [#30 report](checks/acceptance/final-local-30.md) records the exact candidate and commands. The [#31 procedure](docs/second-machine-acceptance.md) covers the second physical computer and reboot before [#16](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/16). The `-Recovery` acceptance mode exercises live Ollama and belongs to separately approved acceptance. For Mock-only crash recovery, run `checks/recovery/check.ps1` and `checks/cancellation/restart-check.ps1` directly.

Run the original BugsInPy regression and public interface checks with Docker
Desktop and Windows PowerShell from the repository root.

```powershell
./pilots/youtube-dl-1/check.ps1
```

See the [pilot record](pilots/youtube-dl-1/README.md) for the observed results.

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

These commands run the MVP checks and save evidence.

[Actual local results and limitations](checks/acceptance/report.md) include a
default generation failure and all 12 scheduled repeats; successful detection
is not assumed. #16 remains open for [second-computer acceptance](docs/second-machine-acceptance.md).
The Codex integration and its login checks are outside the MVP.

Container migration #20: [actual results](checks/ollama-container/report.md),
[Windows comparison](checks/ollama-container/comparison.md), [ADR0006](docs/adr/0006-containerized-ollama.md).
