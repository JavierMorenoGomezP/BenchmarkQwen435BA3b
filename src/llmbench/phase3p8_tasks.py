"""Phase 3 Part 8 · Compare drafting on Python assertions and English summaries."""

from . import phase3p7_mtp


def plans():
    return phase3p7_mtp.plans("code") + phase3p7_mtp.plans("prose")


def preview():
    cases = plans()
    return dict(phase3p7_mtp.preview(), max_chats=len(cases), draft_max_in_order=[p["draft_max"] for p in cases],
                tasks=["Python lookup assertions", "English incident summaries"],
                target_prompt_tokens=cases[0]["target_prompt_tokens"], tolerance_tokens=cases[0]["tolerance_tokens"],
                condition="Require qualifying JSON MTP screen. Stop on any warning, verification error or uncertain release")
