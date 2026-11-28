# Session reports and reproducible ZIP (#15)

Local acceptance on 2026-11-28, integration/v0.1. Protocol definitions and
execution budgets are unchanged; this adds descriptive analysis only.

For each provider/model/digest/method/requirement group, rates are calculated
within each defect, then averaged with equal defect weights. D and F have
separate coverage and defined/UNKNOWN counts. All-UNKNOWN started defects
remain in lower/upper estimates; defined-only estimates omit unavailable
defects. Unstarted runs are excluded; zero denominators give N/A. Cancelled
sessions stay intermediate and never enter completed scientific comparisons.
Mock appears only as explicitly labelled technical results and is excluded
from `scientific_groups`.

The UI shows bounds, defined estimates, coverage, UNKNOWN, denominators,
per-run status, phases, reproduction, prompts/schema/artifacts, recorded times
and quota interruption/wait totals. Carried G is deducted per attempt and
duplicate artifact/stop timings are counted once. Total effort across attempts
is distinct from the final attempt's effective budget G. Historical retained G
is used; missing timing remains N/A. Earlier primary events are never rewritten.

`results.json` and `session.zip` record actual two-variant Mock execution.
`ui-results.json` records comparison, details, ZIP download and zero-start N/A.
`legacy-ollama.json` / `.zip` retain the earlier real A/C x Full/Short session:
all original D/F values and available G are unchanged.

ZIP format 2 includes a JSON hash manifest, versions/source hashes, primary
snapshot, metrics, CSV, events, generated artifacts, both requirement texts,
Buggy context, pinned pair Dockerfile (commits/checksums/Python/dependencies),
application/provider source, Codex schema/template wrapper and protocol.
New Codex requests retain their safe outgoing model payload; credentials and
transport configuration are excluded. Historical requests are not invented.
`python recompute.py` in an extracted ZIP reproduces metrics with Python 3.10+
standard library only. It never executes generated artifacts or requests a model.
The snapshot uses one SQLite read transaction; open waits use a frozen capture
time, so recomputation remains deterministic.

Verification: 58 application unit tests; real API/ZIP test checks every file hash,
CSV and primary event completeness, actual protected credential absence and
byte-independent JSON equality after a separate offline analysis process.
Browser comparison/details/N/A/download and historical Ollama reports passed.
Standards and specification review passed after fixing cumulative timing and
completing pair/provider metadata. Statistical inference, bootstrap, intervals
and H1/H2 remain deferred. #9 fresh login and #16 second-machine checks remain
unverified. No merge or release.

Reproduce: `tests/integration_reporting.py` in web, then
`node ui/report-test.mjs` from the repository root.

Correction during #16: the earlier credential flag did not distinguish an
unconfigured conditional check. The new mandatory check with the restored
actual protected credential passed; decisive evidence and the correction are
in [final local acceptance](../acceptance/report.md). Earlier raw artifacts
are retained rather than rewritten.
