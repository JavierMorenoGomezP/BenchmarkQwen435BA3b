import argparse
import http.client
import json
import signal
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import desktop, evidence, llama, ollama, smoke
from .profile import ALLOCATION_CONTEXTS, CONTEXT, llama_preview, repeat_preview, smoke_preview


def preflight(engine="ollama", weights="installed", *, context=CONTEXT):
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
        if context in ALLOCATION_CONTEXTS:
            limit = (model or {}).get("context_limit")
            if type(limit) is not int or limit < context:
                blockers.append(f"Cannot confirm advertised support for {context} tokens")
        if blockers:
            extra["llama.cpp"] = {"weights": weights, "skipped": "Service or model checks failed"}
        else:
            extra["llama.cpp"] = llama.inventory(blockers, llama_preview(weights, context=context))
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
    parser = argparse.ArgumentParser(description="Local Qwen 4 benchmark")
    parser.add_argument("action", choices=("dry-run", "preflight", "smoke", "repeat", "review"))
    parser.add_argument("--engine", choices=("ollama", "llama.cpp"), default="ollama")
    parser.add_argument("--weights", choices=("installed", "ud-iq4-xs"),
                        help="Standalone weights (default: installed Ollama Q4_K_M)")
    parser.add_argument("--context", type=int, choices=(CONTEXT, *ALLOCATION_CONTEXTS), default=CONTEXT,
                        help="Standalone context in tokens, 4096 by default")
    parser.add_argument("--run-once", action="store_true", help="Authorize one real smoke request")
    parser.add_argument("--run-three", action="store_true",
                        help="Authorize the three-request repeatability test (repeat only)")
    parser.add_argument("--resolve", action="store_true",
                        help="Resolve an unverified release after journal and recovery review")
    args = parser.parse_args(argv)
    if args.weights and (args.engine != "llama.cpp" or args.action == "review"):
        parser.error("--weights applies only to llama.cpp dry-run, preflight, smoke or repeat")
    weights = args.weights or "installed"
    if args.context != CONTEXT and (args.engine != "llama.cpp" or weights != "installed"
                                    or args.action not in ("dry-run", "preflight", "smoke")):
        parser.error("Larger contexts require installed llama.cpp weights and dry-run, preflight or smoke")
    if args.resolve and args.action != "review":
        parser.error("--resolve is only valid with review")
    if (args.action == "smoke") != args.run_once:
        parser.error("Use smoke --run-once for one inference request")
    if args.run_three and args.action != "repeat":
        parser.error("--run-three applies only to repeat")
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
        return evidence.review()

    def inspect():
        return preflight(args.engine, weights, context=args.context) if args.engine == "llama.cpp" else preflight()

    if args.action in ("smoke", "repeat"):
        previous = {sig: signal.signal(sig, interrupt)
                    for sig in (signal.SIGALRM, signal.SIGTERM, signal.SIGHUP)}
        signal.alarm(720 if args.engine == "llama.cpp" else 420)
        try:
            return smoke.run(inspect, args.engine, weights, repeat=args.run_three, context=args.context)
        except (OSError, RuntimeError) as error:
            parser.error(str(error))
        finally:
            signal.alarm(0)
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    report = inspect()
    output = json.dumps(report, indent=2, allow_nan=False)
    print(output)
    directory = Path(".local")
    try:
        directory.mkdir(exist_ok=True)
        with (directory / (report["run_id"] + ".json")).open("x", encoding="utf-8") as file:
            file.write(output + "\n")
    except OSError as error:
        parser.error(f"Cannot save preflight: {error}")
    return int(bool(report["inventory_blockers"]))


if __name__ == "__main__":
    raise SystemExit(main())
