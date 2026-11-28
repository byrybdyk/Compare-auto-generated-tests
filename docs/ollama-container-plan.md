# Containerize Ollama for v0.1

Part of #1; user-authorized architecture change, 2026-11-28. Baseline e85acaa.
Scientific protocol, generation prompts/options, model/digest and Runner stay fixed.

Acceptance:
- Official Ollama 0.40.18 Linux/amd64 image pinned by digest; dedicated Compose
  service, GPU reservation for RTX2060, healthcheck, graceful stop/restart.
- No published API, host network, privileged mode, Docker socket or added
  capabilities. Worker uses internal service DNS. Runner isolation unchanged.
- Reuse E:/Ollama/models with exact 3b Q4_K_M model digest
  f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225;
  persist after recreation, no fallback or parameter changes.
- Actual GPU visibility/offload, VRAM/RAM, streaming/schema, absolute budget,
  warm/cold cancellation and compute-stop proof without Windows observer.
- Same frozen synthetic A/C inputs as checks/ollama/pilot.py; cold+3 warm
  independent repetitions per method. Compare with Windows baseline, retain
  hashes, durations, token speeds, memory, errors and cancellation evidence.
- Actual UI A/C, Mock/Codex regression; retain historical results and all new
  failures. No model/prompt selection using BugsInPy D/F.
- Keep native installation available until Docker acceptance; then stop its
  owned server/observer. Never delete model files or experiment history.
- Update #1/#16, ADR, README, HANDOFF, progress and setup. Second-machine gate,
  #9 fresh login and release remain open. No main merge or release.

Technical evidence goes in checks/ollama-container/. If GPU/container isolation
cannot work without weakening security, record the concrete failure and retain
the functional native route instead of declaring successful migration.
