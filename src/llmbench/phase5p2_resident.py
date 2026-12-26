"""Phase 5 Part 2 · Compare nine turns with edits, follow-ups and a topic switch."""

import hashlib
import json
from statistics import median

from . import workload
from .phase5_tasks import Trial, fixture, example

# One session per task and input size. Session 11 covers the missed 24K boundary direction.
SESSIONS = (("patch", 8), ("state", 24), ("regression", 48), ("api", 8), ("patch", 24),
            ("state", 48), ("regression", 8), ("api", 24), ("patch", 48), ("api", 48),
            ("regression", 24), ("state", 8))

TURNS = ("cold", "repeat", "question", "late_edit", "early_edit",
         "follow_up", "follow_up_2", "unrelated", "return")


def trials(effort):
    for index, (task, size) in enumerate(SESSIONS):
        yield Trial(2, 1, task, 550000 + index, size, effort)


def prepare(plan, first, count_tokens):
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
            _, question, key = example(plan["scenario"], plan["seed"], resident=True,
                                       revised=plan.get("revised", False), **changes)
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


def summarize(rows, chats, summary):
    summary["diagnostic_only"] = True
    summary["profile"] = rows[0]["trial"]["effort"]
    summary["perfect_sessions"] = sum(r["correct"] for r in rows)
    summary["repeat_identical"] = sum(r["repeat_identical"] for r in rows)
    summary["return_identical"] = sum(r["return_identical"] for r in rows)
    summary["stale_answers"] = sum(len(r["stale_answers"]) for r in rows)
    summary["longest_resident_s"] = max(r["resident_s"] for r in rows)
    summary["turns"] = {}
    for name in TURNS:
        group = [c for c in chats if c["case"] == name]
        summary["turns"][name] = dict(n=len(group), exact=sum(c["correct"] for c in group),
            median_cached=median(c["cached_tokens"] for c in group),
            median_first_visible_s=median(c["first_visible_s"] for c in group),
            median_request_s=median(c["elapsed_s"] for c in group))
    return summary
