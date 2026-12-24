"""Owner-selected application confirmation and normal-desktop resident sessions."""

from dataclasses import asdict, dataclass
import http.client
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
BUDGET = {"low": 4, "xhigh": 8}
MANDATORY = ("regression", "api")
# Ten distinct resident sessions. Repeat each in three different cold workers.
SESSIONS = (("patch", 8), ("state", 24), ("regression", 48), ("api", 8), ("patch", 24),
            ("state", 48), ("regression", 8), ("api", 24), ("patch", 48), ("api", 48))


@dataclass(frozen=True)
class Trial:
    part: int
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
    elif part == 2 and winner in BUDGET:
        for repeat in range(1, 4):
            for index, (task, size) in enumerate(SESSIONS):
                yield Trial(2, repeat, task, 550000 + index, size, winner)
    else:
        raise ValueError("Part 2 needs a qualifying Part 1 profile")


def preview(parts):
    if parts not in ([1], [2], [1, 2]):
        raise ValueError("Select --part1, --part2 or --part1 --part2 in order")
    plans = []
    for part in parts:
        workers = len(list(trials(part, "low")))
        if part == 1:
            details = dict(blocks=5, tasks=applications.TASKS, input_k=[8, 24, 48],
                           paired_output_k=BUDGET, export_input_k=[8, 24, 40], export_output_k=16,
                           qualification="10/12 per block including every regression and API task. "
                                         "Prefer lower median time on common correct cases. "
                                         "Score the 15 shuffled exports separately.")
        else:
            details = dict(cold_rounds=3, sessions=SESSIONS, turns=applications.TURNS,
                           pilot_minimum_s=600, profile="Only the verified Part 1 winner",
                           desktop="Owner's normal applications open. No competing inference.")
        plans.append(dict(part=part, workers=workers, chats=workers*(1 if part == 1 else len(applications.TURNS)),
                          estimated_hours=4, max_seconds=LIMIT, **details))
    return dict(offline=True, parts=plans, max_chats=sum(p["chats"] for p in plans),
                estimated_hours=4*len(parts), max_seconds=LIMIT*len(parts), retries=0,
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
    if trial.part == 2:
        plan.update(resident=True, max_chat_requests=len(applications.TURNS),
                    minimum_resident_s=600 if index == 1 else 0)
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
        if (tuple(x["case"] for x in turns) != applications.TURNS
                or tuple(x["case"] for x in answers) != applications.TURNS
                or result["resident_s"] < plan["minimum_resident_s"]):
            raise RuntimeError("Incomplete resident sequence")
        row["resident_s"] = result["resident_s"]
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


def summarize(part, rows):
    chats = [c for row in rows for c in row["chats"]]
    summary = dict(chats=len(chats), exact=sum(c["correct"] for c in chats),
                   exhausted=sum(c["done_reason"] == "length" for c in chats),
                   min_free_vram_gib=min(r["free_vram_bytes"] for r in rows)/desktop.GIB)
    if part == 2:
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


def prerequisites(parts):
    """Only a complete verified cold comparison can authorize the resident sequence."""
    history = evidence.runs()
    paths = list((evidence.ROOT / "smoke").glob("phase5-*.json"))
    if not paths:
        if parts[0] != 1:
            raise RuntimeError("Part 2 requires completed Phase 5 Part 1")
        previous = None
        before = len(history)
    else:
        if len(paths) != 1 or parts != [2]:
            raise RuntimeError("Existing Phase 5 activity. No repeats or automatic resume")
        previous = realistic.read(paths[0])
        sequence = list(trials(1))
        if (previous["part"] != 1 or previous["id"] != paths[0].stem or previous["status"] != "completed"
                or previous["source_sha256"] != realistic.current_sources()
                or previous["order"] != [asdict(c) for c in sequence]
                or len(previous["runs"]) != len(sequence)):
            raise RuntimeError("Changed or unfinished Phase 5 comparison")
        before = len(history) - len(sequence)
        if before < 0:
            raise RuntimeError("Incomplete Phase 5 history")
    controls, _, known, _ = mega3.prior_parts(history[:before])
    if set(known) != set(mega3.TITLES):
        raise RuntimeError("Complete and review all Mega 3 parts first")
    source = known[6]["id"]
    if previous:
        anchors = {}
        if previous["source_batch"] != source:
            raise RuntimeError("Changed Phase 5 predecessor")
        for i, (trial, path, row) in enumerate(zip(sequence, history[before:], previous["runs"], strict=True), 1):
            manifest = realistic.read(path / "manifest.json")
            plan = worker_plan(trial, anchors, i, previous["id"], controls)
            saved = dict(manifest["plan"])
            saved.pop("rest_started", None)
            if (saved != plan or manifest["source_sha256"] != previous["source_sha256"]
                    or path.name != row["run_id"] or measure(path, plan, realistic.read(path/"result.json")) != row):
                raise RuntimeError("Changed Phase 5 worker or unrelated later activity")
            anchors.setdefault(trial.anchor, row)
        if summarize(1, previous["runs"]) != previous["summary"]:
            raise RuntimeError("Changed Phase 5 qualification")
    return controls, source, previous


def run(preflight, parts):
    design = preview(parts)
    started = time.monotonic()
    sources = realistic.current_sources()
    with evidence.locked(review=True):
        controls, source, previous = prerequisites(parts)
        boot = monitor.boot_id()
        verified = None
        rest = None
        print(f"Phase 5  |  {design['max_chats']} chats maximum  |  no retries", flush=True)
        for part in parts:
            winner = previous["summary"]["winner"] if previous else None
            if part == 2 and winner not in BUDGET:
                raise RuntimeError("Neither policy qualified. Review Part 1 before resident testing")
            if part != parts[0]:
                started = time.monotonic()
            deadline = started + LIMIT - realistic.CLEANUP_RESERVE
            sequence = list(trials(part, winner))
            name = f"phase5-p{part}-" + uuid4().hex
            path = evidence.output_dir("smoke") / (name + ".json")
            batch = dict(id=name, part=part, selected_parts=parts, status="incomplete",
                         source_batch=previous["id"] if previous else source, source_sha256=sources,
                         max_seconds=LIMIT, order=[asdict(c) for c in sequence], runs=[])
            evidence.save(path, batch)
            print(f"Part {part}  |  {path}", flush=True)
            anchors = {}
            try:
                delay = monitor.IGPU_INIT_WINDOW_S + monitor.IGPU_MIN_AGE_S - time.monotonic()
                if delay > 0:
                    print(f"Waiting {delay:.0f} s before the boot journal check.", flush=True)
                    time.sleep(delay)
                for index, trial in enumerate(sequence, 1):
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

                    result = smoke.attempt(plan, inspect, controls[0])
                    batch["last_attempt"] = result["run_id"]
                    row = measure(path.parent / result["run_id"], plan, result)
                    batch["runs"].append(row)
                    anchors.setdefault(trial.anchor, row)
                    rest = result["cooldown"]["started"]
                    batch["elapsed_s"] = time.monotonic()-started
                    evidence.save(path, batch)
                    llama.verify_files(verified, plan)
                summary = summarize(part, batch["runs"])
                batch.update(status="completed", summary=summary, elapsed_s=time.monotonic()-started)
                evidence.save(path, batch)
            except (KeyboardInterrupt, RuntimeError, OSError, ValueError, KeyError, TypeError,
                    subprocess.SubprocessError, http.client.HTTPException) as error:
                batch.update(status="stopped", elapsed_s=time.monotonic()-started,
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
            else:
                print(f"Perfect sessions  {summary['perfect_sessions']}/{len(sequence)}")
            print(f"Evidence  {path}", flush=True)
        return 0
