"""A single cancellable stream. Generated content is data and reasoning is discarded."""

import http.client
import json
import socket
import threading
import time

from . import ollama
from .profile import CONTEXT, DIGEST, MODEL, REQUEST_SECONDS


def metrics(final, body):
    keys = ("load_duration", "total_duration", "prompt_eval_count", "prompt_eval_duration",
            "eval_count", "eval_duration")
    if any(type(final.get(k)) is not int or final[k] < 0 for k in keys):
        raise ValueError("Missing or invalid timing or token counts")
    cached = final.get("prompt_eval_cached_count", 0)
    prompt = final["prompt_eval_count"]
    generated = final["eval_count"]
    if type(cached) is not int or not 0 <= cached <= prompt or not prompt:
        raise ValueError("Invalid prompt accounting")
    budget = body["options"]["num_predict"]
    if prompt + budget > CONTEXT or generated > budget:
        raise ValueError("Token reserve or output limit exceeded")
    prompt_ns = final["prompt_eval_duration"]
    generation_ns = final["eval_duration"]
    return {
        "load_s": final["load_duration"] / 1e9,
        "server_total_s": final["total_duration"] / 1e9,
        "prompt_tokens": prompt, "cached_tokens": final.get("prompt_eval_cached_count"),
        "generation_tokens": generated,
        "prompt_s": prompt_ns / 1e9, "generation_s": generation_ns / 1e9,
        "prompt_tok_s": (prompt - cached) * 1e9 / prompt_ns if prompt_ns else None,
        "generation_tok_s": generated * 1e9 / generation_ns if generation_ns else None,
    }


def receive(response, plan, stats, start):
    if response.status != 200:
        raise RuntimeError(f"Chat HTTP {response.status}")
    for _ in range(2048):
        line = response.readline(65537)
        if not line:
            raise RuntimeError("Partial stream without done")
        if len(line) > 65536:
            raise ValueError("Oversized stream chunk")
        if not line.strip():
            continue
        chunk = json.loads(line, parse_constant=ollama.reject_constant)
        if not isinstance(chunk, dict) or chunk.get("error"):
            raise ValueError("Chat returned an error")
        ollama.check_local(chunk)
        if chunk.get("digest", DIGEST) not in (DIGEST, "sha256:" + DIGEST):
            raise ValueError("Unexpected response digest")
        if chunk.get("model") != MODEL or type(chunk.get("done")) is not bool:
            raise ValueError("Unverified stream identity or termination")
        message = chunk.get("message", {})
        if not isinstance(message, dict) or message.get("tool_calls"):
            raise ValueError("Unexpected message or tool request")
        if message.get("thinking"):
            stats["reasoning_seen"] = True
        text = message.get("content", "")
        if not isinstance(text, str) or len(stats["answer"]) + len(text) > 16384:
            raise ValueError("Invalid visible output")
        if text.strip() and stats["first_visible_s"] is None:
            stats["first_visible_s"] = time.monotonic() - start
        stats["answer"] += text
        if chunk["done"]:
            stats.update(done_reason=chunk.get("done_reason"),
                         correct=stats["answer"].strip() == plan["expected_text"])
            stats.update(metrics(chunk, plan["body"]))
            return
    raise RuntimeError("Too many stream chunks")


class Chat:
    def __init__(self, plan, port):
        self.plan = plan
        self.port = port
        self.cancelled = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.sock = None
        self.error = None
        self.stats = {"answer": "", "first_visible_s": None, "reasoning_seen": False,
                      "correct": None, "done_reason": None}

    def run(self):
        conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=REQUEST_SECONDS)
        start = time.monotonic()
        try:
            conn.connect()
            self.sock = conn.sock
            self.port.value = self.sock.getsockname()[1]
            if self.cancelled.is_set():
                return
            conn.request("POST", "/api/chat", json.dumps(self.plan["body"]),
                         {"Content-Type": "application/json"})
            with conn.getresponse() as response:
                receive(response, self.plan, self.stats, start)
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.stats["elapsed_s"] = time.monotonic() - start
            conn.close()

    def cancel(self):
        self.cancelled.set()
        if self.sock is not None:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if self.thread.ident is not None:
            self.thread.join(1)
