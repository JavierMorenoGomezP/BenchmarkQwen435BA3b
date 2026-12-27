# BenchmarkQwen435BA3b | Current state

**26 December 2026 · Campaign paused after [session 9](#phase-5--final-resident-results).** No profile qualified for unattended correctness. Keep the [64K xhigh candidate](../configs/qwen4.toml) for supervised programming. The session 3 retry has already run. Do not restart the old queue. No new hardware campaign is planned.

See the [application guide](../Qwen4-AI-Context.md), [terminal guide](../Qwen4-Human-Context.md), [WhatsApp design](../Qwen4-WA.md) and local report `.local/handoff/Qwen4Report.pdf`. The [command guide](../README.md#command-guide) maps the recorded experiments to phase names.

## VS Code integration · 26 December 2026

**Current installation.** [LocalAIProg](../integrations/vscode/README.md) v1.1.0 replaces the original Local Qwen4 group in place. The extension ID remains `local-llmbench.qwen4-programming` for upgrades. Select one model in Ask or via **LocalAIProg: Ask About Selection**. The Qwen4 programming configuration is unchanged. The two added profiles use the existing verified loopback Ollama 0.40.26 service, automatic placement, Q4_0 KV setting, temperature zero, seed 7900 and five-second keep-alive. Change the budget and effort via **LocalAIProg: Edit Ollama Profiles** in [the JSON file](../configs/localai-prog.json).

| Ollama target | Tag digest prefix | Weights | Effort | Window / input / output | Basis |
| --- | --- | --- | --- | --- | --- |
| `qwen3.8:27b` | `aaee06c39dcf` | Q4_K_M | medium | 32K / 22K / 8K | Historical Qwen 3.8 handoff from the 0.40.21 installation. The input cap adds 2K spare. |
| `muse-glimmer-1.5:latest` | `3f2693b5ab12` | Q4_K_S | medium | 16K / 10K / 4K | Untested starting point. The installed model supports low through xhigh. The [model card](https://ollama.com/library/muse-glimmer-1.5) gives background only. |

Both new profiles passed local read-only checks of the exact digest, model metadata, advertised reasoning, service configuration and resource monitoring. The shared watchdog and stream parser now accept an explicit pinned target while retaining the original benchmark defaults. The provider keeps one supervised request, no retries and verified recovery before returning an answer. The Ollama input check uses a byte estimate before sending, disables truncation and checks the reported count afterward. All 240 Python tests and ten provider tests passed. A temporary VS Code extension host discovered all three profiles, verified the offline previews and opened the settings file. No model loads, live chats, service changes or new accuracy conclusions.

### Initial Qwen4 provider

Installed the [Qwen4 Programming provider](../integrations/vscode/README.md) v1.0.0 in VS Code 1.151.1. The provider uses the existing local `q4-code` launcher, one text request per approval. Discovery and the offline command do not launch inference. The 64K slot has a 48K rendered input cap and an 8K output allowance including reasoning. Chat history supplied by the editor goes into a labeled text prompt. No tools, resident worker or new listener. Keep the existing Ollama service idle. Its original provider remains separate.

The local service reported Ollama 0.40.26, the pinned Q4_K_M digest and zero loaded models. Its settings specify loopback only, cloud disabled, one slot, one loaded model, 32K context and Q4_0 KV. No service changes. Preflight `preflight-aa1be90cffb141329eaf62161062506f` verified the 64K standalone configuration with 23.41 GiB available RAM, 23.96 GiB free VRAM, zero swap used and the advisory at boot. The model scan peaked at 0.00% full memory PSI avg10.

All 234 Python tests and seven offline provider checks passed. An isolated VS Code extension-host test discovered the model through `vscode.lm.selectChatModels` and verified the offline launcher preview. Live editor inference, multi-turn answer quality and sustained use remain untested. No change to the Phase 5 decision.

## Progress and next decision

| Step | Evidence and decision |
| --- | --- |
| 0 · Inventory | Pinned the installed Q4_K_M build, hardware, runtime and monitoring rules. |
| 1 · Viability | Original Ollama automatic placement stopped on resources in 3/3 attempts. Standalone llama.cpp with the same GGUF, 35 GPU layers and different runtime settings passed at 4K. The standalone results do not validate the Ollama service. |
| 2 · Repeatability | A cold request and two warm requests passed at 4K. Warm calls reused part of the prompt. |
| 3 · Capacity | Short prompts passed at 8K and 16K. Across the standalone short tests 7/7 answers were correct, with 4/5 successful releases. Keep the three prelaunch blocks and earlier 16K recovery timeout in the record. Then 5/5 increasing-input and 5/5 fixed-input requests passed with verified release. These share the same 12 targets. |
| 3 · Placement | Two six-request screens passed. The [confirmation](#placement-test-and-remaining-plan) verified 37 at 32K. One retrieval error ended the 128K series early. |
| 3 · Backend | ROCm won 3/3 pairs at 32K. Both backends passed accuracy and recovery checks. |
| 3 · Drafting | MTP won 3/3 JSON pairs with identical answers, faster generation and a slightly later first token. |
| 3 · Python and English | Python assertions were identical and 10.32% faster by median request time with MTP. Only one English pair finished before a scoring failure. |
| 3 · English v2 | One completed pair had different wording. The next answer copied the source rows. No speed recommendation for prose. |
| 4 · Thinking pilot | Low improved all three answers at the cost of longer waits. |
| 4 · Mega 1 | All four efforts passed 12/12 conditions each. The longest output was 268 tokens. |
| 4 · Mega 2 rehearsal | All 11 workers exited cleanly. The warm requests reused 6,545 tokens each. Three isolated chats exhausted their output budgets. |
| 4 · Mega 2 | Verified all 268 cases and 91 deferred repeats. No repeat fixed an error. |
| 4 · Mega 3 parts 1–3 | Verified 318/318 releases and 190 strict answers. Markdown fences alone accounted for 87 failures. |
| 4 · Mega 3 parts 3Bis and 4 | Verified 75/75 releases and 60 strict answers. The revised import prompt passed 26/26. The 192K run kept 5.79 GiB free. |
| 4 · Mega 3 parts 5 and 6 | 42/54 strict at 256K. Low effort exported all 96 records in one request on 3/3 logs. Off passed 0/12 complete jobs. |
| 5 · Application confirmation | [Part 1](#phase-5--part-1-results) scored 48/60 low, 57/60 xhigh and 4/15 shuffled exports. No profile qualified for Part 2. |
| 5 · Part 1Bis | Xhigh missed one mandatory boundary case and two state cases. Retain the failed qualification and measure resident performance separately. |
| 5 · Part 2 | 8/12 sessions passed recovery. Session 9 answered correctly but recovery timed out. Part 3 did not run. |

## Local evidence

Standalone inventory reports are in `.local/preflight/preflight-<id>.json`. Smoke and repeatability attempts are in `.local/smoke/smoke-<timestamp>-<id>/`, with the run lock at `.local/smoke/smoke.lock`. Each attempt retains its own `inventory.json`. The migration preserved seven run directories and twelve standalone reports. No inference was run.

## Phase 3 · Long-input pilot

The [incident handoff workload](protocol.md#phase-3-part-2--long-input-workload) supports 16K, 32K, 64K, 96K and 128K windows. Target 75% of each slot within one percentage point, then request one ordered JSON array for 12 incidents distributed throughout the input. Require exact answers and matching rendered, reported and evaluated token counts. Keep 1,024 output tokens available and a further 512-token margin. The installed model, 35 GPU layers, q8_0 KV, hardware thresholds and recovery rules are unchanged. Each invocation verifies the files once and uses one fresh worker.

The CLI reports preflight separately and records extra worker RAM, disk and GPU observations about every quarter second while loading and chatting. The full request and key are saved in `workload.json` in the run directory. The template count agreed with the live request. All 76 offline tests passed before the pilot.

### Incident handoff results through 128K

The [five owner runs](evidence.csv) share the same source hashes, pinned installed GGUF and runtime, 35/42 layers on ROCm0, q8_0 KV, thinking off, one fresh worker and one request per size. The worker log, template count and evaluated prompt count agree for each window. No cache reuse. Each response matched the regenerated answer key exactly and ended normally at 358 output tokens. These were the same 12 target records in progressively larger logs. Five successes do not establish reliability on new records or full windows.

| Slot | Run suffix | Incidents | Input tokens | First text (s) | Request (s) | Input tok/s | Output tok/s | Min free VRAM (GiB) | Min available RAM (GiB) | Preflight (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16K | 583abbd8 | 368 | 12,292 | 7.80 | 16.66 | 1,577 | 40.30 | 6.60 | 26.28 | 65.50 |
| 32K | f7f60506 | 743 | 24,579 | 15.75 | 24.94 | 1,562 | 38.82 | 6.40 | 26.27 | 95.39 |
| 64K | 7940e904 | 1491 | 49,161 | 34.36 | 44.35 | 1,431 | 35.71 | 5.89 | 26.20 | 65.84 |
| 96K | 2cca0637 | 2240 | 73,744 | 56.77 | 67.50 | 1,299 | 33.28 | 5.33 | 26.10 | 89.27 |
| 128K | 519eb4bf | 2988 | 98,294 | 82.86 | 94.37 | 1,187 | 31.03 | 4.75 | 26.05 | 65.39 |

- **Latency.** Request time excludes preflight and loading. Readiness took about 2.95 s throughout. The 128K prompt took 82.84 s to process and output took 11.50 s. The largest verified input was 98,294 tokens in a 131,072-token slot. Both allocation and occupancy increased together. The results cannot predict the cost of reserving 128K for short requests.
- **Resources.** GPU KV buffers increased from 191.25 to 1,530 MiB. Worker RSS during chat peaked between 4.98 and 5.23 GiB. Storage reads were 29.84–30.59 GiB during preflight versus 46.6–61.1 MiB per chat. All workers exited with code zero and verified recovery in 3.11–3.81 s. No swap activity, resource warnings or live faults. Peak PSI full avg10 0.14%, CPU 63.875 °C, GPU edge/junction/memory 57/83/70 °C.
- **Power observation.** The configured 272 W cap remained unchanged across 296 watchdog samples. The [AMDGPU power reading and selected cap](https://docs.kernel.org/gpu/amdgpu/thermal.html) are different fields. There were 57 readings above 272 W, all during prompt processing. The 128K run had 30 such samples out of 82 recorded before first text during the request, peaking at 329 W with a sample mean of 257 W. Cause unresolved. Keep the cap and protections in place and review power by phase on the next run.

### Fixed-input comparison results

Owner batch `compare-bd8ecdd6c9d24c6f88ca0309c79cc2a4` ran in descending order in 203.88 s from creation to last sample. All [five manifests](evidence.csv) match the local source hashes at review (base `5e54465` plus comparison changes). Each fresh worker used the [same settings](protocol.md#phase-3-part-3--fixed-input-comparison), the exact regenerated 368-incident fixture, 12,292 evaluated tokens and zero cache reuse. Each produced the same 358-token answer as the 16K pilot, 12/12 correct in order with thinking off. All five exited with code zero and verified recovery in 3.27–4.02 s.

| Slot | Run suffix | First text (s) | Request (s) | Input tok/s | Output tok/s | Min free VRAM (GiB) | Min available RAM (GiB) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 128K | 3a44da30 | 7.96 | 16.76 | 1,546 | 40.56 | 4.76 | 26.90 |
| 96K | 1dcbebdf | 7.75 | 16.49 | 1,587 | 40.88 | 5.34 | 26.90 |
| 64K | 88085822 | 7.75 | 16.49 | 1,588 | 40.81 | 5.90 | 26.95 |
| 32K | 579ef16d | 7.75 | 16.41 | 1,587 | 41.23 | 6.41 | 27.02 |
| 16K | ce21cc5d | 7.76 | 16.39 | 1,585 | 41.37 | 6.60 | 27.06 |

- **Allocation.** From 16K to 128K the GPU KV buffers grew by 1,338.75 MiB and the GPU compute buffer by 548.41 MiB. Together they account for about 1.84 GiB. Request time rose 2.28% and generation rate fell 1.96%. One observation per window cannot distinguish small timing differences from order or cache effects. The 128K worker ran first, took 3.96 s to load versus 1.96 s subsequently and read 78.8 MiB from storage during chat versus 0–7.6 MiB subsequently. Preflight took 75.97 s for the full check and 0.66–2.27 s thereafter. All these checks and loads are excluded from request latency.
- **Occupancy.** At 128K, moving from 12,292 to 98,294 actual input tokens across the two series raised first-text time from 7.96 to 82.86 s and request time from 16.76 to 94.37 s. About 97% of the additional wait preceded first text. Generation fell from 40.56 to 31.03 tok/s. A large allocation is viable here when headroom permits, but sending large histories has a substantial cost. No full-window test or independent accuracy validation yet.
- **Health.** Across 128 watchdog samples there were no resource warnings, fatal faults or swap movement. Existing swap stayed at 496 KiB. Peak memory PSI full avg10 was 0.05%, CPU 60.5 °C and GPU edge/junction/memory 49/74/60 °C. Worker RSS during chat peaked at 5.09–5.46 GiB. GPU busy readings had medians of 96% before first text and 60% during generation. The 272 W cap stayed configured. Prompt samples averaged 240 W with 6/35 above 272 W and peak 309 W. Generation averaged 123 W with 0/45 above and peak 170 W. The split uses first text as an approximation. The cause of the readings above the cap is unresolved.
- **Diagnostics.** In addition to the prior integrated display boot advisory, three nonfatal AMDGPU `svm_range_deferred_list_work` CPU-time messages occurred during loading at 64K, 32K and 16K, about 2.4–2.5 s before chat. The earlier series also had this message. All five workers reported disabling the fused top-k mask because layer 3 was on the CPU and the mask on ROCm0. Record both signals in the placement comparison. Neither observation establishes a bottleneck or a reason to change kernel or power settings.

### Placement test and remaining plan

**Step A1 · 35 versus 36.** Owner batch `placement-1f7d4d26a7f941c1bc9f551d841031ad` took 184.8 s from creation to last sample. The [six runs](evidence.csv) matched the source hashes at review (base `5e54465` plus uncommitted changes), pinned runtime and model hash, prior 32K control `579ef16d`, and the same 12,292-token request. Each used the requested split with lazy CPU embeddings, thinking and MTP off. All six workers evaluated the whole input with no cache reuse, gave the identical correct 358-token answer (12/12 records), exited with code zero and verified recovery in 3.16–3.42 s. These repetitions measure performance on one task.

| Measurement at 32K | 35 layers | 36 layers |
| --- | ---: | ---: |
| Median request time, range (s) | 16.360 (16.336–16.511) | 15.591 (15.573–15.604) |
| Median first visible text (s) | 7.754 | 7.342 |
| Median input / output tok/s | 1,586 / 41.48 | 1,675 / 43.28 |
| Median worker CPU time during chat (thread-seconds) | 65.81 | 60.99 |
| GPU model buffer (MiB) | 16,585.56 | 17,044.05 |
| Minimum free VRAM / available RAM (GiB) | 6.41 / 27.00 | 5.96 / 26.97 |
| Median GPU busy during prompt / generation | 96% / 61% | 96% / 62% |
| Mean sampled GPU power during prompt / generation (W) | 238 / 123 | 236 / 135 |

- **Decision.** The 36-layer worker saved 0.907, 0.746 and 0.787 s in the three pairs. Median request time fell 4.70% (excluding checks and loading), short of 5%. Median thread CPU time fell 7.32% at a cost of 0.45 GiB less free VRAM. Keep 35 as the baseline. The consistent gains and 5.96 GiB minimum remaining at 36 justify testing one more layer against 35. No assumption of equal cost or speedup per layer.
- **Resources.** In 148 watchdog samples no resource warnings, fatal faults, swap movement or measurable full avg10 memory pressure occurred. Existing swap stayed at 496 KiB. CPU peaked at 61 °C, GPU edge/junction/memory at 50/75/62 °C. The configured cap stayed at 272 W. Eight of 42 prompt readings exceeded it, peaking at 307 W. None of 51 generation readings did. Cause unresolved. One nonfatal AMDGPU SVM workqueue message appeared in `c3bc2415`. All six workers logged disabling the fused top-k mask. The extra layer did not remove this fallback.

**Step A2 · 35 versus 37.** Owner batch `placement-6c64794849ba485591ac49f7cefe2d23` took 181.72 s from creation to last sample. All [six attempts](evidence.csv) matched the source hashes at review (base `5e54465` plus local changes), pinned runtime and model, prior control and verified A1 series. All six workers evaluated the same 12,292 uncached tokens, produced the same correct 358-token answer with thinking and MTP off and 12/12 records, exited with code zero and verified recovery in 3.07–3.41 s.

| Measurement at 32K | 35 layers | 37 layers |
| --- | ---: | ---: |
| Median request time, range (s) | 16.445 (16.337–16.497) | 14.686 (14.611–14.701) |
| Median first visible text (s) | 7.753 | 6.942 |
| Median input / output tok/s | 1,586 / 41.16 | 1,772 / 46.24 |
| Median CPU time summed across worker threads (s) | 66.21 | 55.11 |
| GPU model buffer (MiB) | 16,585.56 | 17,502.54 |
| Minimum free VRAM / available RAM (GiB) | 6.41 / 27.03 | 5.51 / 27.03 |
| Median GPU busy during prompt / generation | 96% / 61% | 96% / 66% |
| Mean sampled GPU power during prompt / generation (W) | 239 / 123 | 252 / 150 |

- **Decision.** 37 saved 1.89, 1.64 and 1.76 s in the three pairs and reduced median request time by 10.70%. Generation rate rose 12.33% and worker CPU time fell 16.76%. This clears the screen. The cost was about 0.90 GiB less free VRAM. All six workers still logged disabling the fused top-k mask. The measurements cover a single repeated case. Confirm 37 on fresh data and longer inputs before accepting a common placement.
- **Resources.** No resource warnings, fatal faults or swap movement across 145 samples. Existing swap stayed at 496 KiB. Peak memory PSI full avg10 was 0.02%, CPU 61 °C and GPU edge/junction/memory 50/74/62 °C. The 272 W cap remained configured. Eight of 39 prompt readings exceeded it, peaking at 308 W, versus zero of 51 generation readings. Cause unresolved. One nonfatal AMDGPU SVM workqueue message appeared in the first 35-layer run.

**Final Step A result.** Owner batch `confirm-9b9b4a0bf8b54ca1b7761b70f36ed290` ended after 532.63 s. The [nine runs](evidence.csv) matched the source hashes at review, pinned build, placement and regenerated fixtures. Eight requests passed, one returned incorrect data and the final three were never sent. All nine completed generation without reasoning or prompt reuse, exited with code zero and verified recovery in 3.05–4.01 s. The stopped batch produced no common 32K/128K selection.

| 32K, three matched inputs | 35 layers | 37 layers |
| --- | ---: | ---: |
| Exact responses | 3/3 | 3/3 |
| Median request time, range (s) | 24.91 (24.86–24.94) | 22.41 (22.39–22.54) |
| Median first text (s) | 15.85 | 14.34 |
| Median input / output tok/s | 1,554 / 39.24 | 1,716 / 43.82 |
| Median worker CPU time summed across threads (s) | 98.11 | 82.64 |
| Minimum free VRAM (GiB) | 6.41 | 5.51 |

- **32K.** All six requests returned the 12 requested records correctly. The three pairs used 24,608, 24,626 and 24,598 input tokens. Recomputing the predeclared per-window rule from the individual files gives three wins for 37 by 2.51, 2.40 and 2.45 s. Median latency fell 10.04%. Use 37 for the 32K benchmark only.
- **128K.** Seed 84201 (98,398 tokens) passed at both placements in 94.79 s at 35 and 88.57 s at 37. The next 37-layer request, `3101ee02`, evaluated all 98,386 tokens of seed 84202 and ended normally at 359 output tokens in 88.73 s. It matched 11/12 records. For record 8, `INC-466433`, the ID and service were right. The correct team, minutes and action were cobalt, 50 and rotate. The response gave jade, 120 and rollback, a combination present in two other orders incidents. This is a content error. The same seed never ran with 35 layers, so placement causation is unknown. No accuracy or placement recommendation follows at 128K.
- **Health.** Across 496 samples no resource warnings, fatal faults or swap movement. Minimum available RAM was 26.79 GiB. Free VRAM at 128K reached 4.76 GiB with 35 and 3.86 GiB with 37. Peak PSI full avg10 was 0.01%, CPU 65.375 °C and GPU edge/junction/memory 59/84/72 °C. With the cap still set to 272 W, 92/325 prompt and 0/83 generation readings exceeded it, peaking at 323 W. The cause remains unresolved. One nonfatal AMDGPU SVM workqueue message occurred in `09ed7831`.

### Step B · ROCm wins at 32K

I checked `backend-5bbd517ed380488480b6d0a33520fbc4` against the six manifests, source hashes in `f5a0c50`, regenerated requests, independent rescoring, server logs, sampled power, worker exits and recovery. The [sanitized records](evidence.csv) cover all six attempts. The standalone worker used installed Q4_K_M, 37/42 layers on the 7900 XTX, lazy CPU embeddings, q8_0 KV, Flash Attention, 32,768 context and thinking and drafting off. Both devices used about 17,503 MiB for GPU model buffers and 382.5 MiB for GPU KV. All three pairs evaluated the same uncached inputs (24,608, 24,626 and 24,598 tokens). Each pair returned identical text (355, 358 and 356 output tokens respectively). All 72 record checks passed across 36 distinct targets.

| Three fresh workers per backend | ROCm | Vulkan |
| --- | ---: | ---: |
| Median request time (range), s | 22.43 (22.42–22.52) | 29.22 (29.10–29.65) |
| Median first visible text, s | 14.30 | 20.08 |
| Median prompt / generation, tokens/s | 1,721 / 43.74 | 1,226 / 38.66 |
| Median load / launch to answer end, s | 1.93 / 26.46 | 4.93 / 36.16 |
| Minimum free VRAM / available RAM, GiB | 5.50 / 27.02 | 5.97 / 27.12 |
| Peak CPU / GPU junction, °C | 63.1 / 77 | 64.5 / 74 |

ROCm saved 6.67, 7.13 and 6.80 s per pair. Its median request took 23.2% less time relative to Vulkan. Equivalently, the batch's Vulkan change relative to ROCm is −30.27% time saved. The gap before first text accounts for about 5.78 of the 6.79 s median difference. Vulkan saved about 0.47 GiB of VRAM. Mesa disk shader caching was disabled for the Vulkan child. Startup and first use may include compilation. Warm sessions, other tasks, Ollama service performance and other context lengths remain open.

All six exited zero and verified release in 3.26–4.01 s. No monitoring warnings, swap growth, memory PSI full avg10, SVM errors or new fatal diagnostics. The integrated display boot advisory was unchanged. Both backends logged the fused top-k fallback. The cap setting remained 272 W. Sampled prompt power exceeded it in 7/42 ROCm and 9/59 Vulkan samples, peaking at 297 and 315 W respectively. No decode samples exceeded it (0/24 and 0/28). Sample means before and after first text were 241/153 W on ROCm and 193/90 W on Vulkan. These sparse readings do not establish energy per request or why peaks exceeded the configured cap.

### Step C · JSON drafting results

The owner ran `mtp-7a1f0dea36be4ab0b9eee642e17fc453` on 2026-12-20. The six [evidence rows](evidence.csv) record the installed Q4_K_M weights, ROCm0, 37/42 split, q8_0 KV, 32,768 context, greedy decoding and thinking off. The manifests recorded base `f5a0c50` with local changes. Their source hashes match the benchmark files at `14c75e7`. Rechecked the Step B controls, plans, prompts, answer keys, counts, worker placements, draft logs, power samples and exits. All six responses stopped normally with zero prompt reuse, 12/12 records correct each and identical text within each pair (36 distinct targets, 72 record checks).

| Seed | Input / output tokens | Off, s | MTP 2, s | Saved, s | Accepted / proposed |
| --- | ---: | ---: | ---: | ---: | ---: |
| 84101 | 24,608 / 355 | 22.436 | 19.965 | 2.471 | 214 / 280 |
| 84102 | 24,626 / 358 | 22.572 | 20.122 | 2.450 | 213 / 288 |
| 84103 | 24,598 / 356 | 22.444 | 20.046 | 2.399 | 213 / 284 |

| Metric | MTP off | Up to two draft tokens |
| --- | ---: | ---: |
| Median request time, s | 22.44 | 20.05 |
| Median first visible text, s | 14.32 | 14.94 |
| Median prompt / generation, tokens/s | 1,720 / 43.58 | 1,649 / 69.45 |
| Median load / launch to answer end, s | 2.92 / 27.37 | 2.93 / 24.98 |
| Minimum free VRAM / available RAM, GiB | 5.50 / 26.94 | 4.49 / 26.77 |
| Peak CPU / GPU junction, °C | 62.9 / 77 | 63.4 / 79 |

The model accepted 640/852 proposed tokens (75.12%). Generation sped up 59.35% and median decode time fell from 8.15 to 5.10 s. Initial processing slowed slightly and first text arrived about 0.63 s later. The full request still saved 2.40 s at the median and met the [screening criterion](protocol.md#phase-3-part-7--embedded-drafting-at-32k). The GPU model buffer grew from 17,502.54 to 18,033.82 MiB and the draft context added 42.5 MiB of logged GPU KV buffers. Total minimum free VRAM fell by 1.01 GiB. With drafting there was about 1.49 GiB above the 3 GiB stop at the lowest sample.

Six workers exited zero and verified recovery in 3.21–3.81 s. No monitoring warnings, swap growth, memory PSI full avg10, SVM errors or new fatal diagnostics. The integrated display boot advisory was unchanged. With the configured 272 W cap unchanged, 10/42 ordinary and 15/42 drafting prompt power samples were higher, peaking at 315 and 307 W respectively. No decode samples exceeded it. Mean power before and after first text was 241/153 W without drafting and 256/137 W with drafting. These samples do not establish energy consumption per request.

### Step C · Python passed and English stopped

The owner ran `mtp-tasks-bbcf45285b2545d89f364219ca063718` at base `14c75e7` with local changes. Verified all nine [attempts](evidence.csv) against the source hashes at review, regenerated manifests and prompts, rescored answers, worker logs, draft counters, power samples and exits. All evaluated the complete input without reuse. Eight passed, one failed on content and three never ran. All nine completed normally at the server, exited zero and verified release in 3.11–4.01 s. The entire batch remains stopped.

**Python lookup assertions.** All six requests scored 12/12 with identical text in each pair. The three seeds used 24,638, 24,656 and 24,628 input tokens and generated 339, 342 and 340 tokens respectively. Two-token drafting won 3/3 pairs by 3.17, 2.21 and 2.19 s. It accepted 619/800 proposals (77.38%) and met the [prespecified criteria](protocol.md#phase-3-part-8--python-and-english-output). This supports drafting for the constrained assertion task. No generated code was executed and general programming performance remains unknown.

| Three runs per mode | Off | MTP 2 |
| --- | ---: | ---: |
| Median request time (range), s | 22.02 (21.94–22.83) | 19.75 (19.66–19.81) |
| Median first visible text, s | 14.36 | 14.92 |
| Median prompt / generation, tokens/s | 1,718 / 44.46 | 1,653 / 70.20 |
| Median load / launch to answer end, s | 1.96 / 25.99 | 2.96 / 24.72 |
| Minimum free VRAM, GiB | 5.15 | 4.14 |

**English.** Seed 84101 used 24,628 input tokens. MTP on took 20.57 s (389 output tokens, 69.23 tokens/s, 240/298 proposals accepted) and off took 23.09 s (388 tokens, 44.22 tokens/s). Both passed the marker checks. Sentence six described the same connectivity problem with different wording. Identical-output and three-pair requirements were unmet. No English recommendation follows.

On seed 84102, run `6258fa12` evaluated 24,646 tokens with MTP off and generated 392 tokens in a 23.25 s request. All 12 lines corresponded to the right IDs, services, teams, times and recovery actions. All 12 used inflected verbs such as “rotating” and “rolling back” where the prompt explicitly asked for “rotate” and “rollback”. The original literal score remains 0/12. The prompt asked for both free phrasing and exact labels. A separate offline diagnostic with the new action list recognized all 36 markers across the three English outputs, including 24 literal matches. This does not convert the failure to a pass or complete the missing comparisons.

**Resources.** Minimum available RAM was 26.92 GiB and minimum free VRAM was 4.14 GiB. CPU and GPU junction peaks were 64.4 and 82 °C. There was no swap growth, full memory PSI avg10, watchdog warning or fatal diagnostic. Three nonfatal AMDGPU workqueue CPU-time notices appeared in the Python block. The configured cap remained 272 W. Sampled power exceeded it on 32/126 prompt samples and 0/62 decode samples, with a 308 W peak. The ninth worker recovered in 3.51 s.

### Step C · English v2 results

The owner ran `mtp-prose-60a001b7432249fe85748987443615af` with local changes on base `14c75e7`. Verified the three [attempts](evidence.csv) against their source hashes at review, regenerated prompts, answer keys, previous controls, logs, draft counts, watchdog samples and exits. Three of six requests ran. Two passed all 12 marker checks and one failed the [one-sentence requirement](protocol.md#phase-3-part-9--english-v2). All three had thinking off, evaluated the entire prompt with zero cache reuse and ended normally at the server.

| Seed | Drafting | Input / output tokens | First text, s | Request, s | Output tokens/s | Marker checks |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 84101 | 2 | 24,690 / 381 | 14.97 | 20.27 | 71.74 | 12/12 |
| 84101 | Off | 24,690 / 360 | 14.37 | 22.47 | 44.35 | 12/12 |
| 84102 | Off | 24,708 / 392 | 14.41 | 23.29 | 44.04 | 0/12 |

The single pair completed 2.20 s sooner with drafting, which accepted 233/296 proposed tokens (78.72%). First text took 0.60 s longer. The drafted answer contained 21 extra tokens and all 12 lines differed in wording. This misses the three identical-pair requirement. Leave prose performance inconclusive. The JSON and Python findings stand for their respective tasks.

For `ffe2231f`, the 12 output lines matched the 12 requested source rows byte for byte and in order. Each included the incident description, a separate recovery sentence and an action label. The extra periods violated the one-sentence contract. The literal-record count requires a valid sentence too, so it was zero despite the literal action names. This is a format failure with successful retrieval. It occurred with MTP off. No matching drafted request ran for this seed.

All workers exited zero and verified release in 3.31–3.51 s. Minimum free VRAM was 4.12 GiB with MTP and 5.13 GiB without. Minimum available RAM was 26.99 GiB. No swap growth, watchdog warning or fatal diagnostic. Peak full PSI avg10 was 0.13%, CPU 64.75 °C and GPU junction 78 °C. One nonfatal AMDGPU workqueue CPU-time notice appeared. With the cap set to 272 W, 12/42 prompt samples and 0/23 decode samples were higher, peaking at 303 W.

### Phase 4 · Thinking pilot results

Reviewed the owner's `thinking-25a06afcf347488a823018a154e7bd0d` [six workers](evidence.csv). Manifests recorded base `14c75e7` with local changes. Their source hashes match `5f36ea8`. Rechecked the [pilot](protocol.md#phase-4--thinking-pilot) plans, identical user inputs within pairs, answer keys, responses, effort evidence, draft counts, placement and exits. All six ran with the installed Q4_K_M GGUF on standalone llama.cpp 59b716523, ROCm0, 37/42 layers, lazy CPU embedding reads, q8_0 KV, MTP depth two, 32K allocation, temperature zero and a 2,048-token output budget. Each prompt had only 176–197 tokens, with zero cache reuse.

| Measurement | Off | Low |
| --- | ---: | ---: |
| Exact answers | 0/3 | 3/3 |
| Inventory, Python, schedule fields correct | 1, 3, 0 of 4 each | 4, 4, 4 of 4 each |
| Median first visible text | 0.73 s | 3.99 s |
| Median request time | 1.23 s | 4.36 s |
| Request range | 1.18–1.24 s | 3.99–7.57 s |
| Generated tokens across three requests | 87 | 930 |

Off reported −71 remaining stock and zero rejected transactions. The rules give 9 remaining and two rejections. It identified the oldest cache key as 4 instead of 7 and missed all four schedule times. Low corrected all fields. Low took 3.56 times as long by median request time. Its total includes reasoning and visible output. The server provided no separate reasoning token count. Low merits further testing on multi-step tasks. These three short examples give no estimate of long-document accuracy.

All six exited zero and verified release in 3.21–3.83 seconds. Minimum free VRAM was 4.15 GiB and minimum available RAM 26.90 GiB. No swap growth, watchdog warning or fatal diagnostic. Peak full PSI avg10 was 0.02%, CPU 62 °C, GPU junction 54 °C and GPU power 124 W. One nonfatal AMDGPU workqueue notice appeared in the last run.

### Conservative matrix preflight stop

At revision `da72c48`, batch `mega-693edb48fc654c86b401eb2aa702f30c` stopped before model file verification. Its [only attempt](evidence.csv) recorded one creation event, zero samples, no worker and **0/48 chats**. The later matrix covered the first 12K / 20% / off condition. Two subsequent invocations stopped at the history check because the new preflight record displaced the last of the six expected pilot paths. No inference or release occurred.

The same-boot kernel journal showed the integrated GPU initializing at +6.852102 s and the exact priority-4 display REG_WAIT at +7.044013 s, 0.192 s later. At the first check this event was only about 58 seconds old. It correctly failed the 120-second age rule. A later read-only scan found that single advisory and zero blocking faults. No evidence implicated the RX 7900 XTX or the requested context. Keep the existing journal rules.

The CLI now verifies the exact stopped summary and its four artifacts alongside the six pilot runs. It waits until 135 seconds of uptime on fresh boots before starting the first preflight. A new invocation starts at case 1 and retains the prior failure. Any newer attempt still requires review.

### Conservative matrix through case 22

Reviewed `mega-74d56720d9ec473ba478e252029cee26` on base `da72c48` with local changes. All 23 [attempts](evidence.csv) matched the source hashes at review. Rechecked the plans, rendered counts, zero reuse, generated answers, drafting, placement, exit events and recovery. Over 40.0 minutes, 22 chats completed across every 12K cell, 16K at 20% and 40%, then 16K at 60% for low and high. All 22 answers were exact (88/88 durations and 66/66 calculations). Off and xhigh have five results each, low and high six each. The same four target incidents recur, so this is a partial screen with no quality winner.

Every completed worker exited zero with verified release. Minimum free VRAM was 4.76 GiB and available RAM 26.84 GiB. No swap increase or watchdog warnings. Peak CPU 62.125 °C, GPU junction 77 °C, GPU memory 61 °C and full PSI avg10 0.08%. GPU power peaked at 303 W with 12/116 request samples above the configured 272 W cap. These readings were not the stop trigger.

GPU memory began at 42 °C. Its fixed idle limit was therefore 52 °C. End-of-rest readings reached 52 °C by case 10. Case 22 took 100.1 s to cool and its final samples fluctuated between 52 and 53 °C. Case 23 inventory measured 52 °C and the first watchdog sample measured 53 °C. CPU 41.625 °C, GPU edge 41 °C and junction 46 °C all met their idle limits. The single reading stopped dispatch. No worker launched or answer was attempted for case 23. This provides no evidence of an xhigh or context capacity failure.

### Case 23 memory pressure stop

The owner's continuation `mega-174e4289b8dc4b0d9ece40b808fcb690` carried forward the exact 22 rows and stopped in [preflight](evidence.csv). Verified the manifest hashes against the source before this fix, the earlier prompt anchor, both digests, the single creation event and zero samples, loads or chats. The check took 59.18 s and the process read 25.74 GiB from storage. Immediately afterward, full memory PSI avg10 was 51.32% against a 20% critical threshold. Available RAM was 27.76 GiB and free VRAM was 23.96 GiB. CPU was 43.625 °C and GPU memory 38 °C. The stop preceded the cooling check.

PSI measures time stalled under memory pressure. A high recent average can coincide with ample available RAM at the end of the scan. Reading the 33.60 GiB file through the page cache may have caused reclaim stalls. No pre-scan PSI was available for that attempt. There was no matching OOM, I/O failure or GPU reset in the journal around the stop. The same boot later logged a normal system reboot sequence.

Changed the large model verification to aligned direct reads with a 4 MiB buffer. On the subsequent boot, desktop preflight `preflight-cd37ac6c6e764086aa65d20c6700b360` verified all 36,078,191,648 bytes at the pinned digest. Across 39 samples peak full memory PSI avg10 was 0.00%, minimum available RAM 25.85 GiB, and swap-in and swap-out stayed zero. Environment checks matched the first 22 cases. The different boot and cache state limit causal conclusions. Direct verification may change cold load times. Keep the two sessions separate when comparing timings.

### Mega 1 results

The owner completed `mega-8f2a3a7b614c4a16a1559798e2dd9409`. Rechecked the [26 new workers](evidence.csv) against the plans, source hashes at review, fixture keys, prompt counts, draft counters, resource records and exit events. The first 22 rows exactly match the earlier batch. Cases 23–48 took 22 min 50 s. The two productive sessions took 62 min 51 s combined, including 46 min 20 s of after-release rest. The prelaunch stops remain in the history and contributed no answers.

All 48 responses were exact, with 192/192 individual durations and 144/144 calculations. One fresh worker per chat, zero prompt reuse, 37/42 layers on ROCm0, installed Q4_K_M weights, lazy CPU embeddings, q8_0 KV, MTP depth two, temperature zero. There were 413,064 input tokens and 8,632 generated tokens including reasoning. The first 22 responses used the older cooling rule. The continuation used 30-second minimum rests. Four of its last 11 gaps took more than 30.5 s, the longest about 43 s. Load and thermal comparisons across sessions have different cache and cooling conditions.

| Effort | Exact | Median first visible text | Median request | Request range | Median generated tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Off | 12/12 | 4.32 s | 5.09 s | 2.87–12.54 s | 60 |
| Low | 12/12 | 5.98 s | 6.70 s | 4.02–14.48 s | 184.5 |
| High | 12/12 | 6.57 s | 7.32 s | 4.26–15.32 s | 248 |
| Xhigh | 12/12 | 6.96 s | 7.70 s | 4.25–15.49 s | 256 |

Off won on latency at all 12 matched cells. All inputs asked about the same four incidents, so these are repeated checks of a narrow task. The earlier thinking pilot found low valuable for harder logic. Mega 1 alone cannot rank reasoning quality.

| Window | Median request | Median prompt tok/s | Median generation tok/s | Min free VRAM |
| --- | ---: | ---: | ---: | ---: |
| 12K | 5.33 s | 1,547 | 77.9 | 4.76 GiB |
| 16K | 6.60 s | 1,623 | 76.5 | 4.77 GiB |
| 24K | 8.69 s | 1,653 | 75.1 | 4.65 GiB |
| 32K | 10.79 s | 1,666 | 74.3 | 4.51 GiB |

At 20%, 40% and 60% fill the respective median request times were 4.96, 7.28 and 10.31 s. Input grew with both window and fill, from 2,461 to 19,666 tokens. Most of the extra time preceded visible output. The earlier fixed-input comparison better isolates allocation costs. Generated lengths ranged from 47 to 268 tokens despite a 4,096-token allowance. Median load was 1.95 s, maximum 24.04 s. Median release time was 3.47 s. Total chat time was 6 min 10 s. Longer output and repeated use of the same worker merit separate tests.

All 48 workers exited zero and verified release. Minimum available RAM was 26.84 GiB, minimum free VRAM 4.51 GiB. No peak swap increase or watchdog warnings. Peak memory full PSI avg10 was 0.08%, CPU 64.5 °C, GPU edge 57 °C, junction 81 °C and GPU memory 68 °C. With 272 W configured, 51/310 samples before visible output and 0/40 later samples exceeded the cap. Peak sampled GPU power was 309 W. The earlier interval can include reasoning. The readings alone cannot establish sustained power or energy consumption.

### Mega 2 rehearsal results

The owner completed `mega2-short-92367642b5894484ac3ee7a4a6d58e5a` with VS Code open. All [11 cases](evidence.csv) finished in 19 min 26 s including a 39.7 s first preflight and 8 min 36 s of chat time. The only queued recheck, case 1, was skipped under the 20-minute limit. The live retry path remains untested. All 11 workers exited zero and verified release. The rehearsal exercised every window, fill, effort, task and configuration. It used different seeds from the full run.

| Case | Window and input | Task and effort | Request time | Result |
| --- | --- | --- | ---: | --- |
| 1 | 16K 20% | Ledger off | 3.2 s | 2/6 fields correct |
| 2 | 16K 85% | Trace high | 31.6 s | All 1,664 tokens spent before visible text |
| 3–6 | 32K 40% | Ledger low | 23.9–29.4 s | 6/6 in all four configurations |
| 7 | 32K 60% | Export off | 39.3 s | 94/96 correct, two missing IDs and one extra |
| 8 | 48K 75% | Ledger high | 55.5 s | 6/6 correct |
| 9 | 64K 85% | Trace xhigh | 106.8 s | All 4,096 tokens spent before visible text |
| 10 | 16K 40% | Resident ledger off | 18.7 / 15.1 / 15.1 s | All three failed strict JSON and contained wrong values |
| 11 | 24K 40% | Export low | 123.5 s | All 8,192 tokens spent before visible text |

Rescoring visible answers against the regenerated keys reproduced every score. Across 13 chats there were five exact, five completed wrong and three length stops. The seven primary cases yielded two exact answers. The three extra successes repeated the same ledger in different configurations. This sample cannot rank efforts or establish a context limit. The exhausted budgets are important application outcomes. Keep the original caps and scoring for paired comparisons.

At 32K/40% with low effort, baseline, MTP disabled, 35 layers and F16 KV respectively generated 70.9, 45.0, 56.2 and 68.2 tokens/s and left at least 4.51, 5.52, 5.40 and 4.22 GiB free VRAM. All used 13,105 input tokens. Generated lengths varied from 990 to 1,291 tokens, so the fastest single completion with F16 does not establish a speed advantage.

**Case 10.** This was one worker with MTP and thinking off, a cold request and two identical warm prompts. Each warm chat reused 6,545 of 6,549 tokens. First visible text fell from 3.90 s to 0.08 s. The previous console showed only the final chat's 697 generated tokens and first-text time. Cold generated 681 and both warm chats generated 697 each. All returned prose and fenced JSON despite the bare JSON requirement, scoring 0/6 each. Inspecting the embedded objects separately gives 3/6, 4/6 and 4/6. Final stock was 43 cold and 33 both times warm, against 40 expected. Both warm answers were identical. Keep strict scores unchanged.

GPU memory governed the waits. Case 9 peaked at 83 °C junction and 70 °C memory, compared with 75 °C and 68 °C in case 10. After case 9 GPU memory reached 59 °C at 70 s and rebounded to 60 °C during preflight. The 91 s reading was cumulative, adding about 21 s. The next waits lasted 30 and 71 s between requests and 110 s after release. Case 11 also needed about 11 s more before loading. No excessive heat stop occurred.

Across 1,128 watchdog samples, available RAM stayed at or above 24.69 GiB rounded and free VRAM at or above 3.82 GiB rounded. Zero swap usage, zero full memory PSI avg10, no resource warnings or fatal events. CPU peaked at 62.1 °C, iGPU 52 °C, GPU edge 58 °C and sampled power 316 W. The isolated boot display advisory and one nonfatal AMD SVM workqueue message in case 3 were recorded. VS Code's impact on timing and headroom cannot be isolated without a paired run. These observations support proceeding with other applications closed.

### Mega 2 results

The owner completed `mega2-full-a1bb69d3c969496f9f8aeeb9c493970d` under the [protocol](protocol.md#phase-4--mega-2). Its summary SHA-256 is `11650726bbf2d7fab68ee02aa574656b5fed8dc8e33a8be181f3cf3daf22ff13`. The first 234 rows match `mega2-full-2fc552c947bc45d89047abf306280f94`. Original case 235 scored 6/7 and exited zero. RAM and VRAM returned, but 460 KiB of net swap prevented verified release. It remains a separate failed attempt. After review and a new boot the authorized repeat scored 6/7 again with verified release. All 91 deferred rechecks ran. The two benchmark sessions took 10 h 49 min combined, excluding the gap between boots.

Verified the stopped batch, ordered plan, worker fingerprints, fixture text, regenerated answer keys, scores and retry queue. The [ledger](evidence.csv) groups primary cases by task and effort. The 268 first-pass cases include 260 primary comparisons, six configuration variants and two three-chat resident cases. Of 268 cases, 102 were exact, 93 completed with errors and 73 reached the output limit. The scored data contain 272 initial chats plus 91 rechecks. The original failed attempt is additional. Count only the 260 primary comparisons when comparing efforts. There are 52 distinct synthetic prompts, including 40 ledger and trace prompts. Reused prompts and small cells limit generalization.

| Effort | Ledger exact /25 | Trace exact /25 | Export exact /15 | All exact /65 | At limit /65 | Median request | Median ledger and trace request |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Off | 0 | 0 | 0 | 0 | 2 | 15.18 s | 12.23 s |
| Low | 20 | 17 | 0 | 37 | 15 | 31.45 s | 26.98 s |
| High | 18 | 15 | 0 | 33 | 26 | 53.20 s | 43.02 s |
| Xhigh | 10 | 17 | 0 | 27 | 30 | 53.19 s | 41.91 s |

- **Quality.** Across primary cases, 97 exact, 90 completed wrong and 73 at budget, including 71 with no visible text. Low solved 37/50 ledger and trace cases, 30/40 after deduplicating prompts. It returned all 50 in the required schema and matched 296/325 fields. High solved eight of the 13 low mistakes but missed 12 that low solved. For these two tasks high was exact on 33/39 non-exhausted answers, with 11 additional length stops. No general accuracy claim follows. Off passed the narrower Mega 1 task but missed these harder computations even with valid JSON on 43/50.
- **Export.** All 45 reasoning runs used the entire 6,272–8,192 allowance without visible text. Off returned visible text 15/15 times, including two truncations. Some outputs contained duplicate keys, surrounding text or invented IDs. At best 94/96 records passed strict scoring. Approximately half of all primary chat time went to exports. Test smaller chunks and deterministic validation separately.
- **Repeatability.** All 91 cold, same-input rechecks at temperature zero reproduced the identical visible answer, costing about 2 h 9 min with waits. Never count them as independent accuracy evidence. Prefer an independently verified change of approach to an identical repeat.

| Window | Low exact on ledger and trace | Low median request on those tasks | Lowest free VRAM across primary cases | GPU KV buffers including draft |
| --- | ---: | ---: | ---: | ---: |
| 16K | 7/10 | 19.8 s | 4.77 GiB | 212.5 MiB |
| 24K | 8/10 | 24.5 s | 4.62 GiB | 318.8 MiB |
| 32K | 7/10 | 27.4 s | 4.48 GiB | 425 MiB |
| 48K | 9/10 | 39.1 s | 4.17 GiB | 637.5 MiB |
| 64K | 6/10 | 46.9 s | 3.80 GiB | 850 MiB |

At 20/40/60/75/85% fill, low solved 7/7/9/6/8 of ten ledger and trace requests respectively. Their median times rose from 19.2 to 41.5 s. Across all efforts the same tasks had 1/3/5/6/11 length stops per 40 cases at those fills. High occupancy can reduce the output allowance. Different target lengths change the input examples. With identical prompt and effort, all 44 groups shared the same visible output across allocations, including 12 groups without visible text. Comparing largest to smallest allocation within each group, median relative request time increased 0.2% and median free VRAM fell 0.45 GiB. Maximum actual prompt was 55,731 tokens.

**Configuration.** In paired low ledger checks at 16K and 32K, 37 layers, Q8_0 and MTP 2 generated 74.7 and 72.4 tokens/s. Disabling MTP gave 47.4 and 45.8 and recovered 0.93–1.01 GiB. Using 35 layers gave 62.0 and 60.1 and recovered 0.90 GiB. F16 KV gave 77.0 and 74.6 and cost 0.23–0.29 GiB. At 32K the baseline and no-MTP answers scored 5/6 while 35 layers and F16 scored 6/6. Two pairs cannot establish quality superiority. Resident off-effort workers reused 6,567 and 13,094 prompt tokens. First text fell from 3.88 and 7.35 s to about 0.08 s. None of the six resident answers were exact.

**Hardware.** All 359 scored workers exited zero and verified release. Across 38,677 watchdog samples there were no warnings, fatal faults, swap usage or full memory PSI avg10 activity. Minimum available RAM was 26.42 GiB. Peaks were CPU 71.9 °C, iGPU 53 °C, dGPU edge 59 °C, junction 83 °C and memory 74 °C. Peak sampled GPU power was 331 W with a configured 272 W cap. In first chats with visible answers 831/7,355 samples before text and 0/1,501 later samples exceeded the cap. This does not measure sustained power. Nonfatal SVM workqueue and desktop cursor messages were logged. Mega 2 stops at the 3 GiB warning. The separate 2 GiB critical floor was never approached in this series.

### Mega 3 results

The owner ran parts 1–3 on the installed Q4_K_M model with the standalone ROCm0 worker. See [grouped results](evidence.csv), [pinned summaries](../configs/phase4m3_limits.json) and the [protocol](protocol.md#phase-4--mega-3). Checked the saved plans, hashes, expected answers, worker exits and recovery. The runs processed 11,780,894 input and 463,897 generated tokens including reasoning over 9 h 59 min 45 s of combined part time. The same examples recur across conditions. These counts describe the workload and cannot estimate general coding accuracy.

| Part | Elapsed | Strict JSON exact | Exact allowing one JSON fence | Budget spent before visible text | Min free VRAM |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 · Context | 3 h 11 min | 51/90 | 80/90 | 2 | 4.76 GiB |
| 2 · Configuration | 3 h 19 min | 57/108 | 93/108 | 0 | 3.26 GiB |
| 3 · Reasoning | 3 h 30 min | 82/120 | 104/120 | 10 | 3.79 GiB |
| Total | 10 h | 190/318 | 277/318 | 12 | 3.26 GiB |

**Formatting.** An application parsing the entire response as JSON could use 190 exact answers. Of the 96 Python import replies, 88 used one Markdown json code fence and 87 of those contained the exact object. One gave 1440 instead of 1456. The eight bare replies were exact. This explains the 0/66 strict import score across parts 1 and 2 and why the original 192K check blocked. The diagnostic applies the same strict scorer inside a single whole-answer fence. All official scores remain unchanged. After accounting for those 87 formatting failures, 29 responses still had other errors and 12 hit the output limit.

**Machine.** All 318 workers exited cleanly and released memory. Across 35,824 samples there were no recorded resource warnings or new blocking faults. Available RAM stayed at or above 26.62 GiB with no sampled swap increase or full memory PSI avg10 pressure. Peak CPU was 74.75 °C, GPU edge 59 °C, junction 84 °C, memory 74 °C and iGPU 54 °C. Nine SVM messages were nonfatal. GPU power readings exceeded the reported 272 W cap in 2,495 of 35,824 samples and peaked at 345 W. The logs do not explain this difference or establish sustained draw at the peak.

#### Part 1 · Allocating space versus filling it

At low effort, 35 layers, Q8_0 KV, MTP off and 4K output, the same 15 inputs around 32K gave identical visible answers at all three window sizes. Each group scored 10/15 strict and 15/15 with fence diagnosis. Median requests took 39.3, 39.4 and 39.3 s. Minimum free VRAM for those groups fell from 5.90 to 5.34 to 4.76 GiB. Reserving extra space cost memory without a measurable speed benefit here.

| Window | Input at 75% | Median request | Exact cache traces | Exact 12-record audits | Strict total | Allowing one fence |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 64K | 48K | 54.9 s | 4/5 | 5/5 | 9/15 | 14/15 |
| 96K | 72K | 76.9 s | 3/5 | 5/5 | 8/15 | 13/15 |
| 128K | 96K | 106.3 s | 0/5 | 4/5 | 4/15 | 8/15 |

The largest evaluated prompt was 98,374 tokens. At 96K input, median time to first visible text among responses with text was 96.6 s. The audit task held up better than cache reasoning, with 359/360 correct records across all 30 audits. Part 2 solved a different 96K trace under all six configurations. This rules out a universal failure threshold at 96K. Prefer an input near 32K for the tested reasoning tasks when possible and validate larger inputs per workload.

#### Part 2 · Placement and KV cache

Each configuration saw the same 18 cases. The KV type affects the runtime cache. The installed model weights stayed fixed. MTP 2 uses two-token speculative drafting.

| GPU layers / KV / MTP | Strict | Allowing one fence | Median request | Median generation tok/s | Min free VRAM GiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| 35 / Q8 / off | 12 | 18 | 43.3 s | 38.0 | 4.77 |
| 37 / Q8 / off | 10 | 16 | 39.2 s | 42.1 | 3.87 |
| 35 / Q8 / 2 | 9 | 15 | 33.9 s | 57.7 | 3.26 |
| 35 / Q4 / 2 | 7 | 13 | 33.2 s | 58.0 | 4.02 |
| 33 / Q8 / off | 8 | 14 | 50.2 s | 30.8 | 5.89 |
| 33 / Q4 / off | 11 | 17 | 53.5 s | 28.1 | 6.50 |

35/Q8/off had the strongest results in this small comparison. Drafting accelerated generation but 35/Q8/2 came within 0.26 GiB of the 3 GiB stop. Keep 33/Q4/off for the larger-window capacity test. It left the most room with 6/6 exact traces and 5/6 exact audits. Five configurations missed the same incident in the 96K audit. The data are too sparse to attribute this error solely to KV quantization.

#### Part 3 · Effort and output at 64K

Each row below describes the same 12 prompts per output allowance using 37 layers, Q8_0 KV and MTP 2. A budget includes reasoning before visible text.

| Effort | Output K | Strict exact /12 | Allowing one fence /12 | Budget stops | Median request |
| --- | --- | --- | --- | --- | --- |
| low | 4, 8, 16 | 8, 8, 8 | 11, 11, 11 | 0, 0, 0 | about 25 s |
| high | 4, 8, 16 | 3, 7, 8 | 6, 10, 11 | 5, 1, 0 | about 61 s |
| xhigh | 4, 8, 16, 32 | 7, 11, 11, 11 | 8, 12, 12, 12 | 4, 0, 0, 0 | about 35 s |

Low used at most 1,384 tokens, high 9,504 and xhigh 7,634. All xhigh answers were byte-identical across 8K, 16K and 32K. Low/4K and xhigh/8K both solved all three pinned Mega 2 examples. Keep low/4K for the controlled capacity study. Xhigh/8K is promising for harder tasks at 64K, with only 12 examples and no matching large-input evidence.

#### Part 3Bis · Revised instructions at 128K

The owner ran 15 requests in 46 min 34 s, with 13 strict passes. The three matched import prompts and one previously missed audit now passed with the same data and revised instructions. Across all examples, imports passed 6/6 and audits 5/5. Traces passed 2/4, with one wrong calculation and one 4,096-token limit before visible text. The 33-layer configuration with Q4_0 K/V and MTP off retained 6.49 GiB minimum free VRAM. All requests used low effort. The same settings continued into part 4.

#### Part 4 · 192K

The 60 requests took 3 h 49 min 33 s. There were 47 strict passes, 10 wrong answers and three budget stops before visible text. No Markdown fences appeared in either new part. All four failed controls from part 2 passed with the revised instructions in 3Bis. This supports retaining the new wording, with limited evidence for generalization beyond these fixtures.

| Input target | Imports | Cache traces | Audits | Strict total | Median prompt tok/s | Median generation tok/s | Median request |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8K | 4/4 | 3/4 | 4/4 | 11/12 | 1,410.5 | 31.5 | 24.5 s |
| 48K | 4/4 | 0/4 | 3/4 | 7/12 | 1,341.6 | 25.2 | 63.6 s |
| 96K | 4/4 | 2/4 | 4/4 | 10/12 | 1,131.2 | 19.0 | 125.0 s |
| 144K | 4/4 | 2/4 | 3/4 | 9/12 | 972.8 | 15.2 | 204.2 s |
| 163.2K | 4/4 | 3/4 | 3/4 | 10/12 | 919.9 | 14.0 | 230.7 s |

The largest evaluated prompt was 167,187 tokens. At 85% occupancy, median prompt processing alone took 181.1 s. The nine matched 96K inputs produced identical visible output, including one empty answer at the limit, at both 128K and 192K. Both groups scored 7/9 with a median of 126.4 s. The larger allocation consumed about 0.70 GiB more VRAM. The same incorrect trace and budget stop persisted.

The model followed imports in 20/20 cases but solved only 10/20 cache traces. Trace errors often involved the hit, miss and eviction counts. All three failed audits involved the same seed. The 20 audits recovered 225 of 240 requested records including a 12-record loss from one budget stop. Four examples per task at each size give too little evidence for a reliable cutoff. In particular the 48K dip does not establish that adding more input improves reasoning.

**Resources.** All 75 workers exited with code zero and verified recovery. The 16,468 watchdog samples contained no warnings or faults. Minimum available RAM was 26.50 GiB and minimum free VRAM was 5.79 GiB. No sampled swap growth or full memory PSI avg10 pressure. Peak temperatures in °C were CPU 68.6, GPU edge 64, junction 85, memory 78 and integrated GPU 56. GPU memory was the hottest sensor selected at all 311 cooling checks. Six part 4 post-release waits reached 120 s. All ended at or below 60 °C. Eight nonfatal SVM messages were recorded.

The configured cap stayed at 272 W. There were 1,987 higher power samples, peaking at 375 W in 3Bis and 366 W in part 4. The highest estimated rolling 60-second average was 264.3 W, using linear interpolation between adjacent watchdog samples within each worker. This measures driver telemetry and cannot establish instantaneous board draw.

#### Part 5 · 256K

The owner ran 54 cold requests in 4 h 15 min 15 s with 33/42 GPU layers, Q4_0 K/V, MTP off, low effort and a 4K generation budget. The weight build stayed Q4_K_M. The worker reported 1,440 MiB of GPU KV buffers and 360 MiB of CPU KV buffers. Minimum free VRAM was 5.055 GiB and available RAM was at least 26.42 GiB. One trace spent all 4,096 tokens before visible text, 11 completed with wrong answers and 42 passed. All replies with visible text were free of the earlier Markdown wrapper.

| Target input | Imports | Cache traces | Audits | Strict total | Median prompt tok/s | Median generation tok/s | Median request |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8K | 3/3 | 2/3 | 3/3 | 8/9 | 1,367.1 | 32.3 | 23.3 s |
| 64K | 2/3 | 2/3 | 2/3 | 6/9 | 1,265.5 | 22.9 | 86.5 s |
| 96K | 3/3 | 1/3 | 3/3 | 7/9 | 1,133.0 | 19.0 | 126.5 s |
| 128K | 3/3 | 2/3 | 2/3 | 7/9 | 1,022.8 | 16.4 | 192.6 s |
| 192K | 3/3 | 2/3 | 3/3 | 8/9 | 855.1 | 12.5 | 284.3 s |
| 217.6K | 2/3 | 2/3 | 2/3 | 6/9 | 801.7 | 11.4 | 339.4 s |

The largest evaluated prompt was 222,924 tokens, about 85% of 262,144. That import example passed. Median prompt evaluation in the last group took 277.0 s and the slowest request took 578.1 s. The nine matched 96K prompts at 128K, 192K and 256K produced identical visible replies and generation counts, including the same empty answer. Each group scored 7/9. Median time stayed within 0.1 s of 126.4 s. Minimum free VRAM in those groups fell from 6.49 to 5.79 to 5.06 GiB. All nine matched 8K answers were also unchanged between 192K and 256K.

Imports scored 16/18, audits 15/18 (209/216 records) and cache traces 11/18. Both import failures and all three audit failures involved seed 34002. In one import answer the selected rate was wrong. In another the rate was right but both computed results were wrong. Three examples per task at each size cannot support a sharp accuracy cutoff.

#### Part 6 · Complete 96-record exports

The owner ran 150 requests in 3 h 37 min 26 s at 64K, 37/42 layers, Q8_0 K/V and MTP two. Each strategy processed the same three 24K logs. Each slice received the entire log with a different requested range. All calls were cold and uncached. A job passes only when every required slice is exact. Times below are medians across the three jobs of summed request seconds, excluding checks, loading, release and cooling. The total output allowances differ across strategies.

| Effort | Calls × records | Strict calls | Correct records | Exact jobs | Median seconds/job |
| --- | ---: | ---: | ---: | ---: | ---: |
| Low | 1 × 96 | 3/3 | 288/288 | 3/3 | 78.7 |
| Low | 4 × 24 | 11/12 | 264/288 | 2/3 | 125.0 |
| Low | 8 × 12 | 23/24 | 276/288 | 2/3 | 189.9 |
| Low | 12 × 8 | 34/36 | 272/288 | 2/3 | 253.5 |
| Off | 1 × 96 | 0/3 | 189/288 | 0/3 | 157.6 |
| Off | 4 × 24 | 1/12 | 185/288 | 0/3 | 87.4 |
| Off | 8 × 12 | 6/24 | 189/288 | 0/3 | 148.6 |
| Off | 12 × 8 | 9/36 | 213/288 | 0/3 | 208.5 |

Low passed 71/75 calls and 9/12 jobs. All four failed slices used the first log. The 52 mismatching records contained an extra literal `team ` prefix in the team value, with correct IDs and other values. Removing only that prefix in a diagnostic rescore would recover all four slices. Keep the official scores unchanged. Specify a bare team value and check the returned set of IDs and values in application code.

Off passed 16/75 calls and 0/12 jobs. Of 59 failed calls, 58 returned extra IDs and one was truncated. One full response included every requested record correctly plus 520 extras. Full exports with low effort used 4,286–4,513 generated tokens including reasoning, beyond a 4K allowance. Retain the tested 16K allowance for this job. Mega 2 used yes/no markers, other examples and different budgets. The newer task used ordered numbers and an explicit count, so this cannot isolate the cause of the improvement.

#### Mega 3 conclusions

All seven stages including 3Bis took 22 h 28 min 32 s combined. The 597 requests used 261 distinct user prompt hashes, 28,802,909 input tokens and 703,348 generated tokens. Strict outcomes were 379 exact, 200 completed wrong and 18 at budget, including 17 without visible text. The mixed total includes repeated prompts, earlier formatting failures and 150 individual export calls. Use the paired task results for decisions. Regenerated the prompts, keys and strict scores and checked all 24 jobs for complete, disjoint coverage of the original 96 records. See [grouped evidence](evidence.csv). Final summary SHA-256 digests are `03b60fe879bbff50f799fce1fbf9703e0fbd4e5aa6c710142a04257dc63c081f` for part 5 and `e6d55d3187e39b869661bd9bf8c9bb45ad6546cad8312bdde779142cf3d48936` for part 6.

**Resources.** All 597 workers exited zero with verified release. No warnings or blocking faults across 80,548 samples. Minimum free VRAM was 3.26 GiB across all configurations, 5.06 GiB in part 5 and 3.78 GiB in part 6. Minimum available RAM was 26.42 GiB. No sampled swap growth or full memory PSI avg10 activity. Peak CPU, GPU edge, junction and memory temperatures were 74.75, 67, 85 and 82 °C. The cap read 272 W throughout. The highest single reading was 375 W, and the highest estimated rolling 60-second average was 268.46 W over all 45,370 within-worker windows sampled at approximately one-second intervals. These estimates interpolate adjacent driver readings. They cannot establish instantaneous board power.

**Decision.** Close the context sweep. For routine work try a 64K window, inputs around 32K or less when practical, 37 layers, Q8_0 cache, MTP two and low/4K. Compare xhigh/8K for harder tasks. For occasional large inputs use the measured 33-layer Q4_0 cache profile with MTP off and validate every answer. A 256K window is the largest allocation tested. Full occupancy and a reliable accuracy boundary remain unknown. For numbered exports prefer one low/16K call with exact ID and schema checks. These are standalone llama.cpp candidates. No general Ollama service default has been confirmed.

### Phase 5 · Part 1 results

The owner selected both parts of the [two-part plan](protocol.md#phase-5--application-and-resident-confirmation) at 64K on standalone ROCm0 with 37 GPU layers, Q8_0 KV and MTP depth two. Part 1 batch `phase5-p1-f32cbfb1a8664650b617e4fadd5a04b4` completed in 3 h 57 min 46 s. Summary SHA-256 `2fce280cb50b8c9bcf46f8e8a7725773e5791a054d406287eb9b3d83a6761f36`. Rechecked the predecessor chain, worker hashes, plans, generated prompts, keys, scores and qualification. All 135 requests were cold. The 109 exact answers, 16 completed errors and 10 budget stops include two policies on 60 shared application cases plus 15 independent export jobs.

| Policy | Patch | Regression | State | API | Exact by block out of 12 | 8K / 24K / 48K input out of 20 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| Low/4K | 8/15 | 13/15 | 12/15 | 15/15 | 8, 9, 11, 10, 10 | 16, 17, 15 |
| Xhigh/8K | 14/15 | 14/15 | 14/15 | 15/15 | 12, 11, 11, 12, 11 | 19, 18, 20 |

Both solved 45 cases. Median request time on those was 19.03 s low and 24.82 s xhigh. Xhigh alone solved 12 and low alone solved three. Effort and output allowance changed together. Two distinct patch prompts already had the requested fee. Two low replies used `filename` instead of `file` as their only error. Preserve original scores.

**Qualification.** Require 10/12 in every block including all six regression and API cases. Low failed blocks 1 and 2. Xhigh exhausted 8,192 tokens without visible output on request 37 and counted three duplicates instead of two on request 60. The decisive error was request 120 in block 5. At a cutoff of 105 the code used `<=` and the specification required `<`. Xhigh reversed the observed and required results and proposed `<=`. Low made the same kind of error on another example. No winner, so zero of 270 resident requests ran.

**Exports.** Low/16K passed 3/5 at 8K, 1/5 at 24K and 0/5 at 40K. Nine exhausted the budget, seven before visible output. Two completed with 95/96 correct, one missing an ID and one returning a wrong service. The earlier 3/3 ordered logs do not establish reliable shuffled export. Ordering, examples and wording differed. Prefer deterministic extraction for structured logs. Exports had no effect on resident eligibility.

**Resources.** All 135 workers exited zero with verified release. There were no watchdog warnings or blocking faults in 14,128 logged samples. The known boot display advisory and eight nonfatal SVM notices did not stop the run. Free VRAM stayed at or above 3.77 GiB and available RAM at or above 26.68 GiB with no sampled swap growth. Peak CPU, GPU edge, junction and memory temperatures were 68.25, 59, 82 and 74 °C.

### Phase 5 · Part 1Bis results

The owner selected Part 1Bis alone. Batch `phase5-p1bis-81503b2d680140568fe57b2d644e6ae9` ran for 55 min 22 s and stopped at 48/60 scheduled cold requests. Summary SHA-256 `b20c879e5895babab5842ab06f873d179dc31dffebba0e54a4054e51e3082121`. Rechecked the predecessor chain, worker hashes, prompts, keys, scores and decision. Retain 45/48 exact (93.75%) with no budget stops. Blocks scored 12, 11, 12 and 10 out of 12. Block 4 passed the overall minimum but scored 5/6 mandatory. Block 5 could not change that result.

| Input in 64K | Exact | Median request | Median prompt tok/s | Median generation tok/s |
| --- | ---: | ---: | ---: | ---: |
| 8K | 16/16 | 8.82 s | 1,700 | 69.1 |
| 24K | 13/16 | 18.33 s | 1,706 | 67.1 |
| 48K | 16/16 | 36.23 s | 1,530 | 61.5 |

Patch and API each scored 12/12, regression 11/12 and state 10/12. At request 42, the model correctly proposed changing `>` to `>=` at 116 but said equality should be rejected under the new rule. Requests 19 and 43 reported zero duplicates instead of two. Request 43 also gave balance 39 instead of 65 and last transaction 105 instead of 106. All three answers were schema-valid. Only 24K had misses, but the examples differed across sizes. Do not infer a 24K limit or claim a causal improvement from revised wording.

All 48 releases verified, with zero watchdog warnings or blocking faults in 3,266 samples. Minimum free VRAM was 3.81 GiB and available RAM 26.16 GiB with no sampled swap growth. Peak CPU, GPU edge, junction and memory temperatures were 67.1, 58, 82 and 70 °C. Keep the 64K standalone ROCm0 worker, 37 layers, Q8_0 KV, MTP depth two and xhigh/8K for diagnostics. Keep independent validation of boundary logic and state calculations.

**Original plan.** Run [Part 2](../README.md#phase-5--application-and-resident-confirmation) once on the normal desktop. Test one nine-turn session per task and input size, 108 calls in about two hours. Part 3 remains optional for a continuously loaded service. Its 18 calls span at least 45 minutes on a single worker. Neither phase qualifies a default. No further cold retest is planned.

The revised runner revalidated the stopped archive. All 213 offline tests passed. A mock interruption in Part 3 preserved all 108 Part 2 answers and restarted only the continuous session. Manual pause, explicit resume, evidence integrity and optional shutdown are described in the [protocol](protocol.md#phase-5--application-and-resident-confirmation). No live resident requests or power-off attempts were made during implementation.

### Phase 5 · Part 2 recovery timeout

On 24 December the owner selected Parts 2 and 3. Batch `phase5-p2-0b7b4207ce6d495cbf07cd26301add1c` stopped after 1,555.48 s. The first two worker hashes and reconstructed rows matched. The answers scored 9/9 each for patch at 8K, state at 24K and regression at 48K in the 64K window. Only 18 answers belong to sessions with verified release.

Worker `smoke-20261224T164250.460750Z-b568bbe1` exited with code 0 at 17:49:47 CET. All 45 post-exit samples showed an empty model list, free VRAM exactly at baseline and available RAM within 41 MiB of baseline. System swap increased from 496 to 2,756 KiB during inference and remained 2,260 KiB above baseline throughout recovery. No further swap-in or swap-out occurred during those 45 samples. The exact no-growth rule alone prevented release verification. The counters cannot attribute the swap to a process. Across the three workers, minimum available RAM was 23.92 GiB and free VRAM 3.80 GiB. No watchdog warnings or faults were logged.

The summary was saved at 17:50:33 CET. Ubuntu logged an orderly power-off at 17:52:33 CET. The reviewed retry verifies the stopped archive and shutdown, preserves the two valid sessions and records any successor separately. The [protocol](protocol.md#phase-5--application-and-resident-confirmation) defines the extra resident swap check and post-reboot idle requirements. No new inference or power-off was requested during implementation.

### Phase 5 · Part 2 runtime update

The 26 December retry `phase5-p2-cfbe7499743046a59a8041f130d2e950` passed the 60-second idle check, then stopped at discovery with zero model loads and zero requests. The two rows were carried over from 24 December. The owner cancelled shutdown. The launcher and model were unchanged. Ollama changed from 0.40.21 to 0.40.26, llama.cpp from `59b716523` to `868803eb5`, the HIP and server implementation files changed, and the kernel moved from 7.0.0-48-generic to 7.0.0-56-generic. Both branches checked the same old runtime hashes. The discovery error prevented the sensor wake on a suspended dedicated GPU, producing secondary errors.

The new metadata-only 64K check `preflight-9f3a4d2dabc74d36bfb740227505ecc9` verified the 33.60 GiB GGUF and identified the RX 7900 XTX on ROCm0 with its 272 W cap. It reported 23.96 GiB free VRAM and 25.35 GiB available RAM. Close memory-heavy programs to meet the separate 26.13 GiB post-reboot idle requirement. The retry was restricted to this reviewed runtime and the 64K resident plan.

### Phase 5 · Final resident results

The final batch `phase5-p2-7e3e2d5662164553b04fd512c1e4eadd` carried two verified sessions from 24 December. On 26 December it ran sessions 3 through 9 with the new runtime, 64K, 37 layers, Q8_0 K/V, MTP depth 2, xhigh and 8,192 output tokens. Six new sessions verified release, including extended residual reviews for sessions 3 and 6. With the two carried rows this gives 72 exact turns in eight verified sessions. The new build alone produced 63/63 exact turns including the stopped ninth session, 54 in fully released sessions. Exclude the earlier session 3 attempt from these totals. Sessions 10–12 and the 45-minute Part 3 remain unobserved.

| New sessions 3–9, seven observations per turn | Median request s | Median first visible s | Median cached tokens |
| --- | ---: | ---: | ---: |
| Cold | 16.44 | 16.06 | 0 |
| Repeat | 3.52 | 2.98 | 24,581 |
| Changed question | 3.78 | 3.34 | 24,073 |
| Late edit | 16.35 | 15.84 | 14 |
| Early edit | 16.02 | 15.55 | 14 |
| Follow-up | 3.37 | 2.89 | 24,581 |
| Second follow-up | 4.12 | 3.65 | 24,775 |
| Unrelated | 16.41 | 16.01 | 14 |
| Return | 16.06 | 15.70 | 14 |

Cold median prompt and decode speeds were 1,819 and 70.25 tokens/s. First load was 44.01 s, the next six 2.92–2.94 s. All seven repeats and returns matched the first visible answer byte for byte. Follow-ups supplied expected assistant messages. This measures controlled prefix reuse. The longest verified session was 428.7 s on this build, 600.1 s on the previous build, both including waits.

**Stop.** Worker `smoke-20261226T105620.432045Z-26c0f077` exited zero after 9/9 exact 48K patch turns. All 45 post-exit observations found no loaded model, restored VRAM, improved available RAM and no page movement. Swap rose from 328 to 700 KiB during the worker. A recovery reading of 0.01% full memory PSI avg10 made the extended residual check ineligible. Net growth of 372 KiB still failed the strict 45-second rule. The counters do not identify the process or prove a leak. Leave the failure and recovery policy intact.

**Hardware.** Seven new sessions kept at least 24.02 GiB available RAM and 4.09 GiB free dedicated VRAM. CPU peaked at 64.75 °C, GPU edge/junction/memory at 57/89/70 °C and GPU power at 309 W sampled. No watchdog warnings or blocking hardware faults. The 272 W cap is a setting. An individual reading does not measure sustained consumption.

**Handoff.** Reviewed 1,285 run directories and 1,366 response records through 26 December. Verified the prior chain through Mega 3, 191 completed Phase 5 worker rows and the final diagnostic answers. Preserve the earlier version's measurements separately. The [evidence ledger](evidence.csv) counts resident answers per actual attempt, including the first session 3 stop. No new inference, benchmark code, queued run or shutdown. Only consider targeted real-code, WhatsApp and sustained-use evaluations if the intended application needs them.

### What the installed model uses

The [Qwen model card](https://huggingface.co/Qwen/Qwen4-35B-A3B) distinguishes the 35B mixture of experts (about 3B active per token), an additional 20B n-gram lookup table and a 2B multi-token prediction module (MTP). We use the installed quantized Q4_K_M text model. The 35/42 layer count describes GPU placement. The remaining layers still participate on the CPU. The worker uses no vision projector. Step C explicitly compares speculative decoding off and on.

All five pilot logs show `per_layer_token_embd.weight` with lazy reads enabled. The CPU maps include 13,428.04 MiB (13.11 GiB) for the table and a separate 3,851.49 MiB mapping. The ROCm model buffer is 16,585.56 MiB. File-backed pages can be brought into normal RAM on demand and reclaimed. These mapping sizes do not measure resident RAM. The small chat read deltas above give no evidence that the whole table is reread per request. The q8_0 key and value caches are separate from weight quantization. All five templates logged `thinking = 0` with `--reasoning off` and `enable_thinking=false`, and the responses contained no reasoning events.

### Performance research · 2026-12-20

- The supplied transcript of [the speed comparison](https://www.youtube.com/watch?v=3J3ExNrq1cg) separates drafting and workload type (4–8 min), cache and prompt length (8–12 min), table placement and expert caching (13–17 min), and engines and concurrency (17 min onward). For this PC, measure time to first text and single-request completion separately. Distinguish prompt processing from generation, reused prefixes from fresh inputs and aggregate throughput from one user's latency. Keep lazy table reads. An expert cache changes which expert weights stay on the GPU and needs a separate experiment. The video's cache-kernel results on other GPUs do not establish an AMD KV choice.
- Two other indexed video descriptions illustrate the problem with headline rates. The [300 tok/s AMD setup](https://www.youtube.com/watch?v=nSEdPAhl05M) attributes that figure to an engine author's code output after a 65K prompt. The [24 GB fit comparison](https://www.youtube.com/watch?v=SvUHE1YhLCg) uses the same GPU with Windows, Ollama 0.40.21, 8K and temperature 0.7. Neither is a matched local run. Only the supplied transcript and public descriptions were available for the video analysis.
- The [independent RX 7900 XTX study](https://github.com/ggml-org/llama.cpp/discussions/34180) and [raw llama.cpp rows](https://raw.githubusercontent.com/ottoineurope/rx7900xtx-llm-benchmarks/main/runtime-screen.csv) report 58,164 input tokens in a 128K slot, Q4_K_M and q8_0 KV. ROCm processed 2,382 input and 70 output tok/s. Vulkan processed 2,109 input and 93 output tok/s. These are separate from the Ollama rows below. The host used a 7900X, 64 GB, Mint and automatic fitting. Runtime and model hashes are unmatched. The outputs also differed in length. The [32 GB community report](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/discussions/47) used different UD-IQ4_XS weights and MTP. Neither comparison predicts local throughput.
- [Unsloth's measurements](https://unsloth.ai/docs/models/qwen4) on an RTX 5090 with UD-Q4_K_XL, greedy decoding and thinking off found about 27% higher generation speed on code versus 4% on prose with three draft tokens. Treat the speedup as task dependent. The Step C JSON screen verified MTP on the pinned build. It is independent of thinking effort.

The original Ollama resource stops argue against jumping directly to all layers on GPU.

## Phase 3 · Allocation

### 16K passed

Owner run `smoke-20261220T123738.174948Z-0457c114` used the same plan as the first 16K launch. The log and slot confirmed 16,384 tokens. The single 39-token prompt asked for 19 + 23. The model generated three tokens and returned exactly `42`. First visible output took 673 ms and completion took 742 ms. No long-input or sustained throughput measurement.

- **Timing.** Of 104.54 s from record creation through the final sample, 96.59 s preceded worker launch. Preflight reads the entire 36.08 GB GGUF and runtime files for SHA-256. Physical disk traffic and hash duration were not measured separately. Launch to ready took 2.95 s, launch to completed answer 4.69 s and verified recovery 3.07 s after exit code zero.
- **Placement.** ROCm0 on the RX 7900 XTX held 35/42 layers and a 16,585.56 MiB model buffer. The GPU and CPU KV buffers totaled 191.25 and 21.25 MiB respectively, double the 8K values. The CPU mapped 3,851.49 and 13,428.04 MiB with lazy reads enabled for the larger embedding tensor. Physical residency per process was not measured.
- **Resources.** Nine samples showed a 17.045 GiB peak VRAM increase and 6.914 GiB minimum free VRAM. GPU busy peaked in the samples at 59% during loading. The request fell between sample records. Available RAM fell at most 346 MiB from baseline to 26.769 GiB. No sampled swap activity or growth, peak PSI full avg10 0.03%, peak GPU power 82 W. The integrated display boot advisory was unchanged.

This pass supplies the prerequisite for the first long-input test. The tiny-prompt allocation series remains separate.

### Earlier 16K launch answered correctly, recovery timed out

Owner run `smoke-20261220T122616.732305Z-9eb08bd4` confirmed a 16,384-token slot in the log and live response with 35/42 layers on ROCm0. GPU and CPU KV buffers totaled 191.25 and 21.25 MiB respectively. The worker loaded in 5.96 s and answered `42` correctly in 0.751 s with 39 prompt tokens and three output tokens. This tests allocation only. Across 53 samples, minimum free VRAM was 6.92 GiB, minimum available RAM 27.45 GiB and peak PSI full avg10 0.08%. No live journal faults or resource warnings. The display was connected to the integrated GPU. Its earlier boot advisory did not stop inference.

The worker exited with code zero. All 45 observations recorded after exit showed empty Ollama, free VRAM back at baseline and RAM within tolerance. The only failed recovery condition was system swap. It rose from 672 to 1,212 KiB during loading and stayed there through the 45 s deadline. The 8K run had zero net growth. System counters cannot identify the responsible process. No evidence of a VRAM limit or persistent worker follows from this timeout. Review now shows final memory deltas and residual swap growth. All 66 offline tests passed.

**Owner recovery review.** The 60-second same-boot check for `9eb08bd4` recorded no loaded model, recovered RAM and VRAM headroom, zero swap-in, no swap-out and 1,196 KiB residual swap. The run is `reviewed-idle` and the lock cleared. The original timeout still counts as a failed release.

### Earlier 16K attempts blocked before launch

Owner run `smoke-20261220T114206.690511Z-2b3172f2` at `989e971` verified the runtime and 36.08 GB GGUF. The first watchdog sample arrived 75.27 s after record creation. It found an AMDGPU `REG_WAIT` timeout in `optc31_disable_crtc` on the integrated GPU at 8.259 s after boot, about 21 min 50 s before that sample. The kernel logged a warning, which the initial benchmark classified as a blocking fault. The same signature appears in two of the five preceding boot journals. Its underlying cause remains unknown.

The only sample showed 23.09 GiB free dedicated VRAM, 27.57 GiB available RAM and 0.04% PSI full avg10. No worker started, no context was allocated and no request was sent. No release review is needed. This is a startup block with unknown 16K capacity.

The standalone preflight now screens the journal before runtime and GGUF hashing. The independent watchdog still repeats the check before load. Metadata-only `preflight-721773eac9b7453794d2bf9bfca62f63` reproduced the same blocker without scanning the files. All 58 offline tests passed. No inference retry or settings change was made.

Owner attempts `7f870f5b` and `c9d79393` both stopped before file verification, with zero watchdog samples and zero requests. The first saw the same boot event. After restart the warning recurred at 7.757 s. The two affected boot journals place it 0.212 and 0.216 s after integrated AMDGPU initialization. The successful 8K boot had no matching timeout and had active dedicated GPU telemetry. The [Linux AMD display code](https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/%2B/8a0224da5f808694b1fd0d00e26f0c8dcad179b5/drivers/gpu/drm/amd/display/dc/optc/dcn31/dcn31_optc.c) places the wait in display timing shutdown. This identifies the subsystem, without establishing why the warning occurred or guaranteeing stability.

The inventory for `c9d79393` also showed the dedicated RX 7900 XTX runtime-suspended. A direct temperature read returned EBUSY. Briefly opening its PCI-matched render device read-only restored all measurements. Keeping the descriptor open alone did not prevent autosuspend. The strict sampler now checks suspension before each reading. All sensor requirements and resource limits remain in force. The [journal criteria](protocol.md#phase-1-standalone-gguf) preserve the isolated historical display message as an advisory. Recent, repeated, changed and live matches remain blocking.

**Verification.** Metadata-only `preflight-b58a1339727d48b0bac9c11c945a4d5f` passed on the same boot with one advisory, zero loaded models, verified hashes, 25.93 GiB RAM available, 23.96 GiB VRAM free, 0% PSI full avg10, 30/36/40 °C dedicated temperatures and a 272 W cap. A separate 12-second idle check returned 12/12 complete samples without resource warnings or new journal faults. The 16K dry run proposed one request and 65 offline tests passed. No inference, driver or power configuration changes. Console summaries retain full local JSON reports.

### 8K passed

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

The [larger allocation commands](../README.md#phase-3-part-1--context-allocation) use the same tiny prompt. The saved 8K pass satisfies the 16K prerequisite. Filling a window and validating retrieval require independent tests.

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

Base revision `c3a235a39ab25bcfae4492479086f66a6d473aa5` plus uncommitted Phase 0 changes. One host inventory at 17:49:42 UTC, run `preflight-9d3edc1e33c44e31b3556da4b2f896f6`. The ignored JSON is in `.local/preflight/`. Four successful metadata calls, one desktop snapshot, zero inference requests. No load or cleanup attempted. No inventory warnings or blockers.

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
