"""One supervised editor request to either of the two pinned local Ollama tags."""

import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time
from uuid import uuid4

from . import desktop, evidence, monitor, ollama, profile, runner

CONFIG = Path(__file__).resolve().parents[2] / "configs" / "localai-prog.json"
# Only budgets and effort are user-tunable. A new tag or build needs an identity review.
BUILDS = {
    "qwen38": ("qwen3.8:27b", "aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813",
               "Q4_K_M", ("low", "medium", "xhigh")),
    "glimmer": ("muse-glimmer-1.5:latest", "3f2693b5ab12fd2daa553a1ea6f1866cde3c0e3687283c31a637ffdff82e2edf",
                "Q4_K_S", ("low", "medium", "high", "xhigh")),
}


def plan_for(key, text, settings):
    name, digest, quant, efforts = BUILDS[key]
    if set(settings) != {"context", "input", "output", "effort", "temperature"}:
        raise ValueError("Check LocalAIProg profile keys")
    context, cap, budget = (settings[k] for k in ("context", "input", "output"))
    temp = settings["temperature"]
    if (any(type(n) is not int for n in (context, cap, budget))
            or not 4096 <= context <= 65536 or not 512 <= budget <= 16384
            or cap < 512 or cap + budget + 512 > context
            or settings["effort"] not in efforts or type(temp) not in (int, float) or not 0 <= temp <= 1):
        raise ValueError("Invalid LocalAIProg budget, temperature or effort")
    if not text.strip() or "<|" in text or len(text.encode()) > 3 * cap:
        raise ValueError("Split input or remove reserved tokens")
    body = dict(model=name, messages=[dict(role="user", content=text)], stream=True,
                think=settings["effort"], keep_alive="5s", truncate=False,
                options=dict(num_ctx=context, num_predict=budget, temperature=temp, seed=7900))
    return dict(local_target=ollama.Target(name, digest, context), quant=quant,
                input_cap=cap, timeout_seconds=300, body=body)


def verify_model(plan):
    target = plan["local_target"]
    rows = [r for r in ollama.models("/api/tags") if target.model in (r.get("name"), r.get("model"))]
    if len(rows) != 1:
        raise RuntimeError("Expected exactly one installed model tag")
    tag = rows[0]
    ollama.check_local(tag, target.model)
    if tag.get("digest") not in (target.digest, "sha256:" + target.digest):
        raise RuntimeError("Installed model digest changed")
    show = ollama.metadata("/api/show", model=target.model)
    ollama.check_local(show, target.model)
    info = show.get("model_info") or {}
    limit = info.get(str(info.get("general.architecture")) + ".context_length")
    if (any((r.get("details") or {}).get("quantization_level") != plan["quant"] for r in (show, tag))
            or "completion" not in (show.get("capabilities") or [])
            or plan["body"]["think"] not in (show.get("thinking") or {}).get("values", [])
            or type(limit) is not int or limit < target.context
            or hashlib.sha256(show.get("template", "").encode()).hexdigest() != profile.TEMPLATE):
        raise RuntimeError("Model quantization, template, context or reasoning support changed")
    if ollama.models("/api/ps"):
        raise RuntimeError("Ollama already has a loaded model")


def preflight(plan):
    faults, warnings, advisories = [], [], []
    service = desktop.service(faults)
    settings = service["settings"]
    if (faults or not service["verified_listener"] or settings.get("OLLAMA_NO_CLOUD") != "1"
            or settings.get("OLLAMA_KV_CACHE_TYPE") != "q4_0"
            or settings.get("OLLAMA_NUM_PARALLEL") != "1" or settings.get("OLLAMA_MAX_LOADED_MODELS") != "1"):
        raise RuntimeError("Unverified local-only Ollama service or cache configuration")
    if (platform.release() != profile.RESIDENT_KERNEL
            or ollama.metadata("/api/version").get("version") != profile.RESIDENT_OLLAMA):
        raise RuntimeError("Review updated runtime")
    verify_model(plan)
    monitor.screen_journal(faults, advisories)
    host = desktop.snapshot(faults, warnings, strict=True)
    if "7900X3D" not in (host["cpu"] or "") or host["bios"] != "4.43":
        faults.append("Unexpected CPU or BIOS")
    if faults or warnings:
        raise RuntimeError(" / ".join(faults + warnings))
    return runner.initial_caps(host), advisories


class Record:
    """Persist status and resource minima only. The runner also passes private chat data."""

    def __init__(self, plan):
        self.path = evidence.output_dir("manual") / ("localai-" + uuid4().hex)
        self.path.mkdir(mode=0o700)
        evidence.save(self.path / "start.json", dict(model=plan["body"]["model"],
                      options=plan["body"]["options"], effort=plan["body"]["think"], epoch_s=time.time()))

    def event(self, kind, **data):
        if kind != "sample":
            with (self.path / "events.jsonl").open("a") as out:
                print(json.dumps(dict(event=kind, epoch_s=time.time())), file=out, flush=True)
                os.fsync(out.fileno())


def idle(record, result, watch, advisories):
    previous = None
    history = evidence.runs()
    if history:
        path = history[-1]
        last = evidence.read(path / "result.json")
        if last["release"] == "unverified":
            if path.name != "smoke-20261226T105620.432045Z-26c0f077":
                raise RuntimeError("Review unresolved benchmark before use")
            if evidence.read(path / "manifest.json")["boot"] == monitor.boot_id():
                previous = last["baseline"]
    print("Checking 60 seconds of idle resources", file=sys.stderr)
    end = time.monotonic() + 60
    while True:
        packet = watch.next(record)
        if packet is None:
            continue
        sample = runner.observe(result, packet)
        if packet["model"]:
            raise RuntimeError("Ollama already has a loaded model")
        if result["samples"] == 1 and [e for e in packet["events"] if e.get("advisory")] != advisories:
            raise RuntimeError("Journal changed")
        if previous and not runner.headroom_recovered(previous, sample):
            raise RuntimeError("Prior memory headroom has not recovered")
        if not runner.recovered(result["baseline"], sample) or not runner.stable_swap(sample, result["baseline"]):
            raise RuntimeError("Idle memory unstable")
        if packet["monotonic"] >= end:
            return


def checked_text(response, cap):
    if response["prompt_tokens"] > cap:
        raise ValueError("Split input. Rendered prompt exceeded the configured input cap")
    text = response["answer"]
    if (response["done_reason"] != "stop" or not text.strip() or response["generation_tokens"] <= 0
            or "<think>" in text or "</think>" in text):
        raise ValueError("Empty or incomplete answer")
    return "".join(c for c in text if c.isprintable() or c in "\n\t")


def ask(plan):
    # Same nonblocking lock as q4-code. Never unload an existing client's model.
    with evidence.locked(review=True):
        caps, advisories = preflight(plan)
        result = dict(engine="ollama", samples=0, min={}, max={}, diagnostics=[],
                      placement_test=True, load_observed=False, release="not requested")
        record = Record(plan)
        watch = runner.Watchdog(caps, target=plan["local_target"])
        try:
            idle(record, result, watch, advisories)
            # Check again after idle. The watchdog excludes only our own client socket.
            verify_model(plan)
            runner.request(plan, record, result, watch)
            runner.verify_release(record, result, watch)
            return checked_text(result["response"], plan["input_cap"])
        finally:
            watch.close()
            evidence.save(record.path / "status.json", {k: result[k] for k in (
                "samples", "min", "max", "load_observed", "release", "model") if k in result})
