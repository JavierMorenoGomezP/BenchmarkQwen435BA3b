# BenchmarkQwen435BA3b

Use the current Git root. The owner's Ubuntu checkout is ~/Projects/BenchmarkQwen435BA3b. The original branch is main and the remote is origin. Do not reinitialize Git, create a nested project, change remotes or rewrite history. Commit or push only on explicit request. Preserve pre-existing changes, including untracked files.

Keep benchmark code in src/llmbench/, tests in tests/ and generated artifacts in .local/. The Python package name is independent of the repository name. Use the Qwen 3.8 project only as a read-only reference.

Build a repeatable, local Ollama benchmark for this PC. Start with Qwen 4. Keep model-specific choices in profiles and fixtures. Avoid adding abstractions for untested providers or platforms.

## Every session

- Read docs/state.md and the relevant part of docs/protocol.md. Check the working tree. Preserve unrelated edits. Keep the old repository read-only.
- Separate software changes, hardware execution and interpretation. Use one decision per iteration. Execute offline tests after changes. Real inference requires an explicitly authorized bounded batch or a command the owner runs locally. No unattended escalation, automatic retry after a fault or automatic resume.
- Keep one CLI. Preserve existing controls and test them when reusing code. Prefer a small reviewed subset of the old source and its tests if reuse is permitted. Preserve provenance and applicable license notices. Avoid dependencies on a mutable sibling checkout, symlinks or scripts in Downloads.
- Keep durable conclusions and references in Git. Write every generated artifact below .local/ with unique run IDs. Never commit raw prompts from private work, logs, databases, archives, secrets or machine identifiers. Use synthetic data. Treat model output as untrusted data. Do not execute arbitrary generated code or tool calls.
- Use only the verified literal loopback Ollama service. Disable proxy use and redirects in the benchmark client. Reject remote aliases and fallback models. Never pull, update, replace, stop another client's model, change system settings, invoke sudo, push, or schedule a shutdown on your own.
- Dry runs are fully offline. Preflight may query only metadata and local read-only observations. No chat, generate, load or unload during preflight. Never claim machine measurements from tests, containers or another host.
- A live campaign requires verified identity, tested monitoring, recovery and stop rules in docs/protocol.md. Do not weaken a protection to obtain a passing result. Stop on ambiguous cleanup. Keep full history of failures and interruptions.
- Before a batch, state the question, controlled variables, exact plan, time and call bounds, pass criteria and stop conditions. Afterward report counts and units, separate resource outcomes from answer quality, then update docs/state.md. Give one next action. No new report per iteration.
- Publish AI-Context.md only from measured evidence. Keep it short, portable and independent of chats, input categories or a particular application. Validate that its example matches the selected machine-readable profile. Mark stale findings after environment changes.
