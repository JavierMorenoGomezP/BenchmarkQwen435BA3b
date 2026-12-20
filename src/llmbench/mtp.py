"""One 32K paired screen of the installed model's own prediction layer."""

import json
import re
from statistics import median

from . import backend, desktop, evidence, profile, workload


def plans():
    cases = backend.matched_plans()
    for plan, depth in zip(cases, profile.MTP_ORDER, strict=True):
        plan.update(mtp_test=True, draft_max=depth, device="ROCm0",
                    prerequisite="Completed 32K backend comparison retaining ROCm")
        if depth:
            cmd = plan["command"]
            cmd[cmd.index("--spec-type") + 1] = "draft-mtp"
            cmd.extend(["--spec-draft-n-max", str(depth), "--spec-draft-type-k", "q8_0",
                        "--spec-draft-type-v", "q8_0"])
    return cases


def preview():
    return dict(offline=True, engine="llama.cpp", weights="installed", context=profile.PLACEMENT_CONTEXT,
                gpu_layers=37, device="ROCm0", seeds=profile.CONFIRMATION_CASES[0][2], thinking=False,
                kv="q8_0", flash_attention=True, draft_max_in_order=profile.MTP_ORDER,
                max_chats=len(profile.MTP_ORDER), max_seconds=profile.COMPARISON_SECONDS,
                max_output_tokens=profile.WORKLOAD_OUTPUT,
                condition="Require ROCm Step B result. Stop on any warning, unverified drafting, error or uncertain release")


def controls(refs):
    """Check the latest backend batch against its six individual attempts and Step A inputs."""
    prior = backend.controls(refs)
    attempts = []
    for path in reversed(evidence.runs()):
        result = json.loads((path / "result.json").read_text())
        if result.get("backend_test"):
            attempts.append((path, result))
            if len(attempts) == 6:
                break
    if len(attempts) != 6:
        raise RuntimeError("Missing complete Step B results")
    batch_id = attempts[0][1]["comparison_id"]
    if not re.fullmatch(r"backend-[0-9a-f]{32}", batch_id):
        raise RuntimeError("Invalid Step B identifier")
    batch = json.loads((attempts[0][0].parent / (batch_id + ".json")).read_text())
    screen = backend.evaluate(batch["runs"])
    if (batch["id"] != batch_id or batch["status"] != "passed" or batch["screening"] != screen
            or screen["decision"] != "Keep ROCm for 32K" or batch["controls"] != [r["run_id"] for r in prior]):
        raise RuntimeError("Step B did not verify ROCm for 32K")
    controls = []
    for i, ((path, result), plan, source, row) in enumerate(
            zip(reversed(attempts), backend.plans(), prior, batch["runs"], strict=True), 1):
        plan.update(offline=False, comparison_id=batch_id, comparison_index=i, prior_workload=refs[32768],
                    prior_confirmation=source["run_id"], source_workload=source["run_id"],
                    target_prompt_tokens=source["prompt_tokens"], tolerance_tokens=0)
        data = workload.request_data(plan, plan["fixed_records"])
        a, model = result["response"], result["model"]
        if (json.loads((path / "manifest.json").read_text())["plan"] != plan
                or result["comparison_id"] != batch_id or result["comparison_index"] != i
                or result["run_id"] != path.name or row["run_id"] != path.name
                or result["status"] != "passed" or result["release"] != "verified"
                or model["context"] != 32768 or model["gpu_layers"] != 37 or model["device"] != plan["device"]
                or result["input"]["prompt_sha256"] != data["prompt_sha256"]
                or result["min"]["free_vram_bytes"] != row["free_vram_bytes"]
                or a["elapsed_s"] != row["elapsed_s"] or a["prompt_tokens"] != source["prompt_tokens"]
                or a["prompt_tokens"] != row["prompt_tokens"] or a["evaluated_prompt_tokens"] != a["prompt_tokens"]
                or a["cached_tokens"] != 0 or a["done_reason"] != "stop" or a["reasoning_seen"]
                or not workload.score(a["answer"], data["expected"])["correct"]):
            raise RuntimeError(f"Inconsistent Step B evidence in {path.name}")
        if plan["device"] == "ROCm0":
            controls.extend([row, row])
    return batch_id, controls


def counters(response, log, depth):
    """Verify actual proposals after cleanup. The server may also print counts in its log."""
    pairs = [(int(n), int(ok)) for ok, n in re.findall(
        r"draft acceptance = [\d.]+\s*\(\s*(\d+) accepted /\s*(\d+) generated\)", log)]
    if "draft_n" in response or "draft_n_accepted" in response:
        pairs.append((response.get("draft_n"), response.get("draft_n_accepted")))
    if not pairs:
        pairs.append((0, 0))
    n, accepted = pairs[0]
    if (any(type(v) is not int for pair in pairs for v in pair) or any(p != pairs[0] for p in pairs)
            or not 0 <= accepted <= min(n, response["generation_tokens"]) or bool(n) != bool(depth)):
        raise RuntimeError("Missing or inconsistent MTP draft counts")
    return dict(draft_n=n, draft_n_accepted=accepted, acceptance_pct=100 * accepted / n if n else None)


def evaluate(rows):
    if len(rows) != len(profile.MTP_ORDER):
        raise RuntimeError("Incomplete MTP comparison")
    for row, plan in zip(rows, plans()):
        if (row["status"] != "passed" or row["release"] != "verified" or row["free_vram_bytes"] <= 3 * desktop.GIB
                or row["observed_gpu_layers"] != 37 or row["observed_device"] != "ROCm0"
                or row["context"] != plan["context"] or row["seed"] != plan["seed"]
                or row["prompt_sha256"] != plan["expected_prompt_sha256"] or row["cached_tokens"] != 0
                or row["records_correct"] != 12 or row["draft_max"] != plan["draft_max"]
                or row["elapsed_s"] <= 0 or row["generation_tok_s"] <= 0):
            raise RuntimeError("Invalid MTP comparison evidence")
        counters(row, "", plan["draft_max"])
    savings = []
    for left, right in zip(rows[::2], rows[1::2]):
        if left["prompt_tokens"] != right["prompt_tokens"]:
            raise RuntimeError("Unmatched MTP inputs")
        off, on = (left, right) if not left["draft_max"] else (right, left)
        savings.append(off["elapsed_s"] - on["elapsed_s"])
    groups = {}
    for mode, depth in (("off", 0), ("mtp2", 2)):
        group = [r for r in rows if r["draft_max"] == depth]
        groups[mode] = {k: median(r[k] for r in group) for k in (
            "elapsed_s", "first_visible_s", "generation_tok_s", "prompt_tok_s", "load_s", "launch_to_answer_s")}
        groups[mode]["min_free_vram_bytes"] = min(r["free_vram_bytes"] for r in group)
    wins = sum(s > 0 for s in savings)
    base, draft = groups["off"]["elapsed_s"], groups["mtp2"]["elapsed_s"]
    return dict(medians=groups, pair_seconds_saved=savings, mtp_wins=wins,
                median_reduction_pct=100 * (1 - draft / base),
                acceptance_pct=100 * sum(r["draft_n_accepted"] for r in rows) / sum(r["draft_n"] for r in rows),
                decision="Review MTP for 32K JSON" if wins >= 2 and draft <= .95 * base else "Keep MTP off for 32K JSON")
