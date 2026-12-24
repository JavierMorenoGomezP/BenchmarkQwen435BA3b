"""Phase 5 · Deterministic application tasks and strict JSON scoring."""

from dataclasses import dataclass
import json
import random

from . import ollama, workload

TASKS = ("patch", "regression", "state", "api")
COMPARISONS = (("<", "<="), ("<=", "<"), (">", ">="), (">=", ">"))
SCHEMAS = {
    "patch": "file (string), replacement (string), before (integer), after (integer)",
    "regression": "file (string), boundary (integer), observed (boolean), required (boolean), operator (string)",
    "state": "balance (integer), declined (integer), duplicates (integer), last (integer)",
    "api": "method (string), path (string), body (object containing only tenant (integer), service (integer), "
           "region (string), count (integer), dry_run (boolean))",
}
RULE = (" Return exactly one bare JSON object, starting with { and ending with }. "
        "Use only the requested keys and literal JSON types. No Markdown or commentary.")


def example(task, seed, *, early=0, late=0, question=0, resident=False, revised=False):
    """Four relevant source fragments, a question and its independently computed key."""
    rng = random.Random(seed)
    entry, handler, config, helper = rng.sample(range(10000, 20000), 4)
    a, b, x = (rng.randint(3, 17) for _ in range(3))
    if revised and task == "patch":
        # Pick the same base value for every turn, distinct from both fee versions
        # even after changing the question or appending either follow-up.
        while any(x + offset in (b, b + 4) for offset in (0, 3, 5, 7)):
            x = x % 17 + 1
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
        if revised:
            prompt = (f"Start at m{entry}.py and follow the import of price. For price({x}), change "
                      f"only the FEE assignment to {x}. Keep the arithmetic operator. Return the file "
                      "that defines FEE, the replacement line with spaces around =, and the integer "
                      "results before and after this change.")
        sign = 1 if op == "+" else -1
        expected = dict(file=f"m{handler}.py", replacement=f"FEE = {x}",
                        before=a*x + sign*b, after=a*x + sign*x)
    elif task == "regression":
        op, fix = COMPARISONS[seed % 4] if revised else rng.choice(COMPARISONS)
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
        if revised:
            prompt = (f"Follow the import of allowed from m{entry}.py. For n={x}, set boundary to "
                      "limit(n) + EXTRA. Evaluate v equal to boundary. Return the file defining allowed. "
                      "For observed, evaluate the CURRENT comparison in that file before any edits. "
                      f"For required, evaluate the SPECIFICATION instead: accept v exactly when it is "
                      f"{relation} the cutoff. Return the replacement comparison symbol as operator.")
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
    if revised:
        prompt += f" Exact JSON keys and types are {SCHEMAS[task]}."
    return fragments, prompt + RULE, expected


def fixture(plan, count, **changes):
    if not 8 <= count <= 10000:
        raise ValueError("Invalid snapshot size")
    seed = plan["seed"]
    fragments, question, key = example(plan["scenario"], seed, resident=plan.get("resident"),
                                       revised=plan.get("revised", False), **changes)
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


BUDGET = {"low": 4, "xhigh": 8}
MANDATORY = ("regression", "api")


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
