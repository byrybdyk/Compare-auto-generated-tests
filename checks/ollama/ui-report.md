# #19 UI and end-to-end acceptance

Ollama is an explicit recommended option with the admitted exact 3b model.
Mock remains the default development option; Codex and its WSL secret/login
path remain available. Connection status displays precise unavailable
reason and admitted tag/digest. A run shows its frozen model/digest/prompt
version. Server-owned settings snapshots contain digest, quantization,
parameters, Ollama version, admitted OS/driver/hardware, prompt/schema/
protocol versions and implementation hash. Started events store exact
system-prompt SHA-256; completed generation events store actual loaded
model, digest, context and GPU bytes from /api/ps. Pilot environment is
explicitly distinguished from runtime data. The snapshot is copied into
every independent job and ZIP manifest; client provenance is overwritten.

Native schema now requires the import, CHECK and oracle, plus C strategy.
Final definitions are still parsed/validated before Runner, without repair
or automatic retries. Technical prompt development used synthetic syntax
and public arity constraints, not D/F optimization. Prior failed acceptance
sessions remain saved separately; they are not independent study repeats.
Final schema: answer-2-required-definitions; prompt version ollama-ac-3,
with exact implementation and prompt hashes in the final records.

## Actual Edge UI session

Final session and complete artifacts/outcomes: `results/ui-session.json`.
Four separate generations, T=120, one repeat per A/C x Full/Short.

| Method | Requirements | G seconds | Buggy | Fixed stage | D | F |
|---|---|---:|---|---|---|---|
| A | Full | 1.87 | INCOMPATIBLE | INCOMPATIBLE | UNKNOWN | UNKNOWN |
| A | Short | 1.07 | FAIL | FAIL | 0 | 1 |
| C | Full | 2.06 | INCOMPATIBLE | Exploration INCOMPATIBLE | UNKNOWN | UNKNOWN |
| C | Short | 1.22 | INCOMPATIBLE | Exploration INCOMPATIBLE | UNKNOWN | UNKNOWN |

All four artifacts passed schema/static validation and reached the isolated
Runner. C had no confirmed candidates, so no Fixed Replay was applicable;
Fixed Exploration was attempted. Runtime incompatibilities are model output
limitations, not infrastructure success claims. No defect discovery or
scientific quality conclusion is drawn. Generated code was executed only
by the existing Python 3.7.17/Hypothesis 6.79.4 evaluation containers.

UI active cancellation returned CANCELLED and did not start Runner;
native logs confirmed task cancellation and slot release. Partial deltas,
reason and generation elapsed time are retained. General session/queue
cancellation remains #12. Actual service-stop test showed
SERVICE_UNAVAILABLE in Edge; switching to Mock still completed a fixture.
Ollama was restored with OLLAMA_NO_CLOUD=1 and E: model storage. Existing
Codex readiness was verified through the original protected WSL gateway;
this does not verify fresh UI authorization (#9).

The initial schema-1 attempts had rejected Python or omitted definitions;
those records are retained as ui-session-initial/ac2-initial/ac2-arity/
schema1 files. They must not be merged with final profile results.
Portability and physical reboot were not tested. No main merge.

Final verification: 37 unit tests; 7 API integration tests; 7 Runner
integration tests; TypeScript/Vite build; Edge Mock, history, simulated
Codex sign-in/diagnostics and real Ollama cancellation passed. Runner
cleanup check was repeated sequentially because its global container-name
assertion sees unrelated concurrent acceptance jobs; no leaked evaluation
containers remained. Fresh real Codex login was not attempted. Standards
and spec review findings were addressed, with the lack of applicable C
Replay explicitly retained above.

Final verification: 37 unit tests; 7 API integration tests; 7 Runner
integration tests; TypeScript/Vite build; Edge Mock, history, simulated
Codex sign-in/diagnostics and real Ollama cancellation passed. Runner
cleanup check was repeated sequentially because its global container-name
assertion sees unrelated concurrent acceptance jobs; no leaked evaluation
containers remained. Fresh real Codex login was not attempted. Standards
and spec review findings were addressed, with the lack of applicable C
Replay explicitly retained above.
