# LocalAIProg

Use **Ask** in a trusted local VS Code window. Select one of these models from
**LocalAIProg**. The Ollama extension's original model entries remain separate.
Save work and run **Developer: Reload Window** if the old group is still visible.

| Model | Runtime and weights | Window | Input cap | Total output | Reasoning |
| --- | --- | ---: | ---: | ---: | --- |
| Qwen4 Programming | private llama.cpp, Q4_K_M | 65,536 | 49,152 | 8,192 | xhigh |
| Qwen 3.8 27B Programming | Ollama, Q4_K_M | 32,768 | 22,528 | 8,192 | medium |
| Muse Glimmer 1.5 Programming | Ollama, Q4_K_S | 16,384 | 10,240 | 4,096 | medium |

**Qwen4** uses the existing supervised `~/.local/bin/q4-code` launcher, 37 of
42 layers on ROCm0, Q8_0 KV, MTP depth 2, lazy CPU embeddings and temperature 0.
The worker checks the exact rendered input before inference and releases on exit.

**Qwen 3.8** follows the earlier benchmark's medium/32K/8K recommendation for
`qwen3.8:27b`. All 66 layers fit on the previous stack. Actual placement and
accuracy on Ollama 0.40.26 still require observation.

**Glimmer** is a provisional text profile for `muse-glimmer-1.5:latest`. The
installed model advertises low, medium, high and xhigh, with xhigh as its default.
Start with medium, a 16K context and shorter requests to leave room for the
runtime on this 24 GiB GPU. The package contains projector and draft weights.
The [official model description](https://ollama.com/library/muse-glimmer-1.5)
provides background. No Glimmer speed, accuracy or safe maximum is claimed.

Both Ollama profiles use a pinned local digest, automatic layer placement,
the service's Q4_0 KV setting, temperature zero, seed 7900 and model-default
draft settings. The adapter sends one streamed `POST /api/chat` request with
truncation disabled and five seconds of keep-alive. It never forces an unload.
The input estimate uses three UTF-8 bytes per token, with the actual reported
prompt count checked after inference. Allow extra space for dense code or text
in other languages. Hidden reasoning and visible output share the output budget.

## Commands

- **LocalAIProg: Check Profiles Offline** shows all three configurations.
  This starts no model and sends no chat.
- **LocalAIProg: Ask About Selection** lets you choose a model, then enter a
  question. Only the question and selected text are passed. With no selection
  the question is sent alone. Output opens in an unsaved plain-text document.
- **LocalAIProg: Edit Ollama Profiles** opens `configs/localai-prog.json` in the
  benchmark checkout. Edit only the desired entry, save and reload the window
  to refresh picker metadata. No rebuild or service restart is needed.
  Keep input + output + 512 at or below context. The adapter accepts 4K-64K
  windows and 512-16,384 output tokens. Qwen 3.8 supports low, medium and xhigh.
  These bounds are configuration limits, not validated performance guarantees.

## Operation

Keep the checkout at `~/Projects/BenchmarkQwen435BA3b`. Wait for the loopback
Ollama service on 127.0.0.1:11434 to be idle. One model, one slot and local-only
operation are required. The shared lock also excludes concurrent benchmark work.

Approve **Run locally** only for your own request. Chat providers can receive
background requests. The selected profile receives the editor's supplied
history as a labeled text prompt. No tools, images, model fallback or retries.
An independent watchdog monitors resources and competing clients. Allow a
60-second idle check, up to 300 seconds for chat and 45 seconds for recovery.
Qwen4 has a separate integrity scan and load deadline. Results reach the
editor after verified release. Inspect any interrupted run before continuing.

The Ollama adapter records status and resource readings under `.local/manual/`.
The Qwen4 launcher also saves answers and worker logs there. Keep this directory
private. VS Code and Copilot have their own data handling outside this provider.
Never execute generated code without review.

For read-only checks from the repository root, use the following commands.

```bash
python3 -I -B integrations/vscode/ollama_local.py qwen38 --check
python3 -I -B integrations/vscode/ollama_local.py glimmer --check
PYTHONPATH=src python3 -B -m llmbench phase0_check --engine llama.cpp --weights installed --context 65536
```

The [VS Code provider](https://code.visualstudio.com/api/extension-guides/ai/language-model-chat-provider)
keeps the original installation ID `local-llmbench.qwen4-programming` for in-place
upgrades. Disable or remove **LocalAIProg** from the Extensions panel if needed.
Run `node tests/test_vscode.cjs` and `PYTHONPATH=src python3 -B -m unittest discover -s tests`
for offline checks. The provider needs the local files, launcher and approved
runtime versions. Review identity changes before use.
