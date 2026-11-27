# Technical pilot #17, frozen before inference

No BugsInPy code, Fixed, known failures or D/F enter model selection.
Actual admitted input sizes measured in Worker: Buggy 4591 characters,
Full 994, Short 73. Synthetic inputs below exceed their combined size.

For each model and method A/C: one unloaded cold request and three warm
requests, fresh messages every time; temperature 0, seed 42, num_ctx 4096,
num_predict 1024. Each request has an absolute 120 s limit. Admission
requires every warm response to terminate normally, satisfy the supplied
schema and compile as Python, and finish within 90 s (at least 30 s left
for execution). No generated code is executed by the pilot.

Record streaming TTFT, wall time, server prompt/evaluation token counts
and durations, cache counts, loaded model memory and host telemetry.
Compare warm A/C validity first, then worst latency and memory headroom.
Run three cancellation probes per model: close after 16 content fragments,
then immediately request a tiny response; inspect server cancellation logs
and GPU telemetry, not just client closure. Slot recovery must be <=5 s.
No OOM or persistent memory growth allowed. Cold means unloaded model,
not cleared Windows filesystem cache. No automatic model fallback.

Private Worker access and LAN refusal are mandatory. Reboot verification
is recorded separately and never inferred from process restart.
