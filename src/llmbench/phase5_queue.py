"""Phase 5 · Verify predecessors, dispatch selected parts and persist checkpoints."""

from dataclasses import asdict, dataclass
import hashlib
import http.client
import os
import signal
import subprocess
import sys
import time
from uuid import uuid4

from . import (conditions, console, desktop, evidence, llama, metrics, monitor, phase4m3_limits,
               phase5_tasks, phase5p1_accuracy, phase5p1bis_recheck, phase5p2_resident, phase5p2_retry,
               phase5p3_sustain, profile, runner)
from .phase5_tasks import BUDGET
from .phase5p1bis_recheck import BIS

K = 1024
WINDOW = 64*K
LIMIT = 6*3600
LIMITS = {1: LIMIT, BIS: 3*3600, 2: 3*3600, 3: 3600}
ESTIMATES = {1: 4, BIS: 1.5, 2: 2, 3: 1}
REVIEWED_PART1 = "2fce280cb50b8c9bcf46f8e8a7725773e5791a054d406287eb9b3d83a6761f36"
REVIEWED_BIS = "b20c879e5895babab5842ab06f873d179dc31dffebba0e54a4054e51e3082121"


def trials(part, winner=None):
    if part == 1:
        return phase5p1_accuracy.trials()
    if part == BIS:
        return phase5p1bis_recheck.trials()
    if part in (2, 3) and winner in BUDGET:
        return (phase5p2_resident if part == 2 else phase5p3_sustain).trials(winner)
    raise ValueError("Phase 5 resident tests require a verified policy and predecessor")


def preview(parts):
    if parts not in ([1], [1, 2], [BIS], [BIS, 2], [BIS, 2, 3], [2], [2, 3], [3]):
        raise ValueError("Select consecutive Phase 5 parts in order, e.g. phase5p2_resident phase5p3_sustain")
    plans = []
    for part in parts:
        workers = len(list(trials(part, "xhigh")))
        chats = workers
        if part == 1:
            details = dict(blocks=5, tasks=phase5_tasks.TASKS, input_k=[8, 24, 48],
                           paired_output_k=BUDGET, export_input_k=[8, 24, 40], export_output_k=16,
                           qualification="10/12 per block including every regression and API task. "
                                         "Prefer lower median time on common correct cases. "
                                         "Score the 15 shuffled exports separately.")
        elif part == BIS:
            details = dict(blocks=5, tasks=phase5_tasks.TASKS, input_k=[8, 24, 48],
                           effort="xhigh", output_k=8, fixture_version=2,
                           qualification="Stop at first block below 10/12 or any regression or API miss in a block.")
        elif part == 2:
            chats *= len(phase5p2_resident.TURNS)
            details = dict(cold_rounds=1, sessions=phase5p2_resident.SESSIONS, turns=phase5p2_resident.TURNS,
                           pilot_minimum_s=600, profile="Resident diagnostics only after reviewed 1Bis stop",
                           desktop="Owner's normal applications open. No competing inference.")
        else:
            chats = len(phase5p3_sustain.TURNS)
            details = dict(cycles=3, turns_per_cycle=phase5p3_sustain.CYCLE, input_k=[8, 48, 48, 48, 24, 24],
                           cycle_offsets_s=phase5p3_sustain.OFFSETS, minimum_resident_s=2700, minimum_idle_s=240,
                           profile="Only the verified Part 2 profile")
        plans.append(dict(part=part, workers=workers, chats=chats,
                          estimated_hours=ESTIMATES[part], max_seconds=LIMITS[part], **details))
    return dict(offline=True, parts=plans, max_chats=sum(p["chats"] for p in plans),
                estimated_hours=sum(ESTIMATES[p] for p in parts), max_seconds=sum(LIMITS[p] for p in parts), retries=0,
                model="installed Q4_K_M", device="ROCm0", layers=37, kv="q8_0", mtp=2,
                context=WINDOW, temperature=0, cooldown_s=runner.COOL_CHECKS, below_c=60,
                final_max_c=70, minimum_free_vram_gib_exclusive=3)


def plan_for(trial, anchors, index):
    plan = profile.worker(WINDOW, trial.effort, trial.output_k*K)
    del plan["body"]["messages"]
    target = trial.input_k*K
    audit = trial.task == "audit"
    fixture = "audit-shuffled-v1" if audit else f"app-{trial.task}-v1"
    plan.update(phase5=trial.part, trial=asdict(trial), matrix=True, scenario=trial.task,
                fixture=fixture, source_workload=fixture, thinking_case=trial.task,
                kv_type="q8_0", fill_pct=100*target/WINDOW, seed=trial.seed,
                target_prompt_tokens=target, tolerance_tokens=min(WINDOW//200, target//100),
                target_records=96 if audit else 4, max_sizing_rounds=4, initial_records=target//38,
                timeout_seconds=480 if audit else 300, idle_below_c=conditions.IDLE_BELOW_C,
                rest_s=10, max_rest_s=120, cooldown_checks_s=list(runner.COOL_CHECKS),
                final_limit_c=70, retry=False, case_number=index)
    if audit:
        plan["audit_range"] = [1, 96]
    if trial.part != 1:
        fixture = f"app-{trial.task}-v2" if trial.part != 3 else "app-sustained-v2"
        plan.update(revised=True, fixture=fixture, source_workload=fixture)
    if trial.part == 2:
        plan.update(resident=True, max_chat_requests=len(phase5p2_resident.TURNS),
                    minimum_resident_s=600 if index == 1 else 0)
    if trial.part == 3:
        plan.update(resident=True, max_chat_requests=len(phase5p3_sustain.TURNS),
                    minimum_resident_s=2700)
    if trial.anchor in anchors:
        conditions.match_input(plan, {target: anchors[trial.anchor]})
    return plan


def measure(path, plan, result):
    if (result["status"] != "scored" or result["release"] != "verified"
            or result["run_id"] != path.name or result["comparison_id"] != plan["comparison_id"]
            or result["comparison_index"] != plan["case_number"]):
        raise RuntimeError(result.get("reason", "Unverified Phase 5 worker"))
    row = metrics.measure(path, plan, result)
    row.update(run_id=path.name, trial=plan["trial"], number=plan["case_number"],
               release=result["release"], artifacts_sha256=evidence.worker_hash(path))
    if "residual_review" in result:
        row["residual_review"] = result["residual_review"]
    if "runtime_build" in plan:
        row["runtime_build"] = plan["runtime_build"]
    saved = evidence.read(path / "workload.json")
    turns = saved.get("turns", [saved])
    answers = result.get("responses") or [result["response"]]
    if plan.get("resident"):
        names = phase5p3_sustain.TURNS if plan["phase5"] == 3 else phase5p2_resident.TURNS
        if (tuple(x["case"] for x in turns) != names
                or tuple(x["case"] for x in answers) != names
                or result["resident_s"] < plan["minimum_resident_s"]):
            raise RuntimeError("Incomplete resident sequence")
        row["resident_s"] = result["resident_s"]
        if plan["phase5"] == 3:
            for i, (turn, point, chat) in enumerate(zip(turns, result["checkpoints"], row["chats"], strict=True)):
                if (point["case"] != turn["case"] or point["offset_s"] < turn["earliest_s"]
                        or point["idle_s"] < turn["min_idle_s"]
                        or turn["messages_sha256"] != turns[i % len(phase5p3_sustain.CYCLE)]["messages_sha256"]):
                    raise RuntimeError("Unverified sustained schedule")
                chat.update(point)
        else:
            row["repeat_identical"] = answers[0]["answer"] == answers[1]["answer"]
            row["return_identical"] = answers[0]["answer"] == answers[-1]["answer"]
        row["stale_answers"] = [turns[i]["case"] for i in range(1, len(turns))
                                if turns[i]["expected"] != turns[i-1]["expected"]
                                and answers[i]["answer"] == answers[i-1]["answer"]
                                and answers[i-1]["correct"]]
    for turn, answer, chat in zip(turns, answers, row["chats"], strict=True):
        check = phase5_tasks.score(answer["answer"], turn["expected"])
        if (answer["prompt_tokens"] != turn["prompt_tokens"]
                or answer["evaluated_prompt_tokens"] + answer["cached_tokens"] != turn["prompt_tokens"]
                or (check["correct"] and answer["done_reason"] != "length") != chat["correct"]
                or check["fields_correct"] != chat["fields_correct"]):
            raise RuntimeError("Unverified turn accounting or score")
        chat.update(case=turn.get("case", plan["scenario"]), prompt_tokens=answer["prompt_tokens"])
    return row


def summarize(part, rows):
    chats = [c for row in rows for c in row["chats"]]
    summary = dict(chats=len(chats), exact=sum(c["correct"] for c in chats),
                   exhausted=sum(c["done_reason"] == "length" for c in chats),
                   min_free_vram_gib=min(r["free_vram_bytes"] for r in rows)/desktop.GIB)
    if part == 1:
        return phase5p1_accuracy.summarize(rows, summary)
    if part == BIS:
        return phase5p1bis_recheck.summarize(rows, summary)
    if part == 2:
        changed = [r for r in rows if "runtime_build" in r]
        if changed and len(changed) != len(rows):
            carried = rows[:phase5p2_retry.CARRIED]
            if rows[len(carried):] != changed:
                raise RuntimeError("Unexpected runtime transition in Part 2")
            return dict(summary, diagnostic_only=True, profile=rows[0]["trial"]["effort"],
                        perfect_sessions=sum(r["correct"] for r in rows),
                        by_runtime={"0.40.21": summarize(2, carried),
                                    profile.RESIDENT_OLLAMA: summarize(2, changed)})
        return phase5p2_resident.summarize(rows, chats, summary)
    if part == 3:
        return phase5p3_sustain.summarize(rows, chats, summary)
    raise ValueError("Unknown Phase 5 part")


def worker_plan(trial, anchors, index, name, controls, rest=None):
    _, refs, mtp_id, _, _ = controls
    plan = plan_for(trial, anchors, index)
    plan.update(offline=False, comparison_id=name, comparison_index=index, prior_mtp=mtp_id,
                prior_workload=refs.get(str(WINDOW)))
    if (trial.part == 3 or (trial.part == 2 and index > phase5p2_retry.CARRIED)) and (
            controls[3].get("ollama", {}).get("version") == profile.RESIDENT_OLLAMA):
        plan["runtime_build"] = profile.RESIDENT_BUILD
    if rest is not None:
        plan["rest_started"] = rest
    return plan


def require_next(part, previous):
    if part == 1 and previous is None:
        return None
    if not previous:
        raise RuntimeError("This selection requires completed Phase 5 Part 1")
    summary = previous["summary"]
    if part == BIS and previous["part"] == 1 and summary["winner"] is None:
        return None
    if part == 2:
        if previous.get("part") == BIS and previous.get("status") == "stopped":
            # Only prerequisites() can admit the exact reviewed stop. Never promote it.
            if previous.get("id") == "phase5-p1bis-81503b2d680140568fe57b2d644e6ae9":
                return "xhigh"
            raise RuntimeError("Unreviewed Part 1Bis stop")
        if summary.get("winner") not in BUDGET:
            raise RuntimeError("Neither policy qualified. Review the comparison before resident testing")
        if previous["part"] in (1, BIS):
            return summary["winner"]
    if part == 3 and previous["part"] == 2 and summary["profile"] in BUDGET:
        return summary["profile"]
    raise RuntimeError("Missing or repeated Phase 5 part. No repeats or automatic resume")


def paused_worker(path, plan, result):
    """Keep the partial session as evidence but never count it as a cold or warm result."""
    if (result["status"] != "paused" or not result.get("operator_pause")
            or result["release"] != "verified" or not result["cooldown"]["verified"]
            or result["comparison_id"] != plan["comparison_id"] or result["run_id"] != path.name
            or result["comparison_index"] != plan["case_number"] or not plan.get("resident")):
        raise RuntimeError("Unverified operator pause")
    return dict(number=plan["case_number"], run_id=path.name, paused=True, turns=len(result["responses"]),
                artifacts_sha256=evidence.worker_hash(path))


def prerequisites(parts):
    """Rebuild the chain from Mega 3 through each complete authorized part."""
    history = evidence.runs()
    archive = phase5p2_retry.archived_stop(history)
    batches = {}
    sources = evidence.current_sources()
    for path in (evidence.ROOT / "smoke").glob("phase5-*.json"):
        if archive and path.stem in (archive["id"], archive.get("reviewed_block")):
            continue
        batch = evidence.read(path)
        part = batch["part"]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        reviewed = part == BIS and digest == REVIEWED_BIS
        if (part not in LIMITS or part in batches
                or (batch["status"] not in ("completed", "paused") and not reviewed)
                or batch["id"] != path.stem or not path.stem.startswith(f"phase5-p{part}-")):
            raise RuntimeError("Changed or unfinished Phase 5 comparison")
        if batch["source_sha256"] != sources and not (reviewed or (part == 1 and digest == REVIEWED_PART1)):
            raise RuntimeError("Unreviewed Phase 5 software or evidence transition")
        batches[part] = batch
    if 2 in batches:
        phase5p2_retry.validate_link(batches[2], archive)
    elif archive:
        if 3 in batches:
            raise RuntimeError("Part 3 cannot follow an unfinished Part 2")
        batches[2] = archive
    before = len(history) - sum(len(b["runs"]) + len(b.get("partial", [])) for b in batches.values())
    if before < 0:
        raise RuntimeError("Incomplete Phase 5 history")
    if not batches:
        require_next(parts[0], None)
    controls, _, known, _ = phase4m3_limits.prior_parts(history[:before])
    if archive and archive.get("reviewed_block"):
        prior, refs, mtp, settings, rehearsal = controls
        controls = prior, refs, mtp, phase5p2_retry.updated_environment(settings), rehearsal
    if set(known) != set(phase4m3_limits.TITLES):
        raise RuntimeError("Complete and review all Mega 3 parts first")
    source = known[6]["id"]
    previous = None
    for part in LIMITS:
        if part not in batches:
            continue
        if previous and previous["status"] == "paused":
            raise RuntimeError("Unexpected activity after a pause")
        batch = batches[part]
        policy = require_next(part, previous)
        sequence = list(trials(part, policy))
        done = len(batch["runs"])
        paused = batch["status"] == "paused"
        expected = 48 if batch["status"] == "stopped" else len(sequence)
        if batch is archive:
            expected = phase5p2_retry.CARRIED
        if (batch["source_batch"] != (previous["id"] if previous else source)
                or batch["order"] != [asdict(c) for c in sequence]
                or (not paused and done != expected)
                or (paused and (done >= expected or batch.get("policy") != policy or not batch.get("pauses")
                                or batch["pauses"][-1] != dict(completed=done, elapsed_s=batch["elapsed_s"])))
                or [r["number"] for r in batch["runs"]] != list(range(1, done+1))):
            raise RuntimeError("Changed Phase 5 predecessor or schedule")
        anchors = {}
        attempts = sorted([*batch.get("partial", []), *batch["runs"]], key=lambda row: row["number"])
        paths = history[before:before+len(attempts)]
        i = 1
        for path, row in zip(paths, attempts, strict=True):
            if row["number"] != i or i > len(sequence):
                raise RuntimeError("Inconsistent Phase 5 pause history")
            trial = sequence[i-1]
            manifest = evidence.read(path / "manifest.json")
            origin = archive if part == 2 and archive and i <= phase5p2_retry.CARRIED else batch
            plan = worker_plan(trial, anchors, i, origin["id"], controls)
            saved = dict(manifest["plan"])
            saved.pop("rest_started", None)
            if "runtime_build" in plan and conditions.environment(evidence.read(path/"inventory.json")) != controls[3]:
                raise RuntimeError("Changed resident worker environment")
            verify = paused_worker if row.get("paused") else measure
            if (saved != plan or manifest["source_sha256"] != origin["source_sha256"]
                    or path.name != row["run_id"] or verify(path, plan, evidence.read(path/"result.json")) != row):
                raise RuntimeError("Changed Phase 5 worker or unrelated later activity")
            if not row.get("paused"):
                anchors.setdefault(trial.anchor, row)
                i += 1
        if i != done+1 or (not paused and batch is not archive
                           and summarize(part, batch["runs"]) != batch["summary"]):
            raise RuntimeError("Changed Phase 5 qualification")
        if paused and part == BIS and any(not phase5p1bis_recheck.block_score(batch["runs"][n:n+12])["passed"]
                                         for n in range(0, done-11, 12)):
            raise RuntimeError("Cannot resume a disqualified block")
        before += len(attempts)
        previous = batch
    return controls, source, previous


@dataclass
class Control:
    paused: bool = False
    started: bool = False
    retry: bool = False

    def request_pause(self, signum, frame):
        if not self.paused:
            self.paused = True
            os.write(2, b"\nPause requested. Wait for the current request, release and cooling.\n")


def pause_batch(batch, path, elapsed):
    batch.update(status="paused", elapsed_s=elapsed)
    batch.setdefault("pauses", []).append(dict(completed=len(batch["runs"]), elapsed_s=elapsed))
    evidence.save(path, batch)
    print(f"Paused  |  Part {batch['part']}  |  next worker {len(batch['runs'])+1}/{len(batch['order'])}"
          f"  |  add --resume to your command.\nEvidence  {path}", flush=True)
    return 130


def poweroff():
    """No detached timer, privilege escalation or forced shutdown."""
    print("Power off in 120 seconds. Press Ctrl+C now to cancel shutdown.", flush=True)
    try:
        time.sleep(120)
        subprocess.run(["/usr/bin/systemctl", "--no-ask-password", "poweroff"],
                       check=True, timeout=15, stdin=subprocess.DEVNULL)
    except KeyboardInterrupt:
        print("Power-off countdown cancelled.", flush=True)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Power-off request failed. Check local desktop permissions. {error}", file=sys.stderr)
        return False
    return True


def run(preflight, parts, *, resume=False, sleep=False, retry=False):
    design = preview(parts)
    if retry:
        design = phase5p2_retry.preview(design)
        if resume:
            raise ValueError("Select either --retry-3 or --resume")
    started = time.monotonic()
    with evidence.locked(review=True):
        controls, source, previous = prerequisites(parts)
        stopped = previous and previous.get("id") == phase5p2_retry.STOP_ID
        if retry and not stopped:
            raise RuntimeError("--retry-3 requires the original reviewed Part 2 stop as the latest batch")
        if not retry and stopped:
            raise RuntimeError("Part 2 stopped after worker 3. Use --retry-3 for the reviewed continuation")
        pending = previous and previous.get("status") == "paused"
        if resume:
            if not pending or previous["part"] not in parts:
                raise RuntimeError("No matching verified manual pause. Faults and quality stops cannot resume")
            if parts[0] != previous["part"] and parts != previous["selected_parts"]:
                raise RuntimeError("Select the paused part first or repeat the original selection")
            parts = parts[parts.index(previous["part"]):]
        elif pending:
            raise RuntimeError("Phase 5 is paused. Select the paused part and add --resume")
        remaining = preview(parts)["max_chats"] if pending else design["max_chats"]
        if pending or retry:
            completed = len(previous["runs"])
            if pending:
                remaining -= sum(len(row["chats"]) for row in previous["runs"])
            print(f"Resuming Part {parts[0]} at worker {completed+1}. Keeping {completed} completed workers.")
        print(f"Phase 5  |  {remaining} chats maximum  |  no automatic retries", flush=True)
        if sleep:
            print("Power-off requested after the queue, including failure or pause. Countdown is cancellable.", flush=True)
        control = Control(retry=retry)
        shutdown_ok = True
        original = signal.signal(signal.SIGINT, control.request_pause)
        try:
            code = dispatch(preflight, parts, controls, source, previous, started, control)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGINT, original)
            # Retain the exclusive benchmark lock throughout the countdown.
            if control.started and sleep:
                shutdown_ok = poweroff()
        return code or int(not shutdown_ok)


def check_environment(report, expected):
    if not report["inventory_blockers"]:
        actual = conditions.environment(report)
        if actual != expected:
            changed = sorted(k for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k))
            report["inventory_blockers"].append("Changed Phase 5 environment: " + ", ".join(changed))


def startup_check(preflight, expected):
    """Keep initial discovery failures outside the queue and its shutdown countdown."""
    report = preflight("llama.cpp", "installed", context=WINDOW)
    check_environment(report, expected)
    path = evidence.output_dir("preflight") / (report["run_id"] + ".json")
    evidence.save(path, report)
    print(f"Preflight  {path}", flush=True)
    runner.validate(report)
    return report["llama.cpp"]


def dispatch(preflight, parts, controls, source, previous, started, control):
    sources = evidence.current_sources()
    boot = monitor.boot_id()
    verified = None
    rest = None
    for part in parts:
        resuming = previous and previous.get("status") == "paused"
        retry = control.retry and part == 2
        winner = previous["policy"] if resuming or retry else require_next(part, previous)
        if part != parts[0]:
            started = time.monotonic()
        deadline = started + LIMITS[part] - conditions.CLEANUP_RESERVE
        sequence = list(trials(part, winner))
        if resuming:
            batch = previous
            name = batch["id"]
            batch.update(status="incomplete", selected_parts=parts)
        else:
            name = f"phase5-p{part}-" + uuid4().hex
            batch = dict(id=name, part=part, selected_parts=parts, status="incomplete", policy=winner,
                         source_batch=previous["id"] if previous else source, source_sha256=sources,
                         max_seconds=LIMITS[part], order=[asdict(c) for c in sequence], runs=[])
            if retry:
                phase5p2_retry.carry_sessions(batch, previous, boot)
        if verified is None and controls[3].get("ollama", {}).get("version") == profile.RESIDENT_OLLAMA:
            verified = startup_check(preflight, controls[3])
            if monitor.boot_id() != boot or evidence.current_sources() != sources:
                raise RuntimeError("Boot or software changed during startup")
        path = evidence.output_dir("smoke") / (name + ".json")
        evidence.save(path, batch)
        control.started = True
        print(f"Part {part}  |  {path}", flush=True)
        done = len(batch["runs"])
        anchors = {t.anchor: row for t, row in zip(sequence, batch["runs"])}
        carried = batch.get("elapsed_s", 0)
        if part in (2, 3):
            print("Resident diagnostics only. Accuracy qualification is unchanged.", flush=True)
        try:
            delay = monitor.IGPU_INIT_WINDOW_S + monitor.IGPU_MIN_AGE_S - time.monotonic()
            if delay > 0:
                print(f"Waiting {delay:.0f} s before the boot journal check.", flush=True)
                time.sleep(delay)
            for index, trial in enumerate(sequence[done:], done+1):
                if control.paused:
                    return pause_batch(batch, path, carried + time.monotonic()-started)
                if monitor.boot_id() != boot or evidence.current_sources() != sources:
                    raise RuntimeError("Boot or benchmark software changed")
                plan = worker_plan(trial, anchors, index, name, controls, rest)
                remaining = deadline - time.monotonic()
                if remaining < 45:
                    raise TimeoutError("Insufficient time remaining in this part")
                # The whole worker includes loading, sizing, all chats, waits and release.
                bound = 420 + plan["timeout_seconds"] + (plan["max_chat_requests"]-1)*420
                signal.setitimer(signal.ITIMER_REAL, min(bound, remaining))
                print(f"\n[Part {part}  {index}/{len(sequence)}]  {trial.task}  |  "
                      f"{trial.input_k}K input  |  {trial.effort} {trial.output_k}K output  |  "
                      f"{(time.monotonic()-started)/60:.1f} min", flush=True)

                def inspect():
                    nonlocal verified
                    report = preflight("llama.cpp", "installed", context=WINDOW, verified=verified)
                    report["llama.cpp"]["requested_gpu_layers"] = plan["gpu_layers"]
                    check_environment(report, controls[3])
                    if not report["inventory_blockers"] and verified is None:
                        verified = report["llama.cpp"]
                    return report

                result = runner.attempt(plan, inspect, controls[0], pause_requested=lambda: control.paused)
                batch["last_attempt"] = result["run_id"]
                if result["status"] == "paused":
                    partial = paused_worker(path.parent / result["run_id"], plan, result)
                    batch.setdefault("partial", []).append(partial)
                    llama.verify_files(verified, plan)
                    return pause_batch(batch, path, carried + time.monotonic()-started)
                row = measure(path.parent / result["run_id"], plan, result)
                batch["runs"].append(row)
                anchors.setdefault(trial.anchor, row)
                rest = result["cooldown"]["started"]
                batch["elapsed_s"] = carried + time.monotonic()-started
                evidence.save(path, batch)
                llama.verify_files(verified, plan)
                if part == BIS and index % 12 == 0:
                    block = phase5p1bis_recheck.block_score(batch["runs"][-12:])
                    print(f"Block {trial.block}/5  |  {block['exact']}/12 exact  |  "
                          f"{block['mandatory']}/6 mandatory", flush=True)
                    if not block["passed"]:
                        batch["summary"] = summarize(part, batch["runs"])
                        raise RuntimeError(f"Block {trial.block} did not qualify. Need 10/12 and 6/6 mandatory")
            summary = summarize(part, batch["runs"])
            batch.update(status="completed", summary=summary, elapsed_s=carried + time.monotonic()-started)
            evidence.save(path, batch)
        except (KeyboardInterrupt, RuntimeError, OSError, ValueError, KeyError, TypeError,
                subprocess.SubprocessError, http.client.HTTPException) as error:
            batch.update(status="stopped", elapsed_s=carried + time.monotonic()-started,
                         reason=str(error) or "Operator interrupt")
            evidence.save(path, batch)
            print(f"Stopped. No retry or later parts. {batch['reason']}\nEvidence  {path}", file=sys.stderr)
            return 130 if isinstance(error, KeyboardInterrupt) else 1
        previous = batch
        print(f"Part {part} complete in {batch['elapsed_s']/60:.1f} min  |  "
              f"{console.score_text(summary['exact'], summary['chats'])} exact  |  "
              f"{summary['min_free_vram_gib']:.2f} GiB minimum free VRAM")
        if "by_runtime" in summary:
            for version, group in summary["by_runtime"].items():
                print(f"Ollama {version}  |  {group['exact']}/{group['chats']} exact")
                rows = [r for r in batch["runs"] if ("runtime_build" in r) == (version == profile.RESIDENT_OLLAMA)]
                console.speeds([c for row in rows for c in row["chats"]], summary=True)
        else:
            console.speeds([c for row in batch["runs"] for c in row["chats"]], summary=True)
        if part == 1:
            for effort, metrics in summary["profiles"].items():
                print(f"{effort:8}{metrics['exact']}/60  |  qualified {metrics['qualified']}")
            print(f"Exports {summary['exports']['exact']}/15  |  resident candidate {summary['winner'] or 'none'}")
        elif part == BIS:
            print("All five blocks qualified for resident testing.")
        elif part == 3:
            print(f"Resident {summary['resident_s']/60:.1f} min  |  "
                  f"correct after idle {sum(c['after_idle_correct'] for c in summary['cycles'])}/3")
        else:
            print(f"Perfect sessions  {summary['perfect_sessions']}/{len(sequence)}")
        print(f"Evidence  {path}", flush=True)
    return 0
