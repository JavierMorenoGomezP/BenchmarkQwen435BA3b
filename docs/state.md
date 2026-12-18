# BenchmarkQwen435BA3b | Current state

**2026-12-18 · Phase 1 first load attempted and stopped.** One live smoke request started, but the watchdog reached the sustained Free VRAM stop before a response and complete `/api/ps` placement observation. Answer quality, useful context, repeatability and release remain unknown. No validated profile exists.

## Phase 1 decision

Can the existing build complete one cold exact-answer task within the [resource and recovery gates](protocol.md#phase-1-manual-smoke-test)? Preserve automatic placement and the existing backend. A large on-disk embedding table may be mapped or lazily read. Compare Ollama accounting with actual free VRAM, available RAM, swap and logged offload decisions.

## Phase 1 first test

Run `smoke-20261218T183018.130166Z-00a729c3` used the pinned `qwen4:35b-a3b` digest, Ollama 0.40.21 and the one-request 4,096-context plan. The result was `failed`:

- The server started the llama process and loaded the ROCm backend. Ollama reported 42/42 repeating/output layers offloaded, a 20.6955 GiB ROCm model buffer and a 13.428 GiB lazy-read CPU-mapped embedding tensor. This is strong evidence that substantial loading occurred, but `/api/ps` never produced a verified placement row for the complete request, so `load_observed` remains `false`.
- Free VRAM fell from 23.426 GiB at baseline to 2.988 GiB at the minimum. Available RAM fell by 181 MiB, with no swap activity. Edge/junction/memory temperatures remained 32/37/45 °C and CPU temperature reached 55.25 °C; none approached the protection limits.
- The independent watchdog issued Free VRAM warnings for three consecutive samples and stopped at 6683.310 monotonic seconds. The chat thread ended after 3.749 s with `RemoteDisconnected: Remote end closed connection without response`; no visible text, reasoning or token metrics were received.
- Answer correctness is unknown, not failed: `response.correct` is `null`. Cleanup and idle release are unverified, and no repeat or warm result exists.

The result does not prove an Ollama crash or a GPU/OOM failure. It showed that the original 3 GiB warning gate was crossed during a cold load.

The Free VRAM warning threshold has been reduced from 3 GiB to 2.5 GiB. The critical stop remains at 2 GiB, so the watchdog has a distinct warning tier below 2.5 GiB and a critical tier below 2 GiB. The three-consecutive-sample warning stop and all other protections remain unchanged. This boundary change is being prepared for one new owner-run smoke test only.

Next action: run the offline suite and dry run, then follow the manual commands below. Stop on ambiguous recovery or any fault; do not retry automatically.

The CLI now has a locked one-shot runner, independent sampler, monotonic journal polling, bounded socket cancellation, passive expiry verification and durable per-run evidence. The historical CPU limit was found in `scripts/suites/qwen_bios443.py` at the revision below and is enforced at 85 °C. The CPU manufacturer's published maximum is 89 °C. [AMD 7900X3D specifications](https://www.amd.com/en/products/processors/desktops/ryzen/7000-series/amd-ryzen-9-7900x3d.html)

Offline tests and dry run completed against uncommitted changes on the base revision below. No live Phase 1 run ID or cleanup result exists. The owner will close other clients and use the [manual instructions](../README.md) to run `PYTHONPATH=src python3 -B -m llmbench smoke --run-once` once. Review results before any further experiment.

## External evidence used for this decision

| Source | Match, limitations and implication |
| --- | --- |
| [Ollama tags](https://ollama.com/library/qwen4/tags) and [Q4_K_M build](https://ollama.com/library/qwen4:35b-a3b-q4_K_M) | The explicit Q4_K_M tag showed the local prefix and a packaged draft setting of 4. The listing also showed a different short ID for the floating tag, BF16 and MLX variants. Pin the full installed digest. Keep packaged speculation defaults. |
| [Independent RX 7900 XTX study](https://github.com/ottoineurope/rx7900xtx-llm-benchmarks) and [raw runtime table](https://raw.githubusercontent.com/ottoineurope/rx7900xtx-llm-benchmarks/main/runtime-screen.csv) | Same GPU, Ollama 0.40.21 and Q4_K_M, unspecified exact digest. Mint, 7900X, 64 GB, q8_0 KV, high effort, 131,072 allocated and 58,164 input tokens. Single Vulkan and ROCm observations respectively gave 2,100 and 2,226 prompt tokens/s, 92.6 and 67.7 generated tokens/s and 23.06 and 23.56 GiB peak VRAM. Setup plus execution took 65.5 and 72.9 s. Isolated cold load time is unknown. A backend comparison would require a separate controlled experiment. |
| [Ollama issue 20187](https://github.com/ollama/ollama/issues/20187) | Same Ollama version, tag and Q4_K_M, full digest unknown. A Windows 16 GB CUDA / 32 GB RAM user reported expert spill and a lazy-read 13,428 MiB embedding tensor. Placement and speculative decoding costs depend on the build and hardware. |
| [Linux user report](https://www.reddit.com/r/RackBrains/comments/1yfbfjb/qwen4_benchmark_on_consumer_hardware/) and [llama.cpp issue 34093](https://github.com/ggml-org/llama.cpp/issues/34093) | Both describe 7900 XTX and 32 GB RAM. One reports crashes and memory pressure with llama.cpp Vulkan UD-IQ4_XS at large contexts. Another reports HIP allocation failure with heavier Q6/Q8 builds. These anecdotes support measuring headroom and fault logs. Neither establishes behavior of our Ollama build. |
| [Ollama hardware](https://docs.ollama.com/gpu), [FAQ](https://docs.ollama.com/faq), [thinking](https://docs.ollama.com/capabilities/thinking), [chat](https://docs.ollama.com/api/chat) and [running models](https://docs.ollama.com/api/ps) | ROCm supports this GPU and Vulkan is another path. With Flash Attention, q8_0 and q4_0 cache storage can be roughly half and one quarter of f16, with precision tradeoffs. These ratios concern KV only. Keep the configured cache and confirm actual use from runtime evidence where possible. Use the local advertised boolean false and record counts, timing and residency. |

## Desktop evidence

Base revision `c3a235a39ab25bcfae4492479086f66a6d473aa5` plus uncommitted Phase 0 changes. One host inventory at 17:49:42 UTC, run `preflight-9d3edc1e33c44e31b3556da4b2f896f6`. The ignored JSON is in `.local/`. Four successful metadata calls, one desktop snapshot, zero inference requests. No load or cleanup attempted. No inventory warnings or blockers.

- Ollama 0.40.21 on `127.0.0.1:11434` returned one exact `qwen4:35b-a3b` tag and zero loaded models. The full digest `2590105c1e3ff8b0af8a47323af2ad954b1d4d547ff93b56ec765f9967d397cd` matches `2590105c1e3f`. Subsequent preflights check the full digest against this observation.
- Local size 36,981,025,364 bytes (34.44 GiB), architecture `qwen4exp`, weights `Q4_K_M`. The template fingerprint is in the JSON. Advertised capabilities include completion, vision, tools and thinking. Explicit thinking values were `false`, `"low"`, `"medium"`, `"high"`, `"xhigh"` and `"max"`. The advertised context is 1,048,576 tokens. Usable context, effort behavior and answer quality remain unmeasured.
- The systemd unit specifies KV cache `q4_0`, context 32,768, keep-alive 5m, one model, one parallel request and cloud disabled. The process environment was unavailable. Effective cache behavior, Flash Attention, backend and placement under load remain unknown.
- Ubuntu 26.04.1 LTS, kernel 7.0.0-48-generic, Ryzen 9 7900X3D, B650E Steel Legend WiFi BIOS 4.43. Both AMDGPU devices matched the expected PCI roles. The dedicated Navi 31 had 23.33 GiB free and a 272 W cap. Available RAM was 26.19 GiB, swap used 0 bytes and memory PSI full avg10 0%. CPU sensor maximum 40.75 °C, dedicated edge/junction/memory 34/38/44 °C, integrated edge 39 °C. Kernel and Ollama journal entries were visible. This snapshot checks access only. Recent fault screening is pending.
- Earlier inventory identified an RX 7900 XTX 24 GB, 32 GB DDR5 at 5200 MT/s and automatic cooling. PCI description identifies the GPU family. Exact board variant, RAM speed and fan policy were not independently confirmed this session. The historical reset remains unexplained. Background GPU use affected headroom in Qwen 3.8 runs. Its settings and results remain historical.

## Software and Phase 0 reuse review

33 offline tests passed, including the original Phase 0 fixtures, a full simulated CLI run with a spawned sampler, warning checks, partial responses, timeout, cancellation, sensor loss, stop evidence, competing clients, unresolved release and interruption after a boot change. The offline preview uses a streamed exact-answer task (`19 + 23` → `42`), `think=false`, 4,096 context, 512 generation tokens and a 300 s timeout. The five-second idle expiry avoids an explicit unload on uncertain cancellation.

Read-only source review of `BenchmarkQwen3827B` at `e24049b87ff487d4d88086f53fed9f89d56f7d2d`. The new package is independent. No project license file was found. Confirm reuse rights and preserve attribution before copying source or tests.

| Previous files | Decision for this benchmark |
| --- | --- |
| `ollabench/cli.py`, `config.py`, `api.py`, `runner.py` | Keep one CLI, direct HTTP and explicit discovery. Replace editable targets, tag normalization and old mode lists with the exact local build and advertised controls. The old list omits `max`. Keep preflight independent of recovery writes. |
| `hardware.py`, `safety.py`, `monitor.py`, `logs.py` | Reuse the PCI and label mapping, lower hardware caps, per-signal streaks, independent one-second sampler, stale checks and monotonic journal cursors. The core recorded CPU temperature without a CPU stop rule. Verify CPU limits, essential telemetry and recent GPU, kernel and OOM checks before load. |
| `store.py`, `runner.py` | Preserve locking, durable starts, interruption history and previous-boot review. Old error handling could unload after an uncertain disconnect. Require proof of ownership and idleness before unload, then verify release and memory recovery. Stop on ambiguity. |
| `plan.py`, `prompts.py`, `report.py` | Reuse cold/warm comparisons, separate occupancy from allocation, check actual counts, time first visible text and flag reasoning exhaustion. Use versioned synthetic cases, explicit scoring and holdouts. Separate answer, resource and cleanup results. Leave behind campaign scripts, special continuation policies and chat-specific scoring. |
| `tests/test_core.py`, `test_thermal.py`, `test_journal_clock.py`, `test_integration.py` | Adapt fixtures for thresholds, clock jumps, sensor loss and fake streams. Cover partial streams, timeouts, lost watchdog, competing clients, uncertain cancellation, interrupted runs and failed release before enabling inference. |
