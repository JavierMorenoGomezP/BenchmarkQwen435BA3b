"""Phase 3 Part 4 · Screen GPU layer counts in three pairs."""

import json
import re
from statistics import median

from . import desktop, evidence, phase3p3_fixed, profile, workload


def plans(candidate=36):
    return [placement_plan(n, candidate=candidate) for n in placement_order(candidate)]


def preview(candidate=36):
    order = placement_order(candidate)
    plan = placement_plan(35, candidate=candidate)
    return dict(offline=True, engine=plan["engine"], weights=plan["weights"], context=plan["context"],
                gpu_layers_in_order=order, placement=plan["placement"], prerequisite=plan["prerequisite"],
                input_tokens=plan["target_prompt_tokens"], prompt_sha256=plan["expected_prompt_sha256"],
                max_output_tokens=plan["body"]["max_tokens"], thinking=False, speculative_decoding=False,
                max_chats=len(order), max_seconds=profile.COMPARISON_SECONDS,
                condition="One fresh worker per chat. Stop on any resource warning, failure or uncertain release",
                screening=f"{candidate} needs at least 5% lower median request time and two pair wins. Review before further tests")


def control(refs):
    """Match the recorded 32K fixed-input baseline to the same build and original workload."""
    context = profile.PLACEMENT_CONTEXT
    plan = phase3p3_fixed.fixed_input(context)
    data = workload.request_data(plan, plan["fixed_records"])
    for directory in reversed(evidence.runs()):
        result = json.loads((directory / "result.json").read_text())
        if result.get("requested_context") != context or not result.get("comparison_id", "").startswith("compare-"):
            continue
        manifest = json.loads((directory / "manifest.json").read_text())
        expected = dict(plan, offline=False, comparison_id=result["comparison_id"],
                        comparison_index=profile.COMPARISON_WINDOWS.index(context) + 1,
                        source_workload=refs[16384], prior_workload=refs[context])
        answer = result.get("response") or {}
        model = result.get("model") or {}
        if (result["status"] != "passed" or result["release"] != "verified"
                or result.get("run_id") != directory.name or manifest["plan"] != expected
                or model.get("gpu_layers") != 35 or model.get("context") != context
                or result["input"]["prompt_sha256"] != data["prompt_sha256"]
                or answer.get("prompt_tokens") != plan["target_prompt_tokens"]
                or answer.get("evaluated_prompt_tokens") != plan["target_prompt_tokens"]
                or answer.get("cached_tokens") != 0 or answer.get("reasoning_seen") is not False
                or not workload.score(answer["answer"], data["expected"])["correct"]):
            raise RuntimeError("Cannot verify the latest fixed-input 32K control")
        return directory.name
    raise RuntimeError("Missing fixed-input 32K control")


def prior_placement(refs, control_id, *, candidate=36, previous=None):
    """Verify a placement series against its plans, answers and paired screening."""
    order = placement_order(candidate)
    cases = []
    for directory in reversed(evidence.runs()):
        result = json.loads((directory / "result.json").read_text())
        if not result.get("placement_test"):
            continue
        if result["status"] != "passed" or result["release"] != "verified":
            raise RuntimeError(f"Review stopped placement attempt {directory.name}")
        plan = json.loads((directory / "manifest.json").read_text())["plan"]
        if plan.get("confirmation") or plan.get("candidate", 36) != candidate:
            continue
        cases.append((directory, result, plan))
        if len(cases) == len(order):
            break
    if len(cases) != len(order):
        raise RuntimeError(f"Missing complete 35/{candidate} placement evidence")
    batch_id = cases[0][1]["comparison_id"]
    if not re.fullmatch(r"placement-[0-9a-f]{32}", batch_id):
        raise RuntimeError("Invalid placement batch ID")
    batch = json.loads((evidence.ROOT / "smoke" / (batch_id + ".json")).read_text())
    if (batch["id"] != batch_id or batch["status"] != "passed" or batch["control"] != control_id
            or tuple(batch["gpu_layers_in_order"]) != order or len(batch["runs"]) != len(order)):
        raise RuntimeError(f"Incomplete 35/{candidate} placement batch")
    if candidate == 37 and (not previous or batch.get("prior_placement") != previous):
        raise RuntimeError("37-layer batch does not match the verified 35/36 series")
    source = phase3p3_fixed.fixed_input(profile.PLACEMENT_CONTEXT)
    key = workload.request_data(source, source["fixed_records"])["expected"]
    for index, (directory, result, plan) in enumerate(reversed(cases), 1):
        layers = order[index - 1]
        row = batch["runs"][index - 1]
        expected = placement_plan(layers, candidate=candidate)
        if candidate == 37:
            expected["prior_placement"] = previous
        expected.update(offline=False, prior_control=control_id, comparison_id=batch_id, comparison_index=index,
                        source_workload=refs[16384], prior_workload=refs[profile.PLACEMENT_CONTEXT])
        a = result["response"]
        if (plan != expected or result["comparison_id"] != batch_id
                or not directory.name == result["run_id"] == row["run_id"]
                or not layers == result["model"]["gpu_layers"] == row["observed_gpu_layers"]
                or result["min"]["free_vram_bytes"] != row["free_vram_bytes"]
                or result["input"]["prompt_sha256"] != expected["expected_prompt_sha256"]
                or not a["prompt_tokens"] == a["evaluated_prompt_tokens"] == expected["target_prompt_tokens"]
                or a["elapsed_s"] != row["elapsed_s"] or a["cached_tokens"] != 0
                or a["reasoning_seen"] is not False or a["done_reason"] != "stop"
                or not workload.score(a["answer"], key)["correct"]):
            raise RuntimeError(f"Inconsistent placement evidence in {directory.name}")
    screen = evaluate(batch["runs"], candidate)
    if screen != batch["screening"]:
        raise RuntimeError(f"Inconsistent 35/{candidate} screening")
    if candidate == 37 and not qualifies(screen, candidate):
        raise RuntimeError("37 layers did not qualify for confirmation")
    return batch_id


def qualifies(screen, candidate):
    groups = screen["by_layer"]
    return (screen[f"wins_{candidate}"] >= 2
            and groups[str(candidate)]["median_s"] <= 0.95 * groups["35"]["median_s"])


def evaluate(rows, candidate=36):
    if (tuple(r["observed_gpu_layers"] for r in rows) != placement_order(candidate)
            or any(r["status"] != "passed" or r["release"] != "verified" or r["free_vram_bytes"] <= 3 * desktop.GIB
                   or r["elapsed_s"] <= 0 for r in rows)):
        raise RuntimeError("Incomplete or unsafe placement comparison")
    by_layer = {}
    for layers in (35, candidate):
        group = [r for r in rows if r["observed_gpu_layers"] == layers]
        times = [r["elapsed_s"] for r in group]
        by_layer[str(layers)] = dict(median_s=median(times), min_s=min(times), max_s=max(times),
                                    min_free_vram_bytes=min(r["free_vram_bytes"] for r in group))
    pairs = []
    for i in range(0, len(rows), 2):
        times = {r["observed_gpu_layers"]: r["elapsed_s"] for r in rows[i:i + 2]}
        pairs.append(times[35] - times[candidate])
    wins = sum(delta > 0 for delta in pairs)
    candidate_s = by_layer[str(candidate)]["median_s"]
    baseline_s = by_layer["35"]["median_s"]
    gain = 100 * (1 - candidate_s / baseline_s)
    screen = {"by_layer": by_layer, "pair_seconds_saved": pairs, f"wins_{candidate}": wins,
              "median_reduction_pct": gain}
    screen["decision"] = f"Review {candidate} for confirmation" if qualifies(screen, candidate) else "Keep 35 as baseline"
    return screen


def placement_order(candidate):
    if candidate not in profile.PLACEMENT_CANDIDATES:
        raise ValueError("Unsupported placement candidate")
    return (35, candidate, candidate, 35, 35, candidate)


def set_placement(plan, layers, candidate):
    if layers not in placement_order(candidate):
        raise ValueError("Layer count outside the selected placement pair")
    plan["command"][plan["command"].index("-ngl") + 1] = str(layers)
    plan.update(gpu_layers=layers, placement_test=True)


def placement_plan(layers, *, candidate=36):
    """Keep the original 32K control unchanged except for GPU placement."""
    plan = phase3p3_fixed.fixed_input(profile.PLACEMENT_CONTEXT)
    set_placement(plan, layers, candidate)
    plan["prerequisite"] = "Verified fixed-input 32K control with 35 GPU layers"
    if candidate == 37:
        plan.update(candidate=candidate, prerequisite="Verified 32K control and completed 35/36 placement batch")
    return plan
