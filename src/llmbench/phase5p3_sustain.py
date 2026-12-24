"""Phase 5 Part 3 · Measure the same resident worker through three cycles and long idle periods."""

import hashlib
import json
from statistics import median

from . import workload
from .phase5_tasks import Trial, fixture

CYCLE = ("short", "long", "late_edit", "early_edit", "boundary", "after_idle")
OFFSETS = (0, 120, 240, 360, 480, 780)
TURNS = tuple(f"cycle{cycle}_{name}" for cycle in range(1, 4) for name in CYCLE)


def trials(effort):
    yield Trial(3, 1, "api", 570000, 8, effort)


def prepare(plan, first, count_tokens):
    """Keep the text and order identical across three cycles on the same worker."""
    def sized_input(task, size, offset):
        spec = dict(plan, scenario=task, seed=plan["seed"] + offset,
                    target_prompt_tokens=size, tolerance_tokens=min(plan["context"]//200, size//100),
                    initial_records=size//38)
        return spec, workload.prepare(spec, count_tokens)

    spec, long = sized_input("patch", 49152, 1)
    _, boundary = sized_input("regression", 24576, 2)
    edits = []
    for early in (0, 5):
        text, key, _ = fixture(spec, long["rounds"][-1]["records"], early=early, late=4)
        body = dict(long["body"], messages=[dict(role="user", content=text)])
        tokens = count_tokens(body)
        if (type(tokens) is not int or abs(tokens - spec["target_prompt_tokens"]) > spec["tolerance_tokens"]
                or tokens + body["max_tokens"] + plan["margin_tokens"] > plan["context"]):
            raise ValueError("Sustained edit outside token reserve")
        edits.append(dict(body=body, expected=key, prompt_tokens=tokens))
    cycle = (first, long, *edits, boundary, boundary)
    turns = []
    for i, name in enumerate(TURNS):
        round_id, index = divmod(i, len(cycle))
        data = cycle[index]
        messages = data["body"]["messages"]
        turns.append(dict(case=name, warm=bool(i), body=data["body"], expected=data["expected"],
                          prompt_tokens=data["prompt_tokens"], earliest_s=900*round_id + OFFSETS[index],
                          min_idle_s=240 if CYCLE[index] == "after_idle" else 0,
                          messages_sha256=hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()))
    return turns


def summarize(rows, chats, summary):
    cycles = []
    width = len(CYCLE)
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
