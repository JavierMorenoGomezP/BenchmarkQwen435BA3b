"""Synthetic application snapshots and scripted conversations. Never execute model output."""

import hashlib
import json
import random

from . import ollama, workload

TASKS = ("patch", "regression", "state", "api")
TURNS = ("cold", "repeat", "question", "late_edit", "early_edit",
         "follow_up", "follow_up_2", "unrelated", "return")
RULE = (" Return exactly one bare JSON object, starting with { and ending with }. "
        "Use only the requested keys and literal JSON types. No Markdown or commentary.")


def example(task, seed, *, early=0, late=0, question=0, resident=False):
    """Four relevant source fragments, a question and its independently computed key."""
    rng = random.Random(seed)
    entry, handler, config, helper = rng.sample(range(10000, 20000), 4)
    a, b, x = (rng.randint(3, 17) for _ in range(3))
    a += early
    b += late
    x += question
    if task == "patch":
        op = rng.choice(["+", "-"])
        fragments = [
            f"# m{config}.py\nRATE = {a}",
            f"# m{entry}.py\nfrom m{handler} import price",
            f"# m{helper}.py\nfrom m{config} import RATE\ndef base(n): return RATE * n",
            f"# m{handler}.py\nfrom m{helper} import base\nFEE = {b}\ndef price(n): return base(n) {op} FEE",
        ]
        prompt = (f"In m{entry}.py, price({x}) must instead use a fee of {x} with the same operator. "
                  "Change only the FEE assignment. Return file (filename string), replacement "
                  "(exact line with spaces around =), before and after (integer results).")
        sign = 1 if op == "+" else -1
        expected = dict(file=f"m{handler}.py", replacement=f"FEE = {x}",
                        before=a*x + sign*b, after=a*x + sign*x)
    elif task == "regression":
        op, fix = rng.choice([("<", "<="), ("<=", "<"), (">", ">="), (">=", ">")])
        fragments = [
            f"# m{config}.py\nBASE = {a}",
            f"# m{entry}.py\nfrom m{handler} import allowed",
            f"# m{helper}.py\nfrom m{config} import BASE\ndef limit(n): return BASE * n",
            f"# m{handler}.py\nfrom m{helper} import limit\nEXTRA = {b}\n"
            f"def allowed(v, n): return v {op} limit(n) + EXTRA",
        ]
        relation = {"<": "below", "<=": "at or below", ">": "above", ">=": "at or above"}[fix]
        prompt = (f"m{entry}.py should allow v exactly when it is {relation} the cutoff limit(n) + EXTRA. "
                  f"For n={x}, identify the boundary regression. Return file (filename of the faulty "
                  "comparison), boundary (integer v where behavior changes), observed and required "
                  "(booleans at that v), and operator (corrected comparison symbol as a string).")
        expected = dict(file=f"m{handler}.py", boundary=a*x+b, observed="=" in op,
                        required="=" in fix, operator=fix)
    elif task == "state":
        changes = [rng.randint(-12, 12) for _ in range(6)]
        events = [(100+i, v) for i, v in enumerate([*changes, b])]
        events.insert(4, events[1])
        events.insert(7, events[0])
        fragments = [f"account {entry} opens at {a} credits"] + [
            f"account {entry} events (id, signed change): {events[i:i+3]}" for i in (0, 3, 6)]
        prompt = (f"For account {entry} add a bonus of {x} credits before any events. Process in file "
                  "order. Only the first occurrence of an ID counts, even when declined. Decline "
                  "changes that would make balance negative. Return integer balance, declined, "
                  "duplicates and last (last applied event ID, zero if none).")
        balance, declined, duplicates, last = a+x, 0, 0, 0
        seen = set()
        for event, delta in events:
            if event in seen:
                duplicates += 1
            elif balance + delta < 0:
                declined += 1
            else:
                balance += delta
                last = event
            seen.add(event)
        expected = dict(balance=balance, declined=declined, duplicates=duplicates, last=last)
    elif task == "api":
        if resident:
            # Cross the cap, then change it. The last follow-up remains capped.
            x = b - late - 1 + question
        region = rng.choice(("west", "east", "south"))
        fragments = [
            f"workspace {entry} uses queue {handler} with tenant {a}",
            f"queue {handler} routes to service {helper} in {region}",
            f"service {helper} uses policy {config} and endpoint /v2/jobs",
            f"policy {config} batch cap {b}, preview only",
        ]
        prompt = (f"Construct the arguments for workspace {entry}, requested count {x}. Return method "
                  '(string "POST"), path (endpoint string), and body (object with integer tenant, '
                  "integer service, string region, integer count capped by batch cap, and boolean "
                  "dry_run true for preview). Describe the call as data only.")
        expected = dict(method="POST", path="/v2/jobs",
                        body=dict(tenant=a, service=helper, region=region, count=min(x, b), dry_run=True))
    else:
        raise ValueError("Unknown application fixture")
    return fragments, prompt + RULE, expected


def fixture(plan, count, **changes):
    if not 8 <= count <= 10000:
        raise ValueError("Invalid snapshot size")
    seed = plan["seed"]
    fragments, question, key = example(plan["scenario"], seed, resident=plan.get("resident"), **changes)
    positions = [count//30, count//3, 2*count//3, count-1-count//30]
    rng = random.Random(seed + 500000)
    lines = []
    for i in range(count):
        module = 20000+i
        if plan["scenario"] == "api":
            lines.append(f"workspace {module} uses queue {30000+i} with tenant {rng.randrange(25)}. "
                         f"service {40000+i} uses policy {50000+i} and endpoint /v2/tasks, preview only")
        elif plan["scenario"] == "state":
            noise = [(100+j, rng.randint(-12, 12)) for j in range(3)]
            lines.append(f"account {module} events (id, signed change): {noise}")
        elif plan["scenario"] == "regression":
            lines.append(f"# m{module}.py\nfrom m{30000+i} import limit\nEXTRA = {rng.randrange(25)}\n"
                         "def allowed(v, n): return v <= limit(n) + EXTRA")
        else:
            lines.append(f"# m{module}.py\nfrom m{30000+i} import base\nRATE = {rng.randrange(25)}\n"
                         f"FEE = {rng.randrange(25)}\ndef price(n): return base(n) + FEE")
    for pos, fragment in zip(positions, fragments, strict=True):
        lines[pos] = fragment
    return "\n\n".join([*lines, question]), key, positions


def score(answer, expected):
    """Exact types recursively, so true cannot stand in for 1, even inside tool arguments."""
    try:
        obj = json.loads(answer, object_pairs_hook=workload.unique_object, parse_constant=ollama.reject_constant)
    except (ValueError, RecursionError):
        obj = None

    def shape(value, target):
        if type(value) is not type(target):
            return False
        if isinstance(target, dict):
            return value.keys() == target.keys() and all(shape(value[k], v) for k, v in target.items())
        if isinstance(target, list):
            return len(value) == len(target) and all(shape(x, y) for x, y in zip(value, target))
        return True

    valid = shape(obj, expected)
    hits = {k: isinstance(obj, dict) and shape(obj.get(k), v) and obj[k] == v for k, v in expected.items()}
    return dict(correct=valid and all(hits.values()), schema_valid=valid, field_matches=hits,
                fields_correct=sum(hits.values()), fields_total=len(hits))


def session(plan, first, count_tokens):
    """Render every turn locally before dispatch. History contains only scripted assistant text."""
    count = first["rounds"][-1]["records"]
    turns = []
    original = first["body"]["messages"]
    changes = {}
    for name in TURNS:
        tokens = None
        if name in ("cold", "repeat", "return"):
            messages, key = original, first["expected"]
            tokens = first["prompt_tokens"]
        elif name == "unrelated":
            # A different fixture has a different token density. Size it independently
            # and never inherit the repeated session's main prompt hash.
            spec = dict(plan, seed=plan["seed"]+100000, scenario="api" if plan["scenario"] != "api" else "patch",
                        max_sizing_rounds=4, tolerance_tokens=min(plan["context"]//200,
                                                                plan["target_prompt_tokens"]//100))
            for field in ("fixed_records", "expected_prompt_sha256", "matched_tokens"):
                spec.pop(field, None)
            other = workload.prepare(spec, count_tokens)
            messages, key, tokens = other["body"]["messages"], other["expected"], other["prompt_tokens"]
        elif name in ("follow_up", "follow_up_2"):
            changes["question"] += 2
            _, question, key = example(plan["scenario"], plan["seed"], resident=True, **changes)
            prior = turns[-1]
            messages = [*prior["body"]["messages"],
                        dict(role="assistant", content=json.dumps(prior["expected"])),
                        dict(role="user", content=question)]
        else:
            if name == "question":
                changes = dict(question=3)
            elif name == "late_edit":
                changes["late"] = 4
            elif name == "early_edit":
                changes["early"] = 5
            text, key, _ = fixture(plan, count, **changes)
            messages = [dict(role="user", content=text)]
        body = dict(first["body"], messages=messages)
        if tokens is None:
            tokens = count_tokens(body)
        if (type(tokens) is not int or tokens <= 0
                or tokens + body["max_tokens"] + plan["margin_tokens"] > plan["context"]):
            raise ValueError("Resident turn outside token reserve")
        digest = hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()
        turns.append(dict(case=name, warm=bool(turns), body=body, expected=key,
                          prompt_tokens=tokens, messages_sha256=digest))
    return turns
