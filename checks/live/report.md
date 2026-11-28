# Live Monitor acceptance (#13)

2026-11-28, integration/v0.1. Persisted SQLite event IDs define a single-query
snapshot and its cursor. SSE reads strictly after the cursor, honors
Last-Event-ID and uses one read transaction for each batch and terminal check.
Reconnect rebuilds from persisted state; UI deduplicates and orders by ID.
Connection loss and closing the browser have no execution side effect.

`results.json`: an event arrives after snapshot but before subscription; the
union equals the complete persisted log. Reconnection at the last ID delivers
no duplicate. `ui-results.json`: a forced connection reset, duplicate frames,
reload and closure of an active monitor tab. All passed. TypeScript production
build passed, cancellation UI regression passed. Standards/spec review found
no blocker; the transient connection notice clears after successful recovery.

Reproduce with `tests/integration_live.py` in web and `node ui/live-test.mjs`
from the repository root. Generation prompts, scientific budgets and isolated
evaluation are unchanged. Next: #15, then #16 local acceptance; #9 fresh UI login
and #16 second-machine portability remain outstanding.
