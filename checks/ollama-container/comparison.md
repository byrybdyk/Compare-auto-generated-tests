# Synthetic Windows/Docker comparison

All prompt SHA-256 and generation options match the frozen Windows fixtures.

| Runtime | Method | Mode | n | TTFT s | Total s | Schema | Prompt tok/s | Output tok/s |
|---|---|---|---:|---|---|---|---|---|
| Windows #17 | A | cold | 1 | 11.58–11.58 | 20.30–20.30 | 1/1 | 1939.99–1939.99 | 93.13–93.13 |
| Windows #17 | A | warm | 3 | 0.75–1.00 | 1.51–8.68 | 3/3 | 2010.65–2678.48 | 85.24–102.40 |
| Windows #17 | C | cold | 1 | 2.97–2.97 | 3.26–3.26 | 1/1 | 2421.76–2421.76 | 77.84–77.84 |
| Windows #17 | C | warm | 3 | 0.74–0.75 | 1.02–1.58 | 3/3 | 2693.60–2724.78 | 81.18–98.19 |
| Docker initial | A | cold | 1 | 110.67–110.67 | 120.00–120.00 | 0/1 | N/A | N/A |
| Docker initial | A | warm | 3 | 0.84–7.74 | 1.68–9.61 | 3/3 | 2381.40–2695.56 | 89.56–92.54 |
| Docker initial | C | cold | 1 | 31.22–31.22 | 31.60–31.60 | 1/1 | 1816.60–1816.60 | 60.26–60.26 |
| Docker initial | C | warm | 3 | 0.95–1.03 | 1.34–2.10 | 3/3 | 2311.92–2391.42 | 58.02–74.28 |
| Docker cached | A | cold | 1 | 29.97–29.97 | 56.49–56.49 | 1/1 | 1400.14–1400.14 | 30.61–30.61 |
| Docker cached | A | warm | 3 | 0.91–1.04 | 1.79–10.12 | 3/3 | 2224.71–2690.93 | 81.34–89.44 |
| Docker cached | C | cold | 1 | 31.59–31.59 | 32.04–32.04 | 1/1 | 1467.37–1467.37 | 50.93–50.93 |
| Docker cached | C | warm | 3 | 0.91–1.01 | 1.23–2.00 | 3/3 | 2282.39–2597.34 | 72.21–82.12 |

initial sampled resources: `{"samples": 106, "peak_host_vram_mib": 4667.0, "peak_gpu_percent": 89.0, "peak_container_cpu_percent_of_one_core": 689.87, "peak_container_memory_gib": 1.433, "minimum_host_free_ram_kib": 2513580}`.

cached sampled resources: `{"samples": 85, "peak_host_vram_mib": 4690.0, "peak_gpu_percent": 92.0, "peak_container_cpu_percent_of_one_core": 738.64, "peak_container_memory_gib": 1.34, "minimum_host_free_ram_kib": 2510416}`.

Cold means unloaded model, not cleared OS file cache. Docker cached has persistent CUDA JIT cache prepared on E:.
The first empty-CUDA-cache A request hit T=120 with incomplete output; it remains included above.
Subsequent one-time synthetic CUDA setup took 129.277 s outside experimental runs. T remains120 for every measured request.
Docker CPU is percent of one logical core; container RAM accounting differs from Windows process working sets.
Host RAM/background GPU usage differed from the historical Windows measurement; this is descriptive engineering evidence, not causal attribution.
Compare output token rates, not wall time alone: response lengths vary. No D/F or BugsInPy inputs were used.
