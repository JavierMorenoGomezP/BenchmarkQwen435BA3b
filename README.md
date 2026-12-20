# BenchmarkQwen435BA3b

Local Ollama benchmarking on Ubuntu for `qwen4:35b-a3b`. Which settings should an application use on this PC, and when should it change strategy? See the [current evidence](docs/state.md) and [experiment protocol](docs/protocol.md).

## Phase 0

Use Python 3.11 or newer from the repository root. The CLI uses the standard library. Run the fixture tests and preview one proposed smoke request fully offline.

```bash
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
PYTHONPATH=src python3 -B -m llmbench dry-run
```

On the target Ubuntu desktop, collect one inventory with the system Ollama service already running.

```bash
PYTHONPATH=src timeout 45s python3 -B -m llmbench preflight
```

Preflight checks the service and loopback listener, then reads only `/api/version`, `/api/tags`, `/api/show` and `/api/ps` at `127.0.0.1:11434`. It checks the pinned build and proposed thinking control, samples local resources and checks journal visibility. It prints JSON and saves a unique `.local/preflight-<id>.json`. Null or absent measurements are unknown. Check `settings_source` before interpreting configured defaults.

Exit status 0 means the inventory checks passed. A nonzero status calls for review of the blockers or command error. Both commands keep inference disabled. The dry run only prints the proposed request and expected answer.

## Phase 1 · Standalone GGUF

The three Ollama tests stopped while loading. The passing standalone configuration reads the installed `qwen4:35b-a3b` Q4_K_M model directly from Ollama's shared store with `/usr/local/lib/ollama/llama-server`. No download, installation, virtual environment, import, copy or symlink is required. The model stays in `/usr/share/ollama/.ollama/models/blobs/`. Keep Ollama and its files unchanged. Only benchmark evidence goes under the project's `.local/`.

The standalone default is `--weights installed`. It requests 35 GPU layers instead of the previous full offload, lazy CPU embeddings, 4,096 context, q8_0 KV, one 512-token answer budget and no vision projector, thinking or speculative decoding. This passed two short runs. Longer workloads remain untested.

### Verify without loading

Close VS Code, Chrome, Open WebUI and other clients. Leave Ollama running idle so the watchdog can exclude competing use. From an Ubuntu terminal run

```bash
cd ~/Projects/BenchmarkQwen435BA3b
PYTHONPATH=src python3 -B -m llmbench dry-run --engine llama.cpp --weights installed
PYTHONPATH=src python3 -B -m llmbench preflight --engine llama.cpp --weights installed
```

Preflight verifies the Ollama tag against the Phase 0 manifest digest. It separately reads the 36.08 GB model layer in full to check its SHA-256, verifies the server and HIP backend, lists devices, checks Ollama residency and samples the desktop. It may take minutes depending on storage. Check for empty `inventory_blockers` and `warnings` lists and zero loaded models. Stop on any issue. Preflight always reports `live_enabled: false`.

### One manual request

Only after a clean check, authorize one request with

```bash
PYTHONPATH=src python3 -B -m llmbench smoke --engine llama.cpp --weights installed --run-once
```

This repeats preflight under the run lock and verifies the watchdog before starting a private worker. Allow up to 12 minutes plus final evidence writes. The [plan](docs/protocol.md#phase-1-standalone-gguf) allows 180 seconds to load, 300 seconds for chat and 45 seconds for recovery. Press **Ctrl+C once** to cancel and let cleanup finish. The runner stops only its own worker. It never retries. Review after any outcome. A failed or interrupted run may need investigation before cleanup can be verified.

### Optional smaller weights

Only a separate comparison with Unsloth requires the [two UD-IQ4_XS files](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-IQ4_XS). Its offline preview is `PYTHONPATH=src python3 -B -m llmbench dry-run --engine llama.cpp --weights ud-iq4-xs`. This profile expects both original filenames in `/usr/share/ollama/.ollama/models/gguf/UD-IQ4_XS/`, a separate subdirectory of the shared store. It is absent and the parent is service-owned. The benchmark never creates this directory, writes into the store, registers a model or switches builds on failure. No setup for this alternative is needed now.

### Original Ollama series

Omitting `--engine` still selects Ollama. The [original plan](docs/protocol.md#phase-1-manual-smoke-test) is retained for comparison. Do not repeat that configuration after the three stops.

### Phase 2 · Repeatability

The installed standalone profile passed its first cold smoke test. Preview the three-request sequence offline with

```bash
PYTHONPATH=src python3 -B -m llmbench repeat --engine llama.cpp --weights installed
```

For a separately authorized [repeatability test](docs/protocol.md#phase-2-standalone-repeatability), append `--run-three` to that command. It requires a matching cold pass and runs one fresh worker, a repeated prompt and a changed prompt before cleanup. Each request has a 60-second timeout. The 12-minute total limit includes file verification. Inspect `responses` in order for the individual request timings and scores. The singular `response` is the last request. Launch-to-answer times refer to the first call.

### Phase 3 · Context allocation

The [8K pilot](docs/protocol.md#phase-3--8k-allocation-pilot) passed. Keep the same installed model and small prompt for the [larger allocations](docs/protocol.md#larger-allocations). Each K means 1,024 tokens. From the project root you can preview any single size offline, for example

```bash
PYTHONPATH=src python3 -B -m llmbench dry-run --engine llama.cpp --weights installed --context 16384
```

Close other clients and keep the Ollama service idle. Run **one command at a time** in order. Each command checks the preceding results and runs its own preflight, including a full model hash. It loads a fresh private worker, checks the requested slot size, asks for 19 + 23 once, records `model.kv_buffers_mib` by device and verifies recovery. The default stays at 4,096 tokens. These experiments measure allocation with a tiny prompt. Long-input accuracy is a separate test.

| Window | One real inference command |
| --- | --- |
| 16K | `PYTHONPATH=src python3 -B -m llmbench smoke --engine llama.cpp --weights installed --context 16384 --run-once` |
| 32K | `PYTHONPATH=src python3 -B -m llmbench smoke --engine llama.cpp --weights installed --context 32768 --run-once` |
| 64K | `PYTHONPATH=src python3 -B -m llmbench smoke --engine llama.cpp --weights installed --context 65536 --run-once` |
| 96K | `PYTHONPATH=src python3 -B -m llmbench smoke --engine llama.cpp --weights installed --context 98304 --run-once` |
| 128K | `PYTHONPATH=src python3 -B -m llmbench smoke --engine llama.cpp --weights installed --context 131072 --run-once` |

Review the printed result after each command. Continue only on `status: passed`, `release: verified` and the expected `model.context`. Stop on any failure, warning, interruption or unclear cleanup. Press Ctrl+C once to interrupt and let the program finish cleanup. There is no automatic progression or retry. Each run has a 12-minute overall limit.

### Review

```bash
cd ~/Projects/BenchmarkQwen435BA3b
PYTHONPATH=src python3 -B -m llmbench review
ls -td .local/smoke-*/
```

After reviewing evidence, explicitly resolve an unverified failed run only after the
60-second stable-idle check in [the protocol](docs/protocol.md#resolving-a-stopped-attempt).
It allows up to 1 MiB swap-in but requires zero swap-out, records residual swap, and
leaves the inference marked failed. Skip resolution for an already reviewed run.

```bash
PYTHONPATH=src python3 -B -m llmbench review --resolve
```

The review command prints the latest directory and result, or the last events if interrupted. Each run stores the plan, boot and source hashes in `manifest.json`, preflight in `inventory.json`, synchronized observations and request boundaries in `events.jsonl`, and the final outcome in `result.json` when available. A standalone launch also writes `server.log`. `response.correct`, `load_observed`, `release` and `status` answer different questions. A nonzero exit indicates a failed, blocked or incomplete check. Treat output and logs as untrusted local data.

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
| .local/ | Ignored database, logs, manifests, diagnostics, exports and private paths |
| docs/evidence.csv | Small sanitized record of decision-relevant comparisons, including failed boundaries |
| configs/qwen4.toml and AI-Context.md | Validated default and standalone guidance, published when supported |

Create files only when needed. Use one CLI with options for different experiments. Avoid scripts named after runs. Keep backups of local evidence outside Git before cleaning the working tree. Git ignores do not protect files from deletion.
