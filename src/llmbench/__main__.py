import argparse
import json
import signal
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import desktop, evidence, ollama, smoke
from .profile import smoke_preview


def preflight():
    blockers, warnings = [], []
    service = desktop.service(blockers)
    model = ollama.inventory(blockers) if service["verified_listener"] else None
    host = desktop.snapshot(blockers, warnings)
    return {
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
    parser = argparse.ArgumentParser(description="Local Ollama benchmark")
    parser.add_argument("action", choices=("dry-run", "preflight", "smoke", "review"))
    parser.add_argument("--run-once", action="store_true", help="Authorize one real smoke request")
    args = parser.parse_args(argv)
    if (args.action == "smoke") != args.run_once:
        parser.error("Use smoke --run-once for one inference request")
    if args.action == "dry-run":
        print(json.dumps(smoke_preview(), indent=2))
        return 0
    if not Path("src/llmbench/__main__.py").is_file() or not Path("docs/protocol.md").is_file():
        parser.error("Run from the benchmark repository root")
    if args.action == "review":
        return evidence.review()
    if args.action == "smoke":
        previous = {sig: signal.signal(sig, interrupt)
                    for sig in (signal.SIGALRM, signal.SIGTERM, signal.SIGHUP)}
        signal.alarm(420)
        try:
            return smoke.run(preflight)
        except (OSError, RuntimeError) as error:
            parser.error(str(error))
        finally:
            signal.alarm(0)
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    report = preflight()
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
