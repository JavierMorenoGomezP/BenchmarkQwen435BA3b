"""Shared paired comparisons for Phase 3 and the Phase 4 reasoning pilot."""

import hashlib
import signal
import sys
import time
from uuid import uuid4

from . import (desktop, evidence, llama, metrics, monitor, phase3p3_fixed, phase3p4_layers,
               phase3p5_confirm, phase3p6_backend, phase3p7_mtp, phase3p8_tasks, phase3p9_prose, phase4_pilot, profile,
               runner)


# Keys also identify the historical batches in the evidence directory.
EXPERIMENTS = {
    "compare": phase3p3_fixed,
    "placement": phase3p4_layers,
    "confirm": phase3p5_confirm,
    "backend": phase3p6_backend,
    "mtp": phase3p7_mtp,
    "mtp-tasks": phase3p8_tasks,
    "mtp-prose": phase3p9_prose,
    "thinking": phase4_pilot,
}


def run(preflight, action, *, five=False, candidate=None):
    if (action not in EXPERIMENTS or (five and action != "compare")
            or (candidate is not None and action != "placement")):
        raise ValueError("Choose only one experiment")
    experiment = EXPERIMENTS[action]
    screen_layers = experiment is phase3p4_layers
    confirm = experiment is phase3p5_confirm
    placement_test = screen_layers or confirm
    backend_test = experiment is phase3p6_backend
    prose_test = experiment is phase3p9_prose
    thinking_test = experiment is phase4_pilot
    task_test = experiment is phase3p8_tasks or prose_test
    mtp_test = experiment is phase3p7_mtp or task_test or thinking_test
    paired = backend_test or mtp_test
    if screen_layers:
        candidate = 36 if candidate is None else candidate
        plans = experiment.plans(candidate)
    elif experiment is phase3p3_fixed:
        plans = experiment.plans(five)
    else:
        if confirm:
            candidate = 37
        plans = experiment.plans()
    deadline = time.monotonic() + (profile.COMPARISON_SECONDS if len(plans) > 1 else 720)
    with evidence.locked():
        reviewed = evidence.reviewed_prose_stop() if prose_test else None
        if thinking_test:
            reviewed = evidence.thinking_prerequisites()
        prior, refs = phase3p3_fixed.references(prose_review=reviewed)
        batch_id = action + "-" + uuid4().hex
        path = evidence.output_dir("smoke") / (batch_id + ".json")
        boot = monitor.boot_id()
        batch = {"id": batch_id, "windows": [p["context"] for p in plans],
                 "references": refs, "runs": [], "status": "incomplete"}
        if thinking_test:
            batch["prior_mtp"], _ = phase3p7_mtp.task_source(refs, prose_review=reviewed)
            batch.update(reviewed_stops=[p.name for p in reviewed], efforts=phase4_pilot.ORDER,
                         tasks_in_order=[p["thinking_case"] for p in plans])
            for plan in plans:
                plan.update(prior_mtp=batch["prior_mtp"], source_workload=plan["fixture"])
        elif task_test:
            if prose_test:
                batch.update(reviewed_batch=profile.P3P8_REVIEW_BATCH, reviewed_stop=reviewed.name,
                             reviewed_sha256=profile.P3P8_REVIEW_SHA256)
            batch["prior_mtp"], sources = phase3p7_mtp.task_source(refs, prose_review=reviewed)
            batch["controls"] = [sources[p["seed"]] for p in plans]
            batch["draft_max_in_order"] = [p["draft_max"] for p in plans]
            batch["tasks_in_order"] = [p["output_style"] for p in plans]
            for plan in plans:
                plan.update(prior_mtp=batch["prior_mtp"], source_workload=sources[plan["seed"]])
        elif paired:
            if mtp_test:
                batch["prior_backend"], controls = phase3p7_mtp.controls(refs)
                batch["draft_max_in_order"] = profile.MTP_ORDER
            else:
                controls = phase3p6_backend.controls(refs)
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
            batch.update(control=phase3p4_layers.control(refs), gpu_layers_in_order=[p["gpu_layers"] for p in plans],
                         candidate=candidate)
            if candidate == 37:
                batch["prior_placement"] = phase3p4_layers.prior_placement(refs, batch["control"])
            if confirm:
                batch["prior_placement"] = phase3p4_layers.prior_placement(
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
                phase3p5_confirm.match_pair(plan, batch["runs"][-1])
            if task_test and index % 2 == 0:
                phase3p7_mtp.match_pair(plan, batch["runs"][-1])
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

            result = runner.attempt(plan, inspect, prior)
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
                       power=metrics.power_stats(path.parent / result["run_id"], response))
            if thinking_test:
                row.update({key: response[key] for key in ("correct", "fields_correct", "schema_valid",
                                                           "reasoning_seen", "field_matches")})
                row["reported_reasoning_tokens"] = response.get("reported_reasoning_tokens")
                if "prompt" in row["power"]:
                    row["power"]["before_first_text"] = row["power"].pop("prompt")
            else:
                row["records_correct"] = response["records_correct"]
            if placement_test or paired:
                row.update(metrics.observations(path.parent / result["run_id"], result))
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
            batch["screening"] = phase4_pilot.evaluate(batch["runs"])
            batch["status"] = "completed"
            evidence.save(path, batch)
            for name, group in batch["screening"].items():
                print(f"{name:<4}  {group['exact']}/3 exact answers  |  {group['fields']}/12 fields  |  "
                      f"median first text {group['median_first_visible_s']:.2f} s  |  "
                      f"median request {group['median_s']:.2f} s")
            print(f"Summary  {path}")
            return 0
        if task_test:
            batch["screening"] = {style: phase3p7_mtp.evaluate([r for r in batch["runs"] if r["output_style"] == style], style)
                                  for style in dict.fromkeys(batch["tasks_in_order"])}
        elif mtp_test:
            batch["screening"] = phase3p7_mtp.evaluate(batch["runs"])
        elif backend_test:
            batch["screening"] = phase3p6_backend.evaluate(batch["runs"])
        elif confirm:
            batch["screening"] = phase3p5_confirm.evaluate(batch["runs"])
        elif screen_layers:
            batch["screening"] = phase3p4_layers.evaluate(batch["runs"], candidate)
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
        elif screen_layers:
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
