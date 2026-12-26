# Running Qwen4 on this PC

**Start with `code` for difficult programming.** Use llama.cpp from the installed Ollama package, the existing Q4_K_M text weights, ROCm0, 37 of 42 layers on the GPU, Q8_0 key and value caches, MTP depth 2, one 64K slot, xhigh and 8K output. Aim for 24K input. Keep the screen on the integrated GPU. No installation, model conversion, pull, service change or sudo is needed on the measured setup.

The application test scored 57/60 for this combination. An independent check still missed a required boundary condition. Treat every answer as a proposal. A local model can suggest a patch, but a human owns the decision to apply it.

## 1. Check readiness

Run from a regular Ubuntu Bash terminal on the measured machine. Keep Ollama running idle with no loaded models. Close Open WebUI and other inference clients. Save work. Do not start a batch or leave this running unattended. All commands below assume this checkout.

```bash
cd ~/Projects/BenchmarkQwen435BA3b
PYTHONPATH=src python3 -B -m llmbench review
PYTHONPATH=src python3 -B -m llmbench phase0_check --engine llama.cpp --weights installed --context 65536
```

As of 26 December 2026 the last answer was correct but recovery timed out. Swap ended 372 KiB higher. The latest worker exited zero. This guide leaves that result intact. If the machine rebooted, review the previous shutdown and current boot before any new work. Stop on unresolved faults, unexpected processes or uncertain recovery.

```bash
journalctl -b -1 -p warning --no-pager | tail -80
journalctl -b 0 -p warning --no-pager | tail -80
```

A missing prior journal cannot establish a clean shutdown. The helper checks current idle resources for 60 seconds. On the same boot it also checks the previous worker’s memory baseline. It never writes to the benchmark history. If blocked, inspect the reason and stop. A hash scan reads 33.60 GiB from storage before loading. This is separate from inference. The first load on the latest run took 44 s, the next six took about 3 s. Scans, cooling and idle checks add time.

## 2. Make the local command available

Paste this block once per terminal. It defines `q4` for this shell. It copies the one-request example at the end of this guide into an isolated local directory. No model loads during setup. The helper uses this checkout's private worker, tokenizer, watchdog, resource checks and streaming client. It is an application example reviewed offline. It has not been exercised against a live model.

```bash
cd ~/Projects/BenchmarkQwen435BA3b &&
umask 077 &&
mkdir -p .local/manual &&
Q4_DIR=$(mktemp -d .local/manual/use-XXXXXXXX) &&
awk '/^```python$/{p=1; next} /^```$/{p=0} p' Qwen4-Human-Context.md > "$Q4_DIR/ask.py"
q4() { ( cd ~/Projects/BenchmarkQwen435BA3b && PYTHONPATH=src python3 -B "$Q4_DIR/ask.py" "$@" ); }
q4 --list
q4 --show code
```

## 3. Choose one command

`q4 NAME FILE` accepts a UTF-8 prompt file or `-` for standard input. Each invocation starts a private worker, sends at most one chat and stops it. It does not keep earlier replies. The first command below is a self-contained programming example. Run only the example you intend.

```bash
q4 code - <<'PROMPT'
Review this Python function. The policy rejects an amount equal to or above
the limit. Supply the smallest diff and tests just below, at and above 100.
Explain the risk. Do not alter unrelated behavior.
def allowed(amount, limit=100):
    return amount <= limit
PROMPT
```

For real work, prepare your own file containing the task, selected source and tests. The following block creates a new file in this terminal's private directory, opens it in your editor and asks the model once if you save a nonempty prompt.

```bash
prompt=$(mktemp "$Q4_DIR/prompt-XXXXXXXX")
nano "$prompt" && test -s "$prompt" && q4 code "$prompt"
```

| Choose one | Use | Effort | Window / maximum input / total output, K | GPU layers / KV / MTP |
|---|---|---|---|---|
| `q4 code "$prompt"` | hard patches, regressions, API, state | xhigh | 64 / 48 / 8 | 37 / Q8 / 2 |
| `q4 report "$prompt"` | final synthesis from verified notes | xhigh | 64 / 32 / 8 | 37 / Q8 / 2 |
| `q4 quick "$prompt"` | short, easy labels with a check | off | 64 / 8 / 2 | 37 / Q8 / 2 |
| `q4 extract "$prompt"` | small batches, routine transformation | low | 64 / 32 / 4 | 37 / Q8 / 2 |
| `q4 summary "$prompt"` | complex summary pilot | high | 64 / 24 / 16 | 37 / Q8 / 2 |
| `q4 export "$prompt"` | small ordered exports with exact ID checks | low | 64 / 24 / 16 | 37 / Q8 / 2 |
| `q4 lookup96 "$prompt"` | historical retrieval | low | 96 / 64 / 4 | 35 / Q8 / 0 |
| `q4 lookup128 "$prompt"` | historical retrieval | low | 128 / 96 / 4 | 35 / Q8 / 0 |
| `q4 lookup192 "$prompt"` | historical sparse lookup | low | 192 / 128 / 4 | 33 / Q4 / 0 |
| `q4 lookup256 "$prompt"` | historical capacity limit | low | 256 / 192 / 4 | 33 / Q4 / 0 |

**Compatibility.** Only the 64K xhigh/8K setup was run on the newer runtime. Other 64K modes are supervised proposals. Large profiles are historical references. The example deliberately refuses a mismatched build. Current 0.40.26 pins cover 64K only. Use `q4 --show lookup256` to see exact historical arguments offline. Large calls may exceed the helper's 300 s or 16,384 visible-character ceiling. Do not bypass these checks or downgrade the installation. Prefer splitting work.

In `q4 --show code` the placeholder `{run_dir}/server.sock` is a private Unix socket. The client sends an authenticated `POST /v1/chat/completions` and reads only visible text. The real prompt replaces the preview. Switch presets only after the previous run exits. If idle checks detect pressure or at least 16 MiB swap in use, stop and inspect before proceeding. The command uses strict recovery, so even small net swap growth can stop a call. A completed answer may be saved as `answer.txt` before cleanup fails. Treat it as unverified. No HTTP port is opened. Do not send these flags to `ollama run`. Its automatic placement stopped in 3/3 attempts. The installed model includes the 13.11 GiB per-layer token table. Memory mapping lets the system read needed pages into RAM. The text worker omits the vision projector. Q4_K_M describes stored weights. Q8 and Q4 in the table mean `q8_0` and `q4_0` for both KV caches. MTP uses the model's own prediction layer to draft up to two tokens.

## 4. Work effectively

- K means 1,024 tokens. Count the whole rendered request, including system text, examples and history. Input + output allowance + 512 must fit. Reasoning consumes output tokens before you see text. Avoid filling a window just because it fits.
- For demanding programming, include the failing example, exact expected behavior, relevant functions, callers, constraints and tests. Start at 8-24K. Expand toward 48K only when a dependency truly matters. Use a second focused review for boundary directions, empty inputs, state transitions and unintended API changes. Give it the actual diff and failing evidence. Inspect manually, then run trusted tests in isolation. Never pipe output into a shell, Git or an editor command.
- Xhigh/8K solved 11/12 in the matched budget screen. Xhigh/16K and 32K repeated the answers. High needed more room on those examples. Low won the older mixed screen. Off sometimes added hundreds of unexpected IDs. Validate completeness and reject invented data. The real project and prose tasks remain unqualified.
- A stable repeated prefix can save time in a resident application. The new build's seven cold requests had a 16.44 s median, exact repeats 3.52 s. Edits cost about 16 s again. These times exclude model loading. The helper intentionally uses a fresh process for each call.
- Press Ctrl+C once to interrupt. Wait for exit. Check idle status before another call. On timeout, abnormal restart, lost sensors, driver error, active swap, output limit or ambiguous cleanup, stop and inspect. No retries or shutdown. Manual runs use unique directories under `.local/manual/`. Logs can contain sensitive data. Use sanitized inputs, keep them local and protect the directory.

## 5. What else was measured

The full set of observed standalone server families is below. Some settings were experimental controls. The 4K-256K range was tested at discrete sizes. These rows do not imply every cross-product of options was tried. To inspect any actual saved command without loading weights, use the read-only inventory below. It excludes prompts.

| Device | GPU layers | K/V | MTP | Effort | Windows in K |
|---|---:|---|---:|---|---|
| ROCm0 | 35 | Q8 | 0 | off | 4, 8, 16, 32, 64, 96, 128 |
| ROCm0 | 36 | Q8 | 0 | off | 32 |
| ROCm0 | 37 | Q8 | 0 | off | 16, 32, 128 |
| Vulkan0 | 37 | Q8 | 0 | off | 32 |
| ROCm0 | 37 | Q8 | 2 | off, low, high, xhigh | 12, 16, 24, 32, 48, 64 |
| ROCm0 | 37 | F16 | 2 | low | 16, 32 |
| ROCm0 | 37 | Q8 | 0 | low | 16, 32, 96, 128 |
| ROCm0 | 35 | Q8 | 2 | low | 16, 32, 96, 128 |
| ROCm0 | 35 | Q8 | 0 | low | 64, 96, 128 |
| ROCm0 | 35 | Q4 | 2 | low | 96, 128 |
| ROCm0 | 33 | Q8 | 0 | low | 96, 128 |
| ROCm0 | 33 | Q4 | 0 | low | 96, 128, 192, 256 |

```bash
PYTHONPATH=src python3 -B - <<'PY'
from llmbench import evidence
import shlex
rows = set()
for path in evidence.runs():
    p = evidence.read(path / "manifest.json")["plan"]
    if "command" in p:
        budget = p.get("body", {}).get("max_tokens", "per-turn")
        rows.add(f"output={budget}  " + shlex.join(p["command"]))
print("\n".join(sorted(rows)))
PY
```

## Local command source

This is the source extracted in step 2. It uses the project at revision `1d4e38d`. All activity stays local. A manual request is separate from the benchmark history. It cannot certify accuracy, resolve benchmark failures or resume the queue.

```python
import fcntl, json, os, platform, shlex, sys, tempfile, time
from pathlib import Path
from llmbench import evidence, llama, monitor, phase0_check, profile, runner

# window, maximum rendered input, output (Ki tokens), effort, layers, KV, depth
modes = {
    "code": (64,48,8,"xhigh",37,"q8_0",2),
    "report": (64,32,8,"xhigh",37,"q8_0",2),
    "quick": (64,8,2,"off",37,"q8_0",2),
    "extract": (64,32,4,"low",37,"q8_0",2),
    "summary": (64,24,16,"high",37,"q8_0",2),
    "export": (64,24,16,"low",37,"q8_0",2),
    "lookup96": (96,64,4,"low",35,"q8_0",0),
    "lookup128": (128,96,4,"low",35,"q8_0",0),
    "lookup192": (192,128,4,"low",33,"q4_0",0),
    "lookup256": (256,192,4,"low",33,"q4_0",0),
}

class Log:
    def __init__(self):
        self.path = Path(tempfile.mkdtemp(dir=".local/manual"))
        print("Private run", self.path, file=sys.stderr)
    def event(self, kind, **data):
        with (self.path/"events.jsonl").open("a") as f:
            print(json.dumps([time.time(), kind, data.get("returncode")]), file=f)

def main(args):
    if args == ["--list"]:
        print(*modes)
        return
    show = args[:1] == ["--show"]
    if len(args) != 2 or args[int(show)] not in modes:
        raise SystemExit("q4 NAME FILE | q4 --show NAME | q4 --list")
    win, limit, out, effort, layers, kv, depth = modes[args[int(show)]]
    p = profile.worker(win*1024, effort, out*1024, kv=kv, layers=layers, depth=depth)
    p.update(kv_type=kv, thinking_case=True)
    body = p["body"]
    body["messages"][0]["content"] = "PROMPT"
    if show:
        print(shlex.join(p["command"]), json.dumps(body), sep="\n")
        return
    text = (sys.stdin.read() if args[1]=="-" else Path(args[1]).read_text(encoding="utf-8")).strip()
    if not text or "<|" in text or len(text.encode()) > 1000000:
        raise SystemExit("Empty, reserved-token or oversized input")
    body["messages"][0]["content"] = text
    # Use the transport without a synthetic scorer. Ignore its equality flag.
    p.update(experiment="manual", expected_text="", offline=False)
    with (evidence.output_dir("smoke")/"smoke.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        report = phase0_check.preflight("llama.cpp", context=p["context"])
        runner.validate(report)
        if report["ollama"]["version"] == profile.RESIDENT_OLLAMA:
            p["runtime_build"] = profile.RESIDENT_BUILD
            kernel = profile.RESIDENT_KERNEL
        elif report["ollama"]["version"] == "0.40.21":
            kernel = "7.0.0-48-generic"
        else:
            raise RuntimeError("Review updated runtime")
        if platform.release() != kernel:
            raise RuntimeError("Review changed kernel")
        previous = None
        history = evidence.runs()
        if history:
            last = history[-1]
            old = evidence.read(last/"result.json")
            if old["release"] == "unverified":
                if last.name != "smoke-20261226T105620.432045Z-26c0f077":
                    raise RuntimeError("Review the latest failure before use")
                if evidence.read(last/"manifest.json")["boot"] == monitor.boot_id():
                    previous = old["baseline"]
        log = Log()
        stats = dict(engine="llama.cpp", samples=0, min={}, max={}, diagnostics=[],
                     mtp_test=True, load_observed=False)
        server = llama.Server(log, p)
        watch = runner.Watchdog(runner.initial_caps(report["desktop"]))
        def sample():
            packet = watch.next(log)
            if packet:
                runner.observe(stats, packet)
            return packet
        try:
            until = time.monotonic()+60
            print("Checking 60 seconds of idle resources", file=sys.stderr)
            while time.monotonic() < until:
                packet = sample()
                if not packet:
                    continue
                if stats["samples"] == 1:
                    if [e for e in packet["events"] if e.get("advisory")] != report["journal_advisories"]:
                        raise RuntimeError("Journal changed")
                now, start = stats["last"], stats["baseline"]
                if previous and not runner.headroom_recovered(previous, now):
                    raise RuntimeError("Prior memory headroom has not recovered")
                if not runner.recovered(start, now) or not runner.stable_swap(now, start):
                    raise RuntimeError("Idle memory unstable")
            llama.verify_files(report["llama.cpp"], p)
            try:
                server.start()
                while not server.idle():
                    sample()
                    if time.monotonic()-server.start_time > 180:
                        raise TimeoutError("Load deadline")
                server.placement()
                stats["load_observed"] = True
                n = server.count_tokens(body)
                if n > 1024*limit or n+1024*out+512 > 1024*win:
                    raise ValueError(f"Split input ({n} tokens)")
                while not sample():
                    server.check()
                # Keep the template checks above. Collect plain visible text without a fixture scorer.
                runner.request(dict(p, thinking_case=False), log, stats, watch, server)
                a = stats["response"]
                if not server.idle() or a["prompt_tokens"] != n:
                    raise RuntimeError("Unexpected slot or input")
                if a["done_reason"] != "stop" or not a["answer"].strip():
                    raise RuntimeError("Empty or incomplete answer")
                if a["reasoning_seen"] != (effort != "off") or any(
                        tag in a["answer"] for tag in ("<think>", "</think>")):
                    raise RuntimeError("Check thinking mode")
                (log.path/"answer.txt").write_text(a["answer"], encoding="utf-8")
            finally:
                server.stop()
            if server.process.returncode not in (0,-15):
                raise RuntimeError("Unexpected worker exit")
            runner.verify_release(log, stats, watch)
            print("".join(c for c in a["answer"] if c.isprintable() or c in "\n\t"))
        finally:
            watch.close()

if __name__ == "__main__":
    os.umask(0o077)
    main(sys.argv[1:])
```
