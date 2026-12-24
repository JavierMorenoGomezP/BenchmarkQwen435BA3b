"""Owner-selected application confirmation and normal-desktop resident sessions."""

from dataclasses import asdict, dataclass
import hashlib
import http.client
import os
import signal
from statistics import median
import subprocess
import sys
import time
from uuid import uuid4

from . import applications, console, desktop, evidence, llama, mega, mega3, monitor, quality, realistic, smoke

K = 1024
WINDOW = 64*K
LIMIT = 6*3600
BIS = "1bis"
LIMITS = {1: LIMIT, BIS: 3*3600, 2: 3*3600, 3: 3600}
ESTIMATES = {1: 4, BIS: 1.5, 2: 2, 3: 1}
REVIEWED_PART1 = "2fce280cb50b8c9bcf46f8e8a7725773e5791a054d406287eb9b3d83a6761f36"
REVIEWED_BIS = "b20c879e5895babab5842ab06f873d179dc31dffebba0e54a4054e51e3082121"
BUDGET = {"low": 4, "xhigh": 8}
MANDATORY = ("regression", "api")
# One session per task and input size. Session 11 covers the missed 24K boundary direction.
SESSIONS = (("patch", 8), ("state", 24), ("regression", 48), ("api", 8), ("patch", 24),
            ("state", 48), ("regression", 8), ("api", 24), ("patch", 48), ("api", 48),
            ("regression", 24), ("state", 8))


@dataclass(frozen=True)
class Trial:
    part: int | str
    block: int
    task: str
    seed: int
    input_k: int
    effort: str

    @property
    def output_k(self):
        return 16 if self.task == "audit" else BUDGET[self.effort]

    @property
    def anchor(self):
        return self.seed, self.task, self.input_k


def trials(part, winner=None):
    if part == 1:
        for block in range(1, 6):
            for i, size in enumerate((8, 24, 48)):
                for j, task in enumerate(applications.TASKS):
                    seed = 510000 + 100*block + 10*i + j
                    order = ("low", "xhigh") if (block+i+j) % 2 else ("xhigh", "low")
                    for effort in order:
                        yield Trial(1, block, task, seed, size, effort)
            for i, size in enumerate((8, 24, 40)):
                yield Trial(1, block, "audit", 530000 + 10*block + i, size, "low")
    elif part == BIS:
        for block in range(1, 6):
            for i, size in enumerate((8, 24, 48)):
                for j, task in enumerate(applications.TASKS):
                    # Fifteen consecutive regression seeds cycle through all four operators.
                    seed = 560000 + j*100 + 3*(block-1) + i
                    yield Trial(BIS, block, task, seed, size, "xhigh")
    elif part == 2 and winner in BUDGET:
        for index, (task, size) in enumerate(SESSIONS):
            yield Trial(2, 1, task, 550000 + index, size, winner)
    elif part == 3 and winner in BUDGET:
        yield Trial(3, 1, "api", 570000, 8, winner)
    else:
        raise ValueError("Part 2 needs a qualifying Part 1 profile")


def preview(parts):
    if parts not in ([1], [1, 2], [BIS], [BIS, 2], [BIS, 2, 3], [2], [2, 3], [3]):
        raise ValueError("Select consecutive Phase 5 parts in order: --part1Bis --part2 --part3")
    plans = []
    for part in parts:
        workers = len(list(trials(part, "xhigh")))
        chats = workers
        if part == 1:
            details = dict(blocks=5, tasks=applications.TASKS, input_k=[8, 24, 48],
                           paired_output_k=BUDGET, export_input_k=[8, 24, 40], export_output_k=16,
                           qualification="10/12 per block including every regression and API task. "
                                         "Prefer lower median time on common correct cases. "
                                         "Score the 15 shuffled exports separately.")
        elif part == BIS:
            details = dict(blocks=5, tasks=applications.TASKS, input_k=[8, 24, 48],
                           effort="xhigh", output_k=8, fixture_version=2,
                           qualification="Stop at first block below 10/12 or any regression or API miss in a block.")
        elif part == 2:
            chats *= len(applications.TURNS)
            details = dict(cold_rounds=1, sessions=SESSIONS, turns=applications.TURNS,
                           pilot_minimum_s=600, profile="Resident diagnostics only after reviewed 1Bis stop",
                           desktop="Owner's normal applications open. No competing inference.")
        else:
            chats = len(applications.SUSTAINED_TURNS)
            details = dict(cycles=3, turns_per_cycle=applications.SUSTAINED, input_k=[8, 48, 48, 48, 24, 24],
                           cycle_offsets_s=applications.OFFSETS, minimum_resident_s=2700, minimum_idle_s=240,
                           profile="Only the verified Part 2 profile")
        plans.append(dict(part=part, workers=workers, chats=chats,
                          estimated_hours=ESTIMATES[part], max_seconds=LIMITS[part], **details))
    return dict(offline=True, parts=plans, max_chats=sum(p["chats"] for p in plans),
                estimated_hours=sum(ESTIMATES[p] for p in parts), max_seconds=sum(LIMITS[p] for p in parts), retries=0,
                model="installed Q4_K_M", device="ROCm0", layers=37, kv="q8_0", mtp=2,
                context=WINDOW, temperature=0, cooldown_s=smoke.COOL_CHECKS, below_c=60,
                final_max_c=70, minimum_free_vram_gib_exclusive=3)


def plan_for(trial, anchors, index):
    plan = quality.worker(WINDOW, trial.effort, trial.output_k*K)
    del plan["body"]["messages"]
    target = trial.input_k*K
    audit = trial.task == "audit"
    fixture = "audit-shuffled-v1" if audit else f"app-{trial.task}-v1"
    plan.update(phase5=trial.part, trial=asdict(trial), matrix=True, scenario=trial.task,
                fixture=fixture, source_workload=fixture, thinking_case=trial.task,
                kv_type="q8_0", fill_pct=100*target/WINDOW, seed=trial.seed,
                target_prompt_tokens=target, tolerance_tokens=min(WINDOW//200, target//100),
                target_records=96 if audit else 4, max_sizing_rounds=4, initial_records=target//38,
                timeout_seconds=480 if audit else 300, idle_below_c=mega.IDLE_BELOW_C,
                rest_s=10, max_rest_s=120, cooldown_checks_s=list(smoke.COOL_CHECKS),
                final_limit_c=70, retry=False, case_number=index)
    if audit:
        plan["audit_range"] = [1, 96]
    if trial.part != 1:
        fixture = f"app-{trial.task}-v2" if trial.part != 3 else "app-sustained-v2"
        plan.update(revised=True, fixture=fixture, source_workload=fixture)
    if trial.part == 2:
        plan.update(resident=True, max_chat_requests=len(applications.TURNS),
                    minimum_resident_s=600 if index == 1 else 0)
    if trial.part == 3:
        plan.update(resident=True, max_chat_requests=len(applications.SUSTAINED_TURNS),
                    minimum_resident_s=2700)
    if trial.anchor in anchors:
        mega.match_input(plan, {target: anchors[trial.anchor]})
    return plan


def measure(path, plan, result):
    if (result["status"] != "scored" or result["release"] != "verified"
            or result["run_id"] != path.name or result["comparison_id"] != plan["comparison_id"]
            or result["comparison_index"] != plan["case_number"]):
        raise RuntimeError(result.get("reason", "Unverified Phase 5 worker"))
    row = realistic.measure(path, plan, result)
    row.update(run_id=path.name, trial=plan["trial"], number=plan["case_number"],
               release=result["release"], artifacts_sha256=realistic.worker_hash(path))
    saved = realistic.read(path / "workload.json")
    turns = saved.get("turns", [saved])
    answers = result.get("responses") or [result["response"]]
    if plan.get("resident"):
        names = applications.SUSTAINED_TURNS if plan["phase5"] == 3 else applications.TURNS
        if (tuple(x["case"] for x in turns) != names
                or tuple(x["case"] for x in answers) != names
                or result["resident_s"] < plan["minimum_resident_s"]):
            raise RuntimeError("Incomplete resident sequence")
        row["resident_s"] = result["resident_s"]
        if plan["phase5"] == 3:
            for i, (turn, point, chat) in enumerate(zip(turns, result["checkpoints"], row["chats"], strict=True)):
                if (point["case"] != turn["case"] or point["offset_s"] < turn["earliest_s"]
                        or point["idle_s"] < turn["min_idle_s"]
                        or turn["messages_sha256"] != turns[i % len(applications.SUSTAINED)]["messages_sha256"]):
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
        check = applications.score(answer["answer"], turn["expected"])
        if (answer["prompt_tokens"] != turn["prompt_tokens"]
                or answer["evaluated_prompt_tokens"] + answer["cached_tokens"] != turn["prompt_tokens"]
                or (check["correct"] and answer["done_reason"] != "length") != chat["correct"]
                or check["fields_correct"] != chat["fields_correct"]):
            raise RuntimeError("Unverified turn accounting or score")
        chat.update(case=turn.get("case", plan["scenario"]), prompt_tokens=answer["prompt_tokens"])
    return row


def block_score(rows):
    exact = sum(r["correct"] for r in rows)
    mandatory = sum(r["correct"] for r in rows if r["trial"]["task"] in MANDATORY)
    return dict(exact=exact, mandatory=mandatory, passed=len(rows) == 12 and exact >= 10 and mandatory == 6)


def summarize(part, rows):
    chats = [c for row in rows for c in row["chats"]]
    summary = dict(chats=len(chats), exact=sum(c["correct"] for c in chats),
                   exhausted=sum(c["done_reason"] == "length" for c in chats),
                   min_free_vram_gib=min(r["free_vram_bytes"] for r in rows)/desktop.GIB)
    if part == BIS:
        blocks = [block_score(rows[i:i+12]) for i in range(0, len(rows), 12)]
        passed = len(blocks) == 5 and all(b["passed"] for b in blocks)
        return dict(summary, blocks=blocks, winner="xhigh" if passed else None)
    if part == 3:
        cycles = []
        width = len(applications.SUSTAINED)
        for i in range(0, len(chats), width):
            group = chats[i:i+width]
            cycles.append(dict(exact=sum(c["correct"] for c in group),
                               median_request_s=median(c["elapsed_s"] for c in group),
                               after_idle_s=group[-1]["elapsed_s"], idle_s=group[-1]["idle_s"],
                               after_idle_correct=group[-1]["correct"], cached_after_idle=group[-1]["cached_tokens"],
                               free_vram_bytes=group[0]["free_vram_bytes"],
                               available_ram_bytes=group[0]["available_ram_bytes"]))
        return dict(summary, diagnostic_only=True, profile=rows[0]["trial"]["effort"], cycles=cycles,
                    resident_s=rows[0]["resident_s"], stale_answers=len(rows[0]["stale_answers"]))
    if part == 2:
        summary["diagnostic_only"] = True
        summary["profile"] = rows[0]["trial"]["effort"]
        summary["perfect_sessions"] = sum(r["correct"] for r in rows)
        summary["repeat_identical"] = sum(r["repeat_identical"] for r in rows)
        summary["return_identical"] = sum(r["return_identical"] for r in rows)
        summary["stale_answers"] = sum(len(r["stale_answers"]) for r in rows)
        summary["longest_resident_s"] = max(r["resident_s"] for r in rows)
        summary["turns"] = {}
        for name in applications.TURNS:
            group = [c for c in chats if c["case"] == name]
            summary["turns"][name] = dict(n=len(group), exact=sum(c["correct"] for c in group),
                median_cached=median(c["cached_tokens"] for c in group),
                median_first_visible_s=median(c["first_visible_s"] for c in group),
                median_request_s=median(c["elapsed_s"] for c in group))
        return summary
    exports = [r for r in rows if r["trial"]["task"] == "audit"]
    summary["exports"] = dict(exact=sum(r["correct"] for r in exports), n=len(exports),
                              qualified=len(exports) == 15 and all(r["correct"] for r in exports))
    profiles = {}
    common = None
    for effort in BUDGET:
        group = [r for r in rows if r["trial"]["effort"] == effort and r["trial"]["task"] != "audit"]
        scores = []
        for block in range(1, 6):
            sample = [r for r in group if r["trial"]["block"] == block]
            scores.append(dict(exact=sum(r["correct"] for r in sample),
                               mandatory=sum(r["correct"] for r in sample if r["trial"]["task"] in MANDATORY)))
        times = {r["prompt_sha256"]: r["chats"][0]["elapsed_s"] for r in group if r["correct"]}
        common = set(times) if common is None else common.intersection(times)
        by_task = {task: sum(r["correct"] for r in group if r["trial"]["task"] == task)
                   for task in applications.TASKS}
        profiles[effort] = dict(blocks=scores, by_task=by_task, times=times, exact=sum(b["exact"] for b in scores),
                                qualified=all(b["exact"] >= 10 and b["mandatory"] == 6 for b in scores))
    for profile in profiles.values():
        times = profile.pop("times")
        profile["paired_median_s"] = median(times[k] for k in common) if common else None
    eligible = [e for e, p in profiles.items() if p["qualified"]]
    if len(eligible) == 2 and not common:
        raise RuntimeError("Missing paired controls")
    summary.update(profiles=profiles, paired_exact=len(common),
                   winner=min(eligible, key=lambda e: profiles[e]["paired_median_s"]) if eligible else None)
    return summary


def worker_plan(trial, anchors, index, name, controls, rest=None):
    _, refs, mtp_id, _, _ = controls
    plan = plan_for(trial, anchors, index)
    plan.update(offline=False, comparison_id=name, comparison_index=index, prior_mtp=mtp_id,
                prior_workload=refs.get(str(WINDOW)))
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
                artifacts_sha256=realistic.worker_hash(path))


def prerequisites(parts):
    """Rebuild the chain from Mega 3 through each complete authorized part."""
    history = evidence.runs()
    batches = {}
    sources = realistic.current_sources()
    for path in (evidence.ROOT / "smoke").glob("phase5-*.json"):
        batch = realistic.read(path)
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
    before = len(history) - sum(len(b["runs"]) + len(b.get("partial", [])) for b in batches.values())
    if before < 0:
        raise RuntimeError("Incomplete Phase 5 history")
    if not batches:
        require_next(parts[0], None)
    controls, _, known, _ = mega3.prior_parts(history[:before])
    if set(known) != set(mega3.TITLES):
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
            manifest = realistic.read(path / "manifest.json")
            plan = worker_plan(trial, anchors, i, batch["id"], controls)
            saved = dict(manifest["plan"])
            saved.pop("rest_started", None)
            verify = paused_worker if row.get("paused") else measure
            if (saved != plan or manifest["source_sha256"] != batch["source_sha256"]
                    or path.name != row["run_id"] or verify(path, plan, realistic.read(path/"result.json")) != row):
                raise RuntimeError("Changed Phase 5 worker or unrelated later activity")
            if not row.get("paused"):
                anchors.setdefault(trial.anchor, row)
                i += 1
        if i != done+1 or (not paused and summarize(part, batch["runs"]) != batch["summary"]):
            raise RuntimeError("Changed Phase 5 qualification")
        if paused and part == BIS and any(not block_score(batch["runs"][n:n+12])["passed"]
                                         for n in range(0, done-11, 12)):
            raise RuntimeError("Cannot resume a disqualified block")
        before += len(attempts)
        previous = batch
    return controls, source, previous


@dataclass
class Control:
    paused: bool = False
    started: bool = False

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


def run(preflight, parts, *, resume=False, sleep=False):
    preview(parts)
    started = time.monotonic()
    with evidence.locked(review=True):
        controls, source, previous = prerequisites(parts)
        pending = previous and previous.get("status") == "paused"
        if resume:
            if not pending or previous["part"] not in parts:
                raise RuntimeError("No matching verified manual pause. Faults and quality stops cannot resume")
            if parts[0] != previous["part"] and parts != previous["selected_parts"]:
                raise RuntimeError("Select the paused part first or repeat the original selection")
            parts = parts[parts.index(previous["part"]):]
        elif pending:
            raise RuntimeError("Phase 5 is paused. Select the paused part and add --resume")
        design = preview(parts)
        remaining = design["max_chats"]
        if pending:
            completed = len(previous["runs"])
            remaining -= sum(len(row["chats"]) for row in previous["runs"])
            print(f"Resuming Part {parts[0]} at worker {completed+1}. Keeping {completed} completed workers.")
        print(f"Phase 5  |  {remaining} chats maximum  |  no automatic retries", flush=True)
        if sleep:
            print("Power-off requested after the queue, including failure or pause. Countdown is cancellable.", flush=True)
        control = Control()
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


def dispatch(preflight, parts, controls, source, previous, started, control):
    sources = realistic.current_sources()
    boot = monitor.boot_id()
    verified = None
    rest = None
    for part in parts:
        resuming = previous and previous.get("status") == "paused"
        winner = previous["policy"] if resuming else require_next(part, previous)
        if part != parts[0]:
            started = time.monotonic()
        deadline = started + LIMITS[part] - realistic.CLEANUP_RESERVE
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
                if monitor.boot_id() != boot or realistic.current_sources() != sources:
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
                    if not report["inventory_blockers"]:
                        if mega.environment(report) != controls[3]:
                            report["inventory_blockers"].append("Runtime or environment differs from Mega 3")
                        elif verified is None:
                            verified = report["llama.cpp"]
                    return report

                result = smoke.attempt(plan, inspect, controls[0], pause_requested=lambda: control.paused)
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
                    block = block_score(batch["runs"][-12:])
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
