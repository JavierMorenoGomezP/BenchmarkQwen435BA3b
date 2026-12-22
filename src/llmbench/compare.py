"""A bounded fixed-input comparison on the previously verified window sizes."""

import hashlib
import json
import signal
import sys
import time
from uuid import uuid4

from . import backend, confirmation, desktop, evidence, llama, monitor, mtp, placement, profile, quality, smoke, workload


def preview():
    plan = profile.fixed_input(profile.COMPARISON_WINDOWS[0])
    return {"offline": True, "engine": "llama.cpp", "weights": "installed",
            "windows": profile.COMPARISON_WINDOWS, "input_tokens": plan["target_prompt_tokens"],
            "records": plan["fixed_records"], "prompt_sha256": plan["expected_prompt_sha256"],
            "gpu_layers": plan["gpu_layers"], "placement": plan["placement"],
            "max_output_tokens": profile.WORKLOAD_OUTPUT, "thinking": False,
            "max_chats_per_worker": 1, "max_seconds": profile.COMPARISON_SECONDS,
            "condition": "Verified original workload series, fresh worker per window, stop on any failure"}


def references(*, prose_review=None):
    """Verify the original series and regenerate the source. Never execute saved requests."""
    repeat = profile.repeat_preview()
    repeat["prior_smoke"] = evidence.passing_smoke(profile.llama_preview())
    prior = evidence.passing_smoke(repeat)
    ids = {}
    for context in profile.WORKLOAD_CONTEXTS:
        ids[context] = evidence.passing_smoke(smoke.workload_plan(context, prior, prose_review=prose_review))
    directory = next(path for path in evidence.runs() if path.name == ids[16384])
    saved = json.loads((directory / "workload.json").read_text())
    result = json.loads((directory / "result.json").read_text())
    plan = profile.fixed_input(16384)
    generated = workload.request_data(plan, plan["fixed_records"])
    tokens = plan["target_prompt_tokens"]
    response = result["response"]
    if (any(saved.get(key) != value for key, value in generated.items())
            or result["input"]["prompt_sha256"] != generated["prompt_sha256"]
            or saved.get("prompt_tokens") != tokens or response["prompt_tokens"] != tokens
            or response["evaluated_prompt_tokens"] != tokens or response["cached_tokens"] != 0
            or response["reasoning_seen"] or not workload.score(response["answer"], generated["expected"])["correct"]):
        raise RuntimeError("Cannot verify the exact 16K source workload")
    return prior, ids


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


def run(preflight, *, five=False, run_six=False, candidate=None, confirm=False, backend_test=False,
        mtp_test=False, task_test=False, prose_test=False, thinking_test=False):
    modes = (five, run_six, confirm, backend_test, mtp_test, task_test, prose_test, thinking_test)
    if sum(modes) > 1 or (candidate is not None and not run_six):
        raise ValueError("Choose only one experiment")
    placement_test = run_six or confirm
    task_test = task_test or prose_test
    mtp_test = mtp_test or task_test or thinking_test
    paired = backend_test or mtp_test
    if thinking_test:
        plans = quality.plans()
        prefix = "thinking"
    elif prose_test:
        plans = mtp.plans("prose-v2")
        prefix = "mtp-prose"
    elif task_test:
        plans = mtp.task_plans()
        prefix = "mtp-tasks"
    elif mtp_test:
        plans = mtp.plans()
        prefix = "mtp"
    elif backend_test:
        plans = backend.plans()
        prefix = "backend"
    elif confirm:
        prefix = "confirm"
        candidate = 37
        plans = confirmation.plans()
    elif run_six:
        prefix = "placement"
        candidate = 36 if candidate is None else candidate
        order = profile.placement_order(candidate)
        plans = [profile.placement_plan(n, candidate=candidate) for n in order]
    else:
        prefix = "compare"
        windows = profile.COMPARISON_WINDOWS if five else profile.COMPARISON_WINDOWS[:1]
        plans = [profile.fixed_input(context) for context in windows]
    deadline = time.monotonic() + (profile.COMPARISON_SECONDS if len(plans) > 1 else 720)
    with evidence.locked():
        reviewed = evidence.reviewed_prose_stop() if prose_test else None
        if thinking_test:
            reviewed = evidence.thinking_prerequisites()
        prior, refs = references(prose_review=reviewed)
        batch_id = prefix + "-" + uuid4().hex
        path = evidence.output_dir("smoke") / (batch_id + ".json")
        boot = monitor.boot_id()
        batch = {"id": batch_id, "windows": [p["context"] for p in plans],
                 "references": refs, "runs": [], "status": "incomplete"}
        if thinking_test:
            batch["prior_mtp"], _ = mtp.task_source(refs, prose_review=reviewed)
            batch.update(reviewed_stops=[p.name for p in reviewed], efforts=quality.ORDER,
                         tasks_in_order=[p["thinking_case"] for p in plans])
            for plan in plans:
                plan.update(prior_mtp=batch["prior_mtp"], source_workload=plan["fixture"])
        elif task_test:
            if prose_test:
                batch.update(reviewed_batch=profile.PROSE_REVIEW_BATCH, reviewed_stop=reviewed.name,
                             reviewed_sha256=profile.PROSE_REVIEW_SHA256)
            batch["prior_mtp"], sources = mtp.task_source(refs, prose_review=reviewed)
            batch["controls"] = [sources[p["seed"]] for p in plans]
            batch["draft_max_in_order"] = [p["draft_max"] for p in plans]
            batch["tasks_in_order"] = [p["output_style"] for p in plans]
            for plan in plans:
                plan.update(prior_mtp=batch["prior_mtp"], source_workload=sources[plan["seed"]])
        elif paired:
            if mtp_test:
                batch["prior_backend"], controls = mtp.controls(refs)
                batch["draft_max_in_order"] = profile.MTP_ORDER
            else:
                controls = backend.controls(refs)
                batch["devices"] = profile.BACKEND_ORDER
            batch["controls"] = [r["run_id"] for r in controls]
            for plan, control in zip(plans, controls, strict=True):
                plan.update(target_prompt_tokens=control["prompt_tokens"], tolerance_tokens=0,
                            source_workload=control["run_id"])
                if backend_test:
                    plan["prior_confirmation"] = control["run_id"]
                else:
                    plan["prior_backend"] = batch["prior_backend"]
        if placement_test:
            batch.update(control=placement.control(refs), gpu_layers_in_order=[p["gpu_layers"] for p in plans],
                         candidate=candidate)
            if candidate == 37:
                batch["prior_placement"] = placement.prior_placement(refs, batch["control"])
            if confirm:
                batch["prior_placement"] = placement.prior_placement(
                    refs, batch["control"], candidate=37, previous=batch["prior_placement"])
        evidence.save(path, batch)
        print(f"Comparison  {path}", file=sys.stderr, flush=True)
        verified = None
        for index, plan in enumerate(plans, 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or boot != monitor.boot_id():
                raise RuntimeError("Comparison expired or boot changed")
            signal.setitimer(signal.ITIMER_REAL, min(720, remaining))
            context = plan["context"]
            if placement_test:
                plan["prior_control"] = batch["control"]
                if candidate == 37:
                    plan["prior_placement"] = batch["prior_placement"]
            if confirm and index % 2 == 0:
                confirmation.match_pair(plan, batch["runs"][-1])
            if task_test and index % 2 == 0:
                mtp.match_pair(plan, batch["runs"][-1])
            source = plan["source_workload"] if paired else refs[context if confirm else 16384]
            plan.update(comparison_id=batch_id, comparison_index=index, source_workload=source,
                        prior_workload=refs[context])
            approximate = "up to " if thinking_test else "about " if plan["tolerance_tokens"] else ""
            mode = ("  |  MTP 2" if plan.get("draft_max") else "  |  MTP off") if mtp_test else ""
            if task_test:
                mode += "  |  " + plan["output_style"]
            if thinking_test:
                mode += "  |  " + plan["thinking_case"]
            print(f"\n[{index}/{len(plans)}]  {plan.get('device', 'ROCm0')}  |  "
                  f"{plan['gpu_layers']} GPU layers  |  {context // 1024}K window  |  "
                  f"{approximate}{plan['target_prompt_tokens']:,} input tokens  |  thinking {plan.get('effort', 'off')}{mode}",
                  file=sys.stderr, flush=True)

            def inspect():
                nonlocal verified
                options = {"device": plan["device"]} if backend_test else {}
                report = preflight("llama.cpp", "installed", context=context, verified=verified, **options)
                if placement_test or paired:
                    report["llama.cpp"]["requested_gpu_layers"] = plan["gpu_layers"]
                if verified is None and not report["inventory_blockers"]:
                    verified = report["llama.cpp"]
                return report

            result = smoke.attempt(plan, inspect, prior)
            row = {"context": context, "run_id": result["run_id"], "status": result["status"],
                   "gpu_layers": plan["gpu_layers"], "release": result["release"]}
            batch["runs"].append(row)
            if mtp_test:
                row["draft_max"] = plan["draft_max"]
            if task_test:
                row["output_style"] = plan["output_style"]
            if prose_test and result.get("response"):
                for key in ("literal_records", "records_correct", "records_total"):
                    if key in result["response"]:
                        row[key] = result["response"][key]
            if paired:
                row["device"] = plan["device"]
            if thinking_test:
                row.update(effort=plan["effort"], thinking_case=plan["thinking_case"])
            if result["status"] != ("scored" if thinking_test else "passed") or result["release"] != "verified":
                row["reason"] = result.get("reason", "Unverified release")
                batch["status"] = "stopped"
                evidence.save(path, batch)
                print("Comparison stopped. No further requests.", file=sys.stderr)
                return 1
            response = result["response"]
            if task_test:
                row["answer_sha256"] = hashlib.sha256(response["answer"].encode()).hexdigest()
            if mtp_test:
                row.update(result["drafting"])
            if paired:
                row.update(observed_device=result["model"]["device"], load_s=result["load_s"],
                           launch_to_answer_s=result["load_to_answer_end_s"])
            row.update(first_visible_s=response["first_visible_s"], elapsed_s=response["elapsed_s"],
                       prompt_tokens=response["prompt_tokens"], generation_tokens=response["generation_tokens"],
                       generation_tok_s=response["generation_tok_s"], prompt_tok_s=response["prompt_tok_s"],
                       free_vram_bytes=result["min"]["free_vram_bytes"],
                       power=power_stats(path.parent / result["run_id"], response))
            if thinking_test:
                row.update({key: response[key] for key in ("correct", "fields_correct", "schema_valid",
                                                           "reasoning_seen", "field_matches")})
                row["reported_reasoning_tokens"] = response.get("reported_reasoning_tokens")
                if "prompt" in row["power"]:
                    row["power"]["before_first_text"] = row["power"].pop("prompt")
            else:
                row["records_correct"] = response["records_correct"]
            if placement_test or paired:
                row.update(placement.observations(path.parent / result["run_id"], result))
            if confirm or paired:
                row.update(seed=plan.get("seed"), prompt_sha256=result["input"]["prompt_sha256"],
                           cached_tokens=response["cached_tokens"])
                if context == 131072 and plan["gpu_layers"] == 35 and row["free_vram_bytes"] <= 4 * desktop.GIB:
                    batch.update(status="stopped", reason="Insufficient VRAM margin at 128K with 35 layers")
                    evidence.save(path, batch)
                    print(batch["reason"] + ". No further requests.", file=sys.stderr)
                    return 1
            evidence.save(path, batch)
            llama.verify_files(verified, plan)
        if thinking_test:
            batch["screening"] = quality.evaluate(batch["runs"])
            batch["status"] = "completed"
            evidence.save(path, batch)
            for name, group in batch["screening"].items():
                print(f"{name:<4}  {group['exact']}/3 exact answers  |  {group['fields']}/12 fields  |  "
                      f"median first text {group['median_first_visible_s']:.2f} s  |  "
                      f"median request {group['median_s']:.2f} s")
            print(f"Summary  {path}")
            return 0
        if task_test:
            batch["screening"] = {style: mtp.evaluate([r for r in batch["runs"] if r["output_style"] == style], style)
                                  for style in dict.fromkeys(batch["tasks_in_order"])}
        elif mtp_test:
            batch["screening"] = mtp.evaluate(batch["runs"])
        elif backend_test:
            batch["screening"] = backend.evaluate(batch["runs"])
        elif confirm:
            batch["screening"] = confirmation.evaluate(batch["runs"])
        elif run_six:
            batch["screening"] = placement.evaluate(batch["runs"], candidate)
        batch["status"] = "passed"
        evidence.save(path, batch)
        print(("\nMode   " if mtp_test else "\nDevice ") + "    Layers   Window   First text   Request   Output tok/s   Free VRAM")
        for row in batch["runs"]:
            label = row.get("device", "ROCm0")
            if mtp_test:
                label = "MTP 2" if row["draft_max"] else "MTP off"
            if task_test:
                label = f"{row['output_style'].split('-')[0]} {row['draft_max'] or 'off'}"
            print(f"{label:<10} {row['gpu_layers']:>6}   {row['context'] // 1024:>4}K   "
                  f"{row['first_visible_s']:>8.2f} s  "
                  f"{row['elapsed_s']:>7.2f} s  {row['generation_tok_s']:>12.2f}   "
                  f"{row['free_vram_bytes'] / 2**30:>6.2f} GiB")
        if mtp_test:
            screens = batch["screening"] if task_test else {"JSON": batch["screening"]}
            for style, screen in screens.items():
                print(f"\n{style}  |  MTP off vs 2")
                if prose_test:
                    literal = sum(r["literal_records"] for r in batch["runs"])
                    total = sum(r["records_total"] for r in batch["runs"])
                    matches = sum(r["records_correct"] for r in batch["runs"])
                    print(f"Marker checks {matches}/{total}  |  literal labels {literal}/{total}  |  "
                          f"identical answers {screen['identical_pairs']}/3")
                for name, group in screen["medians"].items():
                    print(f"{name}   median {group['elapsed_s']:.2f} s   output {group['generation_tok_s']:.2f} tok/s")
                print(f"MTP won {screen['mtp_wins']}/3 pairs. Median time saved {screen['median_reduction_pct']:+.2f}%. "
                      f"Drafts accepted {screen['acceptance_pct']:.1f}%. {screen['decision']}.")
        elif backend_test:
            screen = batch["screening"]
            for device, group in screen["by_device"].items():
                print(f"{device}   median {group['median_s']:.2f} s   input {group['prompt_tok_s']:.1f} tok/s"
                      f"   output {group['generation_tok_s']:.2f} tok/s")
            print(f"Vulkan won {screen['vulkan_wins']}/3 pairs. Median time saved "
                  f"{screen['median_reduction_pct']:+.2f}%. {screen['decision']}.")
        elif confirm:
            for context, screen in batch["screening"]["windows"].items():
                medians = screen["by_layer"]
                print(f"{int(context) // 1024}K   35 vs 37 median {medians['35']['median_s']:.2f} vs "
                      f"{medians['37']['median_s']:.2f} s   saved {screen['median_reduction_pct']:+.2f}%   "
                      f"37 won {screen['wins_37']}/3   {screen['decision']}")
            print(batch["screening"]["decision"] + ". No further tests scheduled.")
        elif run_six:
            screen = batch["screening"]
            for layers, group in screen["by_layer"].items():
                print(f"{layers} layers   median {group['median_s']:.2f} s   "
                      f"range {group['min_s']:.2f}–{group['max_s']:.2f} s")
            wins = screen[f"wins_{candidate}"]
            print(f"{candidate} layers   {wins}/3 pairs faster   "
                  f"median time saved {screen['median_reduction_pct']:+.2f}%")
            print(screen["decision"] + ". No further tests scheduled.")
        print(f"Summary  {path}")
        return 0
