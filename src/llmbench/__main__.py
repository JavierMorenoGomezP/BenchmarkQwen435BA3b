"""Command line for offline planning, live benchmarks and evidence review."""

import argparse
import http.client
import json
from pathlib import Path
import signal
import sys

from . import (commands, console, evidence, pairs, phase0_plan, phase2_repeat, phase3p2_fill, phase3p3_fixed,
               phase3p4_layers, phase4m1_matrix, phase4m2_mix, phase4m3_limits, phase5_queue,
               phase5p2_retry, runner)
from .phase0_check import preflight
from .profile import ALLOCATION_CONTEXTS, CONTEXT, PLACEMENT_CANDIDATES, WORKLOAD_CONTEXTS


def interrupt(signum, frame):
    if signum == signal.SIGALRM:
        raise TimeoutError("Overall benchmark deadline exceeded")
    raise KeyboardInterrupt


def build_parser():
    parser = argparse.ArgumentParser(
        description="Local Qwen 4 benchmark", allow_abbrev=False,
        epilog=commands.help_text(), formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("commands", nargs="+", type=str.lower, metavar="COMMAND",
                        help="One command or consecutive parts of the same campaign")
    parser.add_argument("--engine", choices=("ollama", "llama.cpp"))
    parser.add_argument("--weights", choices=("installed", "ud-iq4-xs"),
                        help="Standalone weights (default: installed Ollama Q4_K_M)")
    parser.add_argument("--context", type=int, choices=(CONTEXT, *ALLOCATION_CONTEXTS),
                        help="Standalone context in tokens, 4096 by default")
    parser.add_argument("--run-once", action="store_true", help="Authorize one load, allocation, fill or fixed-input request")
    parser.add_argument("--run-five", action="store_true", help="Authorize five fixed-input windows (phase3p3_fixed)")
    parser.add_argument("--candidate", type=int, choices=PLACEMENT_CANDIDATES,
                        help="GPU layers to compare with 35 (phase3p4_layers, default 36)")
    parser.add_argument("--run-six", action="store_true", help="Authorize three placement, backend, MTP or thinking pairs")
    parser.add_argument("--run-twelve", action="store_true", help="Authorize six pairs for phase3p5_confirm or phase3p8_tasks")
    parser.add_argument("--run-48", action="store_true", help="Authorize only the conservative 48-request matrix")
    parser.add_argument("--resume-26", action="store_true", help="Authorize only reviewed Phase 4 Mega 1 cases 23 through 48")
    parser.add_argument("--short", action="store_true", help="Select the 20-minute Mega 2 rehearsal")
    parser.add_argument("--resume-235", action="store_true",
                        help="Continue the reviewed Mega 2 stop at case 235, including deferred rechecks")
    parser.add_argument("--run", action="store_true", help="Authorize the selected Mega 2, Mega 3 or Phase 5 plan")
    parser.add_argument("--resume", action="store_true", help="Resume a manually paused Phase 5 queue")
    parser.add_argument("--retry-3", action="store_true",
                        help="Continue the reviewed Phase 5 Part 2 stop from session 3, retaining sessions 1–2")
    parser.add_argument("--sleep", action="store_true",
                        help="Power off 120 seconds after a live Phase 5 queue ends, including failure or pause")
    parser.add_argument("--part", type=lambda s: s.lower() if s.lower() in (phase4m3_limits.BIS, phase5_queue.BIS) else int(s),
                        choices=[*phase4m3_limits.TITLES, phase5_queue.BIS], dest="parts", action="append",
                        help=argparse.SUPPRESS)
    parser.add_argument("--part1Bis", "--part1bis", dest="parts", action="append_const", const=phase5_queue.BIS,
                        help=argparse.SUPPRESS)
    parser.add_argument("--part3Bis", dest="parts", action="append_const", const=phase4m3_limits.BIS,
                        help=argparse.SUPPRESS)
    for number in phase4m3_limits.TITLES:
        parser.add_argument(f"--part{number}", dest="parts", action="append_const", const=number,
                            help=argparse.SUPPRESS)
    parser.add_argument("--retry-wrong", action="store_true", help="Recheck scored mistakes once after first-pass coverage")
    parser.add_argument("--run-three", action="store_true",
                        help="Authorize the three-request repeatability test (phase2_repeat)")
    parser.add_argument("--resolve", action="store_true",
                        help="Resolve an unverified release after journal and recovery review")
    parser.add_argument("--json", action="store_true", help="Print full JSON instead of a summary")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    commands.select(parser, args, CONTEXT)
    if args.retry_3 and (args.action != "phase5" or args.resume):
        parser.error("--retry-3 applies only to Phase 5 Part 2 and cannot be combined with --resume")
    if (args.resume or args.sleep) and (args.action != "phase5" or not args.run):
        parser.error("--resume and --sleep require Phase 5 parts and --run")
    if args.parts and args.action not in ("mega3", "phase5"):
        parser.error("Part selection applies only to Phase 4 Mega 3 or Phase 5")
    if args.action in ("mega3", "phase5"):
        if any(value is not None and value is not False for key, value in vars(args).items()
               if key not in ("action", "run", "parts", "resume", "sleep", "retry_3")):
            parser.error(f"{args.action} accepts only selected parts and --run")
        try:
            design = (phase5_queue if args.action == "phase5" else phase4m3_limits).preview(args.parts)
            if args.retry_3:
                design = phase5p2_retry.preview(design)
        except ValueError as error:
            parser.error(str(error))
        if not args.run:
            print(json.dumps(design, indent=2))
            return 0
        args.engine = "llama.cpp"
    elif args.action == "mega2":
        if any(value is not None and value is not False for key, value in vars(args).items()
               if key not in ("action", "run", "short", "retry_wrong", "resume_235")):
            parser.error("Phase 4 Mega 2 accepts only --short, --resume-235, --run and --retry-wrong")
        if args.resume_235 and args.short:
            parser.error("The continuation is only for the full Mega 2 campaign")
        if args.resume_235 and args.run and not args.retry_wrong:
            parser.error("The reviewed continuation requires --retry-wrong to preserve the original queue")
        if not args.run:
            design = phase4m2_mix.resume_preview() if args.resume_235 else phase4m2_mix.preview(args.short, args.retry_wrong)
            print(json.dumps(design, indent=2))
            return 0
        args.engine = "llama.cpp"
    elif args.run or args.short or args.retry_wrong or args.resume_235:
        parser.error("--run, --short, --resume-235 and --retry-wrong apply only to Phase 4 Mega 2")
    if (args.run_48 or args.resume_26) and args.action != "mega":
        parser.error("--run-48 and --resume-26 apply only to Phase 4 Mega 1")
    if args.action == "mega":
        if (args.run_48 and args.resume_26) or any(
                value is not None and value is not False for key, value in vars(args).items()
                if key not in ("action", "run_48", "resume_26")):
            parser.error("Use phase4m1_matrix alone for the offline preview or select one fixed batch")
        if not (args.run_48 or args.resume_26):
            print(json.dumps(phase4m1_matrix.preview(), indent=2))
            return 0
        args.engine = "llama.cpp"
    if args.run_five and args.action != "compare":
        parser.error("--run-five applies only to phase3p3_fixed")
    if args.run_six and args.action not in ("placement", "backend", "mtp", "mtp-prose", "thinking"):
        parser.error("--run-six applies only to Phase 3 Parts 4, 6, 7, 9 and the Phase 4 pilot")
    if args.candidate is not None and args.action != "placement":
        parser.error("--candidate applies only to phase3p4_layers")
    if args.run_twelve and args.action not in ("confirm", "mtp-tasks"):
        parser.error("--run-twelve applies only to phase3p5_confirm and phase3p8_tasks")
    if args.action in pairs.EXPERIMENTS and args.action != "compare":
        if (args.engine == "ollama" or args.weights == "ud-iq4-xs" or args.context is not None
                or args.resolve or args.run_once or args.run_three):
            parser.error(f"{args.action} requires the fixed llama.cpp plan and installed weights")
        if not (args.run_six or args.run_twelve):
            experiment = pairs.EXPERIMENTS[args.action]
            preview = (experiment.preview(args.candidate or 36) if experiment is phase3p4_layers
                       else experiment.preview())
            print(json.dumps(preview, indent=2))
            return 0
        if args.json:
            parser.error("Live comparisons save their JSON summary automatically")
        args.engine = "llama.cpp"
    if args.action == "compare":
        if (args.engine == "ollama" or args.weights == "ud-iq4-xs" or args.context is not None
                or args.resolve or args.run_three or (args.run_once and args.run_five)):
            parser.error("phase3p3_fixed uses fixed llama.cpp windows and installed weights. Choose one run mode")
        if not (args.run_once or args.run_five):
            print(json.dumps(phase3p3_fixed.preview(), indent=2))
            return 0
        if args.json:
            parser.error("phase3p3_fixed writes a JSON summary and individual run files automatically")
        args.engine = "llama.cpp"
    args.engine = args.engine or "ollama"
    args.context = args.context or CONTEXT
    if args.weights and (args.engine != "llama.cpp" or args.action == "review"):
        parser.error("--weights requires a llama.cpp experiment")
    weights = args.weights or "installed"
    if args.context != CONTEXT and (args.engine != "llama.cpp" or weights != "installed"
                                    or args.action not in ("dry-run", "preflight", "smoke", "workload")):
        parser.error("Larger contexts require installed llama.cpp weights and dry-run, preflight, smoke or workload")
    if args.resolve and args.action != "review":
        parser.error("--resolve is only valid with review")
    if args.resolve and args.json:
        parser.error("--json does not apply to --resolve")
    if args.action not in ("workload", "compare") and (args.action == "smoke") != args.run_once:
        parser.error("Use --run-once for one load, allocation, fill or fixed-input request")
    if args.run_three and args.action != "repeat":
        parser.error("--run-three applies only to phase2_repeat")
    if args.action == "workload":
        if args.context not in WORKLOAD_CONTEXTS:
            parser.error("phase3p2_fill requires --engine llama.cpp and a 16K to 128K --context")
        if not args.run_once:
            print(json.dumps(phase3p2_fill.preview(args.context), indent=2))
            return 0
    if args.action == "repeat":
        if args.engine != "llama.cpp" or weights != "installed":
            parser.error("phase2_repeat requires --engine llama.cpp with installed weights")
        if not args.run_three:
            print(json.dumps(phase2_repeat.preview(), indent=2))
            return 0
    if args.action == "dry-run":
        plan = phase0_plan.preview(args.engine, weights, args.context)
        print(json.dumps(plan, indent=2))
        return 0
    if not Path("src/llmbench/__main__.py").is_file() or not Path("docs/protocol.md").is_file():
        parser.error("Run from the benchmark repository root")
    if args.action == "review":
        if args.resolve:
            try:
                message = evidence.resolve_unverified()
            except (OSError, RuntimeError, ValueError, http.client.HTTPException) as error:
                parser.error(str(error))
            print(message)
            return int(not message.startswith(("Marked ", "Latest attempt has no unresolved release")))
        return evidence.review(as_json=args.json)

    return execute(parser, args, weights)


def execute(parser, args, weights):
    def inspect():
        return preflight(args.engine, weights, context=args.context) if args.engine == "llama.cpp" else preflight()

    if args.action in pairs.EXPERIMENTS or args.action in (
            "smoke", "repeat", "workload", "mega", "mega2", "mega3", "phase5"):
        previous = {sig: signal.signal(sig, interrupt)
                    for sig in (signal.SIGALRM, signal.SIGTERM, signal.SIGHUP)}
        signal.alarm(720 if args.engine == "llama.cpp" else 420)
        try:
            if args.action == "phase5":
                return phase5_queue.run(preflight, args.parts, resume=args.resume, sleep=args.sleep, retry=args.retry_3)
            if args.action == "mega3":
                return phase4m3_limits.run(preflight, args.parts)
            if args.action == "mega2":
                return phase4m2_mix.run(preflight, short=args.short, retry=args.retry_wrong, resume=args.resume_235)
            if args.action == "mega":
                return phase4m1_matrix.run(preflight, resume=args.resume_26)
            if args.action in pairs.EXPERIMENTS:
                return pairs.run(preflight, args.action, five=args.run_five, candidate=args.candidate)
            return runner.run(inspect, args.engine, weights, repeat=args.run_three, context=args.context,
                             as_json=args.json, long_input=args.action == "workload")
        except KeyboardInterrupt:
            print("Stopped between requests. No automatic resume.", file=sys.stderr)
            return 130
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            if args.action in ("mega", "mega2", "mega3", "phase5"):
                parser.exit(1, f"Batch blocked. {error}\nKeep the saved evidence for review.\n")
            parser.error(str(error))
        finally:
            signal.alarm(0)
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    report = inspect()
    output = json.dumps(report, indent=2, allow_nan=False)
    try:
        directory = evidence.output_dir("preflight")
        path = directory / (report["run_id"] + ".json")
        with path.open("x", encoding="utf-8") as file:
            file.write(output + "\n")
    except OSError as error:
        parser.error(f"Cannot save preflight: {error}")
    if args.json:
        print(output)
    else:
        console.preflight(report, path)
    return int(bool(report["inventory_blockers"]) or any(w.endswith(" warning") for w in report["warnings"]))


if __name__ == "__main__":
    raise SystemExit(main())
