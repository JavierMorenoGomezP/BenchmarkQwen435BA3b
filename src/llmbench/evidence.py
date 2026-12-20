"""Per-attempt evidence, including incomplete runs after a power loss."""

import fcntl
import hashlib
import json
import os
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from . import desktop, monitor

ROOT = Path(".local")
RESOLUTION_SECONDS = 60
MAX_SWAP_IN_BYTES = 1024**2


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


def passing_smoke(plan):
    """Find matching evidence for the next manual test under the run lock."""
    repeat = plan.get("experiment") == "repeatability"
    allocation = plan.get("experiment") == "allocation"
    expected = {**plan, "offline": False}
    for path in reversed(runs()):
        result = json.loads((path / "result.json").read_text())
        if allocation and result.get("requested_context") != plan["context"]:
            continue
        if (result.get("status") == "passed" and result.get("release") == "verified"
                and result.get("load_observed") and (result.get("response") or {}).get("correct")):
            manifest = json.loads((path / "manifest.json").read_text())
            if repeat:
                answers = result.get("responses", [])
                if (len(answers) != 3 or not all(a.get("correct") for a in answers)
                        or [a.get("case") for a in answers] != [c["case"] for c in plan["cases"]]):
                    continue
            if manifest["plan"] == expected and (
                    not allocation or (result.get("model") or {}).get("context") == plan["context"]):
                return path.name
        if allocation:
            # A later failed attempt at this size supersedes an older pass.
            raise RuntimeError(f"Review {path.name}. No verified matching {plan['context']}-token pass")
    if repeat:
        raise RuntimeError("No matching verified 4K repeatability pass for allocation test")
    if allocation:
        raise RuntimeError(f"Missing verified {plan['context']}-token allocation. Stop before scaling")
    raise RuntimeError("No matching verified cold smoke pass for repeatability")


@contextmanager
def locked(*, review=False):
    ROOT.mkdir(exist_ok=True)
    with (ROOT / "smoke.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another smoke test holds the run lock") from None
        for path in ([] if review else runs()):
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


def resolve_unverified():
    with locked(review=True):
        return _resolve_unverified()


def _resolve_unverified():
    from . import smoke

    history = runs()
    if not history:
        return "No smoke attempts recorded."
    path = history[-1]
    result_path = path / "result.json"
    if not result_path.exists():
        return "Latest attempt is incomplete; do not resolve it."
    result = json.loads(result_path.read_text())
    if result.get("release") != "unverified":
        return "Latest attempt has no unresolved release."
    manifest = path / "manifest.json"
    if not manifest.exists():
        return "Latest attempt has no manifest."
    plan = json.loads(manifest.read_text())
    if plan["boot"] != monitor.boot_id():
        return "Boot changed; inspect previous and current boot journals."
    if not result.get("baseline"):
        return "Attempt has no resource baseline; cleanup cannot be verified."
    if plan["plan"].get("engine") == "llama.cpp":
        rows = (json.loads(row) for row in (path / "events.jsonl").read_text().splitlines())
        worker = [(row["event"], row.get("pid")) for row in rows
                  if row["event"] in ("worker_started", "worker_exited")]
        if (len(worker) != 2 or not worker[0][1]
                or worker != [("worker_started", worker[0][1]), ("worker_exited", worker[0][1])]):
            return "Owned worker exit unverified. Inspect server.log and events.jsonl."
    caps = {}
    journal = monitor.Journal()
    initial_swap_pages = None
    last_swap_used = None
    swap_in_bytes = 0
    page_size = os.sysconf("SC_PAGE_SIZE")
    stable_since = None
    previous = None
    while True:
        now = time.monotonic()
        if previous is not None and now - previous >= 4:
            return "Stale recovery observation."
        previous = now
        if monitor.boot_id() != plan["boot"]:
            return "Boot changed during recovery review."
        events = []
        journal.poll(events)
        if any(event["fatal"] for event in events):
            return "Journal fault during recovery review."
        if monitor.ollama.models("/api/ps"):
            return "Model is still loaded; cleanup is unresolved."
        try:
            monitor.check_clients(SimpleNamespace(value=-1))
        except RuntimeError as error:
            return f"Client state is not clear: {error}"
        faults, warnings = [], []
        host = desktop.sample(faults, warnings, caps)
        if faults or warnings:
            return f"Resource recovery is not clean: {' / '.join(faults + warnings)}"
        sample = smoke.readings(host)
        if not smoke.headroom_recovered(result["baseline"], sample):
            return "RAM or VRAM headroom has not recovered to the recorded baseline tolerance."
        swap_pages = (sample["swap_in_pages"], sample["swap_out_pages"])
        if initial_swap_pages is None:
            initial_swap_pages = swap_pages
        swap_in_pages = swap_pages[0] - initial_swap_pages[0]
        if swap_in_pages < 0:
            return "Swap-in counter changed unexpectedly; recovery remains unresolved."
        if swap_pages[1] != initial_swap_pages[1]:
            return "Swap-out observed; recovery remains unresolved."
        swap_in_bytes = swap_in_pages * page_size
        if swap_in_bytes > MAX_SWAP_IN_BYTES:
            return "Swap-in exceeded the 1 MiB recovery allowance."
        if last_swap_used is not None and sample["swap_used_bytes"] > last_swap_used:
            return "Swap use increased; recovery remains unresolved."
        if stable_since is None:
            stable_since = now
        last_swap_used = sample["swap_used_bytes"]
        if now - stable_since >= RESOLUTION_SECONDS:
            break
        time.sleep(min(1, max(0, RESOLUTION_SECONDS - (time.monotonic() - stable_since))))
    if monitor.boot_id() != plan["boot"]:
        return "Boot changed during recovery review."
    swap_used = sample["swap_used_bytes"]
    result["release"] = "reviewed-idle"
    result["resolution"] = {
        "method": "post-failure stable-idle review; not a passing inference or verified full release",
        "stable_observation_seconds": RESOLUTION_SECONDS,
        "boot_unchanged": True,
        "model_loaded": False,
        "ram_vram_headroom_recovered": True,
        "psi_below_warning": True,
        "swap_out_observed": False,
        "swap_in_bytes": swap_in_bytes,
        "swap_in_limit_bytes": MAX_SWAP_IN_BYTES,
        "swap_used_nonincreasing": True,
        "residual_swap_used_bytes": swap_used,
    }
    save(result_path, result)
    return f"Marked {path.name} reviewed-idle; inference remains failed and residual swap is recorded."
