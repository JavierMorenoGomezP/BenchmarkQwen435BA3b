"""Owner-selected Mega 3 parts. One fresh, monitored worker per comparison."""

from dataclasses import asdict, dataclass
import http.client
import json
import signal
from statistics import median
import subprocess
import sys
import time
from uuid import uuid4

from . import desktop, evidence, llama, mega, monitor, profile, quality, realistic, smoke, workload

K = 1024
PART_SECONDS = 6 * 3600
TITLES = {
    1: "Useful context at 64K, 96K and 128K",
    2: "GPU layers, KV precision and MTP at 96K and 128K",
    3: "Reasoning and generation allowance at 64K",
    4: "192K capacity and retrieval",
    5: "256K capacity and retrieval",
    6: "Full versus partitioned incident exports at 64K",
}
TASKS = ("imports", "trace", "audit")
# Layers, KV type (both caches), MTP depth. Compare one variable at a time.
CONFIGS = ((35, "q8_0", 0), (37, "q8_0", 0), (35, "q8_0", 2),
           (35, "q4_0", 2), (33, "q8_0", 0), (33, "q4_0", 0))
# These three 32K inputs hit the output limit in Mega 2. Pin their text from the verified batch.
OLD_CASES = (136, 139, 188)
SIZES = {"imports": 5, "trace": 22, "ledger": 16, "audit": 12}


@dataclass(frozen=True)
class Case:
    part: int
    window_k: int
    target: int
    task: str
    seed: int
    layers: int = 35
    kv: str = "q8_0"
    mtp: int = 0
    effort: str = "low"
    output_k: int = 4
    first: int = 1
    width: int = 0
    old_case: int = 0

    @property
    def anchor(self):
        # Output settings, allocation and effort must never alter user text.
        return (self.task, self.seed, self.target, self.first, self.width)

    @property
    def chat_limit(self):
        if self.part in (4, 5):
            return 600 if self.part == 4 else 900
        return {4: 300, 8: 300, 16: 480, 32: 900}[self.output_k]


def cases(part):
    if part == 1:
        for k in (64, 96, 128):
            for target in (32*K, k*K*3//4):
                for seed in range(31001, 31006):
                    for task in TASKS:
                        yield Case(part, k, target, task, seed)
    elif part == 2:
        for k in (96, 128):
            for index in range(9):
                # Rotate the order so paired changes are not always tested last.
                shift = index % len(CONFIGS)
                target = (16*K, 32*K, k*K*3//4)[index//3]
                for config in CONFIGS[shift:] + CONFIGS[:shift]:
                    yield Case(part, k, target, TASKS[index % 3], 32001 + index//3, *config)
    elif part == 3:
        prompts = [(task, seed, 16*K, 0) for seed in range(33001, 33004)
                   for task in ("imports", "ledger", "trace")]
        for number in OLD_CASES:
            k, fill, task, _, _ = realistic.schedule()[number-1]
            target = round(k*K*fill/100)
            prompts.append((task, 100000 + target, target, number))
        for task, seed, target, old in prompts:
            for effort in ("low", "high", "xhigh"):
                for budget in ((4, 8, 16, 32) if effort == "xhigh" else (4, 8, 16)):
                    yield Case(part, 64, target, task, seed, 37, "q8_0", 2, effort, budget, old_case=old)
    elif part in (4, 5):
        k = 192 if part == 4 else 256
        for target in [8192] + [round(k*K*f/100) for f in (25, 50, 75, 85)]:
            for seed in range(34001, 34005 if part == 4 else 34004):
                for task in TASKS:
                    yield Case(part, k, target, task, seed, 33, "q4_0")
    elif part == 6:
        for seed in range(36001, 36004):
            for effort in ("off", "low"):
                for width, budget in ((96, 16), (24, 8), (8, 4)):
                    for first in range(1, 97, width):
                        yield Case(part, 64, 24*K, "audit", seed, 37, "q8_0", 2,
                                   effort, budget, first, width)
    else:
        raise ValueError("Select parts 1 through 6")


def preview(parts):
    if not parts or parts != sorted(set(parts)) or any(p not in TITLES for p in parts):
        raise ValueError("Select distinct parts in increasing order")
    if set(parts) & {1, 2} and set(parts) & {4, 5}:
        raise ValueError("Review completed parts 1 and 2 before a separate invocation of parts 4 or 5")
    plans = []
    for part in parts:
        items = list(cases(part))
        plans.append(dict(part=part, title=TITLES[part], chats=len(items),
                          windows_k=sorted({c.window_k for c in items}),
                          tasks=sorted({c.task for c in items}), efforts=sorted({c.effort for c in items}),
                          outputs_k=sorted({c.output_k for c in items}),
                          input_tokens=sorted({c.target for c in items}),
                          layers_kv_mtp=sorted({(c.layers,c.kv,c.mtp) for c in items}),
                          max_chat_seconds=max(c.chat_limit for c in items)))
    return dict(offline=True, parts=plans, max_chats=sum(p["chats"] for p in plans), retries=0,
                estimated_hours=4*len(parts), max_seconds_per_part=PART_SECONDS,
                max_seconds=PART_SECONDS*len(parts), cooldown_s=smoke.COOL_CHECKS,
                below_c=60, final_max_c=70, minimum_free_vram_gib_exclusive=3,
                prerequisites="2 needs 1. Review 1 and 2 before 4. 5 needs 4. 3 and 6 are independent.")


def plan_for(c, anchors, previous):
    context = c.window_k*K
    plan = quality.worker(context, c.effort, c.output_k*K, kv=c.kv, layers=c.layers, depth=c.mtp)
    del plan["body"]["messages"]
    fixture = c.task + ("-v1" if c.task != "audit" else "-ranges-v1")
    plan.update(mega3_part=c.part, matrix=True, scenario=c.task, fixture=fixture, source_workload=fixture,
                thinking_case=c.task, kv_type=c.kv, fill_pct=100*c.target/context, seed=c.seed,
                target_prompt_tokens=c.target, tolerance_tokens=min(context//200, c.target//100),
                target_records=96 if c.width else SIZES[c.task], max_sizing_rounds=4,
                initial_records=c.target//{"imports": 40, "audit": 37}.get(c.task, 32),
                timeout_seconds=c.chat_limit, idle_below_c=mega.IDLE_BELOW_C, rest_s=10, max_rest_s=120,
                cooldown_checks_s=list(smoke.COOL_CHECKS), final_limit_c=70, prior_matrix=profile.MEGA2_COMPLETE,
                retry=False)
    if c.task == "audit":
        plan["audit_range"] = [c.first, c.first + (c.width or 12) - 1]
    ref = previous["runs"][c.old_case-1] if c.old_case else anchors.get(c.anchor)
    if ref:
        mega.match_input(plan, {c.target: ref})
    elif c.width and c.width != 96:
        # Keep every byte of the incident log unchanged when selecting a different slice.
        whole = anchors[(c.task, c.seed, c.target, 1, 96)]
        count = whole["records"]
        digest = workload.request_data(plan, count)["prompt_sha256"]
        plan.update(fixed_records=count, expected_prompt_sha256=digest, max_sizing_rounds=1,
                    tolerance_tokens=context//100, matched_tokens=whole["prompt_tokens"])
    return plan


def reviewed_mega2(history):
    """Pin both sessions. Only the exact failed worker with the reviewed restart is historical."""
    if len(history) < 360:
        raise RuntimeError("Missing complete Mega 2 history")
    first = evidence.reviewed_batch(history[-360:-125], profile.MEGA2_STOP,
                                    profile.MEGA2_STOP_SHA256, "stopped", 235)
    final = evidence.reviewed_batch(history[-125:], profile.MEGA2_COMPLETE,
                                    profile.MEGA2_COMPLETE_SHA256, "completed", 125,
                                    carried=first["runs"][:234])
    evidence.check_resolved(history[:-126] + history[-125:])
    # Validate the rehearsal against the actual, fingerprinted continuation code.
    sources = realistic.read(history[-1] / "manifest.json")["source_sha256"]
    controls = realistic.prerequisites(False, history[:-360], full_source=sources)
    restart = final["restart_review"]
    if (final["source_batch"] != first["id"] or final["completed_cases"] != 268
            or final["rehearsal"] != controls[-1] or final["chat_count"] != 363
            or restart["previous_worker"] != history[-126].name or not restart["previous_poweroff_verified"]
            or restart["stable_observation_seconds"] != 60 or restart["residual_swap_used_bytes"]
            or any(r["release"] != "verified" or r["status"] != "scored" for r in final["runs"])):
        raise RuntimeError("Incomplete Mega 2 recovery or campaign")
    return controls, final


def row_for(path, plan, result):
    if (result["status"] != "scored" or result["release"] != "verified"
            or result["comparison_id"] != plan["comparison_id"]
            or result["comparison_index"] != plan["comparison_index"]):
        raise RuntimeError(result.get("reason", "Unverified Mega 3 worker"))
    row = realistic.measure(path, plan, result)
    row.update(run_id=path.name, number=plan["case_number"], case=plan["mega3_case"],
               status=result["status"], release=result["release"], artifacts_sha256=realistic.worker_hash(path))
    return row


def prior_parts():
    """Verify all previous parts and restore only prompt anchors, never job progress."""
    history = evidence.runs()
    root = evidence.ROOT / "smoke"
    paths = list(root.glob("mega3-*.json"))
    summaries = [realistic.read(path) for path in paths]
    if any(path.stem != b["id"] or b["status"] != "completed" or not b["runs"]
           for path, b in zip(paths, summaries)):
        raise RuntimeError("Interrupted or changed Mega 3 part. Inspect the saved evidence before continuing")
    summaries.sort(key=lambda b: b["runs"][0]["run_id"])
    count = sum(len(b["runs"]) for b in summaries)
    before = len(history) - count
    if before < 0:
        raise RuntimeError("Missing or incomplete campaign history")
    controls, previous = reviewed_mega2(history[:before])
    sources = realistic.current_sources()
    known, anchors = {}, {}
    for batch in summaries:
        part = batch["part"]
        sequence = list(cases(part))
        if (part in known or len(sequence) != len(batch["runs"]) or batch["source_batch"] != previous["id"]
                or batch["source_sha256"] != sources or batch["order"] != [asdict(c) for c in sequence]):
            raise RuntimeError("Changed Mega 3 part, schedule or source files")
        for index, (case, row) in enumerate(zip(sequence, batch["runs"], strict=True), 1):
            path = history[before]
            before += 1
            if row["run_id"] != path.name or row["artifacts_sha256"] != realistic.worker_hash(path):
                raise RuntimeError("Changed Mega 3 artifacts or unrelated recent activity")
            manifest = realistic.read(path / "manifest.json")
            plan = manifest["plan"]
            expected = plan_for(case, anchors, previous)
            if (plan["comparison_id"] != batch["id"] or plan["case_number"] != index
                    or plan["comparison_index"] != index or plan["mega3_case"] != asdict(case)
                    or manifest["source_sha256"] != sources
                    or any(plan[k] != v for k, v in expected.items() if k != "offline")
                    or row_for(path, plan, realistic.read(path / "result.json")) != row):
                raise RuntimeError("Unverified Mega 3 controls or result")
            anchors.setdefault(case.anchor, row)
        if batch["screening"] != summarize(batch["runs"]):
            raise RuntimeError("Changed Mega 3 summary")
        known[part] = batch
    return controls, previous, known, anchors


def require_parts(parts, known):
    done = set(known)
    for part in parts:
        if part in done:
            raise RuntimeError(f"Part {part} already completed. No automatic repeats")
        needs = {2: {1}, 4: {1, 2}, 5: {1, 2, 4}}.get(part, set())
        if needs - done:
            raise RuntimeError(f"Part {part} needs completed parts {sorted(needs - done)}")
        done.add(part)


def capacity_check(part, known):
    if part not in (4, 5):
        return
    predecessor = 2 if part == 4 else 4
    size = 128 if part == 4 else 192
    rows = [r for r in known[predecessor]["runs"] if r["case"]["window_k"] == size
            and (r["case"]["layers"], r["case"]["kv"], r["case"]["mtp"]) == CONFIGS[-1]]
    # Never authorize the next larger allocation on a marginal or unusable control.
    if (not rows or min(r["free_vram_bytes"] for r in rows) <= 4.5 * desktop.GIB
            or not all(any(r["correct"] and r["case"]["task"] == task for r in rows) for task in TASKS)):
        raise RuntimeError(f"Review {size}K results before scaling. Need >4.5 GiB free and an exact "
                           "answer on each task with 33 layers, Q4_0 KV and MTP off")


def summarize(rows):
    def stats(group):
        return dict(n=len(group), exact=sum(r["correct"] for r in group),
                    exhausted=sum(r["exhausted"] for r in group),
                    median_request_s=median(r["chats"][0]["elapsed_s"] for r in group),
                    min_free_vram_gib=min(r["free_vram_bytes"] for r in group)/desktop.GIB)
    summary = {"total": stats(rows)}
    for key in ("window_k", "target", "task", "effort", "output_k", "width"):
        summary[key] = {str(value): stats([r for r in rows if r["case"][key] == value])
                        for value in sorted({r["case"][key] for r in rows})}
    if rows[0]["case"]["part"] == 2:
        summary["configs"] = {}
        for layers, kv, mtp in CONFIGS:
            group = [r for r in rows if (r["case"]["layers"], r["case"]["kv"], r["case"]["mtp"])
                     == (layers, kv, mtp)]
            if group:
                summary["configs"][f"{layers}/{kv}/mtp{mtp}"] = stats(group)
    if rows[0]["case"]["part"] == 6:
        # The unit of success is a complete 96-row job, not an individual slice.
        jobs = {}
        for r in rows:
            c = r["case"]
            key = f"{c['seed']}/{c['effort']}/{c['width']}"
            jobs.setdefault(key, []).append(r)
        summary["exports"] = {key: dict(exact=all(r["correct"] for r in group),
                                        records=sum(r["chats"][0]["fields_correct"] for r in group),
                                        request_s=sum(r["chats"][0]["elapsed_s"] for r in group))
                              for key, group in jobs.items()}
    return summary


def run(preflight, parts):
    """The owner explicitly selects every part. Never dispatch after a failed attempt."""
    design = preview(parts)
    with evidence.locked(review=True):
        (prior, refs, mtp_id, settings, _), previous, known, anchors = prior_parts()
        require_parts(parts, known)
        boot = monitor.boot_id()
        sources = realistic.current_sources()
        verified = None
        last_rest = None
        print(f"Mega 3  |  parts {parts}  |  {design['max_chats']} requests maximum  |  no retries", flush=True)
        for part in parts:
            capacity_check(part, known)
            started = time.monotonic()
            deadline = started + PART_SECONDS - realistic.CLEANUP_RESERVE
            items = list(cases(part))
            name = f"mega3-p{part}-" + uuid4().hex
            path = evidence.output_dir("smoke") / (name + ".json")
            batch = dict(id=name, status="incomplete", part=part, selected_parts=parts,
                         source_batch=previous["id"], source_sha256=sources, max_seconds=PART_SECONDS,
                         order=[asdict(c) for c in items], runs=[])
            evidence.save(path, batch)
            print(f"Part {part}  |  {TITLES[part]}  |  {path}", flush=True)
            try:
                delay = monitor.IGPU_INIT_WINDOW_S + monitor.IGPU_MIN_AGE_S - time.monotonic()
                if delay > 0:
                    print(f"Waiting {delay:.0f} s before the boot journal check.", flush=True)
                    time.sleep(delay)
                for index, c in enumerate(items, 1):
                    remaining = deadline - time.monotonic()
                    if remaining < 45:
                        raise TimeoutError("Insufficient time remaining in this part")
                    if monitor.boot_id() != boot or realistic.current_sources() != sources:
                        raise RuntimeError("Boot or benchmark software changed")
                    # Avoid a blind jump after marginal headroom in a smaller base window.
                    if part == 1 and index > 1 and items[index-2].window_k != c.window_k:
                        if min(r["free_vram_bytes"] for r in batch["runs"]) <= 4 * desktop.GIB:
                            raise RuntimeError("Review available VRAM before increasing the window")
                    signal.setitimer(signal.ITIMER_REAL, min(c.chat_limit + 420, remaining))
                    plan = plan_for(c, anchors, previous)
                    plan.update(offline=False, mega3_case=asdict(c), comparison_id=name,
                                comparison_index=index, case_number=index, prior_mtp=mtp_id,
                                prior_workload=refs.get(str(plan["context"])))
                    if last_rest is not None:
                        plan["rest_started"] = last_rest
                    print(f"\n[Part {part}  {index}/{len(items)}]  {c.window_k}K  |  "
                          f"{c.target:,} input target  |  {c.task} {c.effort}  |  {c.output_k}K output  |  "
                          f"{c.layers} layers {c.kv} MTP {c.mtp}  |  {(time.monotonic()-started)/60:.1f} min",
                          flush=True)

                    def inspect():
                        nonlocal verified
                        report = preflight("llama.cpp", "installed", context=plan["context"], verified=verified)
                        report["llama.cpp"]["requested_gpu_layers"] = c.layers
                        if not report["inventory_blockers"]:
                            if mega.environment(report) != settings:
                                report["inventory_blockers"].append("Runtime or environment differs from Mega 2")
                            elif verified is None:
                                verified = report["llama.cpp"]
                        return report

                    result = smoke.attempt(plan, inspect, prior)
                    batch["last_attempt"] = result["run_id"]
                    row = row_for(path.parent / result["run_id"], plan, result)
                    batch["runs"].append(row)
                    anchors.setdefault(c.anchor, row)
                    last_rest = result["cooldown"]["started"]
                    batch["elapsed_s"] = time.monotonic() - started
                    evidence.save(path, batch)
                    llama.verify_files(verified, plan)
                batch.update(status="completed", screening=summarize(batch["runs"]),
                             elapsed_s=time.monotonic() - started)
                evidence.save(path, batch)
            except (KeyboardInterrupt, RuntimeError, OSError, ValueError, KeyError, TypeError,
                    subprocess.SubprocessError, http.client.HTTPException) as error:
                batch.update(status="stopped", elapsed_s=time.monotonic()-started,
                             reason=str(error) or "Operator interrupt")
                evidence.save(path, batch)
                print(f"Stopped. No retry or later parts. {batch['reason']}\nEvidence  {path}", file=sys.stderr)
                return 130 if isinstance(error, KeyboardInterrupt) else 1
            known[part] = batch
            totals = batch["screening"]["total"]
            print(f"Part {part} complete in {batch['elapsed_s']/60:.1f} min  |  "
                  f"{totals['exact']}/{totals['n']} exact  |  {totals['exhausted']} at budget  |  "
                  f"{totals['min_free_vram_gib']:.2f} GiB minimum free VRAM\nEvidence  {path}", flush=True)
        return 0
