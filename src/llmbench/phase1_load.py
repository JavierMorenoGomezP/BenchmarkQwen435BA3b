"""Phase 1 · Select the initial 4K request for the installed engine."""

from . import profile


def plan(engine, weights):
    if engine == "llama.cpp":
        return profile.llama_preview(weights)
    return profile.smoke_preview()
