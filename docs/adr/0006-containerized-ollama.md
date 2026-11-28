# Ollama in Docker Compose with GPU and E: persistence

Status: user-approved, locally checked in #20. Supersedes the Windows route in
ADR0005; model choice and scientific protocol are unchanged. Portability on a
second computer remains unverified.

Use official Ollama0.40.18 Linux/amd64, pinned to
`sha256:4e0d5daa6c5cd91e27011977031466844c5ea4ba2393b35e78068835edec040b`.
Worker calls http://ollama:11434 on a dedicated Compose bridge. No API port is
published. Registry egress permits explicit initial provisioning; cloud inference
is disabled. Ollama has no default/Runner network attachment.

GPU access uses Docker Desktop WSL2 NVIDIA GPU-PV and a device reservation.
UID/GID65534, cap_drop ALL, no-new-privileges, read-only root, bounded tmpfs,
memory/PID limits, no Docker socket/application-data mount. Runner and all
Buggy/Fixed isolation remain unchanged. Generated code still runs only in Runner.

E:/Ollama/models is mounted at /models using OLLAMA_MODELS. Existing files are
reused without a model download; NOPRUNE protects retained models. The selected
3b Q4_K_M digest/options are fixed. CUDA JIT cache is separately persisted at
E:/Ollama/cuda-cache; it is not a model, prompt or experimental artifact.

The first empty-cache request hit120s and is retained. Explicit synthetic setup
then populated the persistent cache (129.277s), separately from experiments like
installation/provisioning. Experimental G still includes all its own load/wait/
generation time and T remains120; no retry, budget reset or fallback is added.
Subsequent cold tests mean unloaded model with prepared CUDA cache. Cold load is
slower than the Windows baseline; unified reproducible deployment justifies this
trade-off. Resource/timing differences are descriptive, not causal attribution.

Native /ps omits activeLoading. A small read-only-mounted Bash PID1 wrapper
records process absence and correlated official load-abort evidence inside the
Ollama namespace. Its tmpfs evidence volume is read-only to Worker. Enumeration
errors invalidate evidence. Warm cleanup uses a bounded one-token slot probe;
cold cleanup requires fresh valid evidence, >=0.75s observed absence and a
pinned-model abort after cancellation. Missing/late evidence leaves cleanup
unconfirmed and blocks the queue. No host process access or control API is added.

A service-instance nonce is captured outside model input. If replacement occurs
after the original Provider returned, a changed instance with fresh empty-process
proof can confirm cleanup even when the old abort log is gone. Same-instance or
too-early replacement cannot. The original request is never regenerated.

CLI healthcheck tests service/model availability; Worker also checks full model
digest/version. Sessions retain image, route, observer hash and observed Linux/
GPU/driver environment alongside prompt/schema/parameter hashes and actual
per-run offload/context. Historical sessions/results remain unchanged.

Native installation is retained for recovery/reference, but its owned server
and observer are stopped after acceptance. Main app/current checks no longer
depend on Windows Ollama. Codex remains optional protected WSL2; #9 login and
release are out of scope.

[Setup](../../checks/ollama-container/README.md) ·
[Comparison](../../checks/ollama-container/comparison.md) ·
[Acceptance](../../checks/ollama-container/report.md).
