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

## Phase 1 · One manual cold request

Close VS Code, Chrome, Open WebUI and other Ollama clients, including background jobs that might send requests. Keep the existing Ollama service running. Use an Ubuntu terminal. The standard library is sufficient, so the system Python works without a virtual environment.

```bash
cd ~/Projects/BenchmarkQwen435BA3b
PYTHONPATH=src timeout 45s python3 -B -m llmbench preflight
PYTHONPATH=src python3 -B -m llmbench dry-run
```

Check for an empty `inventory_blockers` list, zero loaded models and adequate headroom. Resolve warnings before proceeding. The next command authorizes **one real request**. It repeats preflight under a lock, screens the journal and requires a healthy independent sample before dispatch.

```bash
PYTHONPATH=src python3 -B -m llmbench smoke --run-once
```

Allow about seven minutes plus final evidence writes. Cold-load duration is unknown. The chat deadline is 300 seconds. A five-second idle expiry provides time to observe placement. The runner allows 45 seconds after the stream for release and memory recovery. The overall deadline is 420 seconds. See [the controls and scoring rules](docs/protocol.md#phase-1-manual-smoke-test).

Press **Ctrl+C once** and let the command finish recording the interruption. A disconnected request may still be active on the service. The benchmark relies on Ollama's idle expiry and sends no separate unload. An unverified release or incomplete record blocks another smoke run. Keep the evidence and investigate any failure before more inference.

### Review

```bash
cd ~/Projects/BenchmarkQwen435BA3b
PYTHONPATH=src python3 -B -m llmbench review
ls -td .local/smoke-*/
```

After reviewing evidence, explicitly resolve an unverified failed run only after the
60-second stable-idle check in [the protocol](docs/protocol.md#resolving-a-stopped-attempt).
It allows up to 1 MiB swap-in but requires zero swap-out, records residual swap, and
does not change the failed inference result:

```bash
PYTHONPATH=src python3 -B -m llmbench review --resolve
```

The review command prints the latest directory and result, or the last events if interrupted. Each run stores the plan, boot and source hashes in `manifest.json`, preflight in `inventory.json`, synchronized observations and request boundaries in `events.jsonl`, and the final outcome in `result.json` when available. `response.correct`, `load_observed`, `release` and `status` answer different questions. A nonzero exit indicates a failed, blocked or incomplete check. Treat output and logs as untrusted local data.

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
