"""One owner-authorized continuation of the reviewed Part 2 release timeout."""

import hashlib

from . import evidence

STOP_ID = "phase5-p2-0b7b4207ce6d495cbf07cd26301add1c"
STOP_SHA = "a9d518e0b10117423a0f8f866b6a5358e4954294152c409e3714e2b9b5e3ad09"
FAILED_SHA = "d6b24d7efa967486c229d54f15cb82e28770f750becbeccf0badb52d3b1c4449"
CARRIED = 2


def preview(design):
    """Describe the fixed continuation without touching any local evidence."""
    plans = [dict(p) for p in design["parts"]]
    if [p["part"] for p in plans] not in ([2], [2, 3]):
        raise ValueError("--retry-3 requires Phase 5 Part 2, optionally followed by Part 3")
    resident = plans[0]
    resident["sessions"] = resident["sessions"][CARRIED:]
    resident["workers"] -= CARRIED
    resident["chats"] = resident["workers"] * len(resident["turns"])
    resident.pop("pilot_minimum_s")
    return dict(design, parts=plans, max_chats=sum(p["chats"] for p in plans), retry_of=STOP_ID,
                first_worker=CARRIED + 1, retained_sessions=CARRIED, idle_review_s=evidence.RESOLUTION_SECONDS)


def archived_stop(history):
    """Authenticate the failed worker before excluding it from the scored sequence."""
    path = evidence.ROOT / "smoke" / (STOP_ID + ".json")
    if not path.exists():
        return None
    if hashlib.sha256(path.read_bytes()).hexdigest() != STOP_SHA:
        raise RuntimeError("Part 2 stop differs from the reviewed archive")
    batch = evidence.read(path)
    if (batch["id"] != STOP_ID or batch["part"] != 2 or batch["status"] != "stopped"
            or len(batch["runs"]) != CARRIED or batch.get("partial")
            or batch["reason"] != "TimeoutError: Release or memory recovery unverified"):
        raise RuntimeError("Unexpected Part 2 failure")
    failed = path.parent / batch["last_attempt"]
    if failed not in history or evidence.worker_hash(failed) != FAILED_SHA:
        raise RuntimeError("Missing or changed Part 2 failed worker")
    i = history.index(failed)
    if i < CARRIED or [p.name for p in history[i-CARRIED:i]] != [r["run_id"] for r in batch["runs"]]:
        raise RuntimeError("Unexpected history before the Part 2 stop")
    # Only the in-memory list changes. Both scored workers are replayed as usual.
    history.pop(i)
    return batch


def validate_link(batch, archive):
    if archive is None:
        if "retry_of" in batch:
            raise RuntimeError("Missing original Part 2 archive")
        return
    review = batch.get("restart_review", {})
    if (batch.get("retry_of") != archive["id"] or batch["runs"][:CARRIED] != archive["runs"]
            or batch["policy"] != archive["policy"] or batch["order"] != archive["order"]
            or batch["source_batch"] != archive["source_batch"]
            or review.get("previous_worker") != archive["last_attempt"]
            or not review.get("previous_poweroff_verified")
            or review.get("stable_observation_seconds") != evidence.RESOLUTION_SECONDS
            or any(row["number"] <= CARRIED for row in batch.get("partial", []))):
        raise RuntimeError("Changed Part 2 continuation or carried sessions")


def carry_sessions(batch, archive, boot):
    """Only create a successor after the reboot and idle review succeeds."""
    failed = evidence.ROOT / "smoke" / archive["last_attempt"]
    review = evidence.restart_review(failed, boot)
    batch.update(retry_of=archive["id"], restart_review=review, runs=archive["runs"].copy(),
                 source_batch=archive["source_batch"], elapsed_s=archive["elapsed_s"])
    validate_link(batch, archive)
