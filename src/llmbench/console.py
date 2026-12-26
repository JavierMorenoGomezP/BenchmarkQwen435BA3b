"""Short terminal summaries. The private evidence files retain the full observations."""

import os
from statistics import median
import sys

from .desktop import GIB
from .monitor import IGPU_DISPLAY


def color(text, code, *, file=None):
    stream = sys.stdout if file is None else file
    if not stream.isatty() or "NO_COLOR" in os.environ or os.environ.get("TERM") == "dumb":
        return text
    return f"\033[{code}m{text}\033[0m"


def score_text(hits, total, *, passed=True, file=None):
    text = f"{hits}/{total}"
    if total <= 0:
        return text
    if hits == total:
        code = 32 if passed else 91
    elif hits == 0:
        code = 31
    elif hits * 5 > total * 4:
        code = 33
    else:
        code = 91
    return color(text, code, file=file)


def field_score(response, *, file=None):
    return score_text(response["fields_correct"], response["fields_total"],
                      passed=response.get("correct", True) and response.get("done_reason") != "length",
                      file=file)


def speeds(responses, *, summary=False):
    """Use server timings. Decode includes reasoning and visible output together."""
    parts = []
    for key, label in (("prompt_tok_s", "prompt"), ("generation_tok_s", "generation")):
        rates = [r[key] for r in responses if r.get(key) is not None]
        if rates:
            parts.append(f"{label} {median(rates):,.2f} tok/s")
    if parts:
        print(("Median  " if summary else "Speed   ") + "  |  ".join(parts))


def clean(value):
    text = " ".join(str(value).split())
    text = "".join(c if c.isprintable() else "?" for c in text)
    return text if len(text) <= 165 else text[:162] + "..."


def advisories(events, *, file=None):
    for event in events:
        print(f"Note    Integrated GPU display timeout at boot +{event['monotonic']:.3f} s "
              "(isolated REG_WAIT).", file=file)


def problems(messages):
    missing = {
        "Dedicated GPU power unavailable", "GPU power cap differs from Phase 0",
        "Automatic cooling and clocks unverified", "Dedicated GPU power cap unknown",
        *(f"0000:03:00.0 {sensor} unavailable" for sensor in ("edge", "junction", "mem")),
    }
    if missing.issubset(messages):
        print("Stop    Dedicated GPU power, cooling and temperatures could not be verified.")
        messages = [m for m in messages if m not in missing]
    for message in dict.fromkeys(messages):
        if message.endswith(IGPU_DISPLAY):
            message = message.removesuffix(IGPU_DISPLAY) + "integrated GPU display timeout (REG_WAIT)"
        print("Stop    " + clean(message))


def memory(ram, vram, label):
    if ram is not None and vram is not None:
        print(f"{label:<8}{ram / GIB:.2f} GiB RAM available  |  {vram / GIB:.2f} GiB VRAM free")


def recovery(data):
    """Describe the final sample separately from peaks, including for older reports."""
    before, last = data.get("baseline", {}), data.get("last", {})
    fields = ("available_ram_bytes", "free_vram_bytes", "swap_used_bytes")
    if not all(key in before and key in last for key in fields):
        return
    ram, vram, swap = (last[key] - before[key] for key in fields)
    print(f"Final   Available RAM {ram / 2**20:+.1f} MiB  |  free VRAM {vram / 2**20:+.1f} MiB vs start")
    if swap > 0:
        print(f"Swap    {swap / 1024:+,.0f} KiB at timeout. Standard release requires zero net growth.")


def preflight(report, path):
    config = report.get("llama.cpp")
    target = f"llama.cpp  |  {config['requested_context']:,} tokens" if config else "Ollama"
    blocked = report["inventory_blockers"] or any(w.endswith(" warning") for w in report["warnings"])
    print(f"Preflight  {'BLOCKED' if blocked else 'OK'}  |  {target}  |  no inference")
    host = report["desktop"]
    gpu = host.get("dedicated", {})
    memory(host.get("memory", {}).get("MemAvailable_bytes"), gpu.get("vram_free_bytes"), "Now")
    if gpu.get("resumed_for_sensors"):
        print("GPU     Woke the dedicated card for sensor readings.")
    elif gpu.get("runtime_status") == "suspended":
        print("GPU     Dedicated card suspended.")
    advisories(report.get("journal_advisories", []))
    problems(report["inventory_blockers"])
    for warning in report["warnings"]:
        print("Warn    " + clean(warning))
    print(f"Report  {path}")


def workload_details(data):
    preflight_s = data.get("preflight_s")
    if preflight_s is not None:
        reads = data.get("preflight_read_bytes")
        disk = f"  |  {reads / GIB:.2f} GiB storage reads" if reads is not None else ""
        print(f"Checks  {preflight_s:.2f} s{disk}")
    response = data.get("response") or {}
    if "fields_correct" in response and not data.get("responses"):
        print(f"Score   {field_score(response)} fields  |  "
              f"{response['generation_tokens']} generated tokens including reasoning")
        if response.get("first_visible_s") is not None:
            print(f"Text    {response['first_visible_s']:.2f} s to first visible answer")
    if "records_correct" in response:
        if "literal_records" in response:
            print(f"Prose   {response['records_correct']}/{response['records_total']} marker checks passed"
                  f"  |  {response['literal_records']} with literal action labels")
        records = score_text(response["records_correct"], response["records_total"],
                             passed=response.get("correct", True))
        print(f"Tokens  {response['prompt_tokens']:,} input  |  {response['generation_tokens']:,} output"
              f"  |  {records} records correct")
        if response.get("first_visible_s") is not None:
            print(f"Text    {response['first_visible_s']:.2f} s to first visible answer")
    chat = data.get("worker_samples", {}).get("chat", {})
    peaks = chat.get("max", {})
    details = []
    if "gpu_busy_pct" in peaks:
        details.append(f"GPU peak {peaks['gpu_busy_pct']}%")
    if "rss_bytes" in peaks:
        details.append(f"worker RSS peak {peaks['rss_bytes'] / GIB:.2f} GiB")
    if "storage_read_bytes" in peaks and chat.get("initial_read_bytes") is not None:
        delta = peaks["storage_read_bytes"] - chat["initial_read_bytes"]
        details.append(f"{delta / 2**20:.1f} MiB storage reads")
    if details:
        print("Chat    " + "  |  ".join(details))


def result(data, path, *, reviewing=True):
    blocked = data.get("release") == "not requested" and data["status"] == "failed"
    status = "BLOCKED" if blocked else clean(data["status"]).upper()
    context = data.get("requested_context") or (data.get("model") or {}).get("context")
    size = f"  |  {context:,} tokens" if context else ""
    print(f"Test    {status}  |  {clean(data.get('engine', 'unknown'))}{size}")
    if reviewing:
        advisories(data.get("journal_advisories", []))
    if data.get("release") == "not requested":
        print("Stage   Stopped before loading. Zero requests. No cleanup needed.")
    reason = data.get("reason", "").removeprefix("RuntimeError: ")
    if reason == "Journal fault":
        event = next((e for e in data.get("diagnostics", []) if e.get("fatal")), None)
        if event:
            reason += f" at boot +{event['monotonic']:.3f} s  |  {event['message']}"
    if reason:
        problems(reason.split(" / "))
    if data.get("load_s") is not None:
        print(f"Load    {data['load_s']:.2f} s")
    if data.get("experiment") == "workload":
        workload_details(data)
    for response in data.get("responses") or [data.get("response")]:
        if response:
            score = "correct" if response.get("correct") else "incorrect or incomplete"
            if response.get("done_reason") == "length":
                score = "output budget exhausted"
                if not response.get("answer"):
                    score += " (no visible answer)"
            elif response.get("schema_valid") is False:
                score = "wrong JSON format, keys or types"
            elif response.get("schema_valid") and not response.get("correct"):
                score = "wrong values"
            score = color(score, 32 if score == "correct" else 31)
            if data.get("responses") and "fields_correct" in response:
                score += (f"  |  {field_score(response)} fields"
                          f"  |  {response['generation_tokens']} generated")
                if response.get("cached_tokens") is not None:
                    score += f"  |  {response['cached_tokens']:,} cached"
                if response.get("first_visible_s") is not None:
                    score += f"  |  first text {response['first_visible_s']:.2f} s"
            elapsed = response.get("elapsed_s")
            timing = f"  |  {elapsed:.3f} s" if elapsed is not None else ""
            case = clean(response.get("case", "")).replace("_", " ")
            label = f"{case}  |  " if case else ""
            print(f"Answer  {label}{score}{timing}")
            speeds([response])
    low = data.get("min", {})
    memory(low.get("available_ram_bytes"), low.get("free_vram_bytes"), "Minimum")
    if reason == "TimeoutError: Release or memory recovery unverified":
        recovery(data)
    if data.get("release") and data["release"] != "not requested":
        print("Release " + clean(data["release"]))
    if review := data.get("residual_review"):
        print(f"Swap    {review['growth_bytes'] / 1024:+,.0f} KiB after {review['stable_s']:.0f} s extra idle review")
    if reviewing:
        print(f"Files   {path}")
