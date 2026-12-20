# Qwen 4 experiment plan

The settings, repetitions and durations below are proposals. Record the actual plan before each batch. Every stage can stop with insufficient evidence. No requirement to discover a crash point.

## Decisions in order

| Phase | Question and smallest useful experiment | Gate |
| --- | --- | --- |
| 0. Inventory | Read /api/version, /api/tags, /api/show and /api/ps on 127.0.0.1:11434. Inspect allowlisted service settings, GPU identities, free VRAM, available RAM, swap, memory pressure, sensors, power cap and log access. Show one hypothetical request offline. | Report identity, advertised controls and missing information. No inference. Block live testing on unknown critical conditions. |
| 1. First load | Verify protections first. One streamed /api/chat request with num_ctx 4096, num_predict 512, one small exact-answer task and the lowest verified effort. Set a finite timeout. Observe actual placement, memory, final text and unload. | A load, a valid answer and a verified release are three separate outcomes. Review any failure before another call. Mixed placement can be viable. |
| 2. Repeatability | Repeat a passing setting cold, warm with the same prompt and warm with a changed prompt. Verify cleanup after the sequence. | Compare load cost, cache effects and resource recovery. Stop scaling if already impractical. |
| 3. Capacity | With a fixed tiny prompt, step through 8K, 16K, 32K, 64K, 96K and 128K only while useful and monitored. At selected sizes vary actual occupancy independently. | Distinguish allocation, accepted token count, useful accuracy and stable operation. Record last passing and first failing settings or label larger sizes untested. |
| 4. Quality and budget | At a comfortable fixed window compare supported effort values on identical cases and budgets. Then vary generation allowance separately. Measure quality and time to a usable answer. | Keep modes only when the improvement justifies cost. Diagnose truncation, reasoning exhaustion and invalid output separately. |
| 5. Confirm | Freeze the candidate. Validate unseen fixtures, cold and warm repeats, then a short monitored session under normal desktop load. Extend from 10 to 30 or 60 minutes only if intended use warrants it. | Publish only the duration and workloads verified. If nothing qualifies, publish limitations and a narrower candidate or no default. |

If the first load is impractical, investigate placement, model support, host memory pressure and runtime logs first. Treat any alternative model build as a separate experiment with a new fingerprint. A smaller requested window alone may not solve the problem.

## Measurements and fair comparisons

- Pin the full digest, model metadata, Ollama version, backend, kernel/driver, effective service settings, power cap and test revision. Store resolved options, fixture and scorer hashes, seed if supported, timestamps, starting memory and background conditions. A changed build starts a new series.
- Record requested and observed context, actual prompt and generation counts, done reason, load time, first visible answer latency, end-to-end time, prompt and generation rates separately. Record cache reuse if available. Separate cold and warm samples. Never infer reasoning token counts from characters. Discard reasoning text.
- Sample before load, through generation and after release. Record /api/ps placement, VRAM and RAM minima, swap activity, pressure, temperatures, power, GPU errors and verified cleanup. Missing measurements stay unknown.
- Use small synthetic, versioned tasks with known answers. Include JSON schema plus exact values, multi-step logic, code behavior with known outputs, retrieval at several positions with distractors and multi-record synthesis. Add tool argument validation only when supported. Do not execute tool requests. Use generated fixture variants for validation and keep them out of tuning.
- Keep the entire rendered prompt, tool schemas, generation allowance and margin within the requested context. Check truncation signals and actual counts. A successful response can still have wrong content. Score timing and quality separately by task. Include failures in denominators.
- Pilot cheaply. Compare contenders on the same fixtures, alternate their order, and repeat finalists at least three times per critical case as an initial check. Report counts and median with range for small samples. Repeated prompts do not count as distinct tasks. Avoid claiming a population reliability rate.
- Before comparison define mandatory cases, accuracy target, acceptable latency and minimum headroom. If latency requirements are unknown, report measured tradeoffs. Prefer a simple profile passing mandatory checks with reproducible headroom and the lowest end-to-end cost. Require holdout success, verified cleanup and no resource stops for the selected profile. Keep the highest observed passing setting separate from the daily recommendation.

## Protection before live work

Review the previous project's default protections against the actual code. Start with the existing conservative policy. These are historical project thresholds, not hardware ratings. Preserve any stricter applicable limits.

| Signal | Warning | Stop immediately |
| --- | ---: | ---: |
| Available RAM | ≤ 6 GiB | ≤ 4 GiB |
| Free dedicated VRAM | ≤ 3 GiB | ≤ 2 GiB |
| GPU edge / junction / memory | ≥ 80 / 100 / 90 °C | ≥ 90 / 105 / 100 °C |
| iGPU edge | ≥ 85 °C | ≥ 95 °C |
| Memory PSI full avg10 | ≥ 5% | ≥ 20% |

Use a separate watchdog with approximately one-second sampling and stop after three consecutive warnings for the same signal. Respect lower hardware critical readings. Verify CPU monitoring and existing CPU limits. Block on missing essential telemetry, stale watchdog, serious GPU or kernel faults, OOM, unexpected model identity or competing clients. Test cancellation, timeout, lost sampler, partial stream, unverified cleanup and interrupted-run handling with mocks before live use.

Use one request at a time and a run lock. Persist each start before inference. Stop scheduling on any fault. On uncertain cancellation, do not overlap an unload with a potentially active request. Verify the owned runner is idle before unloading and check release and memory recovery. On unexpected reboot preserve evidence and inspect the previous boot before any further work. A watchdog cannot prevent a kernel hang or reset.

### Resolving a stopped attempt

An unverified failed attempt may be marked `reviewed-idle` to unlock a separately authorized one-shot test, without changing its failed status or claiming full resource release. Require the original boot to remain unchanged; an empty `/api/ps` and no other established Ollama clients at every sample; 60 seconds of warning- and fault-free telemetry; available RAM within 1 GiB and free VRAM within 512 MiB of that attempt's baseline; zero swap-out; no more than 1 MiB cumulative swap-in; and swap use that does not increase during the interval. Record residual swap use and observed swap-in. This review does not change any inference stop threshold, permit an automatic retry, or satisfy the successful-run release criterion below. A boot change, model reappearance, swap-out, swap-in above the allowance, increasing swap use, warning, fault, or missing telemetry leaves the attempt unresolved.

## Phase 1 manual smoke test

Can the pinned local build complete one cold Ollama request and release its resources within the existing protections? This is one viability observation. Repeatability, sustained use and practical limits require later evidence.

- Use the Phase 0 digest, template, Ollama 0.40.21, Q4_K_M weights, configured q4_0 KV, one model, one slot and automatic placement. Keep the 272 W cap, automatic cooling and clocks. Close other clients. Require an empty model list. Cold refers to Ollama residency. Filesystem caches may be warm.
- Run one streamed `POST /api/chat` with temperature 0, `think=false`, 4,096 context, 512 output tokens and `keep_alive="5s"`. Ask for the integer sum of 19 and 23. Retain the package's other defaults. One chat maximum, zero retries, zero explicit unloads. Metadata polling continues around the call. Allow 300 s for chat, 45 s for release and a 420 s overall deadline, plus final evidence writes.
- **Load** requires observing the expected running digest and context via `/api/ps`. Record total and VRAM bytes, the non-VRAM difference and sampled system memory independently. Mixed placement is eligible. Byte accounting cannot determine the fraction of operations executed by the CPU. Review layer, backend and KV evidence in journal events where available.
- **Answer** requires a complete stream with valid counts, a normal stop below the budget, no reasoning or tool calls, and exactly `42` after trimming whitespace. Report wall time, time to visible content and the server's load, prompt and generation metrics. Subtract reported cached tokens from prompt throughput. A very short decode gives a weak throughput estimate.
- **Resources** require no stop signal. Keep the table above and the historical BIOS 4.43 replay CPU stop at 85 °C. Respect lower critical sensor limits. Require 512 MiB of free disk space. Screen this boot for serious kernel faults and the preceding two minutes for service faults. Check current journal access, sensor labels, CPU Tctl, dedicated power, swap activity and pressure. Stop on monitor loss or four seconds of stale data after startup. Check other established connections and running identity each sampling cycle. Brief peaks and transient clients can escape sampling.
- **Release** uses Ollama's idle expiry. Require consecutive empty observations spanning at least three seconds after a verified load, with no resource warning, available RAM within 1 GiB and free VRAM within 512 MiB below baseline or better, and no net swap growth. These are conservative acceptance tolerances chosen for this test. Any reappearance during verification fails cleanup. A fault or interruption closes the client, preserves evidence and leaves ambiguous release unverified; the stopped-attempt review above is not a pass.

An overall pass requires every check. Keep incomplete evidence after a crash. Review the previous boot and current kernel journal after a reboot. Only the owner runs the manual command in the [terminal instructions](../README.md#original-ollama-series).

## Phase 1 standalone GGUF

Can the installed Q4_K_M weights complete the same integer sum under the original resource limits when the standalone llama.cpp server uses partial GPU offload and text-only settings? The installed profile is a separate series from the three Ollama attempts. It changes several controls together. A pass cannot identify which one made the difference.

- Select `--engine llama.cpp --weights installed`. Require the exact Phase 0 Ollama tag and manifest digest, Q4_K_M metadata and the pinned model-layer SHA-256. Read that single GGUF blob in place from the shared Ollama store. Exclude the separate projector. Do not copy, rename, link, register or modify model files.
- Screen the entire current kernel boot and preceding two minutes of service events before hashing the runtime and GGUF. Skip those reads if the journal is unavailable or a fault matches. The independent watchdog must still start with its own full screen before launching the worker. Record a prelaunch block as zero inference requests and leave capacity unmeasured.
- Distinguish the observed Raphael display initialization warning from a runtime fault. Retain the full message and timestamps in `journal_advisories` and show a note. Only the exact priority-4 kernel `optc31_disable_crtc line:145` REG_WAIT message on the integrated GPU qualifies, within 0.5 s of its AMDGPU 3.64.0 initialization, within 15 s of boot, at least 120 s before the initial scan and as the only matching event. Require the independent watchdog and any later recovery review to agree with the original screen. Any other signature, recurrence, dedicated GPU timeout or live match still blocks. No general journal override.
- When the dedicated GPU is runtime-suspended, a strict sample may briefly open its verified DRM render node read-only before querying hwmon. Record the wake in `resumed_for_sensors`. Require successful resume and all normal readings, including temperatures, power, 272 W cap and automatic fan and clock modes. No settings writes, estimated values or reuse of old readings.
- Require the pinned launcher, server implementation and HIP backend, and the expected ROCm0 device. Recheck file identities before launch. The integrity read may warm the filesystem cache. Cold means no resident worker. Keep the Ollama service idle and monitor its verified loopback endpoint for competing loads.
- The separate, optional `--weights ud-iq4-xs` profile retains the two [split files](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-IQ4_XS) with independent pinned hashes in the shared store's `gguf/UD-IQ4_XS/` directory and requests all layers with `-ngl 99`. It requires an independent decision before use. No fallback to another build, file or engine.
- Use one private [llama-server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) process with a Unix socket in the owner-only run directory. Verify the peer PID and UID and use a per-run API key. Keep network downloads, web UI, agents, vision projector, warmup and speculative decoding disabled. For the installed weights request 35 GPU layers. Use lazy memory-mapped CPU token embeddings, 6 threads, Flash Attention, 512 batch and microbatch, one 4,096-token slot and q8_0 K/V. This cache setting applies only to the worker. Ollama retains its q4_0 setting.
- Require an idle slot with the expected context, logged ROCm and CPU model buffers, the requested GPU layer count (capped by the total) and lazy embedding reads, then a fresh healthy sample. Poll readiness during startup only. Send at most one streamed `POST /v1/chat/completions` with temperature zero, thinking disabled and a 512-token limit. Apply the same answer and resource gates as above. Track process launch to readiness, first visible answer and completion separately from request-only timings. Require final token counts, timings, normal stop and stream terminator. Keep raw server logs private.
- Allow 180 s for loading and readiness, 300 s for chat, 45 s for recovery and 720 s overall including preflight. Use the same independent sampler and stop rules. On success check idleness, end the owned worker and require its exit and the same three-second recovery window, including no net swap growth. On interruption or fault cancel the stream and terminate only the owned child. Allow 3 s for termination then 2 s for forced cleanup. A forced kill fails the test. Parent death requests kernel termination of that child. No explicit Ollama unload, retry or automatic resume.
- Keep an ambiguous release blocked. The stopped-attempt review must hold the run lock, observe clean journal checks and, for this engine, find matching durable worker start and exit events. Missing exit evidence, an incomplete result or a boot change requires manual investigation. No next context, MTP test or change to protections follows automatically.

## Phase 2 standalone repeatability

Does the verified installed 35-layer profile reproduce its first answer and handle repeated and changed inputs on the same worker? Require the matching successful Phase 1 manifest, verified release and fresh preflight. Use the same 4,096 context, 512 output limit, temperature zero, q8_0 KV, six threads, no MTP, projector or thinking. Leave the existing hardware stops in force.

One load and up to three sequential, independent chats. Ask for the integer sum of 19 and 23 cold, repeat unchanged while warm, then substitute 27 and 36. Require exact answers `42`, `42`, `63`, normal stream termination and valid counts on all three. Check idleness, placement and a new healthy watchdog observation before continuing. Record per-call timings, evaluated prompt counts and reported cache use. For this pinned llama-server, report all output tokens, but calculate decode rate using the output count minus one divided by predicted seconds. The first token is included in prefill. Omit the rate when there is no timed interval. A repeated prompt is one test case seen twice. These short outputs cannot establish sustained throughput.

Stop on the first failure, including a bad answer, monitor fault, competing client, resource warning between calls or deadline. No automatic retry or resume. Limit loading to 180 s, each chat to 60 s, recovery to 45 s and total runtime to 720 s including file verification. Apply Phase 1 worker exit and memory recovery criteria. Keep all three results under one run ID and distinguish answer failures from release failures.

## Phase 3 · 8K allocation pilot

Can the passing installed llama.cpp configuration allocate 8,192 tokens, answer the original tiny prompt and release its resources? Require matching verified 4K cold and repeatability records. Use a single fresh worker. Change only `-c 4096` to `-c 8192` relative to the cold smoke. Keep the 35-layer split, q8_0 K/V, Flash Attention, 6 threads, 512 batch and microbatch, lazy CPU embeddings, projector, reasoning and MTP off, temperature zero and 512 output limit.

Require the 8,192-token slot in the worker log and live slot response, then send one streamed request for 19 + 23. Require exactly `42`, a normal stop with valid counts and no reasoning, tools, truncation or resource stop. Require verified worker exit and the same release criteria as Phase 1. Keep all preflight, watchdog, thermal, memory, client and fault checks. Bound loading to 180 s, chat to 300 s, recovery to 45 s and total runtime to 720 s including verification. Stop on failure with no retry or progression.

Compare CPU and GPU KV buffers, baseline-relative VRAM growth, absolute memory minima, swap, pressure, cold timing and recovery with both 4K runs. The 4K repeatability resource extrema include its two warm requests. Record actual prompt occupancy separately. This pilot tests allocation only. Larger allocations and long-input accuracy require separate experiments.

### Larger allocations

After the 8K pass, test 16,384, 32,768, 65,536, 98,304 and 131,072 tokens in order. Each independent manual invocation changes only the context relative to the 8K pilot. Keep the installed Q4_K_M weights, ROCm0 placement, 35 GPU layers, q8_0 KV, same tiny prompt, output budget, scoring, timeouts, resource and release gates above. Require the exact requested context in both the worker log and live slot. Check the advertised limit before loading.

Require the matching cold and repeatability passes and the recorded passing allocations through the preceding size. Link each new result to its predecessor. Check successful loading, correct answer, verified release, actual context and matching plan. A failed latest attempt at a preceding size blocks scaling even if an older pass exists. No automatic progression, retries or resume. At most five separate single-request tests for the five additional sizes. Stop at the first failure and review the evidence before further testing. Report actual occupancy alongside allocated size.

### Long-input workload

Does a fresh worker process and accurately retrieve records from a prompt occupying about 75% of the requested slot? Run the installed 35-layer profile unchanged except for the task, context and 1,024-token generation limit. Use one worker and at most one chat. Require matching cold, repeatability, 8K and 16K allocation passes. Test 16K first. Larger windows require every earlier workload to pass in sequence, with the same plan and verified release. Each workload checks its own allocation in both the worker log and live slot. The tiny-prompt allocation series remains separate.

- Generate the synthetic `incident-handoff-v1` log with seed 73411. Keep 12 target incidents fixed, one near the center of each twelfth of the log, adding distinct distractors as the window grows. Ask for the full ID, service, team, integer downtime in minutes and recovery action for each in specified order. No real data. Store the generated prompt and expected records before chat. Record source and prompt hashes.
- Count the entire rendered prompt using [llama.cpp formatting and tokenization](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md#post-apply-template-apply-chat-template-to-a-conversation) on the same private worker. Allow at most four sizing rounds, each with one template call and one tokenization call. No generation during sizing. Require input within one percentage point of 75% and reserve 1,024 output tokens plus a 512-token margin. Any failed call, count outside the final bounds or changed worker stops dispatch.
- Require the reported and freshly evaluated input counts to match the measured count, zero reported cache reuse, normal termination below the output limit, no reasoning or tool calls, and all 12 records correct. Accept JSON whitespace and object key order. Reject extra or duplicate keys, wrong types, changed array order, missing rows, prose or fences. Score each array position separately. Keep quality, resource and release outcomes distinct. A completed wrong answer still goes through recovery.
- Preserve the independent one-second watchdog and every Phase 1 resource, fault, client, cancellation, exit and release rule. Allow 180 s for load, 30 s for sizing, 300 s for the single chat, 45 s for recovery and 720 s overall including file verification. No automatic retries or progression. Inspect any failure before another manual decision.
- Record preflight time and process storage reads separately. During loading and chat supplement the watchdog with roughly 250 ms samples of dedicated GPU utilization and VRAM use, worker resident RAM including anonymous and file-backed pages, worker swap and Linux storage read counters. The chat read delta excludes loading. RSS can include shared pages. Storage accounting can miss reads served from cache or attributed elsewhere. Missing observations remain unknown. This single synthetic retrieval case cannot establish general application quality or sustained stability.

### Fixed-input comparison

What does reserving a larger window cost for the same request? After all five workload passes, `compare --run-five` authorizes one descending sequence of previously verified sizes (128K, 96K, 64K, 32K, 16K). `compare --run-once` authorizes only the first case. Plain `compare` is offline. Require the matching prior series, regenerate the 368-incident 16K fixture, and verify its hash, request, answer key and earlier result. Never submit text read from a saved response.

Hold one exclusive lock. Check the installed GGUF SHA-256 once per invocation. In that same process check device, inode, length, mtime and ctime against the verified files before reusing the digest and around each worker. Repeat runtime hashes, device discovery, live preflight, watchdog and recovery for every case. Require the same boot, 35/42 layers on ROCm0, the 13,428 MiB lazy CPU embedding mapping and a thinking-off template. Keep the existing q8_0 KV, attention, thread, batch, sampling and output settings.

Each fresh worker gets one template and token count check with no resizing. Require exactly 12,292 tokens before sending the single chat. Keep all workload score, cache, timing and release checks. Require 12/12 correct and verified recovery before continuing. Limit the sequence to 1,200 seconds and each case to 720 seconds or the remaining time, whichever is shorter. Stop on any error or interruption. No retry or resume.

Save every case independently. Update the comparison JSON after each case with its run ID and outcome. For successes, compare first visible text, total request time, input and generation rates, minimum free VRAM and sampled GPU watts. Use first text as an approximate boundary between prompt processing and generation. Count readings above the reported cap separately in each phase. Missing samples are unknown. Check load time, RAM and reads in the individual results. File cache warmth and test order may affect these single observations. Require repetitions and new tasks before selecting a default.

### GPU placement comparison

Does one additional GPU layer reduce request latency at 32K? Plain `placement` previews offline. Only `placement --run-six` authorizes the sequence 35/36, 36/35, 35/36. Check the original workload prerequisites and the saved 32K fixed-input control against the current profile, source fixture and answer key. Pin the same ROCm build, Q4_K_M weights, 32,768-token slot, CPU-mapped lazy embedding table, q8_0 K/V, Flash Attention, 512 batch and microbatch, six threads, temperature zero, thinking and MTP off. Vary only `-ngl`. Verify the logged split before chat.

Reuse the fixed-input timing, file checks, exclusive lock, independent monitoring and recovery protocol above. Limit the batch to six serial fresh workers and six chats in 1,200 seconds, each case at most 720 seconds within the remaining budget. Require exactly 12,292 uncached input tokens, 12/12 correct records, normal stop below the 1,024-token limit and verified recovery per worker. For this comparison stop at the first resource warning, including any watchdog sample with at most 3 GiB free VRAM. Stop on any other failure or interruption. No retry or automatic progression.

Compare request time excluding preflight and loading. Report median and range per placement and the three paired differences (35 minus 36). Flag 36 for review only if its median is at least 5% lower and it wins at least two pairs. All six cases must pass for a decision. Inspect the extra VRAM cost, prompt and generation rates, power by phase, swap, memory pressure and driver diagnostics. Worker CPU seconds are summed across threads over the sampled chat interval. Missing supplemental readings remain unknown. Record whether the log reports disabling the fused top-k mask. Absence of the message alone cannot prove use of the optimization. A candidate still requires separate confirmation on fresh data and longer inputs. This command never switches backend or enables drafting.

#### Follow-up with 37 GPU layers

The 36-layer comparison won all three pairs but missed the 5% median threshold. Keep 35 as control. Test whether 37 clears the same threshold with acceptable headroom. The separate `placement --candidate 37 --run-six` command authorizes exactly the sequence 35/37, 37/35, 35/37 unless stopped early. Without `--run-six` it previews offline. Require the previous 35/36 batch to have passed all six execution and release checks, matching saved plans, prompt, scores and timing summary. Its performance decision remains unchanged. Use the same fixture, 32K settings, limits, monitoring and scoring above, with differences calculated as 35 minus 37. No further layer increase or automatic promotion. Review results before a separate confirmation or backend comparison.

#### Final placement confirmation

Does the 37-layer gain persist with fresh incident logs and longer inputs? Use `confirm` for offline preview. Only `confirm --run-twelve` authorizes this fixed batch. Require the previous verified 35/36 series and a matching 35/37 series that met both performance criteria. Repeat the same model, ROCm, lazy embeddings, thinking-off, MTP-off, K/V, thread and sampling settings. Keep the 1,024-token generation allowance and 512-token margin.

| Window | Target input tokens | Incidents | Seeds in order | GPU layers per pair |
| --- | ---: | ---: | --- | --- |
| 32K | 24,576 | 743 | 84101, 84102, 84103 | 35/37, 37/35, 35/37 |
| 128K | 98,304 | 2,988 | 84201, 84202, 84203 | 35/37, 37/35, 35/37 |

Use the existing synthetic incident generator with six new seeds. Each pair uses the same prompt and answer key. Pin the hash before loading, tokenize once per worker and reject a first rendered count outside 74–76% of the slot or a second count different from its partner. Require all tokens evaluated, explicit zero reuse, normal stop, all 12 records correct in order and verified release. Persist individual cases and update the batch summary after each case.

Use the placement watchdog, single exclusive lock and file checks above. At most 12 serial workers, one chat per worker, 1,200 seconds total and at most 720 seconds per case within that budget. Stop on the first resource warning, fault, mismatched input, incorrect answer, interruption or uncertain release. Keep the strict 3 GiB free VRAM warning. After each 128K control require more than 4 GiB free at its minimum to continue. This additional 1 GiB allowance reflects the observed 0.90 GiB cost at 32K and does not guarantee the same cost at 128K. No retry or resume.

Score each window separately. For a common ROCm baseline, require 37 to win at least two of three matched pairs and reduce median request time by at least 5% at **both** sizes. Otherwise keep 35 after a complete batch. A stopped batch yields no new selection. Review the saved results before moving to backend comparison. End placement testing here unless a specific failure prevents interpretation. No automatic changes to the runtime or model.

### Step B · Backend comparison

Does standalone Vulkan reduce total request time relative to ROCm on the same RX 7900 XTX at 32K? The completed 32K confirmation block qualifies 37 layers for this comparison only. Leave the stopped 128K block and the common placement decision unresolved. Require the six matching 32K confirmation manifests, verified recovery, prompt hashes, regenerated answers, evaluated counts and the original per-window performance screen. The exclusive lock continues to reject interrupted runs or uncertain cleanup at any context.

Plain `backend` previews offline. Only `backend --run-six` authorizes six fresh serial workers. Use seeds 84101, 84102 and 84103 with ROCm/Vulkan, Vulkan/ROCm and ROCm/Vulkan respectively. Require 24,608, 24,626 and 24,598 input tokens respectively from the saved evidence, rendered once per worker. Hold the installed Q4_K_M weights, 37/42 split, lazy CPU embedding table, 32,768-token slot, q8_0 K/V, Flash Attention, 512 batch and microbatch, six threads, temperature zero, 1,024-token generation allowance, thinking off and MTP off constant.

Pin both GPU libraries, the Vulkan loader, Radeon ICD manifest and driver alongside the existing llama.cpp build. Recheck files and discover both devices before each case. Use separate child environments. Apply [Mesa PCI selection](https://docs.mesa3d.org/envvars.html#envvar-DRI_PRIME) and the [Vulkan driver's manifest](https://github.com/KhronosGroup/Vulkan-Loader/blob/main/docs/LoaderDriverInterface.md) only to the Vulkan child. Disable Mesa's disk shader cache for that child. Require the discrete RX 7900 XTX on ROCm0 and isolated Vulkan0 respectively. Verify actual device, GPU and CPU buffers, q8_0 KV, Flash Attention and at least 14 GiB of dedicated VRAM consumption above baseline before dispatch. The observed 37-layer ROCm model buffer alone was 17,502.54 MiB. Stop on fallback or unknown placement.

Keep the placement watchdog and first-warning stops, including the 3 GiB free VRAM threshold. Bound checks and execution to 1,200 seconds overall, 720 seconds per case within that time, 180 seconds for load, 30 for sizing, 300 for chat and 45 for release. Require zero reuse, all 12 records exactly correct, normal completion and verified cleanup each time. Stop on any fault or interruption. No retry or automatic progression.

Compare paired request times, median and range, first text, prompt and output rates, startup, power and headroom. The primary metric excludes preflight and loading. Flag Vulkan for review only after six passes, at least two faster pairs and at least 5% lower median latency. Keep launch-to-answer times separately, particularly for first-use compilation. The result applies to this 32K workload only.

### Step C · Embedded drafting at 32K

Can Qwen 4's embedded prediction layer reduce total request time for the same structured output without losing correctness or resource margin? Plain `mtp` previews offline. Only `mtp --run-six` authorizes the six fresh, serial workers. Under the run lock require the verified Step A 32K pairs, the latest six Step B attempts and a completed matching summary retaining ROCm. Regenerate trusted fixtures and verify the saved plans, scores, timing and recovery. Use the same three ROCm inputs and exact counts from Step B. Never execute saved output.

Hold ROCm0, the installed Q4_K_M GGUF, 37/42 placement, lazy CPU embedding table, 32,768 context, q8_0 KV, Flash Attention, 512 batch and microbatch, six threads, temperature zero, 1,024 output limit, thinking off and no projector fixed. Test off/2, 2/off and off/2 for seeds 84101–84103. The active mode uses `--spec-type draft-mtp --spec-draft-n-max 2` and requests q8_0 draft K/V. The same file provides the prediction layer. No external model or automatic fallback.

Retain Step B time limits (1,200 s total, 720 per case, 180 load, 30 sizing, 300 chat, 45 release) and hardware stops. Verify the pinned ROCm runtime and device, model, layer split, logged KV types, at least 14 GiB of dedicated VRAM consumption and explicit drafting mode before chat. Stop at the first warning, 3 GiB or less free VRAM, uncertainty, timeout, interruption, incorrect answer or failed recovery. Each chat must complete normally, evaluate the exact input with zero reuse and return all 12 records correctly. After release check draft counts from timings or worker logs. Require positive proposals when enabled, none when disabled, valid accepted counts and agreement when both sources report them. A zero acceptance rate with confirmed proposals is a valid measurement. No retries, resume or automatic progression.

Save `.local/smoke/mtp-<id>.json` and individual worker evidence. Compare all three paired request times, median latency excluding startup, first text, prompt and output rates, startup, power and memory. Report accepted tokens divided by proposed tokens pooled across active workers. Flag MTP for review on this task only after six passes, at least two faster pairs and at least 5% lower median request time. A faster generation rate alone does not establish a lower request time.

## Final handoff

Write one tested profile in configs/qwen4.toml and a self-contained AI-Context.md of about 300–500 words. Include the following.

1. Tested machine, exact model build, date and runtime. State which changes require retesting.
2. A valid minimal /api/chat JSON example matching the profile. Separate server settings from per-request options.
3. Measured resource headroom, cold and warm latency, useful context and output limits, concurrency tested and sustained duration. State workload and sample sizes.
4. Supported reasoning controls, quality tradeoffs, failure signals and unknowns. Give application-level guidance on token budgeting, validation, timeouts, queueing, retries and recovery.
5. Evidence IDs for promoted claims. No dependency on an earlier conversation, repository or single use case. Test that the JSON parses and matches the profile. If no profile qualifies, state that explicitly and omit any claimed working example.

Keep a sanitized docs/evidence.csv with run ID, fingerprint, task and fixture version, settings, repetitions, successes, latency range, memory minima, stop reason and decision. Retain the detailed records locally.

## References

- [Earlier project and historical safeguards](https://github.com/JavierMorenoGomezP/BenchmarkQwen3827B)
- [Local model inventory](https://docs.ollama.com/api/tags) and [loaded models](https://docs.ollama.com/api/ps)
- [Thinking controls](https://docs.ollama.com/capabilities/thinking) and [chat metrics](https://docs.ollama.com/api/chat)
- [Registry tags](https://ollama.com/library/qwen4/tags) and [build matching the earlier ID prefix](https://ollama.com/library/qwen4:35b-a3b-q4_K_M)
