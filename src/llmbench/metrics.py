"""Measure worker resources, prompt processing, generation and speculative decoding."""

import json
import re

from . import conditions, desktop


def power_stats(directory, response):
    """Retain the individual phase counts. These summarize the existing watchdog."""
    groups = {"prompt": [], "decode": []}
    start = None
    with (directory / "events.jsonl").open() as events:
        for line in events:
            event = json.loads(line)
            if event["event"] == "request_started":
                start = event["monotonic"]
            if event["event"] == "request_ended":
                break
            if (start is None or event["event"] != "sample"
                    or not start <= event["monotonic"] < start + response["elapsed_s"]):
                continue
            gpu = event["hardware"]["dedicated"]
            phase = "prompt" if event["monotonic"] < start + response["first_visible_s"] else "decode"
            groups[phase].append((gpu["power_w"], gpu["power_cap_w"]))
    return {name: {"samples": len(rows), "above_cap": sum(w > cap for w, cap in rows),
                   "peak_w": max(w for w, _ in rows), "mean_w": sum(w for w, _ in rows) / len(rows)}
            for name, rows in groups.items() if rows}


def observations(directory, result):
    log = (directory / "server.log").read_text(errors="replace")
    chat = result["worker_samples"]["chat"]
    return dict(observed_gpu_layers=result["model"]["gpu_layers"],
                gpu_model_mib=result["model"].get("gpu_model_mib", result["model"].get("rocm_model_mib")),
                chat_worker_cpu_s=chat.get("cpu_s"), chat_peak_gpu_busy_pct=chat["max"].get("gpu_busy_pct"),
                available_ram_bytes=result["min"]["available_ram_bytes"],
                peak_swap_increase_bytes=result["resource_changes"]["peak_swap_increase_bytes"],
                peak_psi_full_avg10_pct=result["max"]["psi_full_avg10_pct"],
                fused_top_k_disable_logged="fused top-k mask not supported, set to disabled" in log,
                svm_messages=sum("svm_range_" in event.get("message", "") for event in result["diagnostics"]))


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


def measure(path, plan, result):
    answers = result.get("responses") or [result["response"]]
    if len(answers) != plan["max_chat_requests"]:
        raise RuntimeError("Unexpected chat count")
    model = result["model"]
    rest = result["cooldown"]
    if (model["gpu_layers"] != plan["gpu_layers"] or model["device"] != "ROCm0"
            or model["context"] != plan["context"] or set(model["kv_types"]) != {plan["kv_type"]}
            or model["mtp_enabled"] != bool(plan["draft_max"]) or not rest["verified"]
            or not 10 <= rest["elapsed_s"] <= 124 or rest["peak_at_release_c"] > 70
            or result["min"]["free_vram_bytes"] <= 3 * desktop.GIB
            or abs(result["input"]["actual_fill_pct"] - plan["fill_pct"]) > 1):
        raise RuntimeError("Unverified configuration, occupancy or recovery")
    data = result["input"]
    a = answers[0]
    row = dict(records=data["rounds"][-1]["records"], prompt_sha256=data["prompt_sha256"],
               actual_fill_pct=data["actual_fill_pct"], prompt_tokens=a["prompt_tokens"],
               output_budget=plan["body"]["max_tokens"], load_s=result["load_s"],
               recovery_s=result["recovery_s"], rest_s=rest["elapsed_s"], next_temperature_c=rest["peak_at_release_c"],
               free_vram_bytes=result["min"]["free_vram_bytes"], peaks={k: result["max"][k] for k in (*conditions.IDLE_BELOW_C, "gpu_w")},
               kv_mib=model["kv_buffers_mib"], correct=all(x["correct"] for x in answers),
               exhausted=any(x["done_reason"] == "length" for x in answers), chats=[])
    row.update(observations(path, result))
    row.update(result["drafting"])
    for index, answer in enumerate(answers):
        if (answer["cached_tokens"] is None or (not index and answer["cached_tokens"] != 0)
                or not answer["occupancy_verified"] or answer["reasoning_seen"] != (plan["effort"] != "off")):
            raise RuntimeError("Prompt cache or reasoning control failed")
        row["chats"].append({key: answer[key] for key in (
            "correct", "fields_correct", "fields_total", "schema_valid", "done_reason", "first_visible_s",
            "elapsed_s", "generation_tokens", "prompt_tok_s", "generation_tok_s", "evaluated_prompt_tokens",
            "cached_tokens", "reasoning_seen")})
    if a["first_visible_s"] is not None:
        row["first_chat_power"] = power_stats(path, a)
        if "prompt" in row["first_chat_power"]:
            row["first_chat_power"]["before_first_text"] = row["first_chat_power"].pop("prompt")
    return row
