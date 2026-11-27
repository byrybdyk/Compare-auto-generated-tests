# v0.1 development progress

Current task is #5. Branch: integration/v0.1. Baseline: 9599400.
#3 and #4 are closed with Docker and browser evidence in GitHub.
#2 passed the offline stdio handshake. Official ChatGPT authorization and
the authenticated admission checks are pending.

The prior #5 demonstration passed four API checks, four Runner checks and
browser E2E. Review identified aggregate outcomes, brittle stderr matching,
missing check metadata, and missing reproduction status in the browser.
The first follow-up adds a structured single-check artifact and evaluator.
Next: re-run unit, Runner, API and browser checks, then update #5.
#6 depends on #5, #7 and #14 on #6, and #8 on #7.

#5 follow-up passed 14 unit, 4 API, 6 Runner checks, Ruff, Compose,
TypeScript/Vite and Edge E2E. Next is #6 after GitHub confirms #5 closed.

## #6 in progress

#5 was closed after the acceptance run in commit 8362701.
The queue now persists a session and all jobs atomically. The worker
claims jobs in saved order and creates a distinct generation per pilot
run. API and browser verification is running. Next: confirm the Full and
Short integration test, review the queue changes, and publish results to
#6 before starting #7 or #14. Recovery of a job interrupted by a service
restart belongs to #11, outside the authorized scope.

Initial #6 checks passed: 15 unit, Ruff, 5 API checks, Compose/Vite,
and Edge E2E. The API exercised four successful Full/Short pilot jobs
in fixed order with distinct generation sessions and stored results.
