# #18 native adapter acceptance

Shared LLMProvider readiness/generate boundary now covers Mock and the
preserved Codex client; GenerationFailure retains its old import location.
The Ollama adapter pins version 0.40.18 and the selected 3b tag/digest,
uses only the admitted Docker Desktop host route, disables proxy/redirect
handling and permits only version, tags and chat operations. No download,
arbitrary endpoint, tools or fallback. Fresh messages contain only the
fixed prompt and permitted context keys. Partial responses are published
as generation events; final JSON, schema, static CHECK/oracle and C strategy
are checked before return. Invalid output is never repaired or retried.

Absolute generation budget includes readiness and all I/O. Both standalone
readiness and generation have a socket-shutdown watchdog. Cancellation
continues interrupting during connect/header/read phases. Local HTTP 429,
503 and memory errors are RESOURCE_EXHAUSTED, never WAITING_FOR_QUOTA.
Service, version/model mismatch, missing model, HTTP errors, incomplete
stream, invalid artifact, timeout and cancellation have separate codes.

Validation: 37 unit tests passed, including nine provider tests. TDD caught
and fixed a stalled-stream cancellation delay; a local HTTP server now
observes EOF promptly. Tests cover digest changes, pre-cancel, absolute
budget including readiness, missing artifact, malformed readiness,
incomplete NDJSON and truncated HTTP framing, and resource pressure.
TypeScript/Vite build passed. No lint tool is configured in package.json.
Both standards/spec reviews completed; fixes include repeated shutdown,
typed readiness/HTTPException handling, and failing integration exit codes.

Real synthetic A and C returned statically valid artifacts through the
Worker. Active cancellation at 16 deltas returned CANCELLED; server log
contained cancel task/release. Ready status recovered immediately.
Evidence: results/provider-integration.jsonl. Generated code was not
executed here. Runtime correctness and real UI acceptance belong to #19;
no defect outcome is required. The fixed method-specific prompt was
developed against synthetic inputs only. No automatic fallback or retries.

Private listener/LAN refusal evidence remains the measured #17 topology.
No Test Runner changes. #9 login and #16 portability remain unverified.
