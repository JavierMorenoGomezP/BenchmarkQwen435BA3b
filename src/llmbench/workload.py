"""One reproducible incident handoff. No external data or generated code."""

import hashlib
import json
import random
import re

from . import ollama

SERVICES = ("payments", "search", "catalog", "gateway", "shipping", "accounts", "metrics", "orders")
OWNERS = ("indigo", "silver", "cobalt", "jade", "amber", "violet", "coral", "slate")
FIXES = (("rollback", "errors increased after a release"),
         ("restart", "the health probe stopped responding"),
         ("failover", "the primary node lost connectivity"),
         ("resize", "the queue exceeded its capacity"),
         ("reindex", "the lookup index was stale"),
         ("rotate", "the service certificate expired"))

# Only the second English task accepts these explicit, whole-phrase variants.
ACTION_FORMS = {
    "rollback": ("rolling back", "rolled back", "roll back"),
    "restart": ("restarting", "restarted"),
    "failover": ("failing over", "failed over", "fail over"),
    "resize": ("resizing", "resized"),
    "reindex": ("reindexing", "reindexed"),
    "rotate": ("rotating", "rotated"),
}
ACTION_NAMES = {word: name for name, forms in ACTION_FORMS.items() for word in forms}
ACTION_PATTERN = re.compile(r"\b(?:" + "|".join(map(re.escape, ACTION_NAMES)) + r")\b")

TASKS = {
    "code": (
        "Write Python regression checks for lookup(ticket_id), which returns a tuple of "
        "(service, team, minutes, action). Return only 12 unindented Python assert statements, "
        "one per line in the requested order. Use lowercase names and integer minutes. "
        "No trailing punctuation, comments or Markdown. Use this form with the real values.\n"
        'assert lookup("INC-000000") == ("service", "team", 10, "action")'
    ),
    "prose": (
        "Write a shift handover in plain English. Write one complete sentence per incident, "
        "one per line in the requested order. Start each line with its full INC- ID and end with a period. "
        "Describe the recovery in your own words. Include the service, team and action as their exact "
        "lowercase words and the duration in digits followed by minutes. Include each field once. "
        "No other numbers, headings, lists or Markdown."
    ),
    "prose-v2": (
        "Write a shift handover in plain English. Write one complete sentence per incident, "
        "one per line in the requested order. Start each line with its full INC- ID and end with a period. "
        "Describe the recovery in your own words. Use the exact lowercase service and team names, "
        "the duration in digits followed by minutes and one lowercase recovery action. "
        "Use one of these forms for the corresponding action. "
        + ", ".join(" / ".join((key, *forms)) for key, forms in ACTION_FORMS.items())
        + ". Include each field once. No other numbers, headings, lists or Markdown."
    ),
}


def fixture(plan, count):
    """Keep the same target records at evenly spaced positions as distractors grow."""
    if plan.get("phase5") and plan["scenario"] != "audit":
        from . import applications
        return applications.fixture(plan, count)
    if plan.get("scenario"):
        from . import scenarios
        return scenarios.fixture(plan, count)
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
    if plan.get("matrix"):
        minutes = [item["minutes"] for item in expected]
        fields = {f"m{i}": value for i, value in enumerate(minutes, 1)}
        fields.update(total=sum(minutes), spread=max(minutes) - min(minutes),
                      over_90=sum(value > 90 for value in minutes))
        question = ("Use the following incident log to answer the question after the log.\n\n"
                    + "\n".join(entries)
                    + "\n\nUse only the following four incident IDs, in this order.\n"
                    + ", ".join(item["id"] for item in expected)
                    + "\nReturn only a JSON object with seven integer fields. "
                      "m1, m2, m3 and m4 are their respective recovery times in minutes. "
                      "total is the sum of those four times. spread is the largest minus the smallest. "
                      "over_90 counts how many of the four times are strictly greater than 90 minutes. "
                      "No Markdown or other fields.")
        return question, fields, positions
    prompt = ("Prepare an operations handoff from the following closed incident log. "
              "Use only these records. The requested IDs and output format follow the log.\n\n"
              + "\n".join(entries) + "\n\nExtract these incidents in this exact order:\n"
              + ", ".join(item["id"] for item in expected) + "\n")
    if "output_style" in plan:
        return prompt + TASKS[plan["output_style"]], expected, positions
    prompt += ('Return only a JSON array with one object per requested ID. Each object must have '
                'exactly these keys: "id", "service", "team", "minutes", "action". '
                'Copy the full INC- ID and the lowercase service, team and action names exactly. '
                'Use an integer for minutes. No commentary or Markdown.')
    return prompt, expected, positions


def request_data(plan, count):
    prompt, expected, positions = fixture(plan, count)
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    if "fixed_records" in plan and digest != plan["expected_prompt_sha256"]:
        raise RuntimeError("Regenerated prompt differs from the pinned workload")
    body = {**plan["body"], "messages": [{"role": "user", "content": prompt}]}
    return dict(body=body, expected=expected, positions=positions, prompt_sha256=digest)


def prepare(plan, count_tokens):
    """Bounded local formatting/tokenization only. A failed operation is never retried."""
    target = plan["target_prompt_tokens"]
    count = plan.get("fixed_records", plan.get("initial_records", target // 32))
    rounds = []
    for _ in range(plan["max_sizing_rounds"]):
        data = request_data(plan, count)
        tokens = count_tokens(data["body"])
        if type(tokens) is not int or tokens <= 0:
            raise ValueError("Invalid rendered token count")
        rounds.append({"records": count, "tokens": tokens})
        if "fixed_records" in plan and abs(tokens - target) > plan["tolerance_tokens"]:
            raise RuntimeError(f"Fixed input rendered as {tokens} tokens. Expected {target} "
                               f"± {plan['tolerance_tokens']}. No chat sent")
        if abs(tokens - target) <= plan["tolerance_tokens"]:
            if tokens + data["body"]["max_tokens"] + plan["margin_tokens"] > plan["context"]:
                raise ValueError("Insufficient output reserve")
            return dict(data, prompt_tokens=tokens, rounds=rounds)
        count = round(count * target / tokens)
    raise RuntimeError("Prompt outside target range. No chat sent")


def unique_object(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate JSON field")
    return obj


def assertion_matches(line, target):
    """Match only the requested literal assertion. Never evaluate generated Python."""
    def quoted(key):
        value = re.escape(target[key])
        return f"(?:'{value}'|\"{value}\")"

    fields = [quoted("service"), quoted("team"), str(target["minutes"]), quoted("action")]
    values = r"[ \t]*,[ \t]*".join(fields)
    pattern = (rf"assert[ \t]+lookup[ \t]*\([ \t]*{quoted('id')}[ \t]*\)[ \t]*"
               rf"==[ \t]*\([ \t]*{values}[ \t]*\)")
    return re.fullmatch(pattern, line) is not None


def sentence_matches(line, target):
    """Check factual markers, not style, grammar or semantic entailment."""
    if not line.startswith(target["id"]) or not line.endswith("."):
        return False
    body = line[len(target["id"]):]
    if (not re.match(r"[ ,:—-]", body) or "." in body[:-1]
            or re.findall(r"\d+", body) != [str(target["minutes"])]
            or not re.search(rf"(?<![\w+−-]){target['minutes']} minutes\b", body)):
        return False
    known = set(SERVICES + OWNERS) | {action for action, _ in FIXES}
    fields = [word for word in re.findall(r"\w+", body) if word.lower() in known]
    return sorted(fields) == sorted(target[k] for k in ("service", "team", "action"))


def prose_matches(line, target):
    """Keep the original field checks after normalizing a single positive action."""
    normalized = ACTION_PATTERN.sub(lambda match: ACTION_NAMES[match[0]], line)
    if re.search(rf"(?:\b(?:not|no|never|without|instead of|unsuccessful|failed to)|n't) "
                 rf"(?:(?:a|an|the|using|performing) )?{target['action']}\b", normalized, re.I):
        return False
    return sentence_matches(normalized, target)


def score(answer, expected, style="json"):
    if style != "json":
        check = {"code": assertion_matches, "prose": sentence_matches, "prose-v2": prose_matches}[style]
        lines = [line.rstrip() for line in answer.splitlines() if line.strip()]
        valid = len(lines) == len(expected)
        matches = [valid and check(lines[i], target) for i, target in enumerate(expected)]
        result = dict(correct=all(matches), records_correct=sum(matches), records_total=len(expected),
                      record_matches=matches, valid_line_count=valid, output_style=style)
        if style == "prose-v2":
            result["literal_records"] = sum(ok and sentence_matches(lines[i], target)
                                             for i, (ok, target) in enumerate(zip(matches, expected)))
        return result
    try:
        rows = json.loads(answer, object_pairs_hook=unique_object, parse_constant=ollama.reject_constant)
    except (ValueError, RecursionError):
        rows = None
    valid = isinstance(rows, list) and len(rows) == len(expected)
    matches = [valid and row == target and type(row["minutes"]) is int
               for row, target in zip(rows if valid else [None] * len(expected), expected)]
    return {"correct": all(matches), "records_correct": sum(matches), "records_total": len(expected),
            "record_matches": matches, "valid_array_length": valid}
