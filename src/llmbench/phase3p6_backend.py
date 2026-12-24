"""Phase 3 Part 6 · Compare ROCm and Vulkan on paired inputs."""

import json
from statistics import median

from . import desktop, evidence, phase3p4_layers, phase3p5_confirm, profile, workload


def matched_plans():
    cases = phase3p5_confirm.plans()[:6]
    for plan in cases:
        phase3p4_layers.set_placement(plan, 37, 37)
        del plan["confirmation"], plan["placement_test"], plan["candidate"]
    return cases


def plans():
    cases = matched_plans()
    for plan, device in zip(cases, profile.BACKEND_ORDER, strict=True):
        cmd = plan["command"]
        cmd[cmd.index("--device") + 1] = device
        plan.update(backend_test=True, device=device, placement=f"{device} with lazy CPU embeddings",
                    prerequisite="Completed 32K confirmation pairs with qualifying 37-layer placement")
    return cases


def preview():
    return dict(offline=True, engine="llama.cpp", weights="installed", context=profile.PLACEMENT_CONTEXT,
                gpu_layers=37, devices=profile.BACKEND_ORDER, seeds=profile.CONFIRMATION_CASES[0][2],
                max_chats=6, max_seconds=profile.COMPARISON_SECONDS, max_output_tokens=profile.WORKLOAD_OUTPUT,
                thinking=False, speculative_decoding=False, kv="q8_0", flash_attention=True,
                condition="Require both backends on the RX 7900 XTX. Stop on any warning, failure or uncertain release")


def controls(refs, *, prose_review=None):
    """Use only the completed 32K block. Never promote a partial multi-window batch."""
    cases = []
    for path in reversed(evidence.runs()):
        result = json.loads((path / "result.json").read_text())
        if result.get("requested_context") != profile.PLACEMENT_CONTEXT:
            continue
        if evidence.reviewed_content(path, prose_review):
            continue
        if result["status"] != "passed" or result["release"] != "verified":
            raise RuntimeError(f"Review stopped 32K attempt {path.name}")
        plan = json.loads((path / "manifest.json").read_text())["plan"]
        if plan.get("confirmation"):
            cases.append((path, result, plan))
            if len(cases) == 6:
                break
    if len(cases) != 6:
        raise RuntimeError("Missing complete 32K confirmation pairs")
    rows = []
    batch = cases[0][1]["comparison_id"]
    for i, ((path, result, saved), plan) in enumerate(zip(reversed(cases), phase3p5_confirm.plans()[:6]), 1):
        if i % 2 == 0:
            phase3p5_confirm.match_pair(plan, rows[-1])
        plan.update(offline=False, comparison_id=batch, comparison_index=i,
                    prior_control=cases[0][2]["prior_control"], prior_placement=cases[0][2]["prior_placement"],
                    source_workload=refs[plan["context"]], prior_workload=refs[plan["context"]])
        data = workload.request_data(plan, plan["fixed_records"])
        a = result["response"]
        if (saved != plan or result["comparison_id"] != batch or result["run_id"] != path.name
                or result["model"]["context"] != plan["context"] or result["model"]["gpu_layers"] != plan["gpu_layers"]
                or result["input"]["prompt_sha256"] != data["prompt_sha256"]
                or abs(a["prompt_tokens"] - plan["target_prompt_tokens"]) > plan["tolerance_tokens"]
                or a["evaluated_prompt_tokens"] != a["prompt_tokens"] or a["cached_tokens"] != 0
                or a["done_reason"] != "stop" or a["reasoning_seen"] or not workload.score(a["answer"], data["expected"])["correct"]):
            raise RuntimeError(f"Inconsistent 32K confirmation evidence in {path.name}")
        rows.append(dict(status=result["status"], release=result["release"], seed=plan["seed"],
                         gpu_layers=plan["gpu_layers"], observed_gpu_layers=result["model"]["gpu_layers"],
                         context=plan["context"], prompt_sha256=data["prompt_sha256"], prompt_tokens=a["prompt_tokens"],
                         free_vram_bytes=result["min"]["free_vram_bytes"], elapsed_s=a["elapsed_s"], run_id=path.name))
    if not phase3p4_layers.qualifies(phase3p4_layers.evaluate(rows, 37), 37):
        raise RuntimeError("37 layers did not qualify at 32K")
    return rows


def evaluate(rows):
    if len(rows) != 6:
        raise RuntimeError("Incomplete backend comparison")
    for row, plan in zip(rows, plans()):
        if (row["status"] != "passed" or row["release"] != "verified" or row["free_vram_bytes"] <= 3 * desktop.GIB
                or row["observed_gpu_layers"] != 37 or not row["observed_device"] == row["device"] == plan["device"]
                or row["context"] != plan["context"] or row["seed"] != plan["seed"]
                or row["prompt_sha256"] != plan["expected_prompt_sha256"]
                or row["cached_tokens"] != 0 or row["records_correct"] != 12
                or abs(row["prompt_tokens"] - plan["target_prompt_tokens"]) > plan["tolerance_tokens"]):
            raise RuntimeError("Invalid backend evidence")
    groups = {}
    for device in ("ROCm0", "Vulkan0"):
        group = [r for r in rows if r["device"] == device]
        times = [r["elapsed_s"] for r in group]
        groups[device] = dict(median_s=median(times), min_s=min(times), max_s=max(times),
                              load_s=median(r["load_s"] for r in group),
                              launch_to_answer_s=median(r["launch_to_answer_s"] for r in group),
                              first_visible_s=median(r["first_visible_s"] for r in group),
                              prompt_tok_s=median(r["prompt_tok_s"] for r in group),
                              generation_tok_s=median(r["generation_tok_s"] for r in group),
                              min_free_vram_bytes=min(r["free_vram_bytes"] for r in group))
    savings = []
    for left, right in zip(rows[::2], rows[1::2]):
        if left["prompt_tokens"] != right["prompt_tokens"]:
            raise RuntimeError("Unmatched backend token counts")
        times = {r["device"]: r["elapsed_s"] for r in (left, right)}
        savings.append(times["ROCm0"] - times["Vulkan0"])
    wins = sum(s > 0 for s in savings)
    base, vk = groups["ROCm0"]["median_s"], groups["Vulkan0"]["median_s"]
    return dict(by_device=groups, pair_seconds_saved=savings, vulkan_wins=wins,
                median_reduction_pct=100 * (1 - vk / base),
                decision="Review Vulkan for 32K" if wins >= 2 and vk <= .95 * base else "Keep ROCm for 32K")
