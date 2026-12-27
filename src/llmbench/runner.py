"""Monitor, cancel and release benchmark workers across all live phases."""

import json
import multiprocessing
import os
import sys
import threading
import time

from . import (console, desktop, evidence, llama, metrics, monitor, phase1_load, phase2_repeat,
               phase3p1_alloc, phase3p2_fill, phase4_pilot, phase5p2_resident, phase5p3_sustain, workload)
from .chat import Chat
from .profile import ALLOCATION_CONTEXTS, CONTEXT, DIGEST, EFFORTS, OUTPUT, RELEASE_SECONDS, REQUEST_SECONDS, TEMPLATE, WORKER_CONTEXTS, WORKLOAD_CONTEXTS


def validate(report):
    problems = list(report["inventory_blockers"])
    problems.extend(w for w in report["warnings"] if w.endswith(" warning"))
    model = report["ollama"] or {}
    if "llama.cpp" in report:
        if model.get("loaded_count") != 0:
            problems.append("Ollama idle state unverified")
        if report["llama.cpp"].get("weights") == "installed" and (
                model.get("digest") not in (DIGEST, "sha256:" + DIGEST)
                or model.get("weight_quantization") != "Q4_K_M"):
            problems.append("Installed Ollama build unverified")
    elif (model.get("version") != "0.40.21" or model.get("weight_quantization") != "Q4_K_M"
            or model.get("template_sha256") != TEMPLATE or model.get("loaded_count") != 0):
        problems.append("Ollama build, weights, template or idle state differs from Phase 0")
    settings = report["service"]["settings"]
    if ("llama.cpp" not in report and settings.get("OLLAMA_KV_CACHE_TYPE") != "q4_0"
            or settings.get("OLLAMA_NO_CLOUD") != "1"):
        problems.append("KV cache or local-only configuration differs from Phase 0")
    host = report["desktop"]
    if "7900X3D" not in (host["cpu"] or "") or host["bios"] != "4.43":
        problems.append("Unexpected CPU or BIOS")
    if problems:
        raise RuntimeError(" / ".join(problems))


def initial_caps(host):
    caps = {"cpu": host["cpu_stop_c"]}
    for device in (host["dedicated"], host["integrated"]):
        for label, limit in device["stop_c"].items():
            caps[device["pci"], label] = limit
    return caps


def readings(sample):
    mem = sample["memory"]
    gpu = sample["dedicated"]
    return {
        "available_ram_bytes": mem["MemAvailable_bytes"],
        "free_vram_bytes": gpu["vram_free_bytes"],
        "swap_used_bytes": mem["SwapTotal_bytes"] - mem["SwapFree_bytes"],
        "swap_in_pages": mem["pswpin_pages"], "swap_out_pages": mem["pswpout_pages"],
        "psi_full_avg10_pct": mem["psi_full_avg10_pct"], "cpu_c": sample["cpu_max_c"],
        "gpu_w": gpu.get("power_w"), "gpu_busy_pct": gpu["busy_pct"],
        "gtt_bytes": gpu["gtt_used_bytes"], "igpu_c": sample["integrated"]["temperature_c"]["edge"],
        **{f"gpu_{k}_c": v for k, v in gpu["temperature_c"].items()},
    }


def recovered(before, after):
    return (headroom_recovered(before, after)
            and after["swap_used_bytes"] <= before["swap_used_bytes"])


def headroom_recovered(before, after):
    return (after["available_ram_bytes"] >= before["available_ram_bytes"] - desktop.GIB
            and after["free_vram_bytes"] >= before["free_vram_bytes"] - desktop.GIB // 2)


def resource_changes(result):
    baseline = result["baseline"]
    return {
        "peak_ram_available_drop_bytes": baseline["available_ram_bytes"] - result["min"]["available_ram_bytes"],
        "peak_vram_increase_bytes": baseline["free_vram_bytes"] - result["min"]["free_vram_bytes"],
        "peak_swap_increase_bytes": result["max"]["swap_used_bytes"] - baseline["swap_used_bytes"],
        "remaining_ram_drop_bytes": baseline["available_ram_bytes"] - result["last"]["available_ram_bytes"],
        "remaining_vram_increase_bytes": baseline["free_vram_bytes"] - result["last"]["free_vram_bytes"],
    }


def observe(result, packet):
    if result.get("engine") == "llama.cpp" and packet.get("model"):
        packet["faults"].append("Unexpected Ollama load during standalone test")
    result["diagnostics"].extend(packet.get("events", []))
    if packet["faults"]:
        result["stop_sample"] = packet
    try:
        sample = readings(packet["hardware"])
    except (TypeError, KeyError) as error:
        raise RuntimeError(" / ".join(packet["faults"]) or "Incomplete telemetry") from error
    if not result["samples"]:
        result["baseline"] = sample
    result["samples"] += 1
    result["last"] = sample
    for name, value in sample.items():
        if value is not None:
            result["min"][name] = min(result["min"].get(name, value), value)
            result["max"][name] = max(result["max"].get(name, value), value)
    if packet.get("model") and result.get("engine") != "llama.cpp":
        result["load_observed"] = True
        result["model"] = packet["model"]
    if packet["faults"]:
        raise RuntimeError(" / ".join(packet["faults"]))
    if (result.get("placement_test") or result.get("backend_test") or result.get("mtp_test")) and (
            packet["warnings"] or sample["free_vram_bytes"] <= 3 * desktop.GIB):
        result["stop_sample"] = packet
        raise RuntimeError("Placement resource warning. Stop the batch")
    return sample


class Watchdog:
    def __init__(self, caps, *, target=None):
        ctx = multiprocessing.get_context("spawn")
        self.port = ctx.RawValue("i", 0)
        self.pipe, child = ctx.Pipe()
        args = (child, self.port, os.getpid(), caps)
        self.process = ctx.Process(target=monitor.sample_loop, daemon=True,
                                   args=args if target is None else (*args, target))
        self.process.start()
        child.close()
        self.deadline = time.monotonic() + 12

    def next(self, record):
        if time.monotonic() >= self.deadline:
            raise TimeoutError("Stale watchdog")
        if not self.pipe.poll(0.05):
            if not self.process.is_alive():
                raise RuntimeError("Watchdog lost")
            return None
        try:
            packet = self.pipe.recv()
        except EOFError:
            raise RuntimeError("Watchdog disconnected") from None
        record.event("sample", **packet)
        if packet["faults"]:
            return packet
        self.deadline = packet["monotonic"] + 4
        if time.monotonic() >= self.deadline or not self.process.is_alive():
            raise RuntimeError("Lost or stale watchdog")
        return packet

    def close(self):
        self.pipe.close()
        self.process.join(1)
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(1)


def worker_sample(server, record, result, phase, *, force=False):
    if result.get("experiment") != "workload":
        return
    now = time.monotonic()
    summary = result.setdefault("worker_samples", {}).setdefault(phase, {"count": 0, "max": {}})
    if not force and now - summary.get("last_s", -1) < 0.25:
        return
    values = desktop.worker_readings(server.process.pid)
    if not summary["count"]:
        summary["initial_read_bytes"] = values["storage_read_bytes"]
        summary["initial_cpu_s"] = values.get("cpu_s")
    if values.get("cpu_s") is not None and summary["initial_cpu_s"] is not None:
        summary["cpu_s"] = values["cpu_s"] - summary["initial_cpu_s"]
    summary.update(count=summary["count"] + 1, last_s=now)
    for key, value in values.items():
        if value is not None:
            summary["max"][key] = max(summary["max"].get(key, value), value)
    record.event("worker_sample", phase=phase, monotonic=now, **values)


def prepare_workload(plan, record, result, watcher, server):
    if plan.get("thinking_case"):
        print("Checking rendered effort and input size.", file=sys.stderr, flush=True)
    else:
        print(f"Sizing the incident log for {plan['target_prompt_tokens']:,} input tokens.",
              file=sys.stderr, flush=True)
    started = time.monotonic()
    deadline = started + plan["sizing_seconds"]
    prepared = {}
    errors = []

    def size():
        try:
            suite = phase4_pilot if plan.get("thinking_case") and not plan.get("matrix") else workload
            prepared.update(suite.prepare(plan, server.count_tokens))
            if plan.get("phase5") == 2:
                prepared["turns"] = phase5p2_resident.prepare(plan, prepared, server.count_tokens)
            elif plan.get("phase5") == 3:
                prepared["turns"] = phase5p3_sustain.prepare(plan, prepared, server.count_tokens)
            if plan.get("matrix"):
                prepare_count = prepared["prompt_tokens"]
                if abs(prepare_count - plan.get("matched_tokens", prepare_count)) > 8:
                    raise RuntimeError("Rendered counts differ beyond the effort header allowance")
                prepared["actual_fill_pct"] = 100 * prepare_count / plan["context"]
        except Exception as exc:
            errors.append(exc)

    # Formatting uses only the owned socket. Keep servicing the independent
    # watchdog while the worker tokenizes, even at the largest window.
    thread = threading.Thread(target=size, daemon=True)
    thread.start()
    ready = None
    while time.monotonic() < deadline:
        if not thread.is_alive() and ready is None:
            if errors:
                raise errors[0]
            ready = time.monotonic()
            evidence.save(record.path / "workload.json", prepared)
            if "turns" in prepared:
                plan = dict(plan, cases=prepared.pop("turns"))
            result["input"] = {key: value for key, value in prepared.items() if key not in ("body", "expected")}
            result["input"]["sizing_s"] = ready - started
            record.event("prompt_sized", **result["input"])
        packet = watcher.next(record)
        if packet is None:
            continue
        observe(result, packet)
        if packet["warnings"]:
            raise RuntimeError("Resource warning during prompt sizing")
        if ready is not None and packet["monotonic"] >= ready:
            if not server.idle() or server.placement() != result["model"]:
                raise RuntimeError("Worker changed during prompt sizing")
            if plan.get("thinking_case"):
                print(f"Input   {prepared['prompt_tokens']:,} tokens  |  effort {plan['effort']}",
                      file=sys.stderr, flush=True)
                return {**plan, **prepared, "case": plan["thinking_case"]}
            print(f"Input   {prepared['prompt_tokens']:,} tokens  |  {prepared['rounds'][-1]['records']:,} "
                  "incidents  |  12 requested", file=sys.stderr, flush=True)
            return {**plan, **prepared, "case": plan.get("output_style", "incident handoff")}
    raise TimeoutError("Prompt sizing deadline exceeded")


def request(plan, record, result, watcher, server=None):
    client = Chat(plan, watcher.port, server)
    result["release"] = "unverified"
    result["response"] = None
    case = plan.get("case", "cold")
    record.event("request_started", case=case, monotonic=time.monotonic())
    hint = "Ctrl+C pauses after this request." if plan.get("phase5") else "Ctrl+C cancels the client."
    print(f"Sending {case} request. {hint}", file=sys.stderr, flush=True)
    # Only Phase 4 Mega 3 and the Phase 5 Part 1 audit may extend the default cap.
    cap = 900 if plan.get("mega3_part") in (3, 4, 5, 6) else REQUEST_SECONDS
    if plan.get("mega3_part") == "3bis":
        cap = 360
    if plan.get("phase5") == 1 and plan["scenario"] == "audit":
        cap = 480
    deadline = time.monotonic() + min(cap, plan["timeout_seconds"])
    try:
        worker_sample(server, record, result, "chat")
        client.thread.start()
        while client.thread.is_alive():
            if server:
                server.check()
                worker_sample(server, record, result, "chat")
            if time.monotonic() >= deadline:
                raise TimeoutError("Request deadline exceeded")
            packet = watcher.next(record)
            if packet:
                observe(result, packet)
    finally:
        if client.thread.is_alive():
            client.cancel()
        if not client.thread.is_alive():
            result["response"] = client.stats
            if "cases" in plan:
                result["responses"].append({"case": case, **client.stats, "error": client.error})
            record.event("request_ended", case=case, monotonic=time.monotonic(), response=client.stats, error=client.error)
            worker_sample(server, record, result, "chat", force=True)
    if client.error:
        raise RuntimeError(client.error)
    if time.monotonic() >= deadline:
        raise TimeoutError("Request deadline exceeded")


RESIDENT_SWAP_LIMIT = 16 * 1024**2


def stable_swap(sample, reference):
    """Keep the cap absolute so repeated workers cannot accumulate an allowance."""
    return (0 <= sample["swap_used_bytes"] <= reference["swap_used_bytes"] < RESIDENT_SWAP_LIMIT
            and sample["swap_in_pages"] == reference["swap_in_pages"]
            and sample["swap_out_pages"] == reference["swap_out_pages"]
            and sample["psi_full_avg10_pct"] == 0)


def verify_residual(record, result, watcher, ended):
    """Extra idle observation only after an otherwise clean resident worker exit."""
    last = result["last"]
    start = time.monotonic()
    print("Release  Small residual swap. Checking 60 more seconds of idle memory.", flush=True)
    record.event("residual_review_started", swap_used_bytes=last["swap_used_bytes"])
    while time.monotonic() < start + evidence.RESOLUTION_SECONDS + 4:
        packet = watcher.next(record)
        if packet is None:
            continue
        sample = observe(result, packet)
        if (packet["model"] or packet["warnings"] or not headroom_recovered(result["baseline"], sample)
                or not stable_swap(sample, last)):
            raise RuntimeError("Idle memory or paging changed during residual swap review")
        last = sample
        elapsed = packet["monotonic"] - start
        if elapsed >= evidence.RESOLUTION_SECONDS:
            review = dict(stable_s=elapsed, swap_used_bytes=sample["swap_used_bytes"],
                          growth_bytes=sample["swap_used_bytes"] - result["baseline"]["swap_used_bytes"],
                          swap_in_pages=sample["swap_in_pages"], swap_out_pages=sample["swap_out_pages"])
            record.event("residual_review_verified", **review)
            result.update(residual_review=review, release="verified", recovery_s=time.monotonic() - ended)
            return
    raise TimeoutError("Incomplete residual swap review")


def verify_release(record, result, watcher, *, resident=False):
    print("Checking release and memory recovery.", file=sys.stderr, flush=True)
    ended = time.monotonic()
    clean_since = None
    empty_seen = False
    previous_idle = None
    while time.monotonic() < ended + RELEASE_SECONDS:
        packet = watcher.next(record)
        if packet is None:
            continue
        sample = observe(result, packet)
        if packet["monotonic"] < ended:
            continue
        if packet["model"]:
            resident = False
            if empty_seen:
                raise RuntimeError("Model reappeared during cleanup")
            continue
        empty_seen = True
        if not result["load_observed"]:
            raise RuntimeError("Never verified running model placement")
        if resident:
            if (packet["warnings"] or not headroom_recovered(result["baseline"], sample)
                    or not stable_swap(sample, previous_idle or sample)):
                resident = False
            previous_idle = sample
        if not recovered(result["baseline"], sample) or any(
                w.endswith(" warning") for w in packet["warnings"]):
            clean_since = None
            continue
        if clean_since is None:
            clean_since = packet["monotonic"]
        if packet["monotonic"] - clean_since >= 3:
            result["release"] = "verified"
            result["recovery_s"] = time.monotonic() - ended
            return
    if (resident and previous_idle and previous_idle["swap_used_bytes"] > result["baseline"]["swap_used_bytes"]):
        return verify_residual(record, result, watcher, ended)
    raise TimeoutError("Release or memory recovery unverified")


class SessionPause(Exception):
    """A deliberate pause at a request boundary, never a worker fault."""


def resident_wait(until, record, result, watcher, server):
    remaining = until - time.monotonic()
    if remaining > 1:
        print(f"Idle    Monitoring resident worker for {remaining:.0f} s.", flush=True)
    # Cooling samples have their own accumulator. Take a fresh worker reading
    # even when cooling already used up the scheduled idle interval.
    while True:
        server.check()
        packet = watcher.next(record)
        if packet:
            observe(result, packet)
            worker_sample(server, record, result, "resident")
            if time.monotonic() >= until:
                break
            if watcher.pause_requested():
                raise SessionPause
    if not server.idle() or server.placement() != result["model"]:
        raise RuntimeError("Resident worker changed during idle period")


def standalone_requests(plan, record, result, watcher, server, ready):
    cases = plan.get("cases", [{}])
    sustained = plan.get("phase5") == 3
    session = plan.get("phase5") in (2, 3)
    names = phase5p3_sustain.TURNS if sustained else phase5p2_resident.TURNS
    if session and (not plan.get("resident") or tuple(c["case"] for c in cases) != names):
        raise RuntimeError("Unexpected resident session")
    if len(cases) != plan["max_chat_requests"] or (not session and len(cases) not in (1, 3)):
        raise RuntimeError("Unexpected request count")
    if "cases" in plan:
        result["responses"] = []
    ended = ready
    for index, case in enumerate(cases):
        if session and watcher.pause_requested():
            raise SessionPause
        if index and plan.get("resident"):
            thermal_wait(record, result, watcher, server=server)
            if not server.idle() or server.placement() != result["model"]:
                raise RuntimeError("Resident worker changed between chats")
        elif index:
            # Do not let a quick completion bypass an intervening hardware check.
            ended = time.monotonic()
            while True:
                server.check()
                packet = watcher.next(record)
                if packet is None:
                    continue
                observe(result, packet)
                if packet["warnings"]:
                    raise RuntimeError("Resource warning between requests")
                if packet["monotonic"] >= ended:
                    break
        if sustained:
            until = max(ready + case["earliest_s"], ended + case["min_idle_s"])
            resident_wait(until, record, result, watcher, server)
            now = time.monotonic()
            sample = result["last"]
            if max(sample[k] for k in plan["idle_below_c"]) > 70:
                raise RuntimeError("Excessive heat after resident idle period")
            point = dict(case=case["case"], offset_s=now-ready, idle_s=now-ended,
                         free_vram_bytes=sample["free_vram_bytes"], available_ram_bytes=sample["available_ram_bytes"])
            result.setdefault("checkpoints", []).append(point)
            record.event("resident_checkpoint", **point)
        if session:
            if watcher.pause_requested():
                raise SessionPause
            print(f"Turn    {index+1}/{len(cases)}  |  {case['case']}  |  "
                  f"{case['prompt_tokens']:,} input tokens", flush=True)
        request({**plan, **case}, record, result, watcher, server)
        ended = time.monotonic()
        response = result["response"]
        if not index:
            result["load_to_answer_end_s"] = response["launch_to_request_s"] + response["elapsed_s"]
            if response["first_visible_s"] is not None:
                result["load_to_first_visible_s"] = response["launch_to_request_s"] + response["first_visible_s"]
        if not server.idle() or server.placement() != result["model"]:
            raise RuntimeError("Worker idleness or placement unverified")
        if plan.get("resident"):
            check_answer(response, plan["body"]["max_tokens"], plan["effort"])
            if response["cached_tokens"] is None or (not index and response["cached_tokens"] != 0):
                raise RuntimeError("Unverified resident cache counts")
            if session:
                metrics.counters(response, "", plan["draft_max"])
                if response["generation_tok_s"] is None or response["first_visible_s"] is None:
                    raise RuntimeError("Missing resident timing")
            continue
        # Preserve normal cleanup for a completed but incorrect answer. The
        # outer scorer will fail the run after release, with no further calls.
        try:
            check_answer(response, plan["body"]["max_tokens"] if "body" in plan else OUTPUT,
                         plan["effort"] if plan.get("thinking_case") else None)
        except RuntimeError:
            break


def standalone(plan, record, result, watcher):
    server = llama.Server(record, plan)
    result["release"] = "unverified"
    try:
        print("Loading the model in the private llama.cpp worker.", file=sys.stderr, flush=True)
        server.start()
        deadline = server.start_time + plan["load_timeout_seconds"]
        ready = None
        while time.monotonic() < deadline:
            server.check()
            worker_sample(server, record, result, "load")
            packet = watcher.next(record)
            if packet is None:
                continue
            observe(result, packet)
            if ready is None:
                if server.idle():
                    result["model"] = server.placement()
                    ready = time.monotonic()
                    result["load_s"] = ready - server.start_time
                    result["load_observed"] = True
                    record.event("ready", model=result["model"], load_s=result["load_s"])
                continue
            if packet["monotonic"] < ready:
                continue
            if any(w.endswith(" warning") for w in packet["warnings"]):
                raise RuntimeError("Resource warning before chat")
            if plan.get("backend_test") or plan.get("mtp_test"):
                occupied = result["baseline"]["free_vram_bytes"] - result["last"]["free_vram_bytes"]
                if occupied < 14 * desktop.GIB:
                    raise RuntimeError("Cannot confirm at least 14 GiB of dedicated VRAM residency")
            if time.monotonic() >= deadline:
                raise TimeoutError("llama.cpp loading deadline exceeded")
            break
        else:
            raise TimeoutError("llama.cpp loading deadline exceeded")
        if plan.get("experiment") == "workload":
            plan = prepare_workload(plan, record, result, watcher, server)
        try:
            standalone_requests(plan, record, result, watcher, server, ready)
            if plan.get("phase5") in (2, 3):
                resident_wait(ready + plan["minimum_resident_s"], record, result, watcher, server)
        except SessionPause:
            if not server.idle() or server.placement() != result["model"]:
                raise RuntimeError("Cannot verify worker at pause")
            result["operator_pause"] = True
            record.event("operator_pause", turns=len(result["responses"]))
        if plan.get("phase5") in (2, 3):
            result["resident_s"] = time.monotonic() - ready
    finally:
        server.stop()
    if server.process.returncode not in (0, -15):
        raise RuntimeError("Unexpected worker exit")
    resident = plan.get("phase5") in (2, 3) and server.process.returncode == 0
    verify_release(record, result, watcher, resident=resident)


def cool_enough(sample, limits):
    if any(sample.get(key) is None for key in limits):
        raise RuntimeError("Missing idle temperature reading")
    return all(sample[key] < limit for key, limit in limits.items())


def hot_sensors(sample, limits):
    return ", ".join(f"{key} {sample[key]:g}°C ≥ {limit:g}°C"
                     for key, limit in limits.items() if sample[key] >= limit)


COOL_CHECKS = (10, 30, 50, 70, 90, 110, 120)
SENSOR_NAMES = dict(cpu_c="CPU", gpu_edge_c="GPU edge", gpu_junction_c="GPU junction",
                    gpu_mem_c="GPU memory", igpu_c="integrated GPU")


def thermal_wait(record, result, watcher, *, server=None, started=None):
    """Check cooling on schedule while the independent sampler stays live."""
    limits = result["idle_limits_c"]
    entered = time.monotonic()
    start = entered if started is None else started
    phase = "resident" if server else "preload" if started is not None else "release"
    label = {"resident": "between chats", "preload": "before load", "release": "after release"}[phase]
    idle = dict(engine="llama.cpp", mtp_test=True, samples=0, min={}, max={}, diagnostics=[],
                started=start, phase=phase)
    result.setdefault("thermal_checks", []).append(idle)
    if phase == "release":
        if result["release"] != "verified":
            raise RuntimeError("Cannot rest before verified release")
        result["cooldown"] = idle
    record.event("thermal_wait", phase=phase, monotonic=start)
    residual = result.get("residual_review") if phase == "release" else None
    index = 0
    if started is not None:
        # A rebound during the next preflight does not create another two-minute rest.
        elapsed = time.monotonic() - start
        while index < len(COOL_CHECKS) - 1 and COOL_CHECKS[index] < elapsed:
            index += 1
    while time.monotonic() < start + COOL_CHECKS[-1] + 4:
        packet = watcher.next(record)
        if packet is None:
            continue
        if server:
            server.check()
        sample = observe(idle, packet)
        if residual:
            if (not stable_swap(sample, residual) or not headroom_recovered(result["baseline"], sample)
                    or packet["warnings"] or packet["model"]):
                raise RuntimeError("Lost verified idle state after residual swap review")
            residual = sample
        below = cool_enough(sample, limits)
        elapsed = packet["monotonic"] - start
        if elapsed < COOL_CHECKS[index]:
            continue
        while index + 1 < len(COOL_CHECKS) and elapsed >= COOL_CHECKS[index + 1]:
            index += 1
        final = index == len(COOL_CHECKS) - 1
        hottest = max(limits, key=sample.get)
        peak = sample[hottest]
        temperature = f"hottest {peak:g}°C"
        waited = packet["monotonic"] - entered
        memory_ok = server is not None or residual is not None or recovered(result["baseline"], sample)
        record.event("thermal_check", phase=phase, elapsed_s=elapsed, wait_s=waited,
                     sensor=hottest, peak_c=peak, memory_ok=memory_ok)
        if final and peak > 70:
            raise RuntimeError(f"Excessive heat after two minutes ({SENSOR_NAMES[hottest]} {peak:g}°C)")
        if final and not memory_ok:
            raise RuntimeError("Memory recovery lost during rest")
        if memory_ok and (below or final):
            idle.update(verified=True, elapsed_s=elapsed, wait_s=waited, hottest_sensor=hottest,
                        peak_at_release_c=peak)
            total = f" ({elapsed:.0f} s total rest)" if phase == "preload" else ""
            print(f"Ready   {waited:.0f} s {label}{total}  |  {temperature}", flush=True)
            return
        index += 1
        print(f"Rest    {label}  |  {temperature}  |  next check at {COOL_CHECKS[index]} s total", flush=True)
    raise TimeoutError("Missing final temperature check")


def matrix_idle(plan, record, result, watcher, first):
    """Wait only before dispatch, with the original watchdog and no worker."""
    limits = plan["idle_below_c"]
    handoff = plan.get("initial_rest", False)
    sample = result["baseline"]
    start = first["monotonic"]
    if plan.get("scenario"):
        result["idle_limits_c"] = limits
        if not cool_enough(sample, limits):
            previous = plan.get("rest_started", start)
            if start - previous < COOL_CHECKS[-1]:
                thermal_wait(record, result, watcher, started=previous)
            elif max(sample[k] for k in limits) > 70:
                raise RuntimeError("Excessive heat before loading. " + hot_sensors(sample, limits))
        return
    if not cool_enough(sample, limits) or handoff:
        if not handoff and "rest_deadline" not in plan:
            raise RuntimeError("Above idle temperature limits before loading. " + hot_sensors(sample, limits))
        # A new owner-authorized session has its own initial rest. Within a session,
        # a sensor rebound may use only the unspent part of the preceding rest.
        deadline = start + plan["max_rest_s"] if handoff else plan.get("rest_deadline", start)
        minimum = start + plan["rest_s"] if handoff else start
        detail = hot_sensors(sample, limits)
        if handoff:
            print(f"Idle    Checking recovery for {plan['rest_s']}–{plan['max_rest_s']} s. "
                  "All temperature readings must be below 60°C.", flush=True)
        else:
            print(f"Idle    {detail}. Waiting within the remaining rest time.", flush=True)
        record.event("idle_wait", limits=limits, deadline=deadline, handoff=handoff)
        streak = 0
        while time.monotonic() < deadline:
            packet = watcher.next(record)
            if packet is None:
                continue
            sample = observe(result, packet)
            ready = cool_enough(sample, limits) and recovered(result["baseline"], sample)
            streak = streak + 1 if ready else 0
            if minimum <= packet["monotonic"] <= deadline and streak >= 3:
                result["idle_wait_s"] = packet["monotonic"] - start
                record.event("idle_ready", elapsed_s=result["idle_wait_s"], last=sample)
                break
        else:
            detail = hot_sensors(sample, limits) or "three stable recovered readings required"
            raise TimeoutError("Idle check expired before loading. " + detail)
    result["idle_limits_c"] = limits


def cooldown(plan, record, result, watcher):
    """Keep the live watchdog after verified unload. Keep idle samples out of inference peaks."""
    if result["release"] != "verified":
        raise RuntimeError("Cannot begin rest before verified release")
    start = time.monotonic()
    limits = result["idle_limits_c"]
    idle = dict(engine="llama.cpp", mtp_test=True, samples=0, min={}, max={}, diagnostics=[], started=start)
    result["cooldown"] = idle
    record.event("cooldown_started", monotonic=start, limits=limits)
    print(f"Rest    {plan['rest_s']}–{plan['max_rest_s']} s after release  |  monitoring temperatures",
          file=sys.stderr, flush=True)
    cool_samples = 0
    while time.monotonic() - start < plan["max_rest_s"]:
        packet = watcher.next(record)
        if packet is None:
            continue
        sample = observe(idle, packet)
        elapsed = packet["monotonic"] - start
        if elapsed < 0:
            continue
        cool = cool_enough(sample, limits) and recovered(result["baseline"], sample)
        cool_samples = cool_samples + 1 if cool else 0
        if elapsed >= plan["rest_s"] and elapsed <= plan["max_rest_s"] and cool_samples >= 3:
            idle.update(verified=True, elapsed_s=elapsed)
            record.event("cooldown_complete", elapsed_s=elapsed, last=sample)
            return
    detail = hot_sensors(idle["last"], limits) if idle["samples"] else "no samples"
    raise TimeoutError("Temperature or memory did not return to the idle range within the rest period. "
                       + (detail or "three stable recovered readings required"))


def supervise(plan, record, result, watcher, report):
    packet = None
    while packet is None:
        packet = watcher.next(record)
    observe(result, packet)
    notes = [event for event in packet.get("events", []) if event.get("advisory")]
    if notes != report.get("journal_advisories", []):
        raise RuntimeError("Preflight and watchdog disagree on the boot journal")
    if packet["model"] or any(w.endswith(" warning") for w in packet["warnings"]):
        raise RuntimeError("Loaded model or resource warning before dispatch")
    if plan.get("matrix"):
        matrix_idle(plan, record, result, watcher, packet)
    if plan.get("engine") == "llama.cpp":
        llama.verify_files(report["llama.cpp"], plan)
        standalone(plan, record, result, watcher)
    else:
        request(plan, record, result, watcher)
        verify_release(record, result, watcher)


def check_answer(response, budget=OUTPUT, effort=None, *, score_budget=False):
    if effort is None and response["reasoning_seen"]:
        raise RuntimeError("Reasoning despite think=false")
    exhausted = (score_budget and response["done_reason"] == "length"
                 and response["generation_tokens"] == budget)
    if not exhausted and (response["done_reason"] != "stop" or not 0 < response["generation_tokens"] < budget):
        raise RuntimeError("Incomplete answer or invalid generation count")
    if response.get("occupancy_verified") is False:
        raise RuntimeError("Rendered and evaluated token counts differ or cache reuse detected")
    if effort is not None:
        if (effort not in EFFORTS or response.get("unverified_reasoning")
                or response["reasoning_seen"] != (effort != "off")
                or (effort == "off" and response.get("reported_reasoning_tokens"))
                or response.get("occupancy_verified") is not True
                or not response["answer"].strip() and not (exhausted and response["reasoning_seen"])):
            raise RuntimeError("Unverified reasoning mode or missing visible answer")
        # Score completed answers after release for quality experiments.
        return
    if not response["correct"]:
        if "records_correct" in response:
            raise RuntimeError("Incident handoff did not match the requested records")
        raise RuntimeError("Incorrect or empty visible answer")


def run(preflight, engine="ollama", weights="installed", *, repeat=False, context=CONTEXT,
        as_json=False, long_input=False):
    if long_input and context not in WORKLOAD_CONTEXTS:
        raise RuntimeError("Unsupported workload window")
    if context != CONTEXT and (context not in ALLOCATION_CONTEXTS or repeat or engine != "llama.cpp"
                               or weights != "installed"):
        raise RuntimeError("Unsupported allocation test")
    if repeat and (engine != "llama.cpp" or weights != "installed"):
        raise RuntimeError("Repeatability requires the installed standalone profile")
    plan = phase1_load.plan(engine, weights)
    with evidence.locked():
        prior = None
        if repeat or context in ALLOCATION_CONTEXTS:
            prior = evidence.passing_smoke(plan)
            plan = phase2_repeat.preview()
            plan["prior_smoke"] = prior
            if context in ALLOCATION_CONTEXTS:
                prior = evidence.passing_smoke(plan)
                plan = phase3p2_fill.plan_for(context, prior) if long_input else phase3p1_alloc.plan(context, prior)
        result = attempt(plan, preflight, prior, as_json=as_json)
        return int(result["status"] != "passed")


def attempt(plan, preflight, prior, *, as_json=False, pause_requested=lambda: False):
    """Run a single plan inside the caller's exclusive evidence lock and deadline."""
    context = plan.get("context", CONTEXT)
    engine = plan.get("engine", "ollama")
    weights = plan.get("weights", "installed")
    repeat = plan.get("experiment") == "repeatability"
    long_input = plan.get("experiment") == "workload"
    plan["offline"] = False
    record = evidence.Record(plan)
    result = {"run_id": record.path.name, "engine": engine, "status": "failed", "load_observed": False,
              "release": "not requested", "response": None, "samples": 0,
              "min": {}, "max": {}, "diagnostics": []}
    if "comparison_id" in plan:
        result.update(comparison_id=plan["comparison_id"], comparison_index=plan["comparison_index"],
                      source_workload=plan["source_workload"])
    if plan.get("placement_test"):
        result.update(placement_test=True, requested_gpu_layers=plan["gpu_layers"])
    if plan.get("backend_test"):
        result.update(backend_test=True, requested_device=plan["device"], requested_gpu_layers=plan["gpu_layers"])
    if plan.get("mtp_test"):
        result.update(mtp_test=True, draft_max=plan["draft_max"], requested_device=plan["device"],
                      requested_gpu_layers=plan["gpu_layers"])
        if "output_style" in plan:
            result.update(output_style=plan["output_style"], prior_mtp=plan["prior_mtp"])
    if plan.get("thinking_case"):
        result.update(thinking_case=plan["thinking_case"], effort=plan["effort"])
    watcher = None
    if engine == "llama.cpp":
        result["weights"] = weights
    if repeat:
        result.update(experiment="repeatability", prior_smoke=prior)
    if context in WORKER_CONTEXTS:
        result.update(experiment=plan["experiment"], prior_repeat=prior, requested_context=context)
        if long_input:
            result.update(prior_workload=plan["prior_workload"], target_prompt_tokens=plan["target_prompt_tokens"])
        if "prior_allocation" in plan:
            result["prior_allocation"] = plan["prior_allocation"]
    started = time.monotonic()
    try:
        reads = desktop.storage_reads("self") if long_input else None
        report = preflight()
        if long_input:
            after = desktop.storage_reads("self")
            result["preflight_s"] = time.monotonic() - started
            result["preflight_read_bytes"] = after - reads if reads is not None and after is not None else None
        evidence.save(record.path / "inventory.json", report)
        result["diagnostics"].extend(report.get("journal_faults", []))
        if report.get("journal_advisories"):
            result["journal_advisories"] = report["journal_advisories"]
            console.advisories(result["journal_advisories"], file=sys.stderr)
        if engine == "llama.cpp" and "llama.cpp" not in report:
            raise RuntimeError("Missing standalone preflight")
        validate(report)
        if plan.get("backend_test") and report["llama.cpp"].get("requested_device") != plan["device"]:
            raise RuntimeError("Wrong backend preflight")
        if context in WORKER_CONTEXTS and report["llama.cpp"].get("requested_context") != context:
            raise RuntimeError("Wrong allocation preflight")
        watcher = Watchdog(initial_caps(report["desktop"]))
        watcher.pause_requested = pause_requested
        supervise(plan, record, result, watcher, report)
        if result.get("operator_pause"):
            thermal_wait(record, result, watcher)
            result["status"] = "paused"
            console.result(result, record.path, reviewing=False)
            return result
        check_answer(result["response"], plan["body"]["max_tokens"] if long_input else OUTPUT,
                     plan["effort"] if plan.get("thinking_case") else None,
                     score_budget=bool(plan.get("scenario") and not plan.get("resident")))
        if plan.get("mtp_test"):
            log = (record.path / "server.log").read_text(errors="replace")
            if plan.get("phase5") in (2, 3):
                result["drafting"] = metrics.session_counters(result["responses"], log, plan["draft_max"])
            else:
                result["drafting"] = metrics.counters(result["response"], log, plan["draft_max"])
        if "comparison_id" in plan:
            answer = result["response"]
            if not plan.get("resident") and answer.get("cached_tokens") != 0:
                raise RuntimeError("Fixed-input comparison requires explicit zero prompt cache reuse")
            required = ["generation_tok_s"]
            if plan.get("phase5") != 3 or answer["evaluated_prompt_tokens"]:
                required.append("prompt_tok_s")
            if answer["done_reason"] != "length":
                required.append("first_visible_s")
            if any(answer.get(key) is None for key in required):
                raise RuntimeError("Incomplete fixed-input timing measurements")
        if repeat and len(result["responses"]) != 3:
            raise RuntimeError("Incomplete repeatability sequence")
        if plan.get("matrix") and plan["rest_s"]:
            record.event("scored_before_rest", release=result["release"], score=result["response"]["fields_correct"])
            scores = ", ".join(console.field_score(r, file=sys.stderr)
                               for r in result.get("responses") or [result["response"]])
            print(f"Scored  {scores} fields  |  release verified", file=sys.stderr, flush=True)
            if plan.get("scenario"):
                thermal_wait(record, result, watcher)
            else:
                cooldown(plan, record, result, watcher)
        result["status"] = "scored" if plan.get("thinking_case") else "passed"
    except KeyboardInterrupt:
        result.update(status="interrupted", reason="Operator interruption")
    except Exception as exc:
        result["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        if watcher:
            watcher.close()
        if result["release"] != "not requested":
            result["resource_changes"] = resource_changes(result)
        if result["release"] == "unverified":
            # A fast server failure can fall between two watchdog samples.
            try:
                journal = monitor.Journal()
                journal.start = started
                tail = []
                journal.poll(tail)
                result["failure_journal"] = tail
            except Exception as error:
                result["journal_error"] = str(error)
        evidence.save(record.path / "result.json", result)
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        console.result(result, record.path, reviewing=False)
    return result
