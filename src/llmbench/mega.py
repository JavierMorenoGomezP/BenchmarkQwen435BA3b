"""Conservative matrix and one explicitly authorized continuation after review."""

import json
import signal
import sys
import time
from statistics import median
from uuid import uuid4

from . import compare, desktop, evidence, llama, monitor, placement, profile, quality, smoke

FILLS = (20, 40, 60)
BUDGET = 4096
REST = 30
MAX_REST = 120
LIMIT = 3 * 3600
CASE_SECONDS = 720
COUNT = 48
COMPLETED = 22
CONTINUATION_SECONDS = 7200
IDLE_BELOW_C = dict.fromkeys(("cpu_c", "gpu_edge_c", "gpu_junction_c", "gpu_mem_c", "igpu_c"), 60)
# Historical values are used only to reconstruct and verify the stopped session.
ORIGINAL_REST = 90
ORIGINAL_CEILINGS = {"cpu_c": 65, "gpu_edge_c": 55, "gpu_junction_c": 65, "gpu_mem_c": 70}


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
                            idle_below_c=IDLE_BELOW_C, rest_s=REST, max_rest_s=MAX_REST)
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
                idle_below_c=IDLE_BELOW_C, required_cool_samples=3,
                targets={str(c): [round(c * f / 100) for f in FILLS] for c in profile.MEGA_WINDOWS},
                task="Find four incident durations, then calculate total, range and count over 90 minutes.",
                scoring="Seven exact integer fields. Score complete wrong answers and continue after recovery.",
                condition="One fresh worker per case. Stop on any operational fault or incomplete output.")


def reviewed_history(history=None):
    # Only the reviewed, fingerprinted first-case preflight may follow the pilot.
    # A worker launch, a later attempt or a changed record still blocks the batch.
    if history is None:
        history = evidence.runs()
    stopped = evidence.reviewed_batch(history[-1:], profile.MEGA_PRELOAD_BATCH,
                                      profile.MEGA_PRELOAD_SHA256, "stopped", 1, last_prelaunch=True)
    path = history[-1]
    result = json.loads((path / "result.json").read_text())
    events = [json.loads(line)["event"] for line in (path / "events.jsonl").read_text().splitlines()]
    if (stopped["pilot"] != profile.PILOT_BATCH or result["comparison_id"] != stopped["id"]
            or result["comparison_index"] != 1 or result["status"] != "failed"
            or result["release"] != "not requested" or result["load_observed"] is not False
            or result["response"] is not None or result["samples"] != 0 or events != ["created"]):
        raise RuntimeError("Cannot verify that the reviewed attempt stopped before loading")
    return history[-7:-1]


def pilot(history=None):
    paths = reviewed_history(history)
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


def environment(report):
    """Compare stable settings only. Live headroom is checked separately."""
    host = report["desktop"]
    return {**{k: host[k] for k in ("kernel", "cpu", "bios")},
            "gpu": {k: host["dedicated"][k] for k in ("pci", "device", "driver", "power_cap_w")},
            "ollama": {k: report["ollama"][k] for k in ("version", "digest", "template_sha256")},
            "settings": report["service"]["settings"],
            "runtime": {k: report["llama.cpp"][k] for k in ("runtime_sha256", "gguf_sha256")}}


def reviewed_pressure_stop(path, source):
    """Only the fingerprinted inventory failure after the 22 carried rows is eligible."""
    stopped = evidence.reviewed_batch([path], profile.MEGA_PSI_BATCH, profile.MEGA_PSI_SHA256,
                                     "stopped", 1, last_prelaunch=True, carried=source["runs"][:COMPLETED])
    result = json.loads((path / "result.json").read_text())
    inventory = json.loads((path / "inventory.json").read_text())
    events = [json.loads(line)["event"] for line in (path / "events.jsonl").read_text().splitlines()]
    if (stopped["source_batch"] != source["id"] or stopped["carried_cases"] != COMPLETED
            or result["comparison_id"] != stopped["id"] or result["comparison_index"] != COMPLETED + 1
            or result["status"] != "failed" or result["release"] != "not requested"
            or result["response"] is not None or result["load_observed"] is not False
            or result["samples"] != 0 or events != ["created"]
            or inventory["inventory_blockers"] != ["Memory PSI critical"]
            or inventory["desktop"]["memory"]["psi_full_avg10_pct"] < desktop.PSI_CRITICAL_PCT):
        raise RuntimeError("Cannot verify the reviewed memory pressure stop before case 23")


def continuation(cases, history=None):
    """Validate the exact stopped history and restore only the scored prefix."""
    history = evidence.runs() if history is None else list(history)
    if len(history) < COMPLETED + 2:
        raise RuntimeError("Missing reviewed case 23 history")
    pressure_stop = history.pop()
    n = COMPLETED + 1
    paths = history[-n:]
    source = evidence.reviewed_batch(paths, profile.MEGA_PARTIAL_BATCH, profile.MEGA_PARTIAL_SHA256,
                                     "stopped", n, last_prelaunch=True)
    reviewed_pressure_stop(pressure_stop, source)
    original = dict(preview(), offline=False, rest_seconds=[ORIGINAL_REST, MAX_REST],
                    idle_ceilings_c=ORIGINAL_CEILINGS, idle_rise_c=10)
    del original["idle_below_c"], original["required_cool_samples"]
    if (source["pilot"] != profile.PILOT_BATCH or source["reviewed_prelaunch"] != profile.MEGA_PRELOAD_BATCH
            or source["design"] != json.loads(json.dumps(original))
            or source["order"] != [[p["context"], p["fill_pct"], p["effort"]] for p in cases]):
        raise RuntimeError("Matrix controls or order changed")
    prior, refs, prior_mtp = pilot(history[:-n])
    anchors = {}
    settings = environment(json.loads((paths[0] / "inventory.json").read_text()))
    for i, (path, row, case) in enumerate(zip(paths, source["runs"], cases[:n], strict=True), 1):
        result = json.loads((path / "result.json").read_text())
        plan = dict(case, offline=False, comparison_index=i, comparison_id=source["id"],
                    idle_ceilings_c=ORIGINAL_CEILINGS, rest_s=ORIGINAL_REST,
                    prior_workload=refs.get(str(case["context"])), prior_mtp=prior_mtp, source_workload=case["fixture"])
        del plan["idle_below_c"]
        match_input(plan, anchors)
        if i > 1:
            plan["idle_limits_c"] = source["idle_limits_c"]
        if (json.loads((path / "manifest.json").read_text())["plan"] != plan
                or environment(json.loads((path / "inventory.json").read_text())) != settings
                or result["comparison_id"] != source["id"] or result["comparison_index"] != i):
            raise RuntimeError(f"Unmatched matrix case {i}")
        if i == n:
            events = [json.loads(line)["event"] for line in (path / "events.jsonl").read_text().splitlines()]
            if (events != ["created", "sample"] or result["status"] != "failed"
                    or result["release"] != "not requested" or result["load_observed"] is not False
                    or result["response"] is not None or result["samples"] != 1
                    or result["reason"] != "RuntimeError: Above the batch idle temperature limits before loading"):
                raise RuntimeError("Unverified stop before case 23")
            break
        if (result["status"] != "scored" or result["release"] != "verified"
                or any(row[k] != v for k, v in measurements(path, plan, result).items())):
            raise RuntimeError(f"Invalid completed case {i}")
        anchors.setdefault(plan["target_prompt_tokens"], row)
    return (prior, refs, prior_mtp), source, anchors, settings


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
               peaks={k: result["max"][k] for k in (*ORIGINAL_CEILINGS, "gpu_w")},
               rest_s=result.get("cooldown", {}).get("elapsed_s", 0))
    if (row["observed_gpu_layers"] != 37 or row["observed_device"] != "ROCm0"
            or row["free_vram_bytes"] <= 3 * desktop.GIB or not row["draft_n"]
            or row["cached_tokens"] != 0 or row["reasoning_seen"] != (plan["effort"] != "off")
            or abs(row["actual_fill_pct"] - plan["fill_pct"]) > 1
            or (plan["rest_s"] and (not result["cooldown"].get("verified")
                                   or not plan["rest_s"] <= row["rest_s"] <= plan["max_rest_s"]))):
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


def run(preflight, *, resume=False):
    start = time.monotonic()
    deadline = start + (CONTINUATION_SECONDS if resume else LIMIT)
    cases = plans()
    with evidence.locked():
        offset = COMPLETED if resume else 0
        anchors = {}
        if resume:
            (prior, refs, prior_mtp), source, anchors, settings = continuation(cases)
        else:
            prior, refs, prior_mtp = pilot()
        boot = monitor.boot_id()
        name = "mega-" + uuid4().hex
        path = evidence.output_dir("smoke") / (name + ".json")
        batch = dict(id=name, status="incomplete", pilot=profile.PILOT_BATCH, runs=[],
                     reviewed_prelaunch=profile.MEGA_PRELOAD_BATCH,
                     design=dict(preview(), offline=False),
                     order=[(p["context"], p["fill_pct"], p["effort"]) for p in cases])
        if resume:
            batch.update(source_batch=source["id"], source_elapsed_s=source["elapsed_s"],
                         reviewed_pressure_stop=profile.MEGA_PSI_BATCH,
                         source_idle_limits_c=source["idle_limits_c"], carried_cases=offset,
                         runs=source["runs"][:offset], first_case=offset + 1,
                         max_new_chats=COUNT - offset, session_limit_s=CONTINUATION_SECONDS)
            print(f"Verified {offset} completed cases. Continuing at case {offset + 1}.", flush=True)
        evidence.save(path, batch)
        print(f"Conservative matrix  |  {COUNT - offset} new requests  |  {path}", flush=True)
        verified = None
        try:
            # Linux monotonic time uses the same boot clock as Journal. Wait once,
            # before the first screen, never after a failed check.
            remaining_boot_s = monitor.IGPU_INIT_WINDOW_S + monitor.IGPU_MIN_AGE_S - start
            if remaining_boot_s > 0:
                print(f"Boot    Waiting {remaining_boot_s:.1f} s before the first safety check. "
                      "No model loaded. Ctrl+C cancels.", flush=True)
                batch["boot_wait_s"] = remaining_boot_s
                evidence.save(path, batch)
                time.sleep(remaining_boot_s)
            for index, plan in enumerate(cases[offset:], offset + 1):
                remaining = deadline - time.monotonic()
                if remaining <= 0 or monitor.boot_id() != boot:
                    raise RuntimeError("Deadline expired or boot changed")
                signal.setitimer(signal.ITIMER_REAL, min(CASE_SECONDS, remaining))
                context = plan["context"]
                plan.update(comparison_id=name, comparison_index=index, prior_workload=refs.get(str(context)),
                            prior_mtp=prior_mtp, source_workload=plan["fixture"])
                match_input(plan, anchors)
                if index > offset + 1:
                    plan["rest_deadline"] = rest_deadline
                elif resume:
                    plan["initial_rest"] = True
                if resume:
                    plan["source_batch"] = source["id"]
                print(f"\n[{index}/{COUNT}]  {context // 1024}K  |  {plan['fill_pct']}% input  |  "
                      f"thinking {plan['effort']}  |  {(time.monotonic() - start) / 60:.1f} min elapsed", flush=True)

                def inspect():
                    nonlocal verified
                    report = preflight("llama.cpp", "installed", context=context, verified=verified)
                    report["llama.cpp"]["requested_gpu_layers"] = 37
                    if resume and not report["inventory_blockers"] and environment(report) != settings:
                        report["inventory_blockers"].append("Environment changed since the reviewed matrix")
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
                if plan["rest_s"]:
                    rest_deadline = result["cooldown"]["started"] + MAX_REST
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
