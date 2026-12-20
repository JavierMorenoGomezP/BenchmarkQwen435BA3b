# BenchmarkQwen435BA3b | Current state

**2026-12-20 · Phase 3 larger allocations prepared.** Standalone llama.cpp with the installed Q4_K_M weights has completed 5/5 short requests with verified recovery after all three worker launches. The original Ollama configuration remains at 0/3. The largest verified allocation is 8,192 tokens. No daily default or usable long-input limit is established.

## Phase 3 · Allocation

Run `smoke-20261219T142152.372738Z-790be9c8` used revision `b98d59c` plus the uncommitted pilot changes, with source hashes in the local manifest. The offline preview matched the original cold request and worker arguments except for `-c 8192`. Both the log and live slot confirmed the new allocation. The worker kept the 35/42 layer split and the 16,585.56 MiB GPU model buffer. The sole chat returned exactly `42` with a normal stop, 39 uncached prompt tokens and three generated tokens. No retries.

| Metric | 4K cold smoke | 4K repeatability | 8K pilot |
| --- | ---: | ---: | ---: |
| Logged GPU / CPU KV buffers (MiB) | 47.82 / 5.31 | 47.82 / 5.31 | 95.63 / 10.62 |
| Peak VRAM increase from baseline (GiB) | 17.086 | 17.136 | 16.945 |
| Minimum free VRAM (GiB) | 6.419 | 6.237 | 6.398 |
| Minimum available RAM (GiB) | 27.178 | 25.456 | 25.621 |
| Worker launch to ready (s) | 4.883 | 3.960 | 2.959 |
| First request to completion (ms) | 1,111 | 638 | 677 |
| Worker launch to first completed answer (s) | 6.994 | 5.595 | 4.635 |
| Verified recovery after exit (s) | 3.681 | 3.522 | 3.123 |

The repeatability column includes two warm calls in its resource extrema. Logged KV buffers doubled, adding 47.81 MiB on the GPU and 5.31 MiB on the CPU. Sampling and background load vary. The lower sampled VRAM increase and faster launch in one run do not establish an efficiency gain.

The 8K run took 77.29 s through the final sample, including 69.33 s of prelaunch checks and file verification. First visible answer took 610 ms after dispatch. Prompt processing was 64.21 tok/s. Decode measured 29.64 tok/s over only two intervals. Nine samples showed no swap activity or growth, zero PSI full avg10, CPU peak 52.75 °C, GPU edge/junction/memory peaks 37/48/54 °C and GPU power peak 79 W. No warnings or detected faults. Worker exit code zero. Memory recovered within tolerances.

**Next decision.** Run the [16K command](../README.md#phase-3--context-allocation) first. The CLI accepts separate 16K, 32K, 64K, 96K and 128K tests with the original tiny prompt. All five are unmeasured. The 56 offline tests passed, including simulated progression and blocked skips. All five offline previews changed only the worker's context argument. The saved 8K pass satisfies the 16K prerequisite. No hardware runs were performed during preparation. Stop after any failure. Filling a window and validating retrieval require independent tests.

## Phase 1 and 2 standalone results

Keep 35 GPU layers, lazy CPU embeddings, q8_0 KV, six threads, 512 output budget, temperature zero, thinking and MTP off, and no projector. Both 4,096-context tests used the installed GGUF and ROCm0 with the 272 W cap. The server confirmed 35/42 layers offloaded, a 16,585.56 MiB GPU model buffer and CPU mappings of 3,851.49 and 13,428.04 MiB. Mappings are distinct from resident RAM. Several settings changed together from the Ollama runs.

| Run and input | Answer | First visible after dispatch | Complete after dispatch | Evaluated / total prompt tokens | Decode tok/s from server log |
| --- | ---: | ---: | ---: | ---: | ---: |
| Owner smoke · e5cd45e4 · cold 19 + 23 | 42 | 1,028 ms | 1,111 ms | 39 / 39 | 23.91 |
| Repeatability · 2a168daf · cold 19 + 23 | 42 | 573 ms | 638 ms | 39 / 39 | 30.44 |
| Same worker · warm 19 + 23 | 42 | 76 ms | 137 ms | 4 / 39 | 32.87 |
| Same worker · warm 27 + 36 | 63 | 230 ms | 290 ms | 26 / 39 | 33.50 |

- **Cold timing.** Readiness took 4.883 and 3.960 s. Launch to first completed answer took 6.994 and 5.595 s including a watchdog check. Preflight and startup checks before launch took a separate 72.94 and 71.64 s, including full-file hashing. The filesystem cache may be warm. The second test took 82.60 s from evidence creation through the last recovery sample.
- **Resources.** Across 12 samples per run, minimum free VRAM was 6.419 and 6.237 GiB, minimum available RAM 27.178 and 25.456 GiB, peak PSI full avg10 0.02% and 0%. No swap activity during monitoring. CPU peaks were 54.75 and 53.875 °C, GPU edge/junction/memory peaks 36/46/54 and 37/48/54 °C, sampled GPU power peaks 59 and 83 W. Brief peaks can escape sampling. No warnings, recorded faults or retries. Both workers exited with code zero. Recovery verified in 3.681 and 3.522 s.
- **Interpretation.** The warm repeat reused 35 prompt tokens and the changed input reused 13. Only two distinct arithmetic prompts were tested. Each response had three generated tokens. Both original JSON results overstate `generation_tok_s` by 50% because the pinned server times only two decode intervals. The table uses the server logs. The scorer now excludes the first token from decode throughput and keeps the full output count. Original evidence is unchanged. No sustained speed, long-input accuracy or application reliability claim follows.
- **Verification.** 49 offline tests passed after the scoring fix. The new `repeat` command previews offline unless explicitly authorized with `--run-three`. The [evidence table](evidence.csv) links the two runs to their fixtures. No download, model change or larger context was needed.

## Phase 1 Ollama evidence

The [sanitized records](evidence.csv) identify each attempt. All used Ollama 0.40.21, the Phase 0 Q4_K_M weights, 4,096 context, 512 output budget, temperature zero, thinking disabled and automatic placement. The logged runner requested q4_0 K/V, a vision projector and draft MTP up to four tokens. Client time to cancellation is separate from completed load or response latency.

| Attempt on 2026-12-18 (UTC) | Client time | Minimum free VRAM | Minimum available RAM | Peak swap used | Stop and later review |
| --- | ---: | ---: | ---: | ---: | --- |
| 18:30 · 00a729c3 | 3.749 s | 2.988 GiB | 27.330 GiB | 0 | Three consecutive warnings at ≤3 GiB. Later `reviewed-empty` only. |
| 18:52 · 3cbb01ab | 6.854 s | 2.645 GiB | 24.186 GiB | 1,066.5 MiB | Three PSI full avg10 readings ≥5%, peak 12.83%. Later `reviewed-idle`. |
| 19:19 · bc83601d | 21.827 s | 1.467 GiB | 25.524 GiB | 682.5 MiB | Critical VRAM ≤2 GiB. Peak PSI 1.93%. Later `reviewed-idle`. |

- **Placement.** The ROCm loader reported 42/42 layers offloaded and a 20,695.52 MiB (20.21 GiB) GPU model buffer. The embedding tensor already used lazy reads with a 13,428.04 MiB (13.11 GiB) CPU mapping. Mapped size does not establish physical RAM consumption. In attempt 3 Flash Attention was enabled and two early ROCm KV buffers totaled 28.13 MiB. The logs do not isolate the later VRAM drop or show that changing context alone would fix it.
- **Resources.** Attempt 1 crossed the warning by about 12 MiB. Lowering it to 2.5 GiB for attempts 2 and 3 exposed separate limits. In attempt 2 the host swapped out roughly 0.97 GiB and logged AMDGPU SVM worker warnings. System counters cannot attribute all pressure to one process. CPU and GPU junction peaks across all samples were 55.25 and 43 °C. Cancellation and killed-runner messages followed the stops. The records do not establish an independent driver reset, OOM or thermal failure.
- **Outcomes.** No completed load was verified through `/api/ps`. No visible answers, correctness scores or token rates are available. The final result files for attempts 2 and 3 each record 60 seconds of same-boot stable idle, zero swap-out, respectively 53,248 and 24,576 bytes swap-in and 295,522,304 and 720,461,824 bytes residual swap. These reviews cleared the locks. Neither is a full release pass. No further resolution is due for these runs.

## Background and build provenance

Keep the locked runner and independent monitoring from `04134cc`. Retain the stable-idle recovery logic and evidence from `6a804b8`, add exclusive review, journal checks and a nonzero exit on refused resolution. Restore the original 3 GiB warning. Retain the immediate 2 GiB stop, PSI, thermal and verified-release requirements. Do not retry the same Ollama profile.

The [community report](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/discussions/47) used an RX 7900 XTX, 32 GB DDR4, Ryzen 5 5600G, Ubuntu 26.04, ROCm, llama.cpp build 12992, UD-IQ4_XS, q8_0 KV and MTP with two draft tokens. Its reported 22.2 GiB at 128K would leave roughly 1.8 GiB on a 24 GiB card, below our stop. Its speeds and memory use are anecdotal for this PC. Exact matching of the reporter's file hashes is unknown.

The [standalone llama.cpp experiment](protocol.md#phase-1-standalone-gguf) reused the installed weights. The pinned Ollama manifest `2590105c1e3f…` identifies a separate 36,078,191,648-byte GGUF model layer `daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5` and a vision projector. The layer header identifies Qwen4 35B A3B, GGUF v3, 41 blocks including one next-token prediction layer and an embedded Jinja chat template. Read it directly from `/usr/share/ollama/.ollama/models/blobs/`. No additional installation, download or project copy is needed.

Metadata-only preflight `preflight-13312c1cc0444fb8aad3a07a56ff7de4` verified the full manifest and model-layer hashes, installed runtime, ROCm0 RX 7900 XTX and zero resident Ollama models. It recorded 24.54 GiB available RAM, 23.19 GiB free VRAM, 392 KiB swap used, PSI full avg10 0.06%, no blockers and no warnings. The file scan can warm the filesystem cache.

The earlier Unsloth preflight `preflight-7d0c8dfeabf44cafa88ae80c06619f89` identified the installed llama-server 1.1.0-dev (`59b716523`) and HIP backend. Its two missing files apply only to the optional `--weights ud-iq4-xs` comparison. That profile now expects the shared store's separate `gguf/UD-IQ4_XS/` subdirectory. The benchmark never writes to the model store. The [first shard](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/blob/main/UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf) and [second shard](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/blob/main/UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf) supply the pinned SHA-256 values in `profile.py`.

The previous project's BIOS 4.43 CPU stop of 85 °C comes from `scripts/suites/qwen_bios443.py` at the revision below.

## External evidence used for this decision

| Source | Match, limitations and implication |
| --- | --- |
| [Ollama tags](https://ollama.com/library/qwen4/tags) and [Q4_K_M build](https://ollama.com/library/qwen4:35b-a3b-q4_K_M) | The explicit Q4_K_M tag showed the local prefix and a packaged draft setting of 4. The listing also showed a different short ID for the floating tag, BF16 and MLX variants. Pin the full installed digest. Keep packaged speculation defaults. |
| [Independent RX 7900 XTX study](https://github.com/ottoineurope/rx7900xtx-llm-benchmarks) and [raw runtime table](https://raw.githubusercontent.com/ottoineurope/rx7900xtx-llm-benchmarks/main/runtime-screen.csv) | Same GPU, Ollama 0.40.21 and Q4_K_M, unspecified exact digest. Mint, 7900X, 64 GB, q8_0 KV, high effort, 131,072 allocated and 58,164 input tokens. Single Vulkan and ROCm observations respectively gave 2,100 and 2,226 prompt tokens/s, 92.6 and 67.7 generated tokens/s and 23.06 and 23.56 GiB peak VRAM. Setup plus execution took 65.5 and 72.9 s. Isolated cold load time is unknown. A backend comparison would require a separate controlled experiment. |
| [Ollama issue 20187](https://github.com/ollama/ollama/issues/20187) | Same Ollama version, tag and Q4_K_M, full digest unknown. A Windows 16 GB CUDA / 32 GB RAM user reported expert spill and a lazy-read 13,428 MiB embedding tensor. Placement and speculative decoding costs depend on the build and hardware. |
| [Linux user report](https://www.reddit.com/r/RackBrains/comments/1yfbfjb/qwen4_benchmark_on_consumer_hardware/) and [llama.cpp issue 34093](https://github.com/ggml-org/llama.cpp/issues/34093) | Both describe 7900 XTX and 32 GB RAM. One reports crashes and memory pressure with llama.cpp Vulkan UD-IQ4_XS at large contexts. Another reports HIP allocation failure with heavier Q6/Q8 builds. These anecdotes support measuring headroom and fault logs. Neither establishes behavior of our Ollama build. |
| [Ollama hardware](https://docs.ollama.com/gpu), [FAQ](https://docs.ollama.com/faq), [thinking](https://docs.ollama.com/capabilities/thinking), [chat](https://docs.ollama.com/api/chat) and [running models](https://docs.ollama.com/api/ps) | ROCm supports this GPU and Vulkan is another path. With Flash Attention, q8_0 and q4_0 cache storage can be roughly half and one quarter of f16, with precision tradeoffs. These ratios concern KV only. Keep the configured cache and confirm actual use from runtime evidence where possible. Use the local advertised boolean false and record counts, timing and residency. |

## Phase 0 desktop evidence

Base revision `c3a235a39ab25bcfae4492479086f66a6d473aa5` plus uncommitted Phase 0 changes. One host inventory at 17:49:42 UTC, run `preflight-9d3edc1e33c44e31b3556da4b2f896f6`. The ignored JSON is in `.local/`. Four successful metadata calls, one desktop snapshot, zero inference requests. No load or cleanup attempted. No inventory warnings or blockers.

- Ollama 0.40.21 on `127.0.0.1:11434` returned one exact `qwen4:35b-a3b` tag and zero loaded models. The full digest `2590105c1e3ff8b0af8a47323af2ad954b1d4d547ff93b56ec765f9967d397cd` matches `2590105c1e3f`. Subsequent preflights check the full digest against this observation.
- Local size 36,981,025,364 bytes (34.44 GiB), architecture `qwen4exp`, weights `Q4_K_M`. The template fingerprint is in the JSON. Advertised capabilities include completion, vision, tools and thinking. Explicit thinking values were `false`, `"low"`, `"medium"`, `"high"`, `"xhigh"` and `"max"`. The advertised context is 1,048,576 tokens. Usable context, effort behavior and answer quality remain unmeasured.
- The systemd unit specifies KV cache `q4_0`, context 32,768, keep-alive 5m, one model, one parallel request and cloud disabled. The process environment was unavailable. Effective cache behavior, Flash Attention, backend and placement under load remain unknown.
- Ubuntu 26.04.1 LTS, kernel 7.0.0-48-generic, Ryzen 9 7900X3D, B650E Steel Legend WiFi BIOS 4.43. Both AMDGPU devices matched the expected PCI roles. The dedicated Navi 31 had 23.33 GiB free and a 272 W cap. Available RAM was 26.19 GiB, swap used 0 bytes and memory PSI full avg10 0%. CPU sensor maximum 40.75 °C, dedicated edge/junction/memory 34/38/44 °C, integrated edge 39 °C. Kernel and Ollama journal entries were visible. This snapshot checks access only. Recent fault screening is pending.
- Earlier inventory identified an RX 7900 XTX 24 GB, 32 GB DDR5 at 5200 MT/s and automatic cooling. PCI description identifies the GPU family. Exact board variant, RAM speed and fan policy were not independently confirmed this session. The historical reset remains unexplained. Background GPU use affected headroom in Qwen 3.8 runs. Its settings and results remain historical.

## Software and Phase 0 reuse review

At the original Phase 1 implementation, 33 offline tests passed, including the original Phase 0 fixtures, a full simulated CLI run with a spawned sampler, warning checks, partial responses, timeout, cancellation, sensor loss, stop evidence, competing clients, unresolved release and interruption after a boot change. The offline preview uses a streamed exact-answer task (`19 + 23` → `42`), `think=false`, 4,096 context, 512 generation tokens and a 300 s timeout. The five-second idle expiry avoids an explicit unload on uncertain cancellation.

Read-only source review of `BenchmarkQwen3827B` at `e24049b87ff487d4d88086f53fed9f89d56f7d2d`. The new package is independent. No project license file was found. Confirm reuse rights and preserve attribution before copying source or tests.

| Previous files | Decision for this benchmark |
| --- | --- |
| `ollabench/cli.py`, `config.py`, `api.py`, `runner.py` | Keep one CLI, direct HTTP and explicit discovery. Replace editable targets, tag normalization and old mode lists with the exact local build and advertised controls. The old list omits `max`. Keep preflight independent of recovery writes. |
| `hardware.py`, `safety.py`, `monitor.py`, `logs.py` | Reuse the PCI and label mapping, lower hardware caps, per-signal streaks, independent one-second sampler, stale checks and monotonic journal cursors. The core recorded CPU temperature without a CPU stop rule. Verify CPU limits, essential telemetry and recent GPU, kernel and OOM checks before load. |
| `store.py`, `runner.py` | Preserve locking, durable starts, interruption history and previous-boot review. Old error handling could unload after an uncertain disconnect. Require proof of ownership and idleness before unload, then verify release and memory recovery. Stop on ambiguity. |
| `plan.py`, `prompts.py`, `report.py` | Reuse cold/warm comparisons, separate occupancy from allocation, check actual counts, time first visible text and flag reasoning exhaustion. Use versioned synthetic cases, explicit scoring and holdouts. Separate answer, resource and cleanup results. Leave behind campaign scripts, special continuation policies and chat-specific scoring. |
| `tests/test_core.py`, `test_thermal.py`, `test_journal_clock.py`, `test_integration.py` | Adapt fixtures for thresholds, clock jumps, sensor loss and fake streams. Cover partial streams, timeouts, lost watchdog, competing clients, uncertain cancellation, interrupted runs and failed release before enabling inference. |
