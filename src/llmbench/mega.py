"""Conservative first matrix only. No retry, resume or automatic follow-up."""

import json
import signal
import sys
import time
from statistics import median
from uuid import uuid4

from . import compare, desktop, evidence, llama, monitor, placement, profile, quality, smoke

FILLS = (20, 40, 60)
BUDGET = 4096
REST = 90
MAX_REST = 120
LIMIT = 3 * 3600
CASE_SECONDS = 720
COUNT = 48
IDLE_CEILINGS = {"cpu_c": 65, "gpu_edge_c": 55, "gpu_junction_c": 65, "gpu_mem_c": 70}


def plans():
    """Rotate effort order across matched groups, starting with the two pilot modes."""
    cases = []
    for context in profile.MEGA_WINDOWS:
        for fill in FILLS:
            shift = (len(cases) // len(profile.EFFORTS)) % len(profile.EFFORTS)
            for effort in profile.EFFORTS[shift:] + profile.EFFORTS[:shift]:
                plan = quality.worker(context, effort, BUDGET)
                del plan["body"]["messages"]
                plan.update(matrix=True, fixture="incident-matrix-v1", thinking_case="incident arithmetic",
                            fill_pct=fill, target_prompt_tokens=round(context * fill / 100),
                            tolerance_tokens=context // 200, seed=93101, target_records=4, max_sizing_rounds=4,
                            prior_pilot=profile.PILOT_BATCH, scoring="Four durations and three derived integers",
                            idle_ceilings_c=IDLE_CEILINGS, rest_s=REST, max_rest_s=MAX_REST)
                cases.append(plan)
    if len(cases) != COUNT:
        raise RuntimeError("Unexpected conservative batch size")
    cases[-1]["rest_s"] = 0
    return cases


def preview():
    return dict(offline=True, engine="llama.cpp", weights="installed", device="ROCm0", gpu_layers=37,
                kv="q8_0", temperature=0, draft_max=2, windows=profile.MEGA_WINDOWS, fills_pct=FILLS,
                efforts=profile.EFFORTS, max_chats=COUNT, max_output_tokens=BUDGET, margin_tokens=512,
                max_seconds=LIMIT, max_case_seconds=CASE_SECONDS, rest_seconds=[REST, MAX_REST], rests=COUNT-1,
                idle_ceilings_c=IDLE_CEILINGS, idle_rise_c=10,
                targets={str(c): [round(c * f / 100) for f in FILLS] for c in profile.MEGA_WINDOWS},
                task="Find four incident durations, then calculate total, range and count over 90 minutes.",
                scoring="Seven exact integer fields. Score complete wrong answers and continue after recovery.",
                condition="One fresh worker per case. Stop on any operational fault or incomplete output.")


def pilot():
    paths = evidence.runs()[-6:]
    batch = evidence.reviewed_batch(paths, profile.PILOT_BATCH, profile.PILOT_SHA256, "completed", 6)
    if batch["screening"] != quality.evaluate(batch["runs"]):
        raise RuntimeError("Thinking pilot result changed")
    for path, plan, row in zip(paths, quality.plans(), batch["runs"], strict=True):
        result = json.loads((path / "result.json").read_text())
        response = result["response"]
        grade = quality.score(response["answer"], plan["expected"])
        if (result["release"] != "verified" or result["status"] != "scored"
                or any(grade[k] != row[k] for k in ("correct", "fields_correct", "field_matches"))
                or response["reasoning_seen"] != (plan["effort"] != "off")):
            raise RuntimeError("Pilot score or cleanup unverified")
    return result["prior_repeat"], batch["references"], batch["prior_mtp"]


def match_input(plan, anchors):
    # Also match equal input targets across different allocations.
    first = anchors.get(plan["target_prompt_tokens"])
    if first:
        plan.update(fixed_records=first["records"], expected_prompt_sha256=first["prompt_sha256"],
                    matched_tokens=first["prompt_tokens"], tolerance_tokens=plan["context"] // 100,
                    max_sizing_rounds=1)


def measurements(directory, plan, result):
    a = result["response"]
    data = result["input"]
    power = compare.power_stats(directory, a)
    if "prompt" in power:
        power["before_first_text"] = power.pop("prompt")
    fields = a["field_matches"]
    row = {key: a[key] for key in ("prompt_tokens", "generation_tokens", "prompt_tok_s", "generation_tok_s",
                                   "elapsed_s", "first_visible_s", "cached_tokens", "reasoning_seen", "schema_valid",
                                   "correct", "fields_correct", "field_matches")}
    row.update(placement.observations(directory, result))
    row.update(result["drafting"])
    row.update(records=data["rounds"][-1]["records"], prompt_sha256=data["prompt_sha256"],
               actual_fill_pct=data["actual_fill_pct"], reported_reasoning_tokens=a.get("reported_reasoning_tokens"),
               retrieved=sum(fields[f"m{i}"] for i in range(1, 5)),
               derived=sum(fields[k] for k in ("total", "spread", "over_90")),
               observed_device=result["model"]["device"], load_s=result["load_s"],
               launch_to_answer_s=result["load_to_answer_end_s"], recovery_s=result["recovery_s"],
               free_vram_bytes=result["min"]["free_vram_bytes"], power=power,
               peaks={k: result["max"][k] for k in (*IDLE_CEILINGS, "gpu_w")},
               rest_s=result.get("cooldown", {}).get("elapsed_s", 0))
    if (row["observed_gpu_layers"] != 37 or row["observed_device"] != "ROCm0"
            or row["free_vram_bytes"] <= 3 * desktop.GIB or not row["draft_n"]
            or row["cached_tokens"] != 0 or row["reasoning_seen"] != (plan["effort"] != "off")
            or abs(row["actual_fill_pct"] - plan["fill_pct"]) > 1
            or (plan["rest_s"] and (not result["cooldown"].get("verified")
                                   or not REST <= row["rest_s"] <= MAX_REST))):
        raise RuntimeError("Unverified matrix measurement")
    return row


def summarize(rows):
    if len(rows) != COUNT:
        raise RuntimeError("Incomplete matrix")
    summary = {}
    for effort in profile.EFFORTS:
        group = [r for r in rows if r["effort"] == effort]
        if [(r["context"], r["fill_pct"]) for r in group] != [(c, f) for c in profile.MEGA_WINDOWS for f in FILLS]:
            raise RuntimeError("Unmatched window or fill")
        summary[effort] = dict(cases=len(group), exact=sum(r["correct"] for r in group),
                               retrieved=sum(r["retrieved"] for r in group), derived=sum(r["derived"] for r in group),
                               median_first_text_s=median(r["first_visible_s"] for r in group),
                               median_request_s=median(r["elapsed_s"] for r in group),
                               min_free_vram_bytes=min(r["free_vram_bytes"] for r in group))
    return summary


def run(preflight):
    start = time.monotonic()
    deadline = start + LIMIT
    cases = plans()
    with evidence.locked():
        prior, refs, prior_mtp = pilot()
        boot = monitor.boot_id()
        name = "mega-" + uuid4().hex
        path = evidence.output_dir("smoke") / (name + ".json")
        batch = dict(id=name, status="incomplete", pilot=profile.PILOT_BATCH, runs=[],
                     design=dict(preview(), offline=False),
                     order=[(p["context"], p["fill_pct"], p["effort"]) for p in cases])
        evidence.save(path, batch)
        print(f"Conservative matrix  |  {COUNT} requests  |  {path}", flush=True)
        verified = None
        anchors = {}
        try:
            for index, plan in enumerate(cases, 1):
                remaining = deadline - time.monotonic()
                if remaining <= 0 or monitor.boot_id() != boot:
                    raise RuntimeError("Deadline expired or boot changed")
                signal.setitimer(signal.ITIMER_REAL, min(CASE_SECONDS, remaining))
                context = plan["context"]
                plan.update(comparison_id=name, comparison_index=index, prior_workload=refs.get(str(context)),
                            prior_mtp=prior_mtp, source_workload=plan["fixture"])
                match_input(plan, anchors)
                if index > 1:
                    plan["idle_limits_c"] = batch["idle_limits_c"]
                print(f"\n[{index}/{COUNT}]  {context // 1024}K  |  {plan['fill_pct']}% input  |  "
                      f"thinking {plan['effort']}  |  {(time.monotonic() - start) / 60:.1f} min elapsed", flush=True)

                def inspect():
                    nonlocal verified
                    report = preflight("llama.cpp", "installed", context=context, verified=verified)
                    report["llama.cpp"]["requested_gpu_layers"] = 37
                    if verified is None and not report["inventory_blockers"]:
                        verified = report["llama.cpp"]
                    return report

                result = smoke.attempt(plan, inspect, prior)
                row = {k: result[k] for k in ("run_id", "status", "release")}
                row.update(context=context, fill_pct=plan["fill_pct"], effort=plan["effort"])
                batch["runs"].append(row)
                if result["status"] != "scored" or result["release"] != "verified":
                    raise RuntimeError(result.get("reason", "Unverified release"))
                row.update(measurements(path.parent / result["run_id"], plan, result))
                anchors.setdefault(plan["target_prompt_tokens"], row)
                batch.setdefault("idle_limits_c", result["idle_limits_c"])
                batch["elapsed_s"] = time.monotonic() - start
                evidence.save(path, batch)
                llama.verify_files(verified, plan)
            batch["screening"] = summarize(batch["runs"])
            batch["status"] = "completed"
            evidence.save(path, batch)
        except (KeyboardInterrupt, RuntimeError, OSError, ValueError, KeyError) as exc:
            batch.update(status="stopped", reason=str(exc) or "Operator interrupt", elapsed_s=time.monotonic()-start)
            evidence.save(path, batch)
            print(f"Stopped. No retry. {batch['reason']}\nSummary  {path}", file=sys.stderr)
            return 130 if isinstance(exc, KeyboardInterrupt) else 1
        for effort, group in batch["screening"].items():
            print(f"{effort:<6} {group['exact']}/12 exact  |  {group['retrieved']}/48 durations  |  "
                  f"{group['derived']}/36 calculations  |  median {group['median_request_s']:.2f} s")
        print(f"Completed in {batch['elapsed_s']/60:.1f} min. Summary  {path}")
        return 0
