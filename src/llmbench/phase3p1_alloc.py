"""Phase 3 Part 1 · Verify allocation prerequisites in increasing window order."""

from . import evidence
from .profile import ALLOCATION_CONTEXTS, llama_preview


def plan(context, prior_repeat):
    """Check prior records only. Never dispatch earlier sizes to fill a gap."""
    previous = None
    for size in ALLOCATION_CONTEXTS:
        plan = llama_preview("installed", context=size)
        plan["prior_repeat"] = prior_repeat
        if previous is not None:
            plan["prior_allocation"] = previous
        if size == context:
            return plan
        previous = evidence.passing_smoke(plan, scaling=True)
    raise ValueError("Unsupported allocation size")
