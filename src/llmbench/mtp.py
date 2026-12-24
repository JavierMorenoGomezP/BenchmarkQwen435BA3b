"""Paired 32K screens of the installed model's own prediction layer."""

import hashlib
import json
import re
from statistics import median

from . import backend, desktop, evidence, profile, workload


def plans(style=None):
    cases = backend.matched_plans()
    order = profile.MTP_ORDER
    if style in ("prose", "prose-v2"):
        order = order[::-1]
    for plan, depth in zip(cases, order, strict=True):
        plan.update(mtp_test=True, draft_max=depth, device="ROCm0",
                    prerequisite="Completed 32K backend comparison retaining ROCm")
        if style:
            plan.update(output_style=style, fixture=f"incident-{style}-v1", task=workload.TASKS[style],
                        scoring="12 ordered literal assertions" if style == "code" else "12 ordered factual marker checks",
                        prerequisite="Completed qualifying JSON MTP screen at 32K")
            if style == "prose-v2":
                plan.update(fixture="incident-prose-v2", reviewed_batch=profile.PROSE_REVIEW_BATCH,
                            scoring="12 ordered marker checks with listed action forms and separate literal counts",
                            prerequisite="Reviewed v1 wording failure with clean release and qualifying JSON MTP screen")
            prompt = workload.fixture(plan, plan["fixed_records"])[0]
            plan["expected_prompt_sha256"] = hashlib.sha256(prompt.encode()).hexdigest()
        if depth:
            profile.enable_mtp(plan["command"], depth)
    return cases


def task_plans():
    return plans("code") + plans("prose")


def task_preview():
    cases = task_plans()
    return dict(preview(), max_chats=len(cases), draft_max_in_order=[p["draft_max"] for p in cases],
                tasks=["Python lookup assertions", "English incident summaries"],
                target_prompt_tokens=cases[0]["target_prompt_tokens"], tolerance_tokens=cases[0]["tolerance_tokens"],
                condition="Require qualifying JSON MTP screen. Stop on any warning, verification error or uncertain release")


def prose_preview():
    cases = plans("prose-v2")
    return dict(preview(), max_chats=len(cases), draft_max_in_order=[p["draft_max"] for p in cases],
                task=cases[0]["fixture"], scoring=cases[0]["scoring"], prerequisite=cases[0]["prerequisite"],
                target_prompt_tokens=cases[0]["target_prompt_tokens"], tolerance_tokens=cases[0]["tolerance_tokens"])


def preview():
    return dict(offline=True, engine="llama.cpp", weights="installed", context=profile.PLACEMENT_CONTEXT,
                gpu_layers=37, device="ROCm0", seeds=profile.CONFIRMATION_CASES[0][2], thinking=False,
                kv="q8_0", flash_attention=True, draft_max_in_order=profile.MTP_ORDER,
                max_chats=len(profile.MTP_ORDER), max_seconds=profile.COMPARISON_SECONDS,
                max_output_tokens=profile.WORKLOAD_OUTPUT,
                condition="Require ROCm Step B result. Stop on any warning, unverified drafting, error or uncertain release")


def prior_batch(kind):
    attempts = []
    for path in reversed(evidence.runs()):
        result = json.loads((path / "result.json").read_text())
        if result.get(kind + "_test") and not result.get("output_style"):
            attempts.append((path, result))
            if len(attempts) == 6:
                break
    if len(attempts) != 6:
        raise RuntimeError(f"Missing complete {kind} results")
    batch_id = attempts[0][1]["comparison_id"]
    if not re.fullmatch(kind + r"-[0-9a-f]{32}", batch_id):
        raise RuntimeError(f"Invalid {kind} identifier")
    batch = json.loads((attempts[0][0].parent / (batch_id + ".json")).read_text())
    if batch["id"] != batch_id or batch["status"] != "passed":
        raise RuntimeError(f"Unverified {kind} batch")
    return batch, list(reversed(attempts))


def controls(refs, *, prose_review=None):
    """Check the latest backend batch against its six individual attempts and Step A inputs."""
    prior = backend.controls(refs, prose_review=prose_review)
    batch, attempts = prior_batch("backend")
    batch_id = batch["id"]
    screen = backend.evaluate(batch["runs"])
    if (batch["screening"] != screen
            or screen["decision"] != "Keep ROCm for 32K" or batch["controls"] != [r["run_id"] for r in prior]):
        raise RuntimeError("Step B did not verify ROCm for 32K")
    controls = []
    for i, ((path, result), plan, source, row) in enumerate(
            zip(attempts, backend.plans(), prior, batch["runs"], strict=True), 1):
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


def task_source(refs, *, prose_review=None):
    """Revalidate the JSON result before changing the requested output."""
    prior, sources = controls(refs, prose_review=prose_review)
    batch, attempts = prior_batch("mtp")
    screen = evaluate(batch["runs"])
    if (batch["prior_backend"] != prior or batch["controls"] != [s["run_id"] for s in sources]
            or screen != batch["screening"] or screen["decision"] != "Review MTP for 32K JSON"):
        raise RuntimeError("MTP did not qualify on the JSON workload")
    for i, ((path, result), plan, source, row) in enumerate(
            zip(attempts, plans(), sources, batch["runs"], strict=True), 1):
        plan.update(offline=False, prior_backend=prior, comparison_id=batch["id"], comparison_index=i,
                    source_workload=source["run_id"], prior_workload=refs[32768],
                    target_prompt_tokens=source["prompt_tokens"], tolerance_tokens=0)
        a = result["response"]
        expected = workload.request_data(plan, plan["fixed_records"])["expected"]
        counts = counters(a, (path / "server.log").read_text(errors="replace"), plan["draft_max"])
        if (json.loads((path / "manifest.json").read_text())["plan"] != plan
                or result["comparison_id"] != batch["id"] or result["comparison_index"] != i
                or result["run_id"] != path.name or row["run_id"] != path.name
                or result["status"] != "passed" or result["release"] != "verified"
                or result["model"]["mtp_enabled"] != bool(plan["draft_max"])
                or result["model"]["device"] != "ROCm0" or result["model"]["gpu_layers"] != 37
                or result["model"]["context"] != 32768 or result["input"]["prompt_sha256"] != row["prompt_sha256"]
                or result["min"]["free_vram_bytes"] != row["free_vram_bytes"] or result["drafting"] != counts
                or any(row[k] != v for k, v in counts.items())
                or any(a[k] != row[k] for k in ("elapsed_s", "generation_tokens", "prompt_tokens", "cached_tokens"))
                or a["evaluated_prompt_tokens"] != a["prompt_tokens"] or a["prompt_tokens"] != source["prompt_tokens"]
                or a["done_reason"] != "stop" or a["reasoning_seen"] or not workload.score(a["answer"], expected)["correct"]):
            raise RuntimeError(f"Inconsistent JSON MTP evidence in {path.name}")
    return batch["id"], {row["seed"]: row["run_id"] for row in batch["runs"] if not row["draft_max"]}


def match_pair(plan, first):
    if (first["output_style"] != plan["output_style"] or first["draft_max"] == plan["draft_max"]
            or first["prompt_sha256"] != plan["expected_prompt_sha256"] or first["seed"] != plan["seed"]
            or abs(first["prompt_tokens"] - plan["target_prompt_tokens"]) > plan["tolerance_tokens"]):
        raise RuntimeError("Unmatched task pair")
    plan.update(target_prompt_tokens=first["prompt_tokens"], tolerance_tokens=0)


def logged_pairs(log):
    return [(int(n), int(ok)) for ok, n in re.findall(
        r"draft acceptance = [\d.]+\s*\(\s*(\d+) accepted /\s*(\d+) generated\)", log)]


def session_counters(answers, log, depth):
    # Each request gets a different proposal count. Compare the log in dispatch order.
    rows = [counters(answer, "", depth) for answer in answers]
    pairs = logged_pairs(log)
    if pairs and pairs != [(r["draft_n"], r["draft_n_accepted"]) for r in rows]:
        raise RuntimeError("Inconsistent resident MTP log")
    total = sum(r["draft_n"] for r in rows)
    accepted = sum(r["draft_n_accepted"] for r in rows)
    return dict(draft_n=total, draft_n_accepted=accepted, acceptance_pct=100 * accepted / total)


def counters(response, log, depth):
    """Verify actual proposals after cleanup. The server may also print counts in its log."""
    pairs = logged_pairs(log)
    if "draft_n" in response or "draft_n_accepted" in response:
        pairs.append((response.get("draft_n"), response.get("draft_n_accepted")))
    if not pairs:
        pairs.append((0, 0))
    n, accepted = pairs[0]
    if (any(type(v) is not int for pair in pairs for v in pair) or any(p != pairs[0] for p in pairs)
            or not 0 <= accepted <= min(n, response["generation_tokens"]) or bool(n) != bool(depth)):
        raise RuntimeError("Missing or inconsistent MTP draft counts")
    return dict(draft_n=n, draft_n_accepted=accepted, acceptance_pct=100 * accepted / n if n else None)


def evaluate(rows, style=None):
    if len(rows) != len(profile.MTP_ORDER):
        raise RuntimeError("Incomplete MTP comparison")
    for row, plan in zip(rows, plans(style)):
        if (row["status"] != "passed" or row["release"] != "verified" or row["free_vram_bytes"] <= 3 * desktop.GIB
                or row["observed_gpu_layers"] != 37 or row["observed_device"] != "ROCm0"
                or row["context"] != plan["context"] or row["seed"] != plan["seed"]
                or row["prompt_sha256"] != plan["expected_prompt_sha256"] or row["cached_tokens"] != 0
                or row["records_correct"] != 12 or row["draft_max"] != plan["draft_max"]
                or row.get("output_style") != style
                or abs(row["prompt_tokens"] - plan["target_prompt_tokens"]) > plan["tolerance_tokens"]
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
    label = style or "JSON"
    screen = dict(medians=groups, pair_seconds_saved=savings, mtp_wins=wins,
                  median_reduction_pct=100 * (1 - draft / base),
                  acceptance_pct=100 * sum(r["draft_n_accepted"] for r in rows) / sum(r["draft_n"] for r in rows),
                  decision=f"Review MTP for 32K {label}" if wins >= 2 and draft <= .95 * base
                  else f"Keep MTP off for 32K {label}")
    if style:
        screen["identical_pairs"] = sum(a["answer_sha256"] == b["answer_sha256"]
                                        for a, b in zip(rows[::2], rows[1::2]))
        for mode, depth in (("off", 0), ("mtp2", 2)):
            group = [r for r in rows if r["draft_max"] == depth]
            groups[mode]["generation_tokens"] = median(r["generation_tokens"] for r in group)
            screen[mode + "_range_s"] = [min(r["elapsed_s"] for r in group), max(r["elapsed_s"] for r in group)]
        if screen["identical_pairs"] < 3:
            screen["decision"] = f"Review differing {style} outputs before interpreting the timing"
    return screen
