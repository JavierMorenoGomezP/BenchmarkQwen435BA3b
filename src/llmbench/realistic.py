"""Owner-run Mega 2 rehearsal and realistic workloads. No automatic launch or resume."""

from collections import Counter
import hashlib
import http.client
import json
from pathlib import Path
import signal
from statistics import median
import subprocess
import sys
import time
from uuid import uuid4

from . import compare, desktop, evidence, llama, mega, monitor, placement, profile, quality, scenarios, smoke

FILLS = (20, 40, 60, 75, 85)
# One factor at a time. Leave the 96K and 128K windows to the limits experiment.
VARIANTS = {"base": (37, "q8_0", 2), "fp16": (37, "f16", 2), "no-mtp": (37, "q8_0", 0),
            "35-layers": (35, "q8_0", 2), "resident": (37, "q8_0", 0)}
SHORT = (
    (16, 20, "ledger", "off", "base"), (16, 85, "trace", "high", "base"),
    (32, 40, "ledger", "low", "base"), (32, 40, "ledger", "low", "no-mtp"),
    (32, 40, "ledger", "low", "35-layers"), (32, 40, "ledger", "low", "fp16"),
    (32, 60, "export", "off", "base"), (48, 75, "ledger", "high", "base"),
    (64, 85, "trace", "xhigh", "base"), (16, 40, "ledger", "off", "resident"),
    (24, 40, "export", "low", "base"),
)
FILES = ("manifest.json", "inventory.json", "workload.json", "server.log", "events.jsonl", "result.json")
CLEANUP_RESERVE = 30
FULL_SECONDS = 24 * 3600
RESUME_SECONDS = 16 * 3600
CARRIED = 234
QUEUED = 81
REVIEW = Path("configs/mega2-review.json")


def allowance(context, fill, task):
    target = round(context * fill / 100)
    space = context - target - context // 100 - 512
    return min(8192 if task == "export" else 4096, space // 128 * 128)


def schedule(short=False):
    if short:
        return list(SHORT)
    rows = []
    group = 0
    for fill in FILLS:
        for context in profile.REALISTIC_WINDOWS:
            size = context // 1024
            tasks = ["ledger", "trace"]
            if round(context * fill / 100) >= 8192 and allowance(context, fill, "export") >= 6144:
                tasks.append("export")
            for task in tasks:
                shift = group % 4
                efforts = profile.EFFORTS[shift:] + profile.EFFORTS[:shift]
                rows.extend((size, fill, task, effort, "base") for effort in efforts)
                group += 1
            if fill == 40 and size in (16, 32):
                rows.extend((size, fill, "ledger", "low", variant)
                            for variant in ("no-mtp", "35-layers", "fp16"))
                rows.append((size, fill, "ledger", "off", "resident"))
    return rows


def plan_for(spec, short):
    size, fill, task, effort, variant = spec
    context = size * 1024
    target = round(context * fill / 100)
    tolerance = context // 200
    if not short:
        # A first prompt at e.g. 48K/20% must also fit 16K/60% unchanged.
        # Leave room for the eight-token effort header difference on reuse.
        smallest = min(window for window in profile.REALISTIC_WINDOWS
                       if any(round(window * pct / 100) == target for pct in FILLS))
        tolerance = min(tolerance, smallest // 100 - 8)
    budget = allowance(context, fill, task)
    layers, kv, depth = VARIANTS[variant]
    plan = quality.worker(context, effort, budget, kv=kv, layers=layers, depth=depth)
    del plan["body"]["messages"]
    # Hold the user text fixed across efforts and equal absolute input sizes.
    seed = (900000 if short else 100000) + target
    plan.update(matrix=True, scenario=task, fixture=f"{task}-v1", thinking_case=task,
                variant=variant, kv_type=kv, fill_pct=fill, target_prompt_tokens=target,
                tolerance_tokens=tolerance, seed=seed, target_records=scenarios.TARGETS[task],
                max_sizing_rounds=4, idle_below_c=mega.IDLE_BELOW_C, rest_s=10, max_rest_s=120,
                cooldown_checks_s=list(smoke.COOL_CHECKS), final_limit_c=70, prior_matrix=profile.MEGA_COMPLETE)
    if variant == "resident":
        plan.update(resident=True, max_chat_requests=3,
                    cases=[dict(case="cold"), dict(case="warm_1", warm=True), dict(case="warm_2", warm=True)])
    return plan


def preview(short=False, retry=False):
    rows = schedule(short)
    resident = sum(r[-1] == "resident" for r in rows)
    # Retries run after first-pass coverage. No second retries or repeated resident groups.
    extra = (min(1 if short else len(rows), len(rows) - resident) if retry else 0)
    return dict(offline=True, mode="short" if short else "full", windows=profile.REALISTIC_WINDOWS,
                fills_pct=FILLS, efforts=profile.EFFORTS, tasks=dict(Counter(r[2] for r in rows)),
                variants=dict(Counter(r[4] for r in rows)), cases=len(rows),
                first_pass_chats=len(rows) + 2 * resident, max_retries=extra,
                max_chats=len(rows) + 2 * resident + extra, max_seconds=1200 if short else FULL_SECONDS,
                cleanup_reserve_s=CLEANUP_RESERVE, max_case_seconds=mega.CASE_SECONDS,
                cooldown_checks_s=smoke.COOL_CHECKS, below_c=60, final_max_c=70,
                engine="llama.cpp", gpu="ROCm0", layers=37, kv="q8_0", draft=2,
                base_output_cap=4096, export_output_cap=8192, margin=512,
                selection=rows if short else "All paired tasks, eligible exports and two diagnostic panels")


def resume_preview():
    remaining = schedule()[CARRIED:]
    # All resident panels are complete. Each remaining case has just one chat.
    return dict(offline=True, mode="full", source_batch=profile.MEGA2_STOP,
                first_case=CARRIED + 1, carried_cases=CARRIED, cases=len(remaining),
                first_pass_chats=len(remaining), prior_rechecks=QUEUED,
                max_retries=QUEUED + len(remaining), max_chats=QUEUED + 2 * len(remaining),
                max_seconds=RESUME_SECONDS, idle_review_s=evidence.RESOLUTION_SECONDS,
                max_case_seconds=mega.CASE_SECONDS, cleanup_reserve_s=CLEANUP_RESERVE,
                selection=remaining)


def worker_hash(path):
    digest = hashlib.sha256()
    for name in FILES:
        digest.update(hashlib.sha256((path / name).read_bytes()).digest())
    return digest.hexdigest()


def read(path):
    return json.loads(path.read_text())


def current_sources():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob("*.py")}


def source_digest(code):
    return hashlib.sha256(json.dumps(code, sort_keys=True).encode()).hexdigest()


def short_history(history, *, full_source=None):
    """Require identical software or the exact reviewed rehearsal and source transition."""
    if not history:
        raise RuntimeError("Run the short rehearsal first")
    name = read(history[-1] / "result.json").get("comparison_id", "")
    if not name.startswith("mega2-short-") or Path(name).name != name:
        raise RuntimeError("Run and review a complete Mega 2 rehearsal before the full run")
    raw = (evidence.ROOT / "smoke" / (name + ".json")).read_bytes()
    batch = json.loads(raw)
    rows = batch["runs"]
    specs = schedule(True)
    if (batch["id"] != name or batch["status"] != "completed" or not len(specs) <= len(rows) <= len(specs)+1
            or batch["prior_matrix"] != profile.MEGA_COMPLETE or batch["completed_cases"] != len(specs)
            or any(r["retry"] or r["number"] != i for i, r in enumerate(rows[:len(specs)], 1))
            or [tuple(r["spec"]) for r in rows[:len(specs)]] != specs):
        raise RuntimeError("Incomplete or changed rehearsal. Review the saved results")
    code = current_sources() if full_source is None else full_source
    original = read(history[-1] / "manifest.json")["source_sha256"]
    if original != code and read(REVIEW) != dict(
            batch_sha256=hashlib.sha256(raw).hexdigest(),
            short_source_sha256=source_digest(original), full_source_sha256=source_digest(code)):
        raise RuntimeError("Rehearsal or software differs from the reviewed versions")
    for path, row in zip(history[-len(rows):], rows, strict=True):
        result = read(path / "result.json")
        manifest = read(path / "manifest.json")
        if (row["run_id"] != path.name or worker_hash(path) != row["artifacts_sha256"]
                or result["comparison_id"] != name or result["status"] != "scored"
                or result["release"] != "verified" or not result["cooldown"]["verified"]
                or manifest["source_sha256"] != original or manifest["plan"]["case_number"] != row["number"]
                or manifest["plan"]["retry"] != row["retry"]):
            raise RuntimeError("Rehearsal evidence or software changed")
    return history[:-len(rows)], name


def prerequisites(short, history=None, *, full_source=None):
    if history is None:
        history = evidence.runs()
    rehearsal = None
    if not short:
        history, rehearsal = short_history(history, full_source=full_source)
    previous = history[-26:]
    (prior, refs, mtp), source, _, settings = mega.continuation(mega.plans(), history[:-26])
    matrix = evidence.reviewed_batch(previous, profile.MEGA_COMPLETE, profile.MEGA_COMPLETE_SHA256,
                                     "completed", 26, carried=source["runs"][:22])
    if (matrix["source_batch"] != source["id"] or matrix["screening"] != mega.summarize(matrix["runs"])
            or any(r["status"] != "scored" or r["release"] != "verified" for r in matrix["runs"])):
        raise RuntimeError("Unverified Mega 1 completion")
    return prior, refs, mtp, settings, rehearsal


def continuation():
    """Under the review lock, accept only the manually reviewed swap timeout."""
    history = evidence.runs()
    evidence.check_resolved(history[:-1])
    count = CARRIED + 1
    source = evidence.reviewed_batch(history[-count:], profile.MEGA2_STOP,
                                     profile.MEGA2_STOP_SHA256, "stopped", count)
    previous = prerequisites(False, history[:-count])
    rows = source["runs"][:-1]
    queue = [r["number"] for r in rows if not r["correct"] and not r["exhausted"]
             and r["spec"][-1] != "resident"]
    failed = read(history[-1] / "result.json")
    if (source["rehearsal"] != previous[-1] or source["prior_matrix"] != profile.MEGA_COMPLETE
            or source["completed_cases"] != CARRIED or source["elapsed_s"] + RESUME_SECONDS > FULL_SECONDS
            or list(map(tuple, source["order"])) != schedule()
            or any(r["number"] != i or r["retry"] or r["spec"] != source["order"][i-1]
                   or r["status"] != "scored" or r["release"] != "verified" for i, r in enumerate(rows, 1))
            or queue != source["retry_queue"] or len(queue) != QUEUED
            or failed["status"] != "failed" or failed["release"] != "unverified"
            or failed["comparison_index"] != count or failed["comparison_id"] != source["id"]
            or failed["reason"] != "TimeoutError: Release or memory recovery unverified"
            or not smoke.headroom_recovered(failed["baseline"], failed["last"])
            or failed["last"]["swap_used_bytes"] - failed["baseline"]["swap_used_bytes"] != 460 * 1024):
        raise RuntimeError("Unexpected Mega 2 history or stop. No continuation authorized")
    return previous, source, history[-1]


def check_shutdown(path, boot):
    """Verify the end of the reviewed boot, including the gap after telemetry stopped."""
    old = read(path / "manifest.json")["boot"]
    if old == boot:
        raise RuntimeError("Expected a new boot following the reviewed shutdown")
    events = [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]
    workers = [e for e in events if e["event"] in ("worker_started", "worker_exited")]
    if (len(workers) != 2 or workers[0]["event"] != "worker_started" or workers[1]["event"] != "worker_exited"
            or workers[0]["pid"] != workers[1]["pid"] or workers[1]["returncode"] != 0):
        raise RuntimeError("Missing clean exit for the reviewed worker")
    tail = subprocess.run(["journalctl", "--no-pager", "-q", "-b", old, "--since",
                           f"@{int(events[-1]['epoch_s'])}", "-o", "json",
                           "--output-fields=MESSAGE,_SYSTEMD_UNIT,_TRANSPORT,_COMM,PRIORITY"],
                          capture_output=True, text=True, timeout=10)
    poweroff = False
    for line in tail.stdout.splitlines():
        event = json.loads(line)
        message = str(event.get("MESSAGE", ""))
        if (event["_BOOT_ID"] != old or monitor.FAULT.search(message)
                or int(event.get("PRIORITY", 7)) <= 2):
            raise RuntimeError("Fault or boot mismatch in shutdown journal")
        if event.get("_COMM") == "systemd" and message.startswith("Reached target poweroff.target "):
            poweroff = True
    if tail.returncode or tail.stderr.strip() or not poweroff:
        raise RuntimeError("Could not verify the previous clean poweroff")


def restart_review(path, boot):
    check_shutdown(path, boot)
    blockers, advisories = [], []
    monitor.screen_journal(blockers, advisories)
    if blockers:
        raise RuntimeError(" / ".join(blockers))
    print("Checking 60 seconds of idle resources on the new boot. No model loaded.", flush=True)
    baseline = read(path / "result.json")["baseline"]
    observation = evidence.observe_idle(boot, baseline, advisories)
    if isinstance(observation, str):
        raise RuntimeError(observation)
    if observation["residual_swap_used_bytes"] > baseline["swap_used_bytes"]:
        raise RuntimeError("Swap remains above the original baseline")
    return dict(observation, boot=boot, previous_poweroff_verified=True, previous_worker=path.name)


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
               free_vram_bytes=result["min"]["free_vram_bytes"], peaks={k: result["max"][k] for k in (*mega.IDLE_BELOW_C, "gpu_w")},
               kv_mib=model["kv_buffers_mib"], correct=all(x["correct"] for x in answers),
               exhausted=any(x["done_reason"] == "length" for x in answers), chats=[])
    row.update(placement.observations(path, result))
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
        row["first_chat_power"] = compare.power_stats(path, a)
        if "prompt" in row["first_chat_power"]:
            row["first_chat_power"]["before_first_text"] = row["first_chat_power"].pop("prompt")
    return row


def summary(rows):
    primary = [r for r in rows if r["status"] == "scored" and not r["retry"] and r["spec"][-1] == "base"]
    def stats(group):
        return dict(n=len(group), exact=sum(r["correct"] for r in group),
                    exhausted=sum(r["exhausted"] for r in group),
                    median_request_s=median(r["chats"][0]["elapsed_s"] for r in group))
    return {key: {str(value): stats([r for r in primary if r["spec"][index] == value])
                  for value in sorted({r["spec"][index] for r in primary})}
            for index, key in enumerate(("window_k", "fill_pct", "task", "effort"))}


def run(preflight, *, short, retry, resume=False):
    if resume and (short or not retry):
        raise ValueError("Continuation requires the full plan with deferred rechecks")
    start = time.monotonic()
    design = dict(resume_preview() if resume else preview(short, retry), offline=False)
    deadline = start + design["max_seconds"] - CLEANUP_RESERVE
    specs = schedule(short)
    with evidence.locked(review=resume):
        if resume:
            (prior, refs, mtp_id, settings, rehearsal), source, failed_path = continuation()
        else:
            prior, refs, mtp_id, settings, rehearsal = prerequisites(short)
        boot = monitor.boot_id()
        name = "mega2-" + design["mode"] + "-" + uuid4().hex
        path = evidence.output_dir("smoke") / (name + ".json")
        batch = dict(id=name, status="incomplete", prior_matrix=profile.MEGA_COMPLETE, rehearsal=rehearsal,
                     design=design, order=specs, runs=[], completed_cases=0, retry_queue=[])
        anchors = {}
        if resume:
            batch.update(source_batch=source["id"], source_elapsed_s=source["elapsed_s"],
                         failed_attempt=failed_path.name, carried_cases=CARRIED, completed_cases=CARRIED,
                         runs=source["runs"][:CARRIED], retry_queue=source["retry_queue"].copy())
            for row in batch["runs"]:
                size, fill, task, _, _ = row["spec"]
                anchors.setdefault((task, round(size * 1024 * fill / 100)), row)
            print(f"Verified {CARRIED} cases. Starting at 235 with {QUEUED} deferred rechecks.", flush=True)
        evidence.save(path, batch)
        print(f"Mega 2 {design['mode']}  |  {design['cases']} cases  |  {design['max_chats']} chats maximum  |  "
              f"{design['max_seconds']//60} min limit  |  {path}", flush=True)
        verified = None
        last_rest = None
        try:
            delay = monitor.IGPU_INIT_WINDOW_S + monitor.IGPU_MIN_AGE_S - time.monotonic()
            if delay > 0:
                print(f"Waiting {delay:.0f} s before the first boot journal screen.", flush=True)
                time.sleep(delay)
            if resume:
                batch["restart_review"] = restart_review(failed_path, boot)
                evidence.save(path, batch)
            # Keep original job numbers, including across this separate invocation.
            offset = batch["completed_cases"]
            jobs = list(enumerate(specs[offset:], offset + 1))
            jobs.extend((n, specs[n-1]) for n in batch["retry_queue"])
            for sequence, (number, spec) in enumerate(jobs, offset + 1):
                repeated = sequence > len(specs)
                remaining = deadline - time.monotonic()
                if remaining < (120 if repeated else 45):
                    if repeated:
                        batch["retries_skipped_for_time"] = offset + len(jobs) - sequence + 1
                        break
                    raise TimeoutError("Insufficient time left for another case")
                if monitor.boot_id() != boot:
                    raise RuntimeError("Boot changed")
                signal.setitimer(signal.ITIMER_REAL, min(mega.CASE_SECONDS, remaining))
                plan = plan_for(spec, short)
                plan.update(offline=False, comparison_id=name, comparison_index=sequence, case_number=number,
                            source_workload=plan["fixture"], prior_mtp=mtp_id, prior_workload=refs.get(str(plan["context"])),
                            retry=repeated)
                if last_rest is not None:
                    plan["rest_started"] = last_rest
                key = (plan["scenario"], plan["target_prompt_tokens"])
                mega.match_input(plan, {key[1]: anchors[key]} if key in anchors else {})
                if resume and sequence == CARRIED + 1:
                    old = read(failed_path / "manifest.json")["plan"]
                    session = {"comparison_id", "rest_started"}
                    if ({k: v for k, v in plan.items() if k not in session}
                            != {k: v for k, v in old.items() if k not in session}):
                        raise RuntimeError("Case 235 differs from the original plan")
                print(f"\n[{number}/{len(specs)}] {'retry ' if repeated else ''}{spec[0]}K {spec[1]}%  "
                      f"{spec[2]}  {spec[3]}  {spec[4]}  |  {(time.monotonic()-start)/60:.1f} min", flush=True)

                def inspect():
                    nonlocal verified
                    report = preflight("llama.cpp", "installed", context=plan["context"], verified=verified)
                    report["llama.cpp"]["requested_gpu_layers"] = plan["gpu_layers"]
                    if not report["inventory_blockers"]:
                        if mega.environment(report) != settings:
                            report["inventory_blockers"].append("Runtime or environment differs from Mega 1")
                        elif verified is None:
                            verified = report["llama.cpp"]
                    return report

                result = smoke.attempt(plan, inspect, prior)
                row = dict(number=number, spec=spec, retry=repeated, run_id=result["run_id"],
                           status=result["status"], release=result["release"])
                batch["runs"].append(row)
                if result["status"] != "scored" or result["release"] != "verified":
                    raise RuntimeError(result.get("reason", "Unverified cleanup"))
                directory = path.parent / row["run_id"]
                row.update(measure(directory, plan, result))
                row["artifacts_sha256"] = worker_hash(directory)
                last_rest = result["cooldown"]["started"]
                anchors.setdefault(key, row)
                if not repeated:
                    batch["completed_cases"] += 1
                    if (not row["correct"] and not row["exhausted"] and not plan.get("resident")
                            and len(batch["retry_queue"]) < design["max_retries"]):
                        batch["retry_queue"].append(number)
                        jobs.append((number, spec))
                batch["elapsed_s"] = time.monotonic() - start
                evidence.save(path, batch)
                llama.verify_files(verified, plan)
            batch.update(status="completed", screening=summary(batch["runs"]), elapsed_s=time.monotonic()-start,
                         chat_count=sum(len(r["chats"]) for r in batch["runs"]))
            if resume:
                batch["new_chat_count"] = sum(len(r["chats"]) for r in batch["runs"][CARRIED:])
                batch["combined_elapsed_s"] = batch["source_elapsed_s"] + batch["elapsed_s"]
            evidence.save(path, batch)
        except (KeyboardInterrupt, RuntimeError, OSError, ValueError, KeyError,
                subprocess.SubprocessError, http.client.HTTPException) as error:
            batch.update(status="stopped", elapsed_s=time.monotonic()-start, reason=str(error) or "Operator interrupt")
            evidence.save(path, batch)
            print(f"Stopped. No automatic resume. {batch['reason']}\nEvidence  {path}", file=sys.stderr)
            return 130 if isinstance(error, KeyboardInterrupt) else 1
        for effort, group in batch["screening"]["effort"].items():
            print(f"{effort:<6} {group['exact']}/{group['n']} exact  |  {group['exhausted']} at budget  |  "
                  f"median {group['median_request_s']:.2f} s")
        print(f"Completed {batch['completed_cases']} cases, {batch['chat_count']} chats total. Session took "
              f"{batch['elapsed_s']/60:.1f} min. Evidence  {path}")
        if batch.get("retries_skipped_for_time"):
            print(f"Time limit skipped {batch['retries_skipped_for_time']} optional recheck(s).")
        return 0
