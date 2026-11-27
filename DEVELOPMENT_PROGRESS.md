# v0.1 development progress

Branch is integration/v0.1.
Closed after acceptance: #3, #4, #5 and #6.
#2 passed the offline stdio handshake. Official ChatGPT authorization and
the authenticated admission checks are pending.

#5 structured pilot evaluation and ZIP passed 14 unit, 4 API, 6 Runner
checks, Ruff, Compose, TypeScript/Vite and Edge E2E (8362701).
#6 sequential queue starts at bd59d02. Review fixes preserve the selected
result, limit the variant planner to the BugsInPy pilot and retry SQLite
lock contention. Passed 15 unit tests, Ruff, 5 API tests, 6 Runner checks,
Compose, Vite/TypeScript and Edge E2E. The four-job integration case verified
Full, Full, Short, Short, distinct generator sessions, distinct evaluation
containers and separate ZIPs. Interrupted-job recovery belongs to #11.

Next: #7 Method C, including Hypothesis search on Buggy, saved counterexamples
and unchanged-artifact Replay on Fixed. Then #8 Fixed Exploration and #14
experiment navigation and history. #14 depends on #6 and is also available.

## #7 in progress

The first continuation adds a Method C job to the existing run plan and
a Hypothesis search with its example database disabled. The controller
records arguments before replay and reuses the same code and checksum.
F remains UNKNOWN after a successful Replay until #8 evaluates Exploration.
Next: complete Docker validation and review boundary/reproduction behavior.

Review of eda2a04 identified late and truncated capture, missing shrinking,
JSON type drift and incomplete precondition handling. Follow-up changes
stream unique observations from Runner to the controller during execution,
enable shrinking, round-trip argument values before the Buggy oracle, and
replay each recorded candidate within the shared Fixed budget. Docker
verification of the follow-up is pending.

#7 acceptance passed: 20 unit tests, 7 Runner checks, 6 API tests,
Ruff, Compose, TypeScript/Vite, and Edge E2E. The Runner boundary test
retained the observed counterexample during timeout with large ordinary
output in two independent containers. The final Method C API retest passed.
Next: #8 Fixed Exploration within the budget that remains after Replay.

## #8 in progress

Review follow-up for #7 is committed as 415a2d6 and the issue is closed.
#8 now consumes the leftover Fixed budget in Exploration and separates
its findings and rechecks from Replay. Unit and Docker acceptance tests
are running. Next: confirm F=0, UNKNOWN and D=1/F=1, fix review findings,
then take #14.

#8 review follow-up separates measured timeout from Docker inspection
failure, preserves a Fixed failure confirmed independently after interrupted
Exploration, and shows every Replay outcome. Twenty-four unit tests pass.
The full Docker/API/browser recheck is running. #14 can proceed independently
from the closed #6 dependency.

## #14 in progress

#8 final Docker acceptance passed 24 unit, 7 Runner, 7 API, Compose and
Edge E2E; the report records both D=1/F=1 and normal D=1/F=0 cases.
#14 adds persisted experiment history, navigation, copy settings, pilot
inputs preview, and responsive theme controls. The history browser test is
running. Next: fix review findings, repeat browser and API checks, and
publish the accepted #14 evidence. #2 pending official ChatGPT login.
