"""Hold runtime identity, thermal thresholds and matched prompts stable across batches."""

CLEANUP_RESERVE = 30
IDLE_BELOW_C = dict.fromkeys(("cpu_c", "gpu_edge_c", "gpu_junction_c", "gpu_mem_c", "igpu_c"), 60)


def environment(report):
    """Compare stable settings only. Live headroom is checked separately."""
    host = report["desktop"]
    return {**{k: host[k] for k in ("kernel", "cpu", "bios")},
            "gpu": {k: host["dedicated"][k] for k in ("pci", "device", "driver", "power_cap_w")},
            "ollama": {k: report["ollama"][k] for k in ("version", "digest", "template_sha256")},
            "settings": report["service"]["settings"],
            "runtime": {k: report["llama.cpp"][k] for k in ("runtime_sha256", "gguf_sha256")}}


def match_input(plan, anchors):
    # Also match equal input targets across different allocations.
    first = anchors.get(plan["target_prompt_tokens"])
    if first:
        plan.update(fixed_records=first["records"], expected_prompt_sha256=first["prompt_sha256"],
                    matched_tokens=first["prompt_tokens"], tolerance_tokens=plan["context"] // 100,
                    max_sizing_rounds=1)
