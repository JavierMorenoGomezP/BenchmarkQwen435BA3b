"""Per-attempt evidence, including incomplete runs after a power loss."""

import fcntl
import hashlib
import json
import os
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import desktop, monitor

ROOT = Path(".local")


def sync_dir(path):
    fd = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save(path, data):
    temporary = path.with_suffix(".tmp")
    with temporary.open("x", encoding="utf-8") as file:
        json.dump(data, file, allow_nan=False, indent=2)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())
    temporary.rename(path)
    sync_dir(path.parent)


def runs():
    return sorted(ROOT.glob("smoke-*"), key=lambda path: path.name)


@contextmanager
def locked():
    ROOT.mkdir(exist_ok=True)
    with (ROOT / "smoke.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another smoke test holds the run lock") from None
        for path in runs():
            result = path / "result.json"
            if not result.exists() or json.loads(result.read_text())["release"] == "unverified":
                raise RuntimeError(f"Unresolved attempt {path}. Inspect evidence and logs before further work")
        yield


class Record:
    def __init__(self, plan):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        self.path = ROOT / f"smoke-{stamp}-{uuid4().hex[:8]}"
        self.path.mkdir(mode=0o700)
        sync_dir(ROOT)
        print(f"Evidence: {self.path}", flush=True)
        sources = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in sorted(Path(__file__).parent.glob("*.py"))}
        save(self.path / "manifest.json", {
            "run_id": self.path.name, "boot": monitor.boot_id(), "plan": plan,
            "revision": desktop.command("git", "rev-parse", "HEAD"), "source_sha256": sources,
            "fixture_sha256": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest(),
        })
        self.event("created")

    def event(self, kind, **data):
        row = {"event": kind, "epoch_s": time.time(), **data}
        path = self.path / "events.jsonl"
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, allow_nan=False) + "\n")
            file.flush()
            os.fsync(file.fileno())
        if kind == "created":
            sync_dir(self.path)


def review():
    history = runs()
    if not history:
        print("No smoke attempts recorded.")
        return 1
    path = history[-1]
    print(path)
    result = path / "result.json"
    if result.exists():
        print(result.read_text())
        return int(json.loads(result.read_text())["status"] != "passed")
    print("Incomplete attempt. Check for an active benchmark or an interruption. Release unknown.")
    manifest = path / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_text())["boot"] != monitor.boot_id():
        print("Boot changed. Inspect the previous boot journal before any further work.")
    timeline = path / "events.jsonl"
    if timeline.exists():
        for line in timeline.read_text(errors="replace").splitlines()[-3:]:
            print(line)
    return 1
