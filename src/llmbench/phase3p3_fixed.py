"""Phase 3 Part 3 · Compare five windows with identical input."""

import json

from . import evidence, phase2_repeat, phase3p2_fill, profile, workload


def fixed_input(context):
    """Same prompt, response budget and runtime as the 16K pilot at each size."""
    plan = phase3p2_fill.preview(context)
    plan.update(fixed_records=368, target_prompt_tokens=12292, tolerance_tokens=0, max_sizing_rounds=1,
                expected_prompt_sha256="bf15da33e479f1296d6d56f3c8e9682650f03e2346da5c6d577a3af0a9ca91e4",
                prerequisite="Verified workload series through 128K and exact 16K input")
    return plan


def plans(five):
    windows = profile.COMPARISON_WINDOWS
    return [fixed_input(size) for size in (windows if five else windows[:1])]


def preview():
    plan = fixed_input(profile.COMPARISON_WINDOWS[0])
    return {"offline": True, "engine": "llama.cpp", "weights": "installed",
            "windows": profile.COMPARISON_WINDOWS, "input_tokens": plan["target_prompt_tokens"],
            "records": plan["fixed_records"], "prompt_sha256": plan["expected_prompt_sha256"],
            "gpu_layers": plan["gpu_layers"], "placement": plan["placement"],
            "max_output_tokens": profile.WORKLOAD_OUTPUT, "thinking": False,
            "max_chats_per_worker": 1, "max_seconds": profile.COMPARISON_SECONDS,
            "condition": "Verified original workload series, fresh worker per window, stop on any failure"}


def references(*, prose_review=None):
    """Verify the original series and regenerate the source. Never execute saved requests."""
    repeat = phase2_repeat.preview()
    repeat["prior_smoke"] = evidence.passing_smoke(profile.llama_preview())
    prior = evidence.passing_smoke(repeat)
    ids = {}
    for context in profile.WORKLOAD_CONTEXTS:
        ids[context] = evidence.passing_smoke(phase3p2_fill.plan_for(context, prior, prose_review=prose_review))
    directory = next(path for path in evidence.runs() if path.name == ids[16384])
    saved = json.loads((directory / "workload.json").read_text())
    result = json.loads((directory / "result.json").read_text())
    plan = fixed_input(16384)
    generated = workload.request_data(plan, plan["fixed_records"])
    tokens = plan["target_prompt_tokens"]
    response = result["response"]
    if (any(saved.get(key) != value for key, value in generated.items())
            or result["input"]["prompt_sha256"] != generated["prompt_sha256"]
            or saved.get("prompt_tokens") != tokens or response["prompt_tokens"] != tokens
            or response["evaluated_prompt_tokens"] != tokens or response["cached_tokens"] != 0
            or response["reasoning_seen"] or not workload.score(response["answer"], generated["expected"])["correct"]):
        raise RuntimeError("Cannot verify the exact 16K source workload")
    return prior, ids
