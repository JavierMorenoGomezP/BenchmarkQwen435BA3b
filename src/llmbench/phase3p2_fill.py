"""Phase 3 Part 2 · Fill each context to three quarters with an incident log."""

from . import evidence, phase3p1_alloc
from .profile import WORKLOAD_CONTEXTS, WORKLOAD_OUTPUT, llama_preview


def preview(context):
    """The exact synthetic body is sized by the pinned worker before the single chat."""
    if context not in WORKLOAD_CONTEXTS:
        raise ValueError("Unsupported workload window")
    plan = llama_preview(context=context)
    del plan["expected_text"]
    del plan["body"]["messages"]
    plan["body"]["max_tokens"] = WORKLOAD_OUTPUT
    plan.update(experiment="workload", fixture="incident-handoff-v1", seed=73411,
                target_prompt_tokens=context * 3 // 4, tolerance_tokens=context // 100,
                margin_tokens=512, target_records=12, max_sizing_rounds=4, sizing_seconds=30,
                task="Extract 12 incident records from across a synthetic log into an ordered JSON array",
                prerequisite="Verified 16K allocation and all preceding workload sizes",
                scoring="All 12 records and fields exact, in order, normal stop and verified recovery")
    return plan


def plan_for(context, prior_repeat, *, prose_review=None):
    anchor = evidence.passing_smoke(phase3p1_alloc.plan(WORKLOAD_CONTEXTS[0], prior_repeat))
    previous = None
    for size in WORKLOAD_CONTEXTS:
        plan = preview(size)
        plan.update(prior_allocation=anchor, prior_workload=previous)
        if size == context:
            return plan
        previous = evidence.passing_smoke(plan, scaling=True, prose_review=prose_review)
    raise ValueError("Unsupported workload size")
