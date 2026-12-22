"""Phase 4 pilot. Only synthetic questions and exact, non-executable JSON answers."""

import hashlib
import json
from statistics import median

from . import desktop, ollama, profile, workload


CASES = {
    "inventory": ("""A warehouse has 41 units. Process these signed changes in arrival order.
Each event ID is considered only on its first appearance, even if rejected.
Reject a first appearance if it would make stock negative. Rejection leaves stock unchanged.
Count later appearances as duplicates only. Report the lowest stock including the start.
Events: A -19, B -28, A -19, C +17, B -28, D -32, E +14, F -21, G +9, E +14, H -11.
Return integer fields final_stock, minimum_stock, rejected_count and duplicate_count.""",
                  {"final_stock": 9, "minimum_stock": 0, "rejected_count": 2, "duplicate_count": 3}),
    "python": ("""Trace this Python function for the supplied call. Report the returned values as
integer fields hits, evictions, oldest and newest, in that order.
def trace(keys):
    cache = []
    hits = evictions = 0
    for key in keys:
        if key in cache:
            hits += 1
            cache.remove(key)
        elif len(cache) == 3:
            cache.pop(0)
            evictions += 1
        cache.append(key)
    return hits, evictions, cache[0], cache[-1]

trace([4, 2, 7, 4, 8, 2, 8, 7, 7, 4, 2, 4])""",
               {"hits": 4, "evictions": 5, "oldest": 7, "newest": 4}),
    "schedule": ("""A build starts at minute 0. Workers are unlimited. Each task starts as soon as all
its dependencies finish. Durations are in minutes.
A takes 7 and B takes 12, both with no dependencies.
C takes 9 after A. D takes 5 after A and B. E takes 4 after B.
F takes 8 after C and E. G takes 6 after D and E. H takes 3 after F and G.
Compute the normal start of F, normal finish of G and normal finish of H.
Then increase only B's duration by 3. Compute the new finish of H.
Return integer fields start_F, finish_G, finish_H and delayed_finish_H.""",
                 {"start_F": 16, "finish_G": 23, "finish_H": 27, "delayed_finish_H": 30}),
}
ORDER = ("off", "low", "low", "off", "off", "low")
OUTPUT = 2048
INPUT_LIMIT = 4096


def worker(context, effort, budget, *, kv="q8_0", layers=37, depth=2):
    if kv not in ("q8_0", "f16", "q4_0") or layers not in (33, 35, 37) or depth not in (0, 2):
        raise ValueError("Unsupported worker settings")
    if effort not in profile.EFFORTS:
        raise ValueError("Unsupported GGUF reasoning effort")
    plan = profile.llama_preview("installed", context=context)
    del plan["expected_text"]
    plan.update(experiment="workload", effort=effort, output_style="quality", mtp_test=True,
                draft_max=depth, device="ROCm0", gpu_layers=layers, margin_tokens=512, sizing_seconds=30)
    cmd = plan["command"]
    cmd[cmd.index("-ngl") + 1] = str(layers)
    if depth:
        profile.enable_mtp(cmd, depth)
    if kv != "q8_0":
        for flag in ("-ctk", "-ctv", "--spec-draft-type-k", "--spec-draft-type-v"):
            if flag in cmd:
                cmd[cmd.index(flag) + 1] = kv
    if effort != "off":
        cmd[cmd.index("--reasoning") + 1] = "on"
        cmd.extend(["--reasoning-effort", effort])
    cmd.extend(["--reasoning-format", "deepseek"])
    plan["body"].update(max_tokens=budget, chat_template_kwargs={
        "enable_thinking": effort != "off", "reasoning_effort": effort})
    return plan


def plans():
    cases = []
    for index, effort in enumerate(ORDER):
        name = list(CASES)[index // 2]
        question, expected = CASES[name]
        prompt = question + "\nReturn only one JSON object with exactly those four keys. No Markdown."
        plan = worker(profile.PLACEMENT_CONTEXT, effort, OUTPUT)
        plan.update(fixture="thinking-v1", thinking_case=name, target_prompt_tokens=INPUT_LIMIT,
                    expected_prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                    expected=expected.copy(), scoring="Four exact integer fields and no other keys")
        plan["body"]["messages"] = [{"role": "user", "content": prompt}]
        cases.append(plan)
    return cases


def preview():
    return dict(offline=True, engine="llama.cpp", weights="installed", context=profile.PLACEMENT_CONTEXT,
                device="ROCm0", gpu_layers=37, draft_max=2, kv="q8_0", temperature=0,
                max_chats=len(ORDER), max_seconds=profile.COMPARISON_SECONDS, max_output_tokens=OUTPUT,
                input_limit=INPUT_LIMIT, cases=[(p["thinking_case"], p["effort"]) for p in plans()],
                scoring="Score each completed answer separately. Stop on any operational fault or truncation.")


def prepare(plan, count_tokens):
    text = plan["body"]["messages"][0]["content"]
    digest = hashlib.sha256(text.encode()).hexdigest()
    if digest != plan["expected_prompt_sha256"]:
        raise RuntimeError("Thinking question changed")
    tokens = count_tokens(plan["body"])
    if (type(tokens) is not int or not 0 < tokens <= INPUT_LIMIT
            or tokens + plan["body"]["max_tokens"] + plan["margin_tokens"] > plan["context"]):
        raise RuntimeError("Unexpected thinking input size or insufficient output reserve")
    return dict(body=plan["body"], expected=plan["expected"], prompt_sha256=digest, prompt_tokens=tokens)


def score(answer, expected):
    try:
        obj = json.loads(answer, object_pairs_hook=workload.unique_object, parse_constant=ollama.reject_constant)
    except (ValueError, RecursionError):
        obj = None
    if type(next(iter(expected.values()))) is list:
        # Audit export. Reject booleans in integer positions and extra elements.
        def matches(value, target):
            return (type(value) is list and len(value) == len(target)
                    and all(type(v) is type(t) for v, t in zip(value, target)))
        hits = {k: type(obj) is dict and matches(obj.get(k), v) and obj[k] == v for k,v in expected.items()}
        valid = (type(obj) is dict and obj.keys() == expected.keys()
                 and all(matches(obj[k], v) for k,v in expected.items()))
        return dict(correct=valid and all(hits.values()), schema_valid=valid, field_matches=hits,
                    fields_correct=sum(hits.values()), fields_total=len(hits))
    valid = (type(obj) is dict and obj.keys() == expected.keys()
             and all(type(value) is int for value in obj.values()))
    hits = {key: type(obj) is dict and type(obj.get(key)) is int and obj[key] == value
            for key, value in expected.items()}
    return dict(correct=valid and all(hits.values()), schema_valid=valid, field_matches=hits,
                fields_correct=sum(hits.values()), fields_total=len(hits))


def evaluate(rows):
    if len(rows) != len(ORDER):
        raise RuntimeError("Incomplete thinking comparison")
    for row, plan in zip(rows, plans(), strict=True):
        if (row["status"] != "scored" or row["release"] != "verified" or row["effort"] != plan["effort"]
                or row["thinking_case"] != plan["thinking_case"] or row["reasoning_seen"] != (plan["effort"] == "low")
                or row["prompt_sha256"] != plan["expected_prompt_sha256"] or row["cached_tokens"] != 0
                or row["free_vram_bytes"] <= 3 * desktop.GIB or row["observed_device"] != "ROCm0"
                or row["observed_gpu_layers"] != 37 or row["draft_max"] != 2 or not row["draft_n"]):
            raise RuntimeError("Unverified thinking comparison")
    groups = {}
    for effort in ("off", "low"):
        group = [r for r in rows if r["effort"] == effort]
        groups[effort] = dict(exact=sum(r["correct"] for r in group),
                              fields=sum(r["fields_correct"] for r in group),
                              median_s=median(r["elapsed_s"] for r in group),
                              median_first_visible_s=median(r["first_visible_s"] for r in group),
                              total_generated=sum(r["generation_tokens"] for r in group))
    return groups
