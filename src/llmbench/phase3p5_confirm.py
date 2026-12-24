"""Phase 3 Part 5 · Confirm GPU layer placement at 32K and 128K."""

from . import phase3p2_fill, phase3p4_layers, profile, workload


def plans():
    cases = []
    order = phase3p4_layers.placement_order(37)
    for context, records, seeds in profile.CONFIRMATION_CASES:
        for index, seed in enumerate(seeds):
            source = dict(phase3p2_fill.preview(context), seed=seed)
            digest = workload.request_data(source, records)["prompt_sha256"]
            for layers in order[2 * index:2 * index + 2]:
                plan = phase3p2_fill.preview(context)
                phase3p4_layers.set_placement(plan, layers, 37)
                plan.update(confirmation=True, candidate=37, seed=seed, fixed_records=records,
                            max_sizing_rounds=1, expected_prompt_sha256=digest,
                            prerequisite="Verified 35/36 series and qualifying 35/37 result")
                cases.append(plan)
    return cases


def preview():
    cases = plans()
    return dict(offline=True, engine="llama.cpp", weights="installed", thinking=False,
                speculative_decoding=False, max_chats=len(cases), max_seconds=profile.COMPARISON_SECONDS,
                max_output_tokens=profile.WORKLOAD_OUTPUT, target_input_percent=75, tolerance_points=1,
                windows=[dict(context=context, incidents=count, seeds=seeds,
                              gpu_layers_in_order=phase3p4_layers.placement_order(37))
                         for context, count, seeds in profile.CONFIRMATION_CASES],
                condition="One fresh worker per chat. Stop on any warning, failure or uncertain release",
                selection="37 needs two pair wins and at least 5% lower median latency at each window")


def match_pair(plan, first):
    """Pin the second worker to the exact rendered count measured by its partner."""
    if (first["prompt_sha256"] != plan["expected_prompt_sha256"] or first["seed"] != plan["seed"]
            or first["context"] != plan["context"] or first["gpu_layers"] == plan["gpu_layers"]
            or abs(first["prompt_tokens"] - plan["target_prompt_tokens"]) > plan["tolerance_tokens"]):
        raise RuntimeError("Mismatched confirmation pair")
    plan.update(target_prompt_tokens=first["prompt_tokens"], tolerance_tokens=0)


def evaluate(rows):
    expected = plans()
    if len(rows) != len(expected):
        raise RuntimeError("Incomplete placement confirmation")
    for i, (row, plan) in enumerate(zip(rows, expected)):
        if i % 2:
            match_pair(plan, rows[i - 1])
        if (row["context"] != plan["context"] or row["observed_gpu_layers"] != plan["gpu_layers"]
                or row["gpu_layers"] != plan["gpu_layers"] or row["seed"] != plan["seed"]
                or row["prompt_sha256"] != plan["expected_prompt_sha256"]
                or abs(row["prompt_tokens"] - plan["target_prompt_tokens"]) > plan["tolerance_tokens"]
                or row["records_correct"] != plan["target_records"] or row["cached_tokens"] != 0):
            raise RuntimeError("Invalid confirmation measurements")
    windows = {}
    for context, _, _ in profile.CONFIRMATION_CASES:
        group = [r for r in rows if r["context"] == context]
        screen = phase3p4_layers.evaluate(group, 37)
        screen["qualified"] = phase3p4_layers.qualifies(screen, 37)
        screen["decision"] = "37 confirmed" if screen["qualified"] else "Keep 35"
        windows[str(context)] = screen
    selected = 37 if all(s["qualified"] for s in windows.values()) else 35
    return dict(windows=windows, selected_gpu_layers=selected,
                decision=f"Use {selected} GPU layers as the ROCm baseline for the next stage")
