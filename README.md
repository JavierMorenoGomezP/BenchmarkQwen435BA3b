# BenchmarkQwen435BA3b

Local Ollama benchmarking on Ubuntu for `qwen4:35b-a3b`. Which settings should an application use on this PC, and when should it change strategy? See the [current evidence](docs/state.md) and [experiment protocol](docs/protocol.md).

**26 December 2026 handoff.** The [latest results](docs/state.md#phase-5--final-resident-results) support a supervised [programming candidate](configs/qwen4.toml). No unattended profile qualified. See the [human guide](Qwen4-Human-Context.md), [Codex configuration](Qwen4-AI-Context.md) and [WhatsApp application design](Qwen4-WA.md). The generated PDF is local at `.local/handoff/Qwen4Report.pdf`.

## VS Code

Select **LocalAIProg** in a local **Ask** chat and choose Qwen4, Qwen 3.8 27B or Muse Glimmer 1.5. You can also run **LocalAIProg: Ask About Selection** in a trusted editor. The original Ollama entries remain separate. See the [provider guide](integrations/vscode/README.md) for the offline profile check, operating limits and local dependencies.

## Command guide

Use `PYTHONPATH=src python3 -B -m llmbench --help` for the full list. In a command such as `phase4m3p5_256k`, the numbers identify Phase 4, Mega 3 and Part 5. The last word describes the experiment. Shared commands such as `review` have no phase prefix.

| Stage | Commands in execution order |
| --- | --- |
| 0–2 | `phase0_plan`, `phase0_check`, `phase1_load`, `phase2_repeat` |
| 3 · Context | `phase3p1_alloc`, `phase3p2_fill`, `phase3p3_fixed` |
| 3 · Placement and backend | `phase3p4_layers`, `phase3p5_confirm`, `phase3p6_backend` |
| 3 · Drafting | `phase3p7_mtp`, `phase3p8_tasks`, `phase3p9_prose` |
| 4 · Reasoning and workload | `phase4_pilot`, `phase4m1_matrix`, `phase4m2_mix` |
| 4 · Mega 3 | `phase4m3p1_context`, `phase4m3p2_memory`, `phase4m3p3_budget`, `phase4m3p3bis_json`, `phase4m3p4_192k`, `phase4m3p5_256k`, `phase4m3p6_export` |
| 5 · [Application checks](#phase-5--application-and-resident-confirmation) | `phase5p1_accuracy`, `phase5p1bis_recheck`, `phase5p2_resident`, `phase5p3_sustain` |

For Phase 4 Mega 3 or Phase 5, put the selected names in order before the flags. The queue runs one part at a time and checks prerequisites. Omit both `--run` and `--sleep` to preview a queue offline. Earlier command names and part flags remain available for existing scripts. Use one naming style per invocation. Saved evidence keeps its original IDs, file paths and field names.

## Phase 0

Use Python 3.11 or newer from the repository root. The CLI uses the standard library. Run the fixture tests and preview one proposed smoke request fully offline.

```bash
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
PYTHONPATH=src python3 -B -m llmbench phase0_plan
```

On the target Ubuntu desktop, collect one inventory with the system Ollama service already running.

```bash
PYTHONPATH=src timeout 45s python3 -B -m llmbench phase0_check
```

Preflight checks the service and loopback listener, then reads only `/api/version`, `/api/tags`, `/api/show` and `/api/ps` at `127.0.0.1:11434`. It checks the pinned build and proposed thinking control, samples local resources and checks journal visibility. It prints a short summary and saves a complete `.local/preflight/preflight-<id>.json`. Null or absent measurements are unknown. Check `settings_source` before interpreting configured defaults.

Use `--json` with preflight, smoke, live repeat or review for the full report on standard output. Progress goes to standard error. Dry runs still print the full offline plan.

Exit status 0 means the inventory checks passed. A nonzero status calls for review of the blockers or command error. Both commands keep inference disabled. The dry run only prints the proposed request and expected answer.

## Phase 1 · Standalone GGUF

The three Ollama tests stopped while loading. The passing standalone configuration reads the installed `qwen4:35b-a3b` Q4_K_M model directly from Ollama's shared store with `/usr/local/lib/ollama/llama-server`. No download, installation, virtual environment, import, copy or symlink is required. The model stays in `/usr/share/ollama/.ollama/models/blobs/`. Keep Ollama and its files unchanged. Only benchmark evidence goes under the project's `.local/`.

The standalone default is `--weights installed`. It requests 35 GPU layers instead of the previous full offload, lazy CPU embeddings, 4,096 context, q8_0 KV, one 512-token answer budget and no vision projector, thinking or speculative decoding. This passed two short runs. See the [current evidence](docs/state.md) for subsequent long-input tests.

### Verify without loading

Close VS Code, Chrome, Open WebUI and other clients. Leave Ollama running idle so the watchdog can exclude competing use. From an Ubuntu terminal run

```bash
cd ~/Projects/BenchmarkQwen435BA3b
PYTHONPATH=src python3 -B -m llmbench phase0_plan --engine llama.cpp --weights installed
PYTHONPATH=src python3 -B -m llmbench phase0_check --engine llama.cpp --weights installed
```

Preflight verifies the Ollama tag against the Phase 0 manifest digest and screens the current boot journal before file verification. A journal blocker skips the expensive model scan. A clean screen allows the runtime and HIP backend checks and a full SHA-256 read of the 36.08 GB model layer. Disk activity during this step is expected and can last several minutes. The worker starts only in a live run after the watchdog repeats the journal check. Check for empty `inventory_blockers` and `warnings` lists and zero loaded models. Stop on any issue. Preflight always reports `live_enabled: false`.

A suspended RX 7900 XTX may hide its sensors. The strict sampler briefly opens its verified render node read-only to wake it and requires fresh measurements. No power settings change. An isolated integrated GPU display warning at boot can appear as a note under the [journal criteria](docs/protocol.md#phase-1-standalone-gguf). Repeated, recent or live timeouts still stop the run.

A kernel fault from earlier in the current boot remains visible to the watchdog. Waiting or using `review --resolve` cannot clear it. A run with `release: "not requested"` and no worker start requires no cleanup. Inspect the reported event and avoid further inference until the blocker is resolved.

### One manual request

Only after a clean check, authorize one request with

```bash
PYTHONPATH=src python3 -B -m llmbench phase1_load --engine llama.cpp --weights installed --run-once
```

This repeats preflight under the run lock and verifies the watchdog before starting a private worker. Allow up to 12 minutes plus final evidence writes. The [plan](docs/protocol.md#phase-1-standalone-gguf) allows 180 seconds to load, 300 seconds for chat and 45 seconds for recovery. Press **Ctrl+C once** to cancel and let cleanup finish. The runner stops only its own worker. It never retries. Review after any outcome. A failed or interrupted run may need investigation before cleanup can be verified.

### Optional smaller weights

Only a separate comparison with Unsloth requires the [two UD-IQ4_XS files](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-IQ4_XS). Its offline preview is `PYTHONPATH=src python3 -B -m llmbench phase0_plan --engine llama.cpp --weights ud-iq4-xs`. This profile expects both original filenames in `/usr/share/ollama/.ollama/models/gguf/UD-IQ4_XS/`, a separate subdirectory of the shared store. It is absent and the parent is service-owned. The benchmark never creates this directory, writes into the store, registers a model or switches builds on failure. No setup for this alternative is needed now.

### Original Ollama series

Omitting `--engine` still selects Ollama. The [original plan](docs/protocol.md#phase-1-manual-smoke-test) is retained for comparison. Do not repeat that configuration after the three stops.

## Phase 2 · Repeatability

The installed standalone profile passed its first cold smoke test. Preview the three-request sequence offline with

```bash
PYTHONPATH=src python3 -B -m llmbench phase2_repeat --engine llama.cpp --weights installed
```

For a separately authorized [repeatability test](docs/protocol.md#phase-2-standalone-repeatability), append `--run-three` to that command. It requires a matching cold pass and runs one fresh worker, a repeated prompt and a changed prompt before cleanup. Each request has a 60-second timeout. The 12-minute total limit includes file verification. Inspect `responses` in order for the individual request timings and scores. The singular `response` is the last request. Launch-to-answer times refer to the first call.

## Phase 3 Part 1 · Context allocation

The [8K pilot](docs/protocol.md#phase-3-part-1--8k-allocation-pilot) passed. Keep the same installed model and small prompt for the [larger allocations](docs/protocol.md#larger-allocations). Each K means 1,024 tokens. From the project root you can preview any single size offline, for example

```bash
PYTHONPATH=src python3 -B -m llmbench phase0_plan --engine llama.cpp --weights installed --context 16384
```

Close other clients and keep the Ollama service idle. Run **one command at a time** in order. Each command checks the preceding results and runs its own preflight, including a full model hash. It loads a fresh private worker, checks the requested slot size, asks for 19 + 23 once, records `model.kv_buffers_mib` by device and verifies recovery. The default stays at 4,096 tokens. These experiments measure allocation with a tiny prompt. Long-input accuracy is a separate test.

| Window | One real inference command |
| --- | --- |
| 16K | `PYTHONPATH=src python3 -B -m llmbench phase3p1_alloc --engine llama.cpp --weights installed --context 16384 --run-once` |
| 32K | `PYTHONPATH=src python3 -B -m llmbench phase3p1_alloc --engine llama.cpp --weights installed --context 32768 --run-once` |
| 64K | `PYTHONPATH=src python3 -B -m llmbench phase3p1_alloc --engine llama.cpp --weights installed --context 65536 --run-once` |
| 96K | `PYTHONPATH=src python3 -B -m llmbench phase3p1_alloc --engine llama.cpp --weights installed --context 98304 --run-once` |
| 128K | `PYTHONPATH=src python3 -B -m llmbench phase3p1_alloc --engine llama.cpp --weights installed --context 131072 --run-once` |

Review the printed result after each command. Continue only on `status: passed`, `release: verified` and the expected `model.context`. Stop on any failure, warning, interruption or unclear cleanup. Press Ctrl+C once to interrupt and let the program finish cleanup. There is no automatic progression or retry. Each run has a 12-minute overall limit.

## Phase 3 Part 2 · Long-input workload

The [incident handoff test](docs/protocol.md#phase-3-part-2--long-input-workload) measures how well Qwen retrieves exact fields across a large prompt. Each run uses one private llama.cpp worker and one chat. Start with the verified 16K window. Close unrelated applications and other clients, leaving the Ollama service idle. From the project root, preview offline with

```bash
PYTHONPATH=src python3 -B -m llmbench phase3p2_fill --engine llama.cpp --weights installed --context 16384
```

For the first live run only, use

```bash
PYTHONPATH=src python3 -B -m llmbench phase3p2_fill --engine llama.cpp --weights installed --context 16384 --run-once
```

| Window | Context argument | Target input tokens | Output limit |
| --- | ---: | ---: | ---: |
| 16K | 16384 | 12,288 | 1,024 |
| 32K | 32768 | 24,576 | 1,024 |
| 64K | 65536 | 49,152 | 1,024 |
| 96K | 98304 | 73,728 | 1,024 |
| 128K | 131072 | 98,304 | 1,024 |

Each manual launch reads the model and runtime files once to verify their SHA-256 fingerprints before GPU loading. This benchmark check detects file changes between experiments. Its time is included in Checks and excluded from Load and Answer. The private worker sizes a synthetic incident log, then answers one request for 12 specific records. The terminal reports the actual input and output tokens, retrieval score, throughput and sampled GPU, RAM and disk activity. Each window is a separate manual decision. Inspect the printed outcome before deciding on a larger window. No automatic retry or progression. Interrupt with Ctrl+C once and wait for cleanup. The overall limit is 12 minutes.

The run saves its result before printing the summary. **Review is optional.** Use `PYTHONPATH=src python3 -B -m llmbench review` to redisplay the latest summary or append `--json` for the full saved result. The existing run directory under `.local/smoke/` also includes `workload.json` after sizing, with the exact request, answer key, target positions, sizing counts and prompt hash. Treat the response as untrusted data. Keep these files private.

## Phase 3 Part 3 · Same input across five windows

After the five long-input passes, measure the cost of reserving a larger window for the **same 12,292-token request**. Preview offline with `PYTHONPATH=src python3 -B -m llmbench phase3p3_fixed`. Close other GPU clients and leave Ollama idle before authorizing the batch.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase3p3_fixed --run-five
```

This authorizes up to five chats in sequence at 128K, 96K, 64K, 32K and 16K. Each uses a fresh worker, installed Q4_K_M weights, 35 GPU layers, q8_0 KV and thinking off. The first worker's checks include a full model hash. Later checks verify the same files within this invocation. Allow roughly 4–6 minutes with a 20-minute overall limit. To authorize only the 128K control, use `--run-once` in place of `--run-five`.

The [comparison](docs/protocol.md#phase-3-part-3--fixed-input-comparison) stops at the first failure or uncertain release. Press Ctrl+C once and wait for cleanup to interrupt it. After a fault or reboot, preserve the files for review before any further test. The console prints the path to `.local/smoke/compare-<id>.json`, which links the individual run directories. No separate review command is required.

## Phase 3 Part 4 · GPU placement

The [placement comparison](docs/protocol.md#phase-3-part-4--gpu-placement-comparison) requires the saved 32K fixed-input control. The original `phase3p4_layers --run-six` batch compared 35 and 36 layers. The second batch checked that evidence and compared 35 and 37. Both completed on this desktop. The second command is recorded here for reproducibility.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase3p4_layers --candidate 37 --run-six
```

Allow about four minutes, with a 20-minute overall limit. One fresh ROCm worker at a time answers the same 12,292-token request at 32K. The three pairs use 35/37, 37/35 and 35/37 GPU layers. Only the first preflight hashes the full GGUF. The script checks the files, placement, watchdog, exact answers and release for every worker. A single resource warning, failure or uncertain release ends the batch. To interrupt, press Ctrl+C once and wait for cleanup.

The terminal shows the median and range of request times, paired wins and a provisional recommendation. The summary in `.local/smoke/placement-<id>.json` links the six individual run directories as they complete. Keep partial evidence for review after a stop or reboot. There is no automatic retry, resume, backend switch or change to the default.

## Phase 3 Part 5 · Placement confirmation

The saved batch stopped on a wrong answer at 128K on request 9. The 32K pairs passed. Leave the placement evidence intact. The JSON and Python comparisons are complete. See the [Mega 2 results](docs/state.md#mega-2-results). The original command below is retained for reproducibility.

The 37-layer candidate passed the short comparison. Preview the final placement batch offline with `PYTHONPATH=src python3 -B -m llmbench phase3p5_confirm`. Close unnecessary programs, leave Ollama idle, then run this once from a terminal.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase3p5_confirm --run-twelve
```

Allow about 14–17 minutes, with a 20-minute overall limit. This [final placement check](docs/protocol.md#phase-3-part-5--final-placement-confirmation) compares 35 and 37 GPU layers on three new inputs each at 32K and 128K. A fresh worker handles each request. The script prints the per-window results and saves them in `.local/smoke/confirm-<id>.json` alongside the individual run directories. No further placement sweep is planned.

The first resource warning, failed check, incorrect answer or uncertain release ends the batch. At 128K the 35-layer control must leave more than 4 GiB free before continuing. Press Ctrl+C once to interrupt and wait for cleanup. Preserve the files after a stop or reboot. There is no automatic retry or resume.

## Phase 3 Part 6 · ROCm and Vulkan at 32K

The [backend experiment](docs/protocol.md#phase-3-part-6--backend-comparison) uses the three completed 32K inputs, 37 GPU layers, q8_0 KV, thinking and MTP off. Preview offline with `PYTHONPATH=src python3 -B -m llmbench phase3p6_backend`. Close unnecessary applications and leave Ollama idle. From a terminal run

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase3p6_backend --run-six
```

Allow roughly 4–7 minutes based on ROCm timings, with a 20-minute overall limit. The [Part 6 results](docs/state.md#step-b--rocm-wins-at-32k) favor ROCm for this workload. The script checks the pinned libraries and both device listings before the first load. It refuses to substitute another GPU or backend. The first resource warning, verification error, wrong answer or uncertain release stops the batch. Press Ctrl+C once to interrupt and wait for cleanup.

The script prints the comparison and saves `.local/smoke/backend-<id>.json` with links to the individual runs. Keep partial evidence after a stop. No service settings change and no automatic retries.

## Phase 3 Part 7 · Embedded drafting at 32K

Compare ordinary decoding with the installed model proposing up to two tokens at a time for verification. The [protocol](docs/protocol.md#phase-3-part-7--embedded-drafting-at-32k) reuses the three Part 6 inputs on ROCm with 37 GPU layers and thinking off. Preview offline with `PYTHONPATH=src python3 -B -m llmbench phase3p7_mtp`. No new model or install is needed.

Close other applications, leave Ollama idle and run once in a terminal.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase3p7_mtp --run-six
```

Allow roughly 4–7 minutes including the first integrity scan, with a 20-minute overall limit. One worker runs at a time. The first fault, warning, unverified drafting mode, incorrect answer or uncertain release stops the batch. Press Ctrl+C once and wait for cleanup to interrupt. The console prints the result. Keep `.local/smoke/mtp-<id>.json` and the linked run folders after any stop or reboot. Review partial evidence before another run. There is no automatic retry.

## Phase 3 Part 8 · Python and English output

This batch stopped at request nine on English wording. Keep that evidence and use [English v2](#phase-3-part-9--english-v2) for the next run. The original command is retained for reference.

The [JSON comparison](docs/state.md#step-c--json-drafting-results) passed. The [original task test](docs/protocol.md#phase-3-part-8--python-and-english-output) repeats the drafting comparison on Python lookup assertions and English summaries. It checks generated code as text. No generated code runs. Preview offline with `PYTHONPATH=src python3 -B -m llmbench phase3p8_tasks`.

Close unnecessary applications, leave Ollama idle and run once in a terminal.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase3p8_tasks --run-twelve
```

Allow roughly 7–10 minutes including the first integrity scan, with a 20-minute overall limit. The command runs three matched pairs per task, one worker at a time. It stops on the first resource warning, wrong answer, verification failure or uncertain cleanup. Press Ctrl+C once and wait for cleanup to interrupt. Keep `.local/smoke/mtp-tasks-<id>.json` and its linked worker directories after any stop or reboot. Review partial results before any further experiment.

## Phase 3 Part 9 · English v2

The [saved batch](docs/state.md#step-c--english-v2-results) stopped on formatting with verified release. Keep it for review. The next command is in [Phase 4](#phase-4--mega-2).

The [six new requests](docs/protocol.md#phase-3-part-9--english-v2) compare two-token drafting and ordinary decoding on English summaries. The prompt now lists accepted verb forms. The original strict score remains recorded. Preview offline with `PYTHONPATH=src python3 -B -m llmbench phase3p9_prose`.

Close unnecessary applications, leave Ollama idle and run once in a terminal.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase3p9_prose --run-six
```

Allow roughly 5–7 minutes including the first integrity scan. The overall limit is 20 minutes. The command checks the reviewed stop and refuses changed or newer history. A warning, wrong answer, failed verification or uncertain release ends the batch. Press Ctrl+C once and wait for cleanup to interrupt. Keep `.local/smoke/mtp-prose-<id>.json` and the linked run folders after any stop or reboot. Review partial results before further testing.

## Phase 4 · Thinking pilot

The [thinking comparison](docs/protocol.md#phase-4--thinking-pilot) uses three short paired tasks, a 32K worker, MTP depth two and a 2,048-token budget shared by reasoning and the answer. Preview offline with `PYTHONPATH=src python3 -B -m llmbench phase4_pilot`.

The [pilot results](docs/state.md#phase-4--thinking-pilot-results) are complete. Preserve the six reviewed workers and the [reviewed preflight stop](docs/state.md#conservative-matrix-preflight-stop) for the next command.

## Phase 4 · Mega 1

[Batch 1](docs/protocol.md#phase-4--mega-1) compares four reasoning settings on identical incident logs within each window and fill. It uses the installed model with the standalone worker. No extra download, environment or package is needed. Preview offline with `PYTHONPATH=src python3 -B -m llmbench phase4m1_matrix`.

[Mega 1 finished](docs/state.md#mega-1-results) with 48 exact answers. The continuation preserved the original 22 rows and added 26. Retain the prior stops and all worker directories.

## Phase 4 · Mega 2

The [realistic workload protocol](docs/protocol.md#phase-4--mega-2) compares 16K to 64K, 20% to 85% input fill and all four reasoning efforts. It adds a long export, a few matched configuration checks and a three-chat resident worker. The installed model, existing Python standard library and local llama.cpp runtime suffice.

The [rehearsal](docs/state.md#mega-2-rehearsal-results) and [full campaign](docs/state.md#mega-2-results) are complete. All 268 cases and 91 deferred rechecks finished across two sessions. The commands below document past runs. Preview either plan offline by leaving out `--run`.

The original rehearsal command is recorded here for reference.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase4m2_mix --short --retry-wrong --run
```

The rehearsal took 19 min 26 s including the integrity scan. All 11 cases and 13 planned chats completed. The 20-minute limit left too little time for the optional recheck. The full command verifies the reviewed rehearsal and software hashes. A timeout or operational stop leaves the full run blocked for review.

The original full run used this command.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase4m2_mix --retry-wrong --run
```

The full run has 268 cases and 272 planned chats. Allow roughly 9–13 hours for the first pass. Each 50 rechecks could add about 1.5–2.5 hours. The overall limit is 24 hours and 538 chats including rechecks. Estimates depend on output length, cooling and disk speed. Both modes stop early if necessary. Neither automatically starts another batch. Press Ctrl+C once and wait for cleanup to interrupt.

`--retry-wrong` queues a complete, incorrect response for one extra attempt after first-pass coverage, subject to time and call limits. Omit it to disable rechecks. The original score stays in the denominator. A verified output budget exhaustion is recorded separately. Any resource warning, hardware fault, missing control, broken stream, timeout, invalid identity or uncertain cleanup stops the run. Never rerun a stopped session without reviewing its evidence.

Keep `.local/smoke/mega2-short-<id>.json` or `.local/smoke/mega2-full-<id>.json` and the linked `smoke-*` directories. The command displays the exact path. Summaries are updated after every case, and the worker events are flushed independently. After a reboot, preserve the newest worker even when it is missing from the summary. The `review` command below shows only the most recent worker.

## Phase 4 · Mega 3

The [six-part experiment](docs/protocol.md#phase-4--mega-3) runs the selected parts sequentially on one GPU. Choose distinct parts in increasing order. For example, `phase4m3p5_256k` selects Phase 4 Mega 3 Part 5. Without `--run` the command only prints the plan offline.

| Part | Question | Requests |
| --- | --- | ---: |
| 1 | Does low effort preserve the same facts in 64K, 96K and 128K windows? | 90 |
| 2 | How do GPU layers, Q8/Q4 KV and MTP affect accuracy, headroom and speed at 96K and 128K? | 108 |
| 3 | Can 4K–32K output budgets rescue difficult reasoning tasks at 64K? | 120 |
| 3Bis | Can clearer instructions produce directly parseable JSON at 128K? | 15 |
| 4 | How useful is 192K from 8K input through 85% occupancy? | 60 |
| 5 | How useful is 256K, including the same 96K inputs? | 54 |
| 6 | Does exporting 96 records in groups of 24, 12 or 8 reduce errors? | 150 |

[Mega 3 is complete](docs/state.md#mega-3-conclusions). All 597 requests have verified release, including the 256K allocation and 24 export jobs. The runner refuses repeats. Preview the final two schedules offline with the following command.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase4m3p5_256k phase4m3p6_export
```

Each answer shows prompt processing and generation in tokens per second when measured. Generation includes reasoning. Each part ends with the median of each rate. During cooling, `hottest` is the current maximum across CPU, GPU edge, junction, memory and integrated GPU. The detailed sensor names stay in the event log.

Interactive terminals show correct answers in green and errors in red. Field scores use green for a full pass, yellow above 80% with partial credit, bright red for nonzero scores through 80%, and dark red for zero. A full field count with an invalid schema or budget stop remains red. Redirected output, JSON, `TERM=dumb` and `NO_COLOR` use plain text.

Parts 4 and 5 also require measured headroom and accuracy at the previous size. A blocked check or operational failure ends the queue. Wrong answers and verified budget misses are recorded once. There is no short mode, automatic retry or resume. To interrupt press Ctrl+C once and wait for cleanup. Preserve the summaries and linked worker folders after any stop or reboot. Inspect them before further testing.

```bash
ls -lt .local/smoke/mega3-p*.json
```

## Phase 5 · Application and resident confirmation

[Part 1Bis](docs/state.md#phase-5--part-1bis-results) stopped after 48 requests. Xhigh remains unqualified for unattended correctness. No repeat is needed. The remaining tests measure resident behavior using the installed Q4_K_M weights, standalone llama.cpp on ROCm0, 64K context, 37 GPU layers, Q8_0 KV, MTP depth two and xhigh with 8,192 output tokens. Keep your normal desktop open, Ollama idle and other inference clients inactive.

| Part | Question | Requests | Estimate | Limit |
| --- | --- | ---: | ---: | ---: |
| 2 | How do cache reuse, source edits, follow-ups and topic switches affect latency and correctness? | 12 sessions × 9 turns | ~2 h | 3 h |
| 3 (optional) | Does one model load stay responsive through three cycles with long idle periods? | 1 session × 18 turns | 45–60 min | 1 h |

**Historical commands only.** The reviewed retry below already ran. It carried sessions 1 and 2, verified sessions 3–8 on the updated runtime and stopped after session 9 during recovery. The remaining queue and shutdown examples describe previous operation. Do not use the session 3 retry for the new stop.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase5p2_resident phase5p3_sustain --retry-3 --run --sleep
```

Omit both `--run` and `--sleep` for the offline schedule. After a later deliberate pause replace `--retry-3` with `--resume`. A failed idle check or initial runtime preflight before queue creation leaves the retry available and does not request shutdown. The preflight report is in `.local/preflight/`.

**Original selection.** Run Part 2 alone or include `phase5p3_sustain` for the optional sustained test. Omit `--run` for a fully offline preview.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase5p2_resident --run
```

**Optional power-off.** Save other work before using `--sleep`. This example runs both parts and asks Ubuntu to power off 120 seconds after the queue ends, including failure or a deliberate pause. Leave the terminal open. To cancel shutdown press Ctrl+C during the countdown. Ubuntu may deny the request. The runner never elevates privileges or forces shutdown. Invalid arguments, a busy lock and blocked history checks do not start a countdown.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase5p2_resident phase5p3_sustain --run --sleep
```

**Pause and resume.** Press Ctrl+C once during testing. Allow the current request, release and cooling checks to finish. Wait for the `Paused` checkpoint. Reuse your original part selection with `--resume`. Add `--sleep` again only if you want power-off. For the two-part example use

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
PYTHONPATH=src python3 -B -m llmbench phase5p2_resident phase5p3_sustain --resume --run
```

Completed sessions are retained. The interrupted session starts cold again to restore cache conditions. Part 3 requires one continuous session and restarts from its beginning. Preserve the runner and evidence between commands. After a fault, uncertain release or unexpected reboot, inspect the evidence before further testing. See the [protocol](docs/protocol.md#phase-5--application-and-resident-confirmation).

```bash
ls -lt .local/smoke/phase5-p*.json
```

## Review

```bash
cd ~/Projects/BenchmarkQwen435BA3b
PYTHONPATH=src python3 -B -m llmbench review
ls -td .local/smoke/smoke-*/
ls -t .local/preflight/preflight-*.json
```

After reviewing evidence, explicitly resolve an unverified failed run only after the
60-second stable-idle check in [the protocol](docs/protocol.md#resolving-a-stopped-attempt).
It allows up to 1 MiB swap-in but requires zero swap-out, records residual swap, and
leaves the inference marked failed. Skip resolution for an already reviewed run.

```bash
PYTHONPATH=src python3 -B -m llmbench review --resolve
```

The review command prints the latest directory and a result summary, or the last event names if interrupted. Each smoke, repeatability or workload run has a directory under `.local/smoke/`. It stores the plan, boot and source hashes in `manifest.json`, preflight in `inventory.json`, synchronized observations and request boundaries in `events.jsonl`, and the final outcome in `result.json` when available. A standalone launch also writes `server.log`. `response.correct`, `load_observed`, `release` and `status` answer different questions. A nonzero exit indicates a failed, blocked or incomplete check. Treat output and logs as untrusted local data.

After a failure, inspect current service and kernel logs. After an unexpected restart, first preserve the run directory and inspect the previous boot and current boot before further work. Journal retention determines what is available.

```bash
journalctl --list-boots --no-pager
journalctl -b -1 -k -n 250 --no-pager
journalctl -b -1 -u ollama.service -n 200 --no-pager
journalctl -b 0 -k -p warning --no-pager
journalctl -b 0 -u ollama.service -n 100 --no-pager
```

## File ownership

| Location | Purpose |
| --- | --- |
| AGENTS.md | Persistent instructions for Codex |
| docs/state.md | Current decision, evidence and next step. Rewrite the current state in place |
| docs/protocol.md | Methods, scoring and criteria agreed before experiments |
| pyproject.toml and src/llmbench/ | One CLI, testable modules and minimal dependencies |
| configs/ and cases/ | Reusable TOML profiles and versioned synthetic fixtures |
| tests/ | Offline tests with fake services and sensor readings |
| .local/smoke/ | Smoke and repeatability run directories with their own inventories, results and logs, plus the shared run lock |
| .local/preflight/ | Standalone preflight JSON reports, including blocked checks |
| .local/references/ | Local reference material |
| docs/evidence.csv | Small sanitized record of decision-relevant comparisons, including failed boundaries |
| configs/qwen4.toml and AI-Context.md | Validated default and standalone guidance, published when supported |

Create files only when needed. Use one CLI with options for different experiments. Avoid scripts named after runs. Keep backups of local evidence outside Git before cleaning the working tree. Git ignores do not protect files from deletion.
