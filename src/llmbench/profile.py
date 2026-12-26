"""Pinned model, hardware-independent options and shared worker plans."""

from pathlib import Path

MODEL = "qwen4:35b-a3b"
DIGEST_PREFIX = "2590105c1e3f"
# First resolved on this desktop in Phase 0. See docs/state.md for provenance.
DIGEST = "2590105c1e3ff8b0af8a47323af2ad954b1d4d547ff93b56ec765f9967d397cd"
CONTEXT = 4096
# Ordered allocation experiments. Each step is a separate manual run.
ALLOCATION_CONTEXTS = (8192, 16384, 32768, 65536, 98304, 131072)
# Phase 4 windows are separate from the Phase 3 allocation sequence.
P4M1_WINDOWS = (12288, 16384, 24576, 32768)
P4M2_WINDOWS = (16384, 24576, 32768, 49152, 65536)
P4M3_WINDOWS = (196608, 262144)
WORKER_CONTEXTS = set(ALLOCATION_CONTEXTS).union(P4M1_WINDOWS, P4M2_WINDOWS, P4M3_WINDOWS)
EFFORTS = ("off", "low", "high", "xhigh")
OUTPUT = 512
REQUEST_SECONDS = 300
RELEASE_SECONDS = 45
TEMPLATE = "b507b9c2f6ca642bffcd06665ea7c91f235fd32daeefdf875a0f938db05fb315"

MODEL_STORE = Path("/usr/share/ollama/.ollama/models")
# The model layer of the pinned Ollama manifest DIGEST, excluding the vision projector.
MODEL_LAYER = "daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5"
UNSLOTH = {
    "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf":
        "9ac1d6d207656af457571f7acd06896f0af1a71c40cd14ea1c99d2c1d2bd1832",
    "Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf":
        "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4",
}
SERVER = "/usr/local/lib/ollama/llama-server"
# Installed build 59b716523 and ROCm backend, preflight-7d0c8dfeabf44cafa88ae80c06619f89.
RUNTIME = {
    "llama-server": "233365c647e462fa783d479565ce0e08c81654503b8024cb607f51b696ea9a81",
    "libllama-server-impl.so": "b0e02d3f74062eefb698c9324b05bb87f0583e148370376a31b761ca9f89599f",
    "libggml-hip.so": "5a037e46f85c0b9c070943e8a6ff13bfb938582ab70402702d73c6a9c5b0452f",
}
# Reviewed 64K resident continuation. Keep the original pins for archived comparisons.
RESIDENT_OLLAMA = "0.40.26"
RESIDENT_KERNEL = "7.0.0-56-generic"
RESIDENT_BUILD = "868803eb5"
RESIDENT_RUNTIME = {
    "llama-server": RUNTIME["llama-server"],
    "libllama-server-impl.so": "4d60bd951e2f0918395d643ebdfbe2a9817d8c43f4d1be174c45d4e6963b05fd",
    "libggml-hip.so": "6315dc0747ee8f373d08f95bfcb60c402c5278306e4be87192d6617d37e6da25",
}
VULKAN_FILES = {
    "/usr/local/lib/ollama/vulkan/libggml-vulkan.so": "77bbc1955934173738c83fd7c2e441a86b534a031c9481afb5cb7f14a06ee3ce",
    "/usr/share/vulkan/icd.d/radeon_icd.json": "bca32a660ca32a42b598d53cdc63b3e3e917ea40c0b3b1e00fdbd3115280b51d",
    "/usr/lib/x86_64-linux-gnu/libvulkan_radeon.so": "03ba104611f1eef6f6de94e49fac00dc90711d40f937e7272e78f1328ee53e47",
    "/usr/lib/x86_64-linux-gnu/libvulkan.so.1.4.341": "def4af45e9e5784cf65eaaaa289530a5c73546b01015da4c0920ef0a144fe189",
}
BACKEND_ORDER = ("ROCm0", "Vulkan0", "Vulkan0", "ROCm0", "ROCm0", "Vulkan0")
MTP_ORDER = (0, 2, 2, 0, 0, 2)
# Reviewed Phase 3 and 4 batches. Preserve the original on-disk identifiers.
P3P8_REVIEW_BATCH = "mtp-tasks-bbcf45285b2545d89f364219ca063718"
P3P8_REVIEW_SHA256 = "ab20cc6e7c9314d9071efcdc3e574aeff41443f2e6e1ece91ca6c5c5c36eae54"
P3P9_REVIEW_BATCH = "mtp-prose-60a001b7432249fe85748987443615af"
P3P9_REVIEW_SHA256 = "db24d37336260108764cd52bf80776c0c2221c80e49aaab143231d61b7732f08"
P4_PILOT_BATCH = "thinking-25a06afcf347488a823018a154e7bd0d"
P4_PILOT_SHA256 = "38099c3ef1fa6ea6aa2c2d8f80af2abdd06d2f439c7bb9c1f30844a0a736578b"
P4M1_PRELOAD_BATCH = "mega-693edb48fc654c86b401eb2aa702f30c"
P4M1_PRELOAD_SHA256 = "4b9925536ccfde178abe22b6af377ac9738f5dcd075134916575ddffa4d53843"
P4M1_PARTIAL_BATCH = "mega-74d56720d9ec473ba478e252029cee26"
P4M1_PARTIAL_SHA256 = "7d56bc7e7e5c56b9f36d613e31aa965e31f03f62d56f8aed51b1da59ae685ab2"
P4M1_PSI_BATCH = "mega-174e4289b8dc4b0d9ece40b808fcb690"
P4M1_PSI_SHA256 = "b8ac6fd1caab7c0d94b83ae92c6b4d0fd92968871a3fe2170a503bcd715a17a7"
P4M1_COMPLETE = "mega-8f2a3a7b614c4a16a1559798e2dd9409"
P4M1_COMPLETE_SHA256 = "59ddbf0b0f8afe07941a82bd0e6729cfd0aeb131d25859112f63c6b66d1924f2"
P4M2_STOP = "mega2-full-2fc552c947bc45d89047abf306280f94"
P4M2_STOP_SHA256 = "08544fa961f51d1e46bea21ae6a6241e5636ea95bb18189af1cdc10e76b001b1"
P4M2_COMPLETE = "mega2-full-a1bb69d3c969496f9f8aeeb9c493970d"
P4M2_COMPLETE_SHA256 = "a7df26c0adbbcc7b129b1b38e2f4fb672e4b864a7d08ef97287e83088696e470"


def enable_mtp(cmd, depth):
    cmd[cmd.index("--spec-type") + 1] = "draft-mtp"
    cmd.extend(["--spec-draft-n-max", str(depth), "--spec-draft-type-k", "q8_0",
                "--spec-draft-type-v", "q8_0"])


def smoke_preview():
    return {
        "offline": True,
        "condition": "Pinned local build, advertised false, idle service and healthy watchdog",
        "max_chat_requests": 1,
        "placement": "automatic",
        "release_timeout_seconds": RELEASE_SECONDS,
        "method": "POST",
        "path": "/api/chat",
        "timeout_seconds": REQUEST_SECONDS,
        "expected_text": "42",
        "body": {
            "model": MODEL,
            "stream": True,
            "think": False,
            "keep_alive": "5s",
            "messages": [{"role": "user", "content": "What is 19 + 23? Reply with only the integer."}],
            "options": {"num_ctx": CONTEXT, "num_predict": OUTPUT, "temperature": 0},
        },
    }


def llama_preview(weights="installed", *, context=CONTEXT):
    if context != CONTEXT and (context not in WORKER_CONTEXTS or weights != "installed"):
        raise ValueError("Unsupported standalone context or build")
    if weights == "installed":
        files = {str(MODEL_STORE / "blobs" / f"sha256-{MODEL_LAYER}"): MODEL_LAYER}
        alias, layers = "qwen4-35b-a3b-q4-k-m", 35
    elif weights == "ud-iq4-xs":
        files = {str(MODEL_STORE / "gguf" / "UD-IQ4_XS" / name): sha
                 for name, sha in UNSLOTH.items()}
        alias, layers = "qwen4-35b-a3b-ud-iq4-xs", 99
    else:
        raise ValueError("Unknown standalone weights")
    plan = smoke_preview()
    plan.update(
        engine="llama.cpp", weights=weights, gpu_layers=layers,
        condition="Verified GGUF, idle Ollama and healthy watchdog",
        placement="ROCm0 with lazy CPU embeddings", path="/v1/chat/completions",
        gguf_sha256=files, load_timeout_seconds=180,
        command=[
            SERVER, "--offline", "--host", "{run_dir}/server.sock", "--no-webui", "--no-agent",
            "-m", next(iter(files)), "--alias", alias, "--device", "ROCm0",
            "-ngl", str(layers), "-t", "6", "-fa", "on", "-np", "1", "-c", str(context),
            "-ctk", "q8_0", "-ctv", "q8_0", "-b", "512", "-ub", "512",
            "--jinja", "--reasoning", "off", "--load-mode", "mmap", "--lazy-mode", "on",
            "-ot", "per_layer_token_embd=CPU", "--spec-type", "none", "--no-mmproj",
            "--no-warmup", "--slots", "--log-verbosity", "4",
        ],
    )
    # Keep the 4K manifests identical for the repeatability evidence check.
    if context in WORKER_CONTEXTS:
        plan.update(experiment="allocation", context=context)
    plan["body"] = {
        "model": alias, "stream": True, "stream_options": {"include_usage": True},
        "messages": plan["body"]["messages"], "temperature": 0, "max_tokens": OUTPUT,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    return plan


WORKLOAD_CONTEXTS = (16384, 32768, 65536, 98304, 131072)
WORKLOAD_OUTPUT = 1024


COMPARISON_WINDOWS = (131072, 98304, 65536, 32768, 16384)
COMPARISON_SECONDS = 1200


PLACEMENT_CONTEXT = 32768
PLACEMENT_CANDIDATES = (36, 37)
# Window, number of synthetic incidents, independent seeds for the three pairs.
CONFIRMATION_CASES = ((32768, 743, (84101, 84102, 84103)),
                      (131072, 2988, (84201, 84202, 84203)))


def worker(context, effort, budget, *, kv="q8_0", layers=37, depth=2):
    if kv not in ("q8_0", "f16", "q4_0") or layers not in (33, 35, 37) or depth not in (0, 2):
        raise ValueError("Unsupported worker settings")
    if effort not in EFFORTS:
        raise ValueError("Unsupported GGUF reasoning effort")
    plan = llama_preview("installed", context=context)
    del plan["expected_text"]
    plan.update(experiment="workload", effort=effort, output_style="quality", mtp_test=True,
                draft_max=depth, device="ROCm0", gpu_layers=layers, margin_tokens=512, sizing_seconds=30)
    cmd = plan["command"]
    cmd[cmd.index("-ngl") + 1] = str(layers)
    if depth:
        enable_mtp(cmd, depth)
    if kv != "q8_0":
        for flag in ("-ctk", "-ctv", "--spec-draft-type-k", "--spec-draft-type-v"):
            if flag in cmd:
                cmd[cmd.index(flag) + 1] = kv
    if effort != "off":
        cmd[cmd.index("--reasoning") + 1] = "on"
        cmd.extend(["--reasoning-effort", effort])
    cmd.extend(["--reasoning-format", "deepseek"])
    plan["body"].update(max_tokens=budget, chat_template_kwargs={
        "enable_thinking": effort != "off", "reasoning_effort": effort})
    return plan
