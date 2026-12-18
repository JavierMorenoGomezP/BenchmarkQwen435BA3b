"""Inventory target and synthetic smoke proposal. No validated defaults yet."""

MODEL = "qwen4:35b-a3b"
DIGEST_PREFIX = "2590105c1e3f"
# First resolved on this desktop in Phase 0. See docs/state.md for provenance.
DIGEST = "2590105c1e3ff8b0af8a47323af2ad954b1d4d547ff93b56ec765f9967d397cd"
CONTEXT = 4096
OUTPUT = 512
REQUEST_SECONDS = 300
RELEASE_SECONDS = 45
TEMPLATE = "b507b9c2f6ca642bffcd06665ea7c91f235fd32daeefdf875a0f938db05fb315"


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
