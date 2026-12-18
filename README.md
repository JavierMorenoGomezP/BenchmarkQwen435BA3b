# BenchmarkQwen435BA3b

Local Ollama benchmarking on Ubuntu for `qwen4:35b-a3b`. This repository already has Git history and an upstream branch. Work directly from its root.

Which settings should a program use with my local Qwen 4 installation, and when should it change strategy?

This starter contains instructions and an experiment plan. It has no executable runner or Qwen 4 results yet. Start with [project state](docs/state.md) and [test protocol](docs/protocol.md). The first task for Codex is below. Replace this introduction and the initial prompt with verified setup and usage commands once implemented.

## First Codex session

```text
Work locally in the existing VS Code workspace ~/Projects/BenchmarkQwen435BA3b. Read AGENTS.md, docs/state.md and docs/protocol.md. Check git rev-parse --show-toplevel, git status --short --branch and git remote -v before editing. The repository is already initialized with main tracking origin/main. Preserve its history, branch, remote and existing work. Do not initialize, clone, rename or nest a repository. If the root is wrong, stop and tell me. Complete phase 0 only. My end goal is a validated default for local qwen4:35b-a3b, practical operating limits and a short, standalone AI-Context.md for developing any application on this machine.

Inspect ~/Projects/BenchmarkQwen3827B read-only if accessible. Compare its CLI, preflight, model assumptions, sampler, recovery, scoring and tests to this protocol. Identify specific files worth reusing, what must change, and what to leave behind. Record the source revision. If unavailable, state that and proceed with the minimal independent preflight.

Use one Python package in src/llmbench, one CLI, pyproject.toml and tests/. Keep generated output in .local/. Implement a small read-only preflight and an offline dry run for one proposed smoke request. Test with fixtures, including failure paths. Run the offline tests. Run preflight only if this is my actual Ubuntu desktop and the local Ollama endpoint is available. If it is a different machine, give me the exact local command. Check the full local digest against the previously observed prefix 2590105c1e3f, discover supported thinking controls and distinguish weight quantization from KV cache settings. Report observed vs unknown values, anything that blocks a first load, and a concise plan to reuse the existing protections before inference. Update docs/state.md. Review git status. No inference, pulls, model changes, sudo, service changes, commits or pushes in this iteration. Stop after phase 0.
```

## Next Codex session

```text
Read AGENTS.md and docs/state.md. Inspect the latest relevant local run if present. Explain what passed, what failed and what remains unknown. Choose the smallest experiment that can change the next decision. State the single variable, controls, pass criteria, resource limits, maximum calls, estimated duration and stop conditions before execution. Implement only what this step needs. Run offline tests and show the dry run. Unless I already authorized that exact batch, stop before inference and give the exact command. Update the state after analysis. Do not advance to another batch automatically.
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
