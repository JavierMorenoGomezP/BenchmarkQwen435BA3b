import argparse
import http.client
import json
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import (backend, compare, confirmation, console, desktop, evidence, llama, mega, mega3, monitor,
               mtp, ollama, phase5, placement, quality, realistic, smoke)
from .profile import (ALLOCATION_CONTEXTS, CONTEXT, PLACEMENT_CANDIDATES, WORKER_CONTEXTS, WORKLOAD_CONTEXTS, llama_preview,
                      repeat_preview, smoke_preview, workload_preview)


def preflight(engine="ollama", weights="installed", *, context=CONTEXT, verified=None, device=None):
    blockers, warnings = [], []
    extra = {}
    service = desktop.service(blockers)
    model = None
    if service["verified_listener"]:
        if engine == "llama.cpp" and weights != "installed":
            try:
                model = {"loaded_count": len(ollama.models("/api/ps"))}
                if model["loaded_count"]:
                    blockers.append("Ollama already has a loaded model")
            except (OSError, ValueError, http.client.HTTPException) as error:
                blockers.append(f"Ollama idle check failed: {error}")
        else:
            model = ollama.inventory(blockers)
    if engine == "llama.cpp":
        if service["settings"].get("OLLAMA_NO_CLOUD") != "1":
            blockers.append("Local-only Ollama configuration unverified")
        if weights == "installed" and (model or {}).get("weight_quantization") != "Q4_K_M":
            blockers.append("Installed Q4_K_M weights unverified")
        if context in WORKER_CONTEXTS:
            limit = (model or {}).get("context_limit")
            if type(limit) is not int or limit < context:
                blockers.append(f"Cannot confirm advertised support for {context} tokens")
        if not blockers:
            extra["journal_advisories"] = []
            extra["journal_faults"] = monitor.screen_journal(blockers, extra["journal_advisories"])
        if blockers:
            extra["llama.cpp"] = {"weights": weights, "skipped": "Blocked before file verification"}
        else:
            plan = llama_preview(weights, context=context)
            if device is not None:
                plan.update(backend_test=True, device=device)
                print("Verifying ROCm and Vulkan on the RX 7900 XTX.", file=sys.stderr, flush=True)
            if verified is None:
                print("Checking runtime and model SHA-256 on disk. Allow 1–3 minutes. No model loaded.",
                      file=sys.stderr, flush=True)
                extra["llama.cpp"] = llama.inventory(blockers, plan)
                for scan in extra["llama.cpp"].get("model_scans", {}).values():
                    if "peak_psi_full_avg10_pct" in scan:
                        print(f"Scan    {scan['bytes'] / desktop.GIB:.2f} GiB read directly  |  "
                              f"peak memory PSI {scan['peak_psi_full_avg10_pct']:.2f}%",
                              file=sys.stderr, flush=True)
            else:
                print("Rechecking runtime, model file identity and GPU.", file=sys.stderr, flush=True)
                extra["llama.cpp"] = llama.inventory(blockers, plan, verified=verified)
        extra["llama.cpp"]["requested_context"] = context
    host = desktop.snapshot(blockers, warnings, strict=engine == "llama.cpp")
    return {
        **extra,
        "run_id": "preflight-" + uuid4().hex,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "service": service,
        "ollama": model,
        "desktop": host,
        "inventory_blockers": blockers,
        "warnings": warnings,
        "live_enabled": False,
        "pending": ["Live watchdog checks run only inside an explicitly requested smoke test"],
    }


def interrupt(signum, frame):
    if signum == signal.SIGALRM:
        raise TimeoutError("Overall smoke deadline exceeded")
    raise KeyboardInterrupt


def main(argv=None):
    parser = argparse.ArgumentParser(description="Local Qwen 4 benchmark", allow_abbrev=False)
    parser.add_argument("action", choices=("dry-run", "preflight", "smoke", "repeat", "workload",
                                          "compare", "placement", "confirm", "backend", "mtp", "mtp-tasks",
                                          "mtp-prose", "thinking", "mega", "mega2", "mega3", "phase5", "review"))
    parser.add_argument("--engine", choices=("ollama", "llama.cpp"))
    parser.add_argument("--weights", choices=("installed", "ud-iq4-xs"),
                        help="Standalone weights (default: installed Ollama Q4_K_M)")
    parser.add_argument("--context", type=int, choices=(CONTEXT, *ALLOCATION_CONTEXTS),
                        help="Standalone context in tokens, 4096 by default")
    parser.add_argument("--run-once", action="store_true", help="Authorize one real smoke or workload request")
    parser.add_argument("--run-five", action="store_true", help="Authorize five fixed-input windows (compare only)")
    parser.add_argument("--candidate", type=int, choices=PLACEMENT_CANDIDATES,
                        help="GPU layers to compare with 35 (placement only, default 36)")
    parser.add_argument("--run-six", action="store_true", help="Authorize three placement, backend, MTP or thinking pairs")
    parser.add_argument("--run-twelve", action="store_true", help="Authorize six pairs for confirm or mtp-tasks")
    parser.add_argument("--run-48", action="store_true", help="Authorize only the conservative 48-request matrix")
    parser.add_argument("--resume-26", action="store_true", help="Authorize only reviewed mega cases 23 through 48")
    parser.add_argument("--short", action="store_true", help="Select the 20-minute Mega 2 rehearsal")
    parser.add_argument("--resume-235", action="store_true",
                        help="Continue the reviewed Mega 2 stop at case 235, including deferred rechecks")
    parser.add_argument("--run", action="store_true", help="Authorize the selected Mega 2, Mega 3 or Phase 5 plan")
    parser.add_argument("--resume", action="store_true", help="Resume a manually paused Phase 5 queue")
    parser.add_argument("--sleep", action="store_true",
                        help="Power off 120 seconds after a live Phase 5 queue ends, including failure or pause")
    parser.add_argument("--part", type=lambda s: s.lower() if s.lower() in (mega3.BIS, phase5.BIS) else int(s),
                        choices=[*mega3.TITLES, phase5.BIS], dest="parts", action="append",
                        help="Select parts in order. Phase 5 also supports --part1Bis, --part2 and --part3")
    parser.add_argument("--part1Bis", "--part1bis", dest="parts", action="append_const", const=phase5.BIS,
                        help=argparse.SUPPRESS)
    parser.add_argument("--part3Bis", dest="parts", action="append_const", const=mega3.BIS,
                        help=argparse.SUPPRESS)
    for number in mega3.TITLES:
        parser.add_argument(f"--part{number}", dest="parts", action="append_const", const=number,
                            help=argparse.SUPPRESS)
    parser.add_argument("--retry-wrong", action="store_true", help="Recheck scored mistakes once after first-pass coverage")
    parser.add_argument("--run-three", action="store_true",
                        help="Authorize the three-request repeatability test (repeat only)")
    parser.add_argument("--resolve", action="store_true",
                        help="Resolve an unverified release after journal and recovery review")
    parser.add_argument("--json", action="store_true", help="Print full JSON instead of a summary")
    args = parser.parse_args(argv)
    if (args.resume or args.sleep) and (args.action != "phase5" or not args.run):
        parser.error("--resume and --sleep require phase5 with selected parts and --run")
    if args.parts and args.action not in ("mega3", "phase5"):
        parser.error("Part selection applies only to mega3 or phase5")
    if args.action in ("mega3", "phase5"):
        if any(value is not None and value is not False for key, value in vars(args).items()
               if key not in ("action", "run", "parts", "resume", "sleep")):
            parser.error(f"{args.action} accepts only selected parts and --run")
        try:
            design = (phase5 if args.action == "phase5" else mega3).preview(args.parts)
        except ValueError as error:
            parser.error(str(error))
        if not args.run:
            print(json.dumps(design, indent=2))
            return 0
        args.engine = "llama.cpp"
    elif args.action == "mega2":
        if any(value is not None and value is not False for key, value in vars(args).items()
               if key not in ("action", "run", "short", "retry_wrong", "resume_235")):
            parser.error("mega2 accepts only --short, --resume-235, --run and --retry-wrong")
        if args.resume_235 and args.short:
            parser.error("The continuation is only for the full Mega 2 campaign")
        if args.resume_235 and args.run and not args.retry_wrong:
            parser.error("The reviewed continuation requires --retry-wrong to preserve the original queue")
        if not args.run:
            design = realistic.resume_preview() if args.resume_235 else realistic.preview(args.short, args.retry_wrong)
            print(json.dumps(design, indent=2))
            return 0
        args.engine = "llama.cpp"
    elif args.run or args.short or args.retry_wrong or args.resume_235:
        parser.error("--run, --short, --resume-235 and --retry-wrong apply only to mega2")
    if (args.run_48 or args.resume_26) and args.action != "mega":
        parser.error("--run-48 and --resume-26 apply only to mega")
    if args.action == "mega":
        if (args.run_48 and args.resume_26) or any(
                value is not None and value is not False for key, value in vars(args).items()
                if key not in ("action", "run_48", "resume_26")):
            parser.error("Use mega alone for the offline preview or select one fixed batch")
        if not (args.run_48 or args.resume_26):
            print(json.dumps(mega.preview(), indent=2))
            return 0
        args.engine = "llama.cpp"
    if args.run_five and args.action != "compare":
        parser.error("--run-five applies only to compare")
    if args.run_six and args.action not in ("placement", "backend", "mtp", "mtp-prose", "thinking"):
        parser.error("--run-six applies only to placement, backend, mtp, mtp-prose and thinking")
    if args.candidate is not None and args.action != "placement":
        parser.error("--candidate applies only to placement")
    if args.run_twelve and args.action not in ("confirm", "mtp-tasks"):
        parser.error("--run-twelve applies only to confirm and mtp-tasks")
    if args.action in ("placement", "confirm", "backend", "mtp", "mtp-tasks", "mtp-prose", "thinking"):
        if (args.engine == "ollama" or args.weights == "ud-iq4-xs" or args.context is not None
                or args.resolve or args.run_once or args.run_three):
            parser.error(f"{args.action} requires the fixed llama.cpp plan and installed weights")
        if not (args.run_six or args.run_twelve):
            if args.action == "thinking":
                preview = quality.preview()
            elif args.action == "mtp-prose":
                preview = mtp.prose_preview()
            elif args.action == "mtp-tasks":
                preview = mtp.task_preview()
            elif args.action == "mtp":
                preview = mtp.preview()
            elif args.action == "backend":
                preview = backend.preview()
            else:
                preview = confirmation.preview() if args.action == "confirm" else placement.preview(args.candidate or 36)
            print(json.dumps(preview, indent=2))
            return 0
        if args.json:
            parser.error("Live comparisons save their JSON summary automatically")
        args.engine = "llama.cpp"
    if args.action == "compare":
        if (args.engine == "ollama" or args.weights == "ud-iq4-xs" or args.context is not None
                or args.resolve or args.run_three or (args.run_once and args.run_five)):
            parser.error("compare uses fixed llama.cpp windows and installed weights. Choose one run mode")
        if not (args.run_once or args.run_five):
            print(json.dumps(compare.preview(), indent=2))
            return 0
        if args.json:
            parser.error("Live compare writes a JSON summary and individual run files automatically")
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
        parser.error("Use smoke or workload with --run-once for one inference request")
    if args.run_three and args.action != "repeat":
        parser.error("--run-three applies only to repeat")
    if args.action == "workload":
        if args.context not in WORKLOAD_CONTEXTS:
            parser.error("workload requires --engine llama.cpp and a 16K to 128K --context")
        if not args.run_once:
            print(json.dumps(workload_preview(args.context), indent=2))
            return 0
    if args.action == "repeat":
        if args.engine != "llama.cpp" or weights != "installed":
            parser.error("repeat requires --engine llama.cpp with installed weights")
        if not args.run_three:
            print(json.dumps(repeat_preview(), indent=2))
            return 0
    if args.action == "dry-run":
        plan = llama_preview(weights, context=args.context) if args.engine == "llama.cpp" else smoke_preview()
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

    def inspect():
        return preflight(args.engine, weights, context=args.context) if args.engine == "llama.cpp" else preflight()

    if args.action in ("smoke", "repeat", "workload", "compare", "placement", "confirm",
                       "backend", "mtp", "mtp-tasks", "mtp-prose", "thinking", "mega", "mega2", "mega3", "phase5"):
        previous = {sig: signal.signal(sig, interrupt)
                    for sig in (signal.SIGALRM, signal.SIGTERM, signal.SIGHUP)}
        signal.alarm(720 if args.engine == "llama.cpp" else 420)
        try:
            if args.action == "phase5":
                return phase5.run(preflight, args.parts, resume=args.resume, sleep=args.sleep)
            if args.action == "mega3":
                return mega3.run(preflight, args.parts)
            if args.action == "mega2":
                return realistic.run(preflight, short=args.short, retry=args.retry_wrong, resume=args.resume_235)
            if args.action == "mega":
                return mega.run(preflight, resume=args.resume_26)
            if args.action == "thinking":
                return compare.run(preflight, thinking_test=True)
            if args.action == "mtp-prose":
                return compare.run(preflight, prose_test=True)
            if args.action == "mtp-tasks":
                return compare.run(preflight, task_test=True)
            if args.action == "mtp":
                return compare.run(preflight, mtp_test=True)
            if args.action == "backend":
                return compare.run(preflight, backend_test=True)
            if args.action in ("compare", "placement", "confirm"):
                return compare.run(preflight, five=args.run_five, run_six=args.run_six,
                                   candidate=args.candidate, confirm=args.run_twelve)
            return smoke.run(inspect, args.engine, weights, repeat=args.run_three, context=args.context,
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
