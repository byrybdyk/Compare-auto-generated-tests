# Session cancellation acceptance (#12)

Local Windows/Docker Desktop acceptance, 2026-11-28, integration/v0.1.
Scientific inputs, budgets and Test Runner isolation are unchanged.

Cancellation intent is committed before stopping work. Started and unstarted
runs receive distinct terminal statuses; known D/F survive, remaining values
are UNKNOWN. Completed runs retain their results. The intermediate denominator
excludes unstarted runs and is N/A when zero. Repeated/concurrent cancellation
does not duplicate terminal events. Closing a browser is not cancellation.

`results.json` records generation, Buggy, Fixed, quota and before-start checks.
Owned evaluation containers are removed, queued work never starts, partial ZIPs
retain events/artifacts and exclude the actual protected gateway credential.
`restart-results.json` and `restart-partial.zip` record SIGKILL after durable
cancel intent: recovery stops execution and does not create another attempt.
`ui-results.json` records cancel, partial ZIP download, reload and zero-start N/A.

`ollama-cold-confirmed.json` verifies cold cancellation: official model-load
abort after cancellation, no native runner process, fresh host observation,
and final cleanup in 1.24 s. `ollama-ui.json` records warm cancellation using
an independent one-token slot probe bounded by five seconds. These probes are
technical cleanup, excluded from generation attempts and G.

The initial `ollama-cold-pending.json` is retained: its diagnostic probe wrongly
started another cold load. This was corrected. `/api/ps=[]` alone cannot prove
that Ollama's loader stopped. The pinned Windows observer now correlates the
official cancellation log with process absence. Missing, stale, ambiguous or
late evidence keeps CLEANUP_UNCONFIRMED and blocks the queue; the UI can retry
cleanup without restarting experimental work. Three bounded cleanup attempts
and their failures are recorded, never a new experimental budget.

Run `checks/ollama/start.ps1` from the repository root to launch the pinned
server and foreground read-only observer. Models remain in E:\Ollama\models.
The observer publishes `.local/ollama-observer/status.json`; only this directory
is mounted read-only into web. No port or host command interface is added.
Runner receives no mount. The observer includes all native runner processes,
including reparented processes, and validates the pinned server executable.
The cold-loading branch requires the official pinned-blob cancellation log
after the session's cancellation timestamp. An ambiguous early cancellation
can therefore remain unconfirmed rather than falsely reporting termination.

Verification: 53 application unit tests, 9 protected gateway tests, controlled
public API cancellation checks, real Runner execution/crash, browser checks,
and actual cold/warm Ollama cancellation. Codex UI fresh login (#9) and second
computer portability (#16) remain unverified and open.

Relevant pinned implementation: [Chat API](https://docs.ollama.com/api/chat),
[scheduler](https://github.com/ollama/ollama/blob/v0.40.18/server/sched.go).
