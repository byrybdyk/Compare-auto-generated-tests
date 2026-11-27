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
