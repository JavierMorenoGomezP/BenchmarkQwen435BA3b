"""Deterministic application tasks. No execution of generated text."""

import random

from . import workload

TARGETS = {"ledger": 16, "trace": 22, "export": 96}


def dependencies(seed, count, positions):
    """Five files in a synthetic Python package, with unrelated modules between them."""
    rng = random.Random(seed)
    entry, worker, config, policy, helper = rng.sample(range(10000, 20000), 5)
    batch, retries, base, extra = (rng.randint(2, 25) for _ in range(4))
    sources = {
        entry: f"from m{worker} import dispatch\nresult = dispatch({batch})",
        worker: (f"from m{config} import RETRIES\nfrom m{helper} import cost\n"
                 "def dispatch(n): return cost(n) * (1 + RETRIES)"),
        config: f"RETRIES = {retries}",
        policy: f"RATE = {base}\nFEE = {extra}",
        helper: f"from m{policy} import RATE, FEE\ndef cost(n): return RATE * n + FEE",
    }
    files = list(sources.items())
    rng.shuffle(files)
    at = dict(zip(positions, files, strict=True))
    lines = []
    for i in range(count):
        if i in at:
            module, code = at[i]
        else:
            module = 20000 + i
            code = (f"RATE = {rng.randrange(30)}\nFEE = {rng.randrange(30)}\n"
                    f"RETRIES = {rng.randrange(30)}\ndef cost(n): return RATE * n + FEE")
        lines.append(f"# m{module}.py\n{code}")
    expected = dict(worker=worker, policy=policy, retries=retries, rate=base, fee=extra,
                    result=(base * batch + extra) * (1 + retries),
                    after=(base * batch + extra + 1) * (1 + retries))
    question = (f"Follow imports from m{entry}.py. Give the numeric module IDs (omit m) for the "
                "module defining dispatch and the module defining its RATE, as worker and policy. "
                "Report retries, rate, fee, result and after (result if the imported FEE increases "
                "by one before startup). Return only JSON with exactly these integer keys: "
                + ", ".join(expected) + ".")
    return "\n\n".join(lines + [question]), expected, positions


def audit(plan, count, positions):
    """Keep the same incident IDs and facts when adding noise or requesting a subset."""
    rng = random.Random(plan["seed"])
    ids = rng.sample(range(100000, 1000000), 10000)
    extras = iter(ids[len(positions):])
    ids = ids[:len(positions)]
    selected = dict(zip(positions, enumerate(ids, 1), strict=True))
    first, last = plan["audit_range"]
    expected, records = {}, []
    filler = random.Random(plan["seed"] + 1000000)
    for i in range(count):
        rank, ticket = selected[i] if i in selected else (0, next(extras))
        source = rng if rank else filler
        service, team = source.choice(workload.SERVICES), source.choice(workload.OWNERS)
        action, cause = source.choice(workload.FIXES)
        duration = source.randint(2, 360)
        key = f"INC-{ticket}"
        records.append(f"{key} | audit={rank:03} | {service} | {cause}. Team {team} restored service "
                       f"after {duration} minutes. Action: {action}.")
        if first <= rank <= last:
            expected[key] = [service, team, duration, action]
    question = (f"Extract incidents with audit numbers {first:03} through {last:03} inclusive. "
                "Ignore all other rows including audit=000. Return only one JSON object with the "
                "exact INC- IDs as keys and [service, team, minutes, action] as each value. "
                "Use lowercase strings and integer minutes. No commentary or Markdown.")
    if plan.get("fixture") == "audit-ranges-v2":
        question += (f" Include exactly {last-first+1} IDs, one per requested audit number. "
                     "Check for missing numbers before answering. Start with { and end with }.")
    if plan.get("phase5"):
        question += (" Include exactly 96 IDs. Return just the bare team name, for example "
                     "'coral' instead of 'team coral'. Start with { and end with }.")
    return "\n".join(records + [question]), expected, positions


def fixture(plan, count):
    task = plan["scenario"]
    n = plan["target_records"] if plan.get("mega3_part") or plan.get("phase5") else TARGETS[task]
    if not n <= count <= (10000 if plan.get("mega3_part") else 5000):
        raise ValueError("Invalid scenario size")
    rng = random.Random(plan["seed"])
    positions = [(2*i + 1) * count // (2*n) for i in range(n)]
    if task == "imports":
        text, expected, positions = dependencies(plan["seed"], count, positions)
        if plan.get("fixture") == "imports-v2":
            text += (" A program will parse your entire response as one JSON object. "
                     "Start with { and end with }. No Markdown, code fences, backticks or commentary.")
        return text, expected, positions
    if task == "audit":
        if plan.get("phase5"):
            rng.shuffle(positions)
        return audit(plan, count, positions)
    selected = set(positions)
    if task == "export":
        ids = rng.sample(range(100000, 1000000), count)
        records, expected = [], {}
        for i, ticket in enumerate(ids):
            key = f"INC-{ticket}"
            service, team = rng.choice(workload.SERVICES), rng.choice(workload.OWNERS)
            action, cause = rng.choice(workload.FIXES)
            duration = rng.randint(2, 360)
            flag = "yes" if i in selected else "no"
            records.append(f"{key} | audit={flag} | {service} | {cause}. Team {team} restored service "
                           f"after {duration} minutes. Action: {action}.")
            if i in selected:
                expected[key] = [service, team, duration, action]
        question = ("Export every audit=yes incident and exclude audit=no. There are 96 audited incidents. "
                    "Return a single JSON object keyed by the exact incident IDs. Each value must be the "
                    "four-element array [service, team, minutes, action], with three lowercase strings and "
                    "an integer for minutes. Include every audited ID once. No prose or Markdown.")
    else:
        account = rng.randrange(1000, 9000)
        records = []
        if task == "ledger":
            batch = [(i, rng.choice((-31, -23, -11, -9, 7, 13, 19))) for i in range(n)]
            for dest, src in ((4, 1), (10, 3), (14, 8)):
                batch[dest] = batch[src]
            stock = lowest = rng.randint(25, 50)
            initial = stock
            seen = set()
            rejected = duplicates = 0
            for key, delta in batch:
                if key in seen:
                    duplicates += 1
                    continue
                seen.add(key)
                if stock + delta < 0:
                    rejected += 1
                else:
                    stock += delta
                    lowest = min(lowest, stock)
            expected = dict(first_delta=batch[0][1], last_delta=batch[-1][1], final_stock=stock,
                            minimum_stock=lowest, rejected=rejected, duplicates=duplicates)
            question = (f"For warehouse {account} only, start with {initial} units. Read signed deltas in log "
                        "order. Only the first occurrence of each event ID counts, even when rejected. Count "
                        "each later occurrence as a duplicate. Reject a first occurrence that would make stock "
                        "negative, leaving stock unchanged. Include initial stock in the minimum. Report first "
                        "and last raw deltas before filtering, final and minimum stock and the two counts.")
        else:
            batch = [(i, rng.randrange(1, 9)) for i in range(n)]
            cache = []
            hits = evictions = 0
            for _, key in batch:
                if key in cache:
                    hits += 1
                    cache.remove(key)
                elif len(cache) == 4:
                    cache.pop(0)
                    evictions += 1
                cache.append(key)
            expected = dict(first_key=batch[0][1], last_key=batch[-1][1], hits=hits,
                            misses=n-hits, evictions=evictions, oldest=cache[0], newest=cache[-1])
            question = (f"Trace this Python cache for tenant {account} only. Use its keys in log order. "
                        "Report first and last input keys, hits, misses, evictions and final oldest and newest keys.\n"
                        "cache = []\nhits = misses = evictions = 0\nfor k in keys:\n"
                        "    if k in cache:\n        hits += 1\n        cache.remove(k)\n"
                        "    else:\n        misses += 1\n        if len(cache) == 4:\n"
                        "            cache.pop(0)\n            evictions += 1\n    cache.append(k)\n"
                        "oldest, newest = cache[0], cache[-1]\n")
        target = iter(batch)
        for i in range(count):
            if i in selected:
                who = account
                event, value = next(target)
            else:
                who = account + rng.randint(1, 99)
                event, value = rng.randrange(100), rng.randint(-40, 40) if task == "ledger" else rng.randrange(1, 9)
            detail = (f"warehouse={who} event=E{event:03} delta={value:+d}" if task == "ledger"
                      else f"tenant={who} request=R{event:03} key={value}")
            records.append(f"seq={i:05} | {detail} | source={rng.choice(workload.SERVICES)} | status=recorded")
        question += (" Return only a JSON object with exactly these integer fields: "
                     + ", ".join(expected) + ". No Markdown or other fields.")
    message = "Use this ordered application log to answer the question after it.\n\n"
    return message + "\n".join(records) + "\n\n" + question, expected, positions
