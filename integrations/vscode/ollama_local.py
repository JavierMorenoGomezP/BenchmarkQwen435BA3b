"""Private LocalAIProg adapter, invoked with isolated Python by the desktop extension."""
import json
import os
from pathlib import Path
import sys

ROOT = Path.home() / "Projects" / "BenchmarkQwen435BA3b"
sys.path.insert(0, str(ROOT / "src"))
from llmbench import programming


def main(args):
    os.umask(0o077)
    os.chdir(ROOT)
    if len(args) != 2 or args[0] not in programming.BUILDS or args[1] not in ("--show", "--check", "-"):
        raise SystemExit("Expected a pinned LocalAIProg profile and one operation")
    key, op = args
    settings = json.loads(programming.CONFIG.read_text())[key]
    text = sys.stdin.read(1000001) if op == "-" else "PROMPT"
    plan = programming.plan_for(key, text, settings)
    if op == "--show":
        print(json.dumps(plan, indent=2))
    elif op == "--check":
        programming.preflight(plan)
        print(plan["body"]["model"], "metadata and resource checks passed. No inference.")
    else:
        print(programming.ask(plan))


if __name__ == "__main__":
    main(sys.argv[1:])
