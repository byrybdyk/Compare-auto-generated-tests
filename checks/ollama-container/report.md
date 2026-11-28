# Container Ollama acceptance (#20)

Local Windows11/Docker Desktop WSL2/RTX2060 acceptance, 2026-11-28. Baseline
e85acaa, implementation88c757f and restart fix1f3f24b. User-approved migration;
protocol unchanged.

## Deployment and persistence

Official Ollama0.40.18 Linux/amd64 image is pinned to
`sha256:4e0d5daa6c5cd91e27011977031466844c5ea4ba2393b35e78068835edec040b`.
Actual container nvidia-smi sees RTX2060,6144MiB,driver610.88. Server log confirms
CUDA/GPU-PV and all37/37 layers offloaded. Runtime retains GPU memory/context.
Service is UID65534, cap_drop ALL, no-new-privileges, read-only root, bounded
tmpfs/memory/PIDs, no Docker socket/app-data mount, no published API ports.
Worker uses http://ollama:11434 on its private Compose bridge. Runner source,
network-none evaluation containers and security limits are unchanged.

Both existing model tags were visible immediately from E:/Ollama/models, without
a model download. Selected3b remains Q4_K_M/digest
`f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`.
seed42/temp0/ctx4096/predict1024 are unchanged. NOPRUNE protects retained files.
The local wrapper-manifest file has a different SHA from its referenced upstream
manifest blob: lifecycle verifies the upstream f72... blob and unchanged local
wrapper bytes, as well as the API digest. No substitute digest was selected.

`lifecycle.json`: stop completed in0.386s; start/recreation retained model digest,
E: files and GPU. New container ID, no host PortBindings, read-only/nonprivileged
settings retained. Models and CUDA cache survive recreation. During an actual
service stop, the UI reported unavailability and independent Mock completed
(`unavailable.json`). Healthcheck/diagnostics and startup script passed locally.

## Frozen synthetic comparison and initial limitation

[Comparison](comparison.md) verifies every A/C prompt SHA and option against
Windows #17. `initial/` and `cached/` each retain one cold+3 warm independent
requests per method and3 active streaming cancellations. Generated benchmark
Python was parsed/compiled only, never executed.

First empty CUDA/JIT-cache A request hit120s with incomplete output. It remains
in initial/results.jsonl. Temporary cache could not be recovered through Docker
cp before recreation; no model or experiment data was deleted. A separate
explicit synthetic setup populated persistent E:/Ollama/cuda-cache in129.277s.
This is infrastructure preparation, not a scientific run or T increase. Every
subsequent measured request still counts its own complete G against120s.

With prepared cache, all8 ordinary requests passed JSON/schema/Python syntax
and the frozen90s engineering threshold. Cold A56.495s, C32.038s; warm
1.229–10.118s. Cold A left63.5s of T for each execution budget. Warm generation
rates: A81.3–89.4tok/s, C72.2–82.1tok/s; prompt processing about2225–2691tok/s.
Windows warm output was A85.2–102.4,C81.2–98.2tok/s; Docker cold loads are slower.
This migration is for deployment reproducibility, not a speed improvement claim.
Cold here means unloaded model with prepared CUDA cache, not cleared OS cache.

Cached-phase sampled total host VRAM peak4690/6144MiB, GPU utilization92%,
container memory peak1.34GiB with8GiB cap, CPU peak738.64% of one core (about46.2%
of16 logical processors). Minimum free host RAM2510416KiB. Raw resource samples
are retained. Docker RAM accounting differs from Windows process working sets;
background RAM/GPU loads differed. No causal performance or long-term/OOM-limit
claim follows from these bounded measurements.

## Streaming, budget, cancellation and UI

Three warm active cancellations after16 NDJSON fragments recovered the slot in
0.149–0.173s. `cancellation.json` verifies3 independent cold cancellations:
actual runner PID first observed, request cancelled, official pinned-model load
abort correlated after cancellation, no runner process and >=0.75s quiescence.
Complete confirmation took1.389–1.492s. A production request with1s technical
budget raised BUDGET_EXHAUSTED at1.003s; cleanup proof followed in0.716s.

An early cold-observation test refused malformed status JSON caused by awk
precedence. This was an engineering harness failure, not accepted stop proof;
fixed before the verified cold/UI cases. Enumeration failures now explicitly
invalidate evidence; tests cover refusal. Missing/stale/late evidence remains
CLEANUP_UNCONFIRMED and blocks the queue, including a possible driver hang.

`ui-session.json`/`.zip`: actual A/C x Full/Short through unchanged UI. A/Full
INVALID_RESULT =>D0/FUNKNOWN, A/Short FAIL/FAIL=>D0/F1, C variants
INCOMPATIBLE/UNKNOWN. Both methods reached the isolated pair in applicable
statically validated cases. No real C Replay was applicable. All failures and
prior Windows INCOMPATIBLE/UNKNOWN remain retained; no repair/retry or selection
using target-defect success was performed. New provenance records image/route,
observed Linux/GPU/driver, observer hash and actual runtime alongside existing
prompt/schema/configuration hashes.

## Regression and removal of native dependency

TDD: Compose contract and internal Provider/cleanup semantics failed before
implementation and passed after.60unit tests plus all18 local API/Runner/gateway/
browser regression steps passed (`regression/summary.json`), including9 gateway
tests,7 API tests,7 Runner tests, active-container stop/unrelated-run isolation,
Mock, simulated Codex, quota/error/budget, cancellation, SSE and reports/ZIP.
Actual configured credential exclusion and offline recomputation passed in the
retained reporting ZIP evidence. No generated benchmark code ran on the host.
Standards/spec review findings on provenance, observation failure and setup
watcher cleanup were fixed.

Additional restart edge: the supervisor records an instance nonce/start time,
and generation records that nonce as metadata, never in model input. Cleanup
can also accept a different instance started after the original Provider fully
returned, with the same fresh valid empty-process/quiescence/deadline checks.
Same-instance and too-early replacement are rejected. Events are refreshed after
the producer ends so a late started event cannot bypass verification.
`restart-during-cancel*.json` retains two controlled tests: an active backend was
SIGSTOP-paused, client cancelled/stopped, then the service stopped/restarted.
Cleanup finished without reloading the model, another generation or Runner
execution. The final case took6.524s including service replacement and3 bounded
cleanup attempts; each probe retains its5s cap. Final61unit tests, production
cold/deadline rechecks and all Mock cancellation boundaries passed after this fix.

Additional restart edge: the supervisor records an instance nonce/start time,
and generation records that nonce as metadata, never in model input. Cleanup
can also accept a different instance started after the original Provider fully
returned, with the same fresh valid empty-process/quiescence/deadline checks.
Same-instance and too-early replacement are rejected. Events are refreshed after
the producer ends so a late started event cannot bypass verification.
`restart-during-cancel*.json` retains two controlled tests: an active backend was
SIGSTOP-paused, client cancelled/stopped, then the service stopped/restarted.
Cleanup finished without reloading the model, another generation or Runner
execution. The final case took6.524s including service replacement and3 bounded
cleanup attempts; each probe retains its5s cap. Final61unit tests, production
cold/deadline rechecks and all Mock cancellation boundaries passed after this fix.

Only after the above checks, owned Windows serve PID36548 and its observer were
stopped. Installation/binaries, E: models and historical results remain. No
Windows listener remains on11434; `final-state.json` confirms internal Ollama
and saved Codex ready. With native Windows already stopped, cold/warm UI cancel
and Web SIGKILL recovery passed (`ui-*-cancel.json`, `ui-crash-recovery.json`).
Protected authorization/keys were preserved. Main app and current recovery
checks no longer depend on a separately launched Windows Ollama.

The final launcher also passed with both -EnableCodex and -InitializeCudaCache
after native shutdown; setup-verified.json records27.695s with the absolute
setup guard. Final evidence credential scan checked57 files and80 decompressed
ZIP members against the actual configured token, without printing it.

Second-computer portability and physical Windows reboot remain unverified in
#16. Fresh official login #9 was not attempted. No release, main merge or model/
prompt/protocol change. Official setup sources:
[Ollama Docker](https://docs.ollama.com/docker),
[Docker Desktop GPU-PV](https://docs.docker.com/desktop/features/gpu/).
