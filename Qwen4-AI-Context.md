# Qwen4 local integration | 26 December 2026

**Use supervised outputs. No unattended profile qualified.** On Ubuntu 26.04.1, Ryzen 9 7900X3D, 32 GB RAM, RX 7900 XTX 24 GB (ROCm0, 272 W, display on iGPU), use the installed text GGUF directly. Ollama automatic placement stopped on resources 3/3 times at 4K. No pull, remote fallback, projector or competing inference.

## Fixed server contract

- Ollama package 0.40.26, bundled llama.cpp 1.2.0-dev `868803eb5`, kernel `7.0.0-56-generic`. Recheck hashes, device, memory, template and task accuracy after any package, driver, kernel, model, placement or prompt change.
- `qwen4:35b-a3b` manifest `2590105c1e3ff8b0af8a47323af2ad954b1d4d547ff93b56ec765f9967d397cd`. Q4_K_M file `/usr/share/ollama/.ollama/models/blobs/sha256-daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5`. Keep the 13.11 GiB embedding table CPU-mapped on demand.
- Run `/usr/local/lib/ollama/llama-server` offline with an ephemeral `LLAMA_API_KEY` and private Unix socket. Set `LD_LIBRARY_PATH=/usr/local/lib/ollama:/usr/local/lib/ollama/rocm_v7_2` and `GGML_BACKEND_PATH=/usr/local/lib/ollama/rocm_v7_2/libggml-hip.so`. Substitute file, socket and profile values.

```text
--offline --host SOCKET --no-webui --no-agent -m FILE --alias qwen4-35b-a3b-q4-k-m
--device ROCm0 -ngl 37 -t 6 -fa on -np 1 -c 65536 -ctk q8_0 -ctv q8_0 -b 512 -ub 512
--jinja --reasoning on --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU
--spec-type draft-mtp --no-mmproj --no-warmup --slots --log-verbosity 4
--spec-draft-n-max 2 --spec-draft-type-k q8_0 --spec-draft-type-v q8_0
--reasoning-effort xhigh --reasoning-format deepseek
```

## Routing policy

K = 1,024 tokens. Each input cap includes history and template. Use the fixed server above unless overridden. These are engineering starting points. Only the xhigh 64K/8K profile has new-build observations.

| Work | Effort | Window / input cap / output, K | GPU layers / K and V / MTP |
|---|---|---|---|
| Easy labels with deterministic checks | off | 64 / 8 / 2 | 37 / q8_0 / 2 |
| Routine extraction, simple transformations | low | 64 / 32 / 4 | 37 / q8_0 / 2 |
| Complex synthesis pilot | high | 64 / 24 / 16 | 37 / q8_0 / 2 |
| Difficult code, regression, state, API, final review | xhigh | 64 / 48 / 8 | 37 / q8_0 / 2 |
| Small ordered exports, verify every ID | low | 64 / 24 / 16 | 37 / q8_0 / 2 |
| Historical longer retrieval | low | 96 or 128 / 64 or 96 / 4 | 35 / q8_0 / 0 |
| Historical sparse lookup only | low | 192 or 256 / 128 or 192 / 4 | 33 / q4_0 / 0 |

Change both effort fields together. For off use `--reasoning off`, omit server effort, send `enable_thinking=false` and `reasoning_effort="off"`. For MTP 0 use `--spec-type none` and omit all three draft flags. Restart for profile changes. Count via `/apply-template` then `/tokenize` with special tokens. Keep input + max_tokens + 512 ≤ window. Reasoning shares output. Split before overflow.

## Candidate request shape

Authenticated `POST /v1/chat/completions` on the owned socket. This describes the observed interface, without a production qualification or Ollama service equivalent.

```json
{"model":"qwen4-35b-a3b-q4-k-m","messages":[{"role":"user","content":"Review the supplied diff for boundary errors. Cite lines and propose a failing test."}],"temperature":0,"max_tokens":8192,"stream":true,"stream_options":{"include_usage":true},"chat_template_kwargs":{"enable_thinking":true,"reasoning_effort":"xhigh"}}
```

Start programming at 24K input. Supply relevant code, invariants, diff and failing test. Request one change. Check equality at thresholds, state transitions and API contracts. Inspect the patch before running trusted tests in isolation. Never execute generated text directly. Validate schema, IDs and source evidence. Accept visible content only after `stop` and `[DONE]`. Reject empty, truncated, leaked reasoning or tool output. Never retry blindly.

Queue one request. Preserve stable prefixes within a trusted session. Load/chat/release deadlines 180/300/45 s. Stop on lost monitoring, pressure, paging, thermal warnings, faults or uncertain cleanup. Keep >3 GiB VRAM and >6 GiB RAM free. Cancel the client and terminate only the owned worker. Verify idle and memory recovery before reuse.

**Evidence.** Older `59b716523`, Phase 5 `f32cbfb1`, xhigh 57/60 vs low 48/60, follow-up `81503b2d` 45/48 missed a mandatory check. Current `7e3e2d56` sessions 3-9, 63/63 scripted answers, six clean sessions, last release unverified. Median cold/repeat 16.44/3.52 s after load. Minimum 4.09 GiB VRAM free and 24.02 GiB RAM available. Longest verified current session 429 s including rests. No sustained or concurrent guarantee.
