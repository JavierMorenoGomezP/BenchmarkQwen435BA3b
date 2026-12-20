"""One reproducible incident handoff. No external data or generated code."""

import hashlib
import json
import random

from . import ollama

SERVICES = ("payments", "search", "catalog", "gateway", "shipping", "accounts", "metrics", "orders")
OWNERS = ("indigo", "silver", "cobalt", "jade", "amber", "violet", "coral", "slate")
FIXES = (("rollback", "errors increased after a release"),
         ("restart", "the health probe stopped responding"),
         ("failover", "the primary node lost connectivity"),
         ("resize", "the queue exceeded its capacity"),
         ("reindex", "the lookup index was stale"),
         ("rotate", "the service certificate expired"))


def fixture(plan, count):
    """Keep the same target records at evenly spaced positions as distractors grow."""
    rng = random.Random(plan["seed"])
    n = plan["target_records"]
    if not n <= count <= 5000:
        raise ValueError("Invalid fixture size")
    positions = [(2 * i + 1) * count // (2 * n) for i in range(n)]
    ids = rng.sample(range(100000, 1000000), 5000)
    entries, expected = [None] * count, []
    order = positions + [i for i in range(count) if i not in positions]
    for index, position in enumerate(order):
        ticket = f"INC-{ids[index]}"
        service, team = rng.choice(SERVICES), rng.choice(OWNERS)
        minutes = rng.randint(3, 180)
        action, issue = rng.choice(FIXES)
        entries[position] = (f"{ticket} | {service} | {issue}. Team {team} restored service "
                             f"after {minutes} minutes. Action: {action}.")
        if index < n:
            expected.append(dict(id=ticket, service=service, team=team, minutes=minutes, action=action))
    prompt = ("Prepare an operations handoff from the following closed incident log. "
              "Use only these records. The requested IDs and output format follow the log.\n\n"
              + "\n".join(entries) + "\n\nExtract these incidents in this exact order:\n"
              + ", ".join(item["id"] for item in expected)
              + '\nReturn only a JSON array with one object per requested ID. Each object must have '
                'exactly these keys: "id", "service", "team", "minutes", "action". '
                'Copy the full INC- ID and the lowercase service, team and action names exactly. '
                'Use an integer for minutes. No commentary or Markdown.')
    return prompt, expected, positions


def prepare(plan, count_tokens):
    """Bounded local formatting/tokenization only. A failed operation is never retried."""
    target = plan["target_prompt_tokens"]
    count = target // 32
    rounds = []
    for _ in range(plan["max_sizing_rounds"]):
        prompt, expected, positions = fixture(plan, count)
        body = {**plan["body"], "messages": [{"role": "user", "content": prompt}]}
        tokens = count_tokens(body)
        if type(tokens) is not int or tokens <= 0:
            raise ValueError("Invalid rendered token count")
        rounds.append({"records": count, "tokens": tokens})
        if abs(tokens - target) <= plan["tolerance_tokens"]:
            if tokens + body["max_tokens"] + plan["margin_tokens"] > plan["context"]:
                raise ValueError("Insufficient output reserve")
            return dict(body=body, expected=expected, positions=positions, prompt_tokens=tokens,
                        prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(), rounds=rounds)
        count = round(count * target / tokens)
    raise RuntimeError("Prompt outside target range. No chat sent")


def unique_object(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate JSON field")
    return obj


def score(answer, expected):
    try:
        rows = json.loads(answer, object_pairs_hook=unique_object, parse_constant=ollama.reject_constant)
    except (ValueError, RecursionError):
        rows = None
    valid = isinstance(rows, list) and len(rows) == len(expected)
    matches = [valid and row == target and type(row["minutes"]) is int
               for row, target in zip(rows if valid else [None] * len(expected), expected)]
    return {"correct": all(matches), "records_correct": sum(matches), "records_total": len(expected),
            "record_matches": matches, "valid_array_length": valid}
