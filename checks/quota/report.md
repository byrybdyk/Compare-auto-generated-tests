# #10 controlled quota/error acceptance

Confirmed WAITING_FOR_QUOTA now durably pauses the global sequential queue
at the same run. Attempts, partial response events, elapsed generation,
wait start/duration and next probe are retained. Probe intervals increase
1, 2, 4, 8, 16, 32, 60 seconds (capped). Recovery time is explicitly unknown
when the official provider has not supplied it. No rate-limit window is
invented. A probe reopens a fresh generation session using identical frozen
settings and permitted context. Failed quota attempts never add runs.

Only confirmed quota clears accumulated G. Network/auth/provider/unknown
and local Ollama resource/service errors pause with the consumed generation
time retained. An explicit retry uses T minus that time; successful return
adds prior G before the existing A/C controller computes execution budgets.
Timeout/incomplete/invalid responses do not trigger quota retries. There is
no automatic provider/model/account fallback. Codex's existing structured
quota classifier remains unchanged. Actual Codex quota was not consumed.

The managed Mock scenario emits two confirmed quota interruptions and a
partial diagnostic fragment, then recovers on the third attempt. Other
managed scenarios cover network, authorization, unknown, local unavailability,
timeout, incomplete response and invalid source. Nonquota transient Mock
errors recover only after the explicit resume action, with residual T.

Validation:

- Two public queue unit tests verify blocking order, same run/settings,
  increasing intervals, attempt count and retained nonquota G.
- Real API integration verifies two independent planned runs remain two
  runs despite three attempts each; each attempt has a distinct session,
  identical context and original T only for confirmed quota. Partial text
  never enters generated code or subsequent context.
- API integration verifies manual residual-budget recovery for network,
  auth, unknown and local service errors, and no quota retry for incomplete,
  timeout or invalid generation. Evidence: integration-results.json.
- Edge quota monitor/recovery and unknown-error residual retry passed;
  completed wait durations remain fixed. Evidence: ui-results.json.
- 39 unit tests and TypeScript/Vite build passed. Standards/spec reviews
  fixed historical-wait display, resumed-attempt cancellation gating and
  classification of Codex PROVIDER_UNAVAILABLE.

Saved RUNNING jobs still require #11 restart recovery. General cancellation
is #12. No experimental definitions, Test Runner settings or Codex login
state were changed. #9 and second-machine #16 remain unverified.
