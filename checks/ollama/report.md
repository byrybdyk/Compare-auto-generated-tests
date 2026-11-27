# Technical pilot #17 — 2026-11-28

Selected for adapter work: **qwen2.5-coder:3b**, Q4_K_M,
digest `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`.
7b digest: `dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364`.
Ollama 0.40.18; seed 42, temperature 0, num_ctx 4096, num_predict 1024,
parallelism 1, maximum loaded models 1. Weights are on E: only.

Each method/model: one unloaded cold and three fresh-message warm requests.
Synthetic A input: 7587 characters/1949 tokens; C: 7658/1968. Both exceed
the real allowed Full input (4591 + 994 characters). Identical prompt hashes
and options across models. No target defect data, outcomes or D/F used.

| Model | Method | Cold TTFT / total s | Warm TTFT s | Warm total s | Warm prompt tok/s | Warm output tok/s | Schema |
|---|---|---|---|---|---|---|---|
| 7b | A | 84.57 / 98.33 | 1.64–1.66 | 2.37–4.12 | 1197–1201 | 27.1–27.6 | 4/4 |
| 7b | C | 5.24 / 8.66 | 1.64–1.68 | 4.95–6.14 | 1191–1219 | 25.9–27.2 | 4/4 |
| 3b | A | 11.58 / 20.30 | 0.75–1.00 | 1.51–8.68 | 2011–2678 | 85.2–102.4 | 4/4 |
| 3b | C | 2.97 / 3.26 | 0.74–0.75 | 1.02–1.58 | 2694–2725 | 81.2–98.2 | 4/4 |

Warm prompt rates subtract the 28 reported cached tokens. Cold means model
unloaded, not cleared OS cache; C reloads benefit from cached weights.
Output lengths differ (7b A sometimes 20 tokens); wall time alone is not a
speed comparison. Full counts and durations are in `results/results.jsonl`.

| Resource | 7b | 3b |
|---|---:|---:|
| Weight bytes | 4683087561 | 1929912626 |
| GPU layers | 25/29 | 37/37 |
| API size_vram bytes | 4199263764 | 2163568803 |
| Peak total host VRAM MiB | 5848/6144 | 3887/6144 |
| Peak captured process working sets bytes | 1976819712 | 1085538304 |
| Minimum free host RAM KiB | 5930580 | 7388300 |
| Active cancel recovery s, three follow-up probes | 0.220–0.285 | 0.059–0.067 |

Both passed frozen warm schema/syntax and <=90 s criteria. 3b has faster
generation, full GPU placement and more memory headroom. It leaves at least
111 s after the slowest warm sample, or 99 s after cold A, from T=120.
7b cold A leaves only 21.7 s. These observations are not latency guarantees.

Peak sampled inference CPU: 52.93% of 16 logical processors. A 3b GPU sample
reached 95%. CPU is calculated from cumulative process counters. Initial
monitor samples omitted llama-server; this was corrected during cold 7b
initialization. Overall peak private allocation: 6478557184 bytes (distinct
from working set). Background desktop GPU use varied. No OOM, transport or
stream errors occurred. After unload only server remained (~60 MB working
set), free RAM returned to 8405072 KiB, GPU to 1717 MiB. This bounded pilot
does not establish long-term stability or maximum context; 4096 is the only
admitted effective context, not the advertised 32768.

Original cancellation probes show server `cancel task` and slot release.
Review strengthened the client with explicit socket shutdown and active
cancellation markers. All six follow-up probes in `results/cancel-v2/`
stopped active generation at 16 content fragments, recovered within 0.285 s,
and have independent server cancellation/release logs. The following
one-token request completed. GPU samples support, but do not alone prove,
cancellation. Raw original and follow-up records are retained separately.

Worker access via host.docker.internal succeeded. Windows listener was
127.0.0.1 only; Worker access through host LAN address returned ECONNREFUSED.
Executable signature was Valid (Ollama Inc.) and archive checksum matched.
An absent synthetic model returned 404, without fallback. Runner unchanged.

**Artifact limitation:** the schema/syntax-valid synthetic answers did not
reliably include CHECK/oracle/strategy (see summary.txt static inspection).
This is not usable A/C artifact acceptance. #18 must enforce the artifact
contract and improve the fixed prompt before #19. Selection is technical;
Ollama is not yet recommended in the UI. No generated code was executed.

No physical reboot or second-computer test was performed. Explicit portable
restart commands are in README.md; no autostart service was installed.
#9 fresh UI login and #16 portability remain unverified. Raw model metadata,
server logs and telemetry are in results/. `summarize.py` reproduces metrics.
