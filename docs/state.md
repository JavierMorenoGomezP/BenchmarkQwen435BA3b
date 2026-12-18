# BenchmarkQwen435BA3b | Current state

Existing checkout: `~/Projects/BenchmarkQwen435BA3b`. The initial empty commit on main was pushed to origin/main. Verify current Git state at the start of work. The original Qwen 3.8 checkout is a separate sibling directory.

**Phase 0 pending.** No Qwen 4 configuration has been validated. No inference is authorized by this file.

## Prior observations to verify locally

- Target Ollama tag `qwen4:35b-a3b`. Earlier local listing showed ID prefix `2590105c1e3f`, 36 GB. Resolve the entire digest from /api/tags. Verify quantization, template and capabilities using /api/show. Stop for reconciliation on an unexpected identity. Do not pull a newer tag.
- Ubuntu 26.04.1 LTS, Ryzen 9 7900X3D, 32 GB DDR5 running at 5200 MT/s, Radeon RX 7900 XTX 24 GB (previously 0000:03:00.0), integrated Radeon (previously 0000:0e:00.0), B650E Steel Legend WiFi BIOS 4.43. Last Qwen 3.8 runs used automatic GPU cooling and a 272 W cap. Verify live settings.
- Previously Ollama 0.40.21 at http://127.0.0.1:11434, local only, one model, one concurrent request, 5m keep-alive, context default 32768 and KV cache q4_0. Record service defaults separately from request overrides and observed runtime state. A KV type is distinct from weight quantization. Verify backend and placement under load.
- Historical Qwen 3.8 tests saw an unexplained reboot before the BIOS update, a sustained free VRAM warning afterward and completed requests with no visible answer. No assumption that the reboot is fixed. Background GPU use mattered. Previous thinking modes, token rates, context limits and quality scores do not transfer.
- Old source if accessible from the owner's computer: ~/Projects/BenchmarkQwen3827B or https://github.com/JavierMorenoGomezP/BenchmarkQwen3827B . Inspect only. Skip campaign scripts, historical data, service installers and system modifications.

## Next decision

Can this exact model be identified and can its first small load be supervised? Record blockers before trying it. A large file on disk does not establish runtime placement or usable context.

## Handoff after each iteration

Replace this section in place. Keep the baseline above current, with provenance.

- Current phase, date and source revision
- Model digest, runtime fingerprint and changes since baseline
- Question, pass criteria, run IDs and sample counts
- Observed outcomes, failures, monitoring gaps and cleanup status
- Decision and evidence, current candidate or validated profile
- One next question and command, with live execution status
