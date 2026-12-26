"""Phase 3 Part 9 · Retest English summaries with the revised action vocabulary."""

from . import phase3p7_mtp


def plans():
    return phase3p7_mtp.plans("prose-v2")


def preview():
    cases = plans()
    return dict(phase3p7_mtp.preview(), max_chats=len(cases), draft_max_in_order=[p["draft_max"] for p in cases],
                task=cases[0]["fixture"], scoring=cases[0]["scoring"], prerequisite=cases[0]["prerequisite"],
                target_prompt_tokens=cases[0]["target_prompt_tokens"], tolerance_tokens=cases[0]["tolerance_tokens"])
