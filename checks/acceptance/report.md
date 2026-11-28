# Local v0.1 acceptance — #16 remains open

2026-11-28, Windows workstation already admitted in #17. Core application
revision: `1792fc1`; source/model/runtime details are retained in inventory,
settings and ZIPs. This is local evidence, not a second-computer result or release.

## Automated checks

All 18 steps of `local.ps1` passed (`logs/summary.json`): 58 application unit
tests, 9 gateway tests, 7 API tests, 7 Runner tests, explicit active-container
interruption and unrelated-run isolation, quota/cancellation/SSE/report APIs,
Mock/history/simulated-Codex/quota/cancellation/live/report browser checks.
PowerShell errors and native nonzero exits both fail the harness.

Seven additional checks passed (`recovery-logs/summary.json`): original pair
regression/public interface/context checksum, durable crash recovery, cancelled
session recovery, warm and cold native cancellation, unload and cold Ollama
crash recovery. Original regression failure on Buggy and pass on Fixed are
expected pair-admission observations; regression input never enters generation.
Warm slot verification took 0.219 s; cold cleanup verification took 2.650 s,
using the correlated official load-abort log and fresh host process evidence.
Primary recovery evidence is stored separately from the earlier #11/#12 files.

The base Compose configuration omits the optional Codex secret. After these
base-path checks, the existing protected Codex service/configuration was restored
with `start-wsl-admission.ps1 -EnableCodex`, preserving authorization and keys.
`final-state.json` confirms both providers ready and no evaluation containers.
Fresh official UI login was not performed and #9 remains open.

## Actual Ollama UI runs

[Complete comparison](ollama-summary.md), [primary summary](ollama-summary.json).
`ollama/default.json` and `.zip` retain the first default A/Full attempt:
T=120, one fresh generation, INVALID_RESULT after 25.486 s, D=0/F=UNKNOWN,
no Runner execution. It was not rerun to obtain a favorable artifact.

Then all 12 predetermined independent repeats (3 per A/C x Full/Short) completed.
All produced statically valid artifacts and reached isolated Buggy/Fixed stages;
G was 0.923–2.305 s. A/Short yielded D=0/F=1 in all three. Other conditions had
INCOMPATIBLE outcomes and D/F UNKNOWN. No executable-test quality or discovery
claim follows from static validation. C had no applicable candidates for real
Replay; Mock verifies Replay. Real Replay execution is not claimed.

All 13 generations have distinct session IDs and one attempt each. The pinned
3b model/digest/Q4_K_M, ctx4096, seed42/temp0/predict1024 and experimental T were
unchanged. Outputs were not used to reselect the model or optimize prompts.
The 7b/3b selection remains based solely on the frozen synthetic #17 pilot.
Models remain on E:; inventory found zero bytes in C:'s default model blobs.

## Credential-check correction and decisive evidence

Earlier ZIP tests conditionally checked a configured credential but wrote
`credential_absent: true` even if no Codex configuration existed. That flag
alone did not prove a check occurred. Historical raw artifacts are retained.
The harness now records `not_configured` distinctly and its mandatory mode
fails if configuration is absent. After restoring Codex, `local.ps1
-ProtectedExport` passed six steps (`protected-export-logs/summary.json`).
`mock/protected-reporting.json` explicitly records `actual_protected_gateway`;
the actual token was absent from every decompressed archive member. The same
enforced check passed on partial cancellation ZIPs. No secret was printed.
Offline recomputation still exactly matched the saved metrics.

## Outstanding gates

- #16: no clean second physical developer computer was available. Ollama,
  Docker/Worker/UI/pair portability remains UNVERIFIED. Codex WSL2 portability
  is separately UNVERIFIED. [Concrete second-computer procedure](../../docs/second-machine-acceptance.md).
- #9: fresh official Codex login through UI remains UNVERIFIED. Existing-service
  readiness and simulated login tests are not substitutes.
- Physical Windows reboot has not been tested. Process/Compose crash recovery
  does not establish host reboot behavior.
- Model generation/runtime limitations above remain actual outcomes. No claim
  of universally valid/executable generated tests, target detection, statistical
  significance, confidence intervals, bootstrap or H1/H2 testing.
- No release, remote code publication or merge into main was performed.

All currently executable local tasks are complete. The remaining external
acceptance gates must be observed, not inferred from this workstation.
