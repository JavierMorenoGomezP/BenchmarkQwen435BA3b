"""A single cancellable stream. Generated content is data and reasoning is discarded."""

import http.client
import json
import math
import socket
import threading
import time

from . import ollama, phase4_score, phase5_tasks, workload
from .profile import CONTEXT, OUTPUT, REQUEST_SECONDS


def metrics(final, body, *, context=CONTEXT):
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
    if prompt + budget > context or generated > budget:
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
    target = plan.get("local_target", ollama.DEFAULT_TARGET)
    # The programming profiles have larger bounded reasoning and answer budgets.
    budget = plan["body"]["options"]["num_predict"]
    for _ in range(max(2048, 2 * budget + 128)):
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
        ollama.check_local(chunk, target.model)
        if chunk.get("digest", target.digest) not in (target.digest, "sha256:" + target.digest):
            raise ValueError("Unexpected response digest")
        if chunk.get("model") != target.model or type(chunk.get("done")) is not bool:
            raise ValueError("Unverified stream identity or termination")
        message = chunk.get("message", {})
        if not isinstance(message, dict) or message.get("tool_calls"):
            raise ValueError("Unexpected message or tool request")
        if message.get("thinking"):
            stats["reasoning_seen"] = True
        text = message.get("content", "")
        if not isinstance(text, str) or len(stats["answer"]) + len(text) > max(16384, 4 * budget):
            raise ValueError("Invalid visible output")
        if text.strip() and stats["first_visible_s"] is None:
            stats["first_visible_s"] = time.monotonic() - start
        stats["answer"] += text
        if chunk["done"]:
            stats["done_reason"] = chunk.get("done_reason")
            if "expected_text" in plan:
                stats["correct"] = stats["answer"].strip() == plan["expected_text"]
            stats.update(metrics(chunk, plan["body"], context=target.context))
            return
    raise RuntimeError("Too many stream chunks")


def llama_metrics(usage, timings, context=CONTEXT, budget=OUTPUT):
    prompt = usage.get("prompt_tokens")
    generated = usage.get("completion_tokens")
    if (type(prompt) is not int or not 0 < prompt <= context - budget
            or type(generated) is not int or not 0 < generated <= budget):
        raise ValueError("Invalid llama.cpp token counts")
    data = {"prompt_tokens": prompt, "generation_tokens": generated}
    for key, label in (("prompt", "prompt"), ("predicted", "generation")):
        ms = timings.get(key + "_ms")
        count = timings.get(key + "_n")
        if (type(ms) not in (int, float) or not math.isfinite(ms) or ms < 0
                or type(count) is not int or count < 0
                or (key == "prompt" and count > prompt)
                or (key == "predicted" and count != generated)):
            raise ValueError("Missing or invalid llama.cpp timings")
        data[label + "_s"] = ms / 1000
        # This pinned llama-server accounts for the first output token during
        # prefill. Its decode timer covers only the subsequent intervals.
        timed = count - 1 if key == "predicted" else count
        data[label + "_tok_s"] = timed * 1000 / ms if timed and ms else None
    data["timed_generation_tokens"] = generated - 1
    data["evaluated_prompt_tokens"] = timings["prompt_n"]
    cached = timings.get("cache_n")
    if cached is not None and (type(cached) is not int or not 0 <= cached <= prompt):
        raise ValueError("Invalid cached token count")
    data["cached_tokens"] = cached
    return data


def receive_llama(response, plan, stats, start):
    if response.status != 200:
        raise RuntimeError(f"Chat HTTP {response.status}")
    usage, timings = {}, {}
    visible = ""
    # Each SSE data line can have a blank delimiter, including during reasoning.
    for _ in range(max(4096, 2 * plan["body"].get("max_tokens", OUTPUT) + 128)):
        line = response.readline(65537)
        if not line or len(line) > 65536:
            raise RuntimeError("Incomplete or oversized llama.cpp stream")
        if not line.strip() or line.startswith(b":"):
            continue
        if not line.startswith(b"data:"):
            raise ValueError("Unexpected server event")
        payload = line[5:].strip()
        if payload == b"[DONE]":
            if not stats["done_reason"]:
                raise ValueError("Missing finish reason")
            stats.update(llama_metrics(usage, timings, plan.get("context", CONTEXT),
                                       plan["body"].get("max_tokens", OUTPUT)))
            if plan.get("mtp_test"):
                for key in ("draft_n", "draft_n_accepted"):
                    if key in timings:
                        stats[key] = timings[key]
            if plan.get("experiment") == "workload":
                if plan.get("thinking_case"):
                    if ("<think>" in visible or "</think>" in visible
                            or stats["reasoning_seen"] != (plan["effort"] != "off")):
                        stats["unverified_reasoning"] = True
                    else:
                        stats["answer"] = visible
                    scorer = phase5_tasks if plan.get("phase5") else phase4_score
                    stats.update(scorer.score(stats["answer"], plan["expected"]))
                    details = usage.get("completion_tokens_details") or {}
                    count = details.get("reasoning_tokens")
                    if type(count) is int and 0 <= count <= stats["generation_tokens"]:
                        stats["reported_reasoning_tokens"] = count
                else:
                    stats.update(workload.score(stats["answer"], plan["expected"], plan.get("output_style", "json")))
                stats["occupancy_verified"] = (
                    stats["prompt_tokens"] == stats["evaluated_prompt_tokens"] == plan["prompt_tokens"]
                    and stats["cached_tokens"] in (None, 0))
                if plan.get("resident") and plan.get("warm"):
                    cached = stats["cached_tokens"]
                    stats["occupancy_verified"] = (
                        cached is not None and stats["prompt_tokens"] == plan["prompt_tokens"]
                        and stats["evaluated_prompt_tokens"] + cached == plan["prompt_tokens"])
                if plan.get("scenario") and stats["done_reason"] == "length":
                    stats["correct"] = False
            else:
                stats["correct"] = stats["answer"].strip() == plan["expected_text"]
            return
        chunk = json.loads(payload, parse_constant=ollama.reject_constant)
        if chunk.get("error") or chunk.get("model") != plan["body"]["model"]:
            raise ValueError("Unexpected llama.cpp response")
        usage = chunk.get("usage") or usage
        timings = chunk.get("timings") or timings
        choices = chunk["choices"]
        if not choices:
            continue
        if len(choices) != 1 or stats["done_reason"]:
            raise ValueError("Unexpected additional completion")
        delta = choices[0]["delta"]
        if delta.get("tool_calls") or delta.get("function_call"):
            raise ValueError("Unexpected tool request")
        reasoning = delta.get("reasoning_content") or delta.get("reasoning")
        if reasoning:
            if not isinstance(reasoning, str):
                raise ValueError("Invalid reasoning stream")
            if reasoning.strip() or plan.get("effort", "off") == "off":
                stats["reasoning_seen"] = True
        content = delta.get("content") or ""
        limit = 32768 if plan.get("scenario") else 16384
        if plan.get("mega3_part") in (3, 6) or plan.get("phase5"):
            # Keep the same bounded character allowance per token for 16K/32K output trials.
            limit = max(limit, min(131072, 4 * plan["body"]["max_tokens"]))
        if not isinstance(content, str) or len(visible) + len(content) > limit:
            raise ValueError("Invalid visible output")
        if content.strip() and stats["first_visible_s"] is None:
            stats["first_visible_s"] = time.monotonic() - start
        visible += content
        if not plan.get("thinking_case"):
            stats["answer"] = visible
        stats["done_reason"] = choices[0].get("finish_reason")
    raise RuntimeError("Too many stream events")


class Chat:
    def __init__(self, plan, port, server=None):
        self.plan = plan
        self.port = port
        self.server = server
        self.cancelled = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.sock = None
        self.error = None
        self.stats = {"answer": "", "first_visible_s": None, "reasoning_seen": False,
                      "correct": None, "done_reason": None}

    def run(self):
        start = time.monotonic()
        if self.server:
            self.stats["launch_to_request_s"] = start - self.server.start_time
        conn = None
        try:
            if self.server:
                conn = self.server.connection(self.plan["timeout_seconds"])
                path, headers, reader = "/v1/chat/completions", self.server.headers(), receive_llama
            else:
                conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=REQUEST_SECONDS)
                path, headers, reader = "/api/chat", {"Content-Type": "application/json"}, receive
            conn.connect()
            self.sock = conn.sock
            if not self.server:
                self.port.value = self.sock.getsockname()[1]
            if self.cancelled.is_set():
                return
            conn.request("POST", path, json.dumps(self.plan["body"]), headers)
            with conn.getresponse() as response:
                reader(response, self.plan, self.stats, start)
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.stats["elapsed_s"] = time.monotonic() - start
            if conn is not None:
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
