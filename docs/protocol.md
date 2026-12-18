# Qwen 4 experiment plan

The settings, repetitions and durations below are proposals. Record the actual plan before each batch. Every stage can stop with insufficient evidence. No requirement to discover a crash point.

## Decisions in order

| Phase | Question and smallest useful experiment | Gate |
| --- | --- | --- |
| 0. Inventory | Read /api/version, /api/tags, /api/show and /api/ps on 127.0.0.1:11434. Inspect allowlisted service settings, GPU identities, free VRAM, available RAM, swap, memory pressure, sensors, power cap and log access. Show one hypothetical request offline. | Report identity, advertised controls and missing information. No inference. Block live testing on unknown critical conditions. |
| 1. First load | Verify protections first. One streamed /api/chat request with num_ctx 4096, num_predict 512, one small exact-answer task and the lowest verified effort. Set a finite timeout. Observe actual placement, memory, final text and unload. | A load, a valid answer and a verified release are three separate outcomes. Review any failure before another call. Mixed placement can be viable. |
| 2. Repeatability | Repeat a passing setting cold, warm with the same prompt and warm with a changed prompt. Verify cleanup after the sequence. | Compare load cost, cache effects and resource recovery. Stop scaling if already impractical. |
| 3. Capacity | With a fixed tiny prompt, step through 8K, 16K, 32K only while useful and monitored. Probe larger windows only to answer a concrete need. At selected sizes vary actual occupancy independently. | Distinguish allocation, accepted token count, useful accuracy and stable operation. Record last passing and first failing settings or label larger sizes untested. |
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
