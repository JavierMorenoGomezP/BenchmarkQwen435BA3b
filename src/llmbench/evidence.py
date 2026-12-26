"""Per-attempt evidence, including incomplete runs after a power loss."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from uuid import uuid4

from . import console, desktop, monitor, profile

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


def output_dir(name):
    directory = ROOT / name
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink():
        raise OSError(f"Refusing a linked output directory: {directory}")
    sync_dir(ROOT)
    return directory


def runs():
    # Keep older or partially migrated attempts visible to review and safety checks.
    history = [*ROOT.glob("smoke-*"), *(ROOT / "smoke").glob("smoke-*")]
    return sorted(history, key=lambda path: path.name)


def reviewed_batch(paths, batch_id, fingerprint, status, count, *, last_prelaunch=False, carried=()):
    """Verify a reviewed summary and all its linked worker artifacts in order."""
    directory = ROOT / "smoke"
    raw = (directory / (batch_id + ".json")).read_bytes()
    batch = json.loads(raw)
    if (batch["id"] != batch_id or batch["status"] != status or len(paths) != count
            or batch["runs"][:len(carried)] != list(carried)
            or [r["run_id"] for r in batch["runs"][len(carried):]] != [p.name for p in paths]):
        raise RuntimeError("Expected the reviewed batch. Inspect newer activity before testing")
    digest = hashlib.sha256(raw)
    for index, path in enumerate(paths, 1):
        names = ("manifest.json", "inventory.json", "result.json", "workload.json", "events.jsonl", "server.log")
        if last_prelaunch and index == count:
            names = ("manifest.json", "inventory.json", "result.json", "events.jsonl")
            if {entry.name for entry in path.iterdir()} != set(names):
                raise RuntimeError("Unexpected artifacts in the reviewed prelaunch block")
        for name in names:
            digest.update(hashlib.sha256((path / name).read_bytes()).digest())
    if digest.hexdigest() != fingerprint:
        raise RuntimeError("Changed evidence in the reviewed batch")
    return batch


def _reviewed_stop(paths, batch_id, fingerprint, style, count):
    """Identify only a pinned, reviewed content failure with verified cleanup."""
    reviewed_batch(paths, batch_id, fingerprint, "stopped", count)
    last = json.loads((paths[-1] / "result.json").read_text())
    if (last["status"] != "failed"
            or last["release"] != "verified" or last["output_style"] != style
            or last["reason"] != "RuntimeError: Incident handoff did not match the requested records"):
        raise RuntimeError("Unverified prose stop or changed evidence")
    return paths[-1]


def reviewed_prose_stop():
    return _reviewed_stop(runs()[-9:], profile.P3P8_REVIEW_BATCH, profile.P3P8_REVIEW_SHA256, "prose", 9)


def thinking_prerequisites():
    paths = runs()[-12:]
    first = _reviewed_stop(paths[:9], profile.P3P8_REVIEW_BATCH, profile.P3P8_REVIEW_SHA256, "prose", 9)
    last = _reviewed_stop(paths[9:], profile.P3P9_REVIEW_BATCH, profile.P3P9_REVIEW_SHA256, "prose-v2", 3)
    return first, last


def reviewed_content(path, review):
    if isinstance(review, tuple):
        return path in review and review == thinking_prerequisites()
    return path == review and path == reviewed_prose_stop()


def passing_smoke(plan, *, scaling=False, prose_review=None):
    """Find matching evidence for the next manual test under the run lock."""
    repeat = plan.get("experiment") == "repeatability"
    workload = plan.get("experiment") == "workload"
    allocation = plan.get("experiment") == "allocation" or workload
    expected = {**plan, "offline": False}
    latest = True
    for path in reversed(runs()):
        result = json.loads((path / "result.json").read_text())
        if allocation and result.get("requested_context") != plan["context"]:
            continue
        if scaling and reviewed_content(path, prose_review):
            continue
        if scaling and latest and (result.get("status") != "passed" or result.get("release") != "verified"):
            raise RuntimeError(f"Review {path.name}. Latest attempt at {plan['context']} tokens failed")
        latest = False
        # Fixed-input controls never substitute for a 75%-occupancy prerequisite.
        if result.get("comparison_id"):
            continue
        if (result.get("experiment") == "workload") != workload:
            continue
        if (result.get("status") == "passed" and result.get("release") == "verified"
                and result.get("load_observed") and (result.get("response") or {}).get("correct")):
            manifest = json.loads((path / "manifest.json").read_text())
            if workload:
                answer = result["response"]
                if (answer.get("occupancy_verified") is not True
                        or answer.get("records_correct") != plan["target_records"]
                        or abs(answer.get("prompt_tokens", 0) - plan["target_prompt_tokens"])
                        > plan["tolerance_tokens"]):
                    raise RuntimeError(f"Unverified workload evidence in {path.name}")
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
        raise RuntimeError(f"Missing verified {plan['context']}-token {plan['experiment']}. Stop before scaling")
    raise RuntimeError("No matching verified cold smoke pass for repeatability")


def check_resolved(paths):
    for path in paths:
        result = path / "result.json"
        if not result.exists() or json.loads(result.read_text())["release"] == "unverified":
            raise RuntimeError(f"Unresolved attempt {path}. Inspect evidence and logs before further work")


@contextmanager
def locked(*, review=False):
    directory = output_dir("smoke")
    with (directory / "smoke.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another smoke test holds the run lock") from None
        if not review:
            check_resolved(runs())
        yield


class Record:
    def __init__(self, plan):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        self.path = output_dir("smoke") / f"smoke-{stamp}-{uuid4().hex[:8]}"
        self.path.mkdir(mode=0o700)
        sync_dir(self.path.parent)
        print(f"Saving evidence in {self.path}", file=sys.stderr, flush=True)
        sources = current_sources()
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


def review(*, as_json=False):
    history = runs()
    if not history:
        print("No smoke attempts recorded.")
        return 1
    path = history[-1]
    result = path / "result.json"
    if result.exists():
        data = json.loads(result.read_text())
        if as_json:
            print(json.dumps(data, indent=2))
        else:
            console.result(data, path)
        return int(data["status"] != "passed")
    print(path)
    print("Incomplete attempt. Check for an active benchmark or an interruption. Release unknown.")
    manifest = path / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_text())["boot"] != monitor.boot_id():
        print("Boot changed. Inspect the previous boot journal before any further work.")
    timeline = path / "events.jsonl"
    if timeline.exists():
        for line in timeline.read_text(errors="replace").splitlines()[-3:]:
            try:
                print("  " + console.clean(json.loads(line)["event"]))
            except (ValueError, KeyError, TypeError):
                print("  Incomplete event")
    return 1


def resolve_unverified():
    with locked(review=True):
        return _resolve_unverified()


def _resolve_unverified():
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
    observation = observe_idle(plan["boot"], result["baseline"], result.get("journal_advisories", []))
    if isinstance(observation, str):
        return observation
    result["release"] = "reviewed-idle"
    result["resolution"] = dict(observation,
        method="post-failure stable-idle review; not a passing inference or verified full release")
    save(result_path, result)
    return f"Marked {path.name} reviewed-idle; inference remains failed and residual swap is recorded."


def check_shutdown(path, boot):
    """Verify the end of the reviewed boot, including the gap after telemetry stopped."""
    old = read(path / "manifest.json")["boot"]
    if old == boot:
        raise RuntimeError("Expected a new boot following the reviewed shutdown")
    events = [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]
    workers = [e for e in events if e["event"] in ("worker_started", "worker_exited")]
    if (len(workers) != 2 or workers[0]["event"] != "worker_started" or workers[1]["event"] != "worker_exited"
            or workers[0]["pid"] != workers[1]["pid"] or workers[1]["returncode"] != 0):
        raise RuntimeError("Missing clean exit for the reviewed worker")
    tail = subprocess.run(["journalctl", "--no-pager", "-q", "-b", old, "--since",
                           f"@{int(events[-1]['epoch_s'])}", "-o", "json",
                           "--output-fields=MESSAGE,_SYSTEMD_UNIT,_TRANSPORT,_COMM,PRIORITY"],
                          capture_output=True, text=True, timeout=10)
    poweroff = False
    for line in tail.stdout.splitlines():
        event = json.loads(line)
        message = str(event.get("MESSAGE", ""))
        if (event["_BOOT_ID"] != old or monitor.FAULT.search(message)
                or int(event.get("PRIORITY", 7)) <= 2):
            raise RuntimeError("Fault or boot mismatch in shutdown journal")
        if event.get("_COMM") == "systemd" and message.startswith("Reached target poweroff.target "):
            poweroff = True
    if tail.returncode or tail.stderr.strip() or not poweroff:
        raise RuntimeError("Could not verify the previous clean poweroff")


def restart_review(path, boot):
    check_shutdown(path, boot)
    blockers, advisories = [], []
    monitor.screen_journal(blockers, advisories)
    if blockers:
        raise RuntimeError(" / ".join(blockers))
    print("Checking 60 seconds of idle resources on the new boot. No model loaded.", flush=True)
    baseline = read(path / "result.json")["baseline"]
    observation = observe_idle(boot, baseline, advisories)
    if isinstance(observation, str):
        raise RuntimeError(observation)
    if observation["residual_swap_used_bytes"] > baseline["swap_used_bytes"]:
        raise RuntimeError("Swap remains above the original baseline")
    return dict(observation, boot=boot, previous_poweroff_verified=True, previous_worker=path.name)


def observe_idle(boot, baseline, advisories):
    """Observe this boot without changing the historical verdict or writing any files."""
    from . import runner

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
        if monitor.boot_id() != boot:
            return "Boot changed during recovery review."
        events = []
        journal.poll(events)
        if any(event["fatal"] for event in events):
            return "Journal fault during recovery review."
        if stable_since is None and [e for e in events if e.get("advisory")] != advisories:
            return "Recovery journal differs from the original boot screen."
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
        sample = runner.readings(host)
        if not runner.headroom_recovered(baseline, sample):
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
    if monitor.boot_id() != boot:
        return "Boot changed during recovery review."
    swap_used = sample["swap_used_bytes"]
    return {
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


FILES = ("manifest.json", "inventory.json", "workload.json", "server.log", "events.jsonl", "result.json")


def worker_hash(path):
    digest = hashlib.sha256()
    for name in FILES:
        digest.update(hashlib.sha256((path / name).read_bytes()).digest())
    return digest.hexdigest()


def read(path):
    return json.loads(path.read_text())


def current_sources():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(__file__).parent.glob("*.py"))}


def source_digest(code):
    return hashlib.sha256(json.dumps(code, sort_keys=True).encode()).hexdigest()
