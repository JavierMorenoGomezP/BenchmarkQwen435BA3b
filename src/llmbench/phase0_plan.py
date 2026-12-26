"""Phase 0 · Preview one initial request or a proposed allocation without I/O."""

from . import profile


def preview(engine, weights, context):
    if engine == "llama.cpp":
        return profile.llama_preview(weights, context=context)
    return profile.smoke_preview()
