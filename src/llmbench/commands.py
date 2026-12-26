"""Public phase names and their stable action and part identifiers."""

# Keep the original action names for existing scripts and evidence readers.
ACTIONS = {
    "phase0_plan": "dry-run",
    "phase0_check": "preflight",
    "phase1_load": "smoke",
    "phase2_repeat": "repeat",
    "phase3p1_alloc": "smoke",
    "phase3p2_fill": "workload",
    "phase3p3_fixed": "compare",
    "phase3p4_layers": "placement",
    "phase3p5_confirm": "confirm",
    "phase3p6_backend": "backend",
    "phase3p7_mtp": "mtp",
    "phase3p8_tasks": "mtp-tasks",
    "phase3p9_prose": "mtp-prose",
    "phase4_pilot": "thinking",
    "phase4m1_matrix": "mega",
    "phase4m2_mix": "mega2",
    "review": "review",
}

PARTS = {
    "phase4m3p1_context": ("mega3", 1),
    "phase4m3p2_memory": ("mega3", 2),
    "phase4m3p3_budget": ("mega3", 3),
    "phase4m3p3bis_json": ("mega3", "3bis"),
    "phase4m3p4_192k": ("mega3", 4),
    "phase4m3p5_256k": ("mega3", 5),
    "phase4m3p6_export": ("mega3", 6),
    "phase5p1_accuracy": ("phase5", 1),
    "phase5p1bis_recheck": ("phase5", "1bis"),
    "phase5p2_resident": ("phase5", 2),
    "phase5p3_sustain": ("phase5", 3),
}


def help_text():
    names = [*ACTIONS, *PARTS]
    lines = ["Commands by phase"]
    for phase in range(6):
        group = [name for name in names if name.startswith(f"phase{phase}")]
        for i in range(0, len(group), 3):
            lines.append("  " + "  ".join(group[i:i+3]))
    lines.extend(["  review", "", "Preview consecutive parts together",
                  "  python3 -m llmbench phase5p2_resident phase5p3_sustain"])
    return "\n".join(lines)


def select(parser, args, initial_context):
    """Normalize once. The phase planner validates the exact sequence and limits."""
    names = vars(args).pop("commands")
    first = names[0]
    if first in PARTS:
        if args.parts:
            parser.error("Use named commands or legacy part flags separately")
        args.action = PARTS[first][0]
        if any(name not in PARTS or PARTS[name][0] != args.action for name in names):
            parser.error("Only parts of the same campaign can run together")
        args.parts = [PARTS[name][1] for name in names]
        return
    if len(names) != 1:
        parser.error("Only Phase 4 Mega 3 and Phase 5 accept multiple parts")
    if first in ACTIONS:
        args.action = ACTIONS[first]
    elif first in ACTIONS.values() or first in ("phase5", "mega3"):
        args.action = first
    else:
        parser.error(f"Unknown command {first!r}. See --help for phase names")
    if first == "phase1_load" and args.context not in (None, initial_context):
        parser.error("Use phase3p1_alloc for larger contexts")
    if first == "phase3p1_alloc" and args.context in (None, initial_context):
        parser.error("phase3p1_alloc needs a larger --context")
