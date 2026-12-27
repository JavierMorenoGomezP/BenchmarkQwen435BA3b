"""Offline editor profiles, model identity, response and cleanup checks."""

import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from llmbench import chat, evidence, monitor, ollama, programming as app, runner


def make_plan(key="glimmer", **changes):
    settings = json.loads(app.CONFIG.read_text())[key]
    return app.plan_for(key, "example", {**settings, **changes})


class Profiles(unittest.TestCase):
    def test_settings(self):
        for key, name, ctx, cap, budget in (
                ("glimmer", "muse-glimmer-1.5:latest", 16384, 10240, 4096),
                ("qwen38", "qwen3.8:27b", 32768, 22528, 8192)):
            p = make_plan(key)
            b = p["body"]
            self.assertEqual(p["input_cap"], cap)
            self.assertEqual(b["model"], name)
            self.assertEqual(b["options"], dict(num_ctx=ctx, num_predict=budget, temperature=0, seed=7900))
            self.assertEqual((b["think"], b["keep_alive"], b["truncate"]), ("medium", "5s", False))
            self.assertNotIn("num_gpu", b["options"])

    def test_tuning_is_bounded(self):
        self.assertEqual(make_plan(effort="high")["body"]["think"], "high")
        for change in (dict(effort="off"), dict(context=2048), dict(input=13000),
                       dict(temperature=True), dict(output=999999), dict(model="other")):
            with self.assertRaises(ValueError):
                make_plan(**change)
        with self.assertRaises(ValueError):
            make_plan("qwen38", effort="high")

    def test_metadata_target_and_device(self):
        p = make_plan()
        target = p["local_target"]
        row = dict(model=target.model, name=target.model, digest=target.digest, size=100,
                   size_vram=86, context_length=target.context)
        with patch.object(ollama, "models", return_value=[row]):
            self.assertEqual(monitor.placement(target)["gpu_percent"], 86)
            with self.assertRaises(ValueError):
                monitor.placement(make_plan("qwen38")["local_target"])
            with self.assertRaises(ValueError):
                monitor.placement()
            for extra in [dict(remote_host="remote"), dict(name="another"),
                          dict(digest="0"*64), dict(context_length=4096)]:
                with patch.object(ollama, "models", return_value=[{**row, **extra}]):
                    with self.assertRaises((ValueError, RuntimeError)):
                        monitor.placement(target)

    def test_metadata_drift_before_load(self):
        p = make_plan()
        target = p["local_target"]
        tag = dict(name=target.model, digest=target.digest, details=dict(quantization_level=p["quant"]))
        with patch.object(ollama, "models", return_value=[tag]), patch.object(ollama, "metadata") as show:
            show.return_value = {"model_info": {}, "thinking": {"values": ["high"]}}
            with self.assertRaisesRegex(RuntimeError, "support changed"):
                app.verify_model(p)
            show.assert_called_once_with("/api/show", model=target.model)
            tag["digest"] = "0"*64
            with self.assertRaisesRegex(RuntimeError, "digest changed"):
                app.verify_model(p)
            tag["cloud"] = True
            with self.assertRaisesRegex(ValueError, "Remote"):
                app.verify_model(p)

    def test_stream_and_budget(self):
        for key in ("qwen38", "glimmer"):
            p = make_plan(key)
            row = dict(model=p["body"]["model"], done=True, done_reason="stop",
                       message=dict(content="answer", thinking="hidden"), prompt_eval_count=8000,
                       eval_count=200, prompt_eval_duration=1000, eval_duration=5000,
                       load_duration=123, total_duration=9999)

            def read(**changes):
                response = io.BytesIO(json.dumps({**row, **changes}).encode())
                response.status = 200
                stats = chat.Chat(p, None).stats
                chat.receive(response, p, stats, time.monotonic())
                return app.checked_text(stats, p["input_cap"])

            self.assertEqual(read(), "answer")
            for changes in (dict(done_reason="length"), dict(model="wrong"), dict(digest="wrong"),
                            dict(message={"content": "<think>hidden</think>"}), dict(done=False),
                            dict(message={"tool_calls": [{}]}), dict(prompt_eval_count=p["input_cap"]+1),
                            dict(eval_count=20000), dict(message={"content": ""})):
                with self.assertRaises((RuntimeError, ValueError)):
                    read(**changes)

    def test_watchdog_and_release_gate(self):
        p = make_plan()
        def answer(plan, record, result, watch):
            record.event("request_ended", response={"answer": "secret"})
            result.update(response=dict(done_reason="stop", prompt_tokens=12, answer="secret", generation_tokens=4),
                          load_observed=True)
        with tempfile.TemporaryDirectory() as local, patch.object(evidence, "ROOT", Path(local)), \
                patch.object(app, "preflight", return_value=({}, [])), patch.object(app, "idle"), \
                patch.object(app, "verify_model"), patch.object(runner, "Watchdog") as watchdog, \
                patch.object(runner, "request", side_effect=answer) as send, \
                patch.object(runner, "verify_release", side_effect=TimeoutError("Unverified")):
            with self.assertRaises(TimeoutError):
                app.ask(p)
            watchdog.assert_called_once_with({}, target=p["local_target"])
            watchdog.return_value.close.assert_called_once()
            send.assert_called_once()
            logs = list(Path(local).glob("manual/localai-*/*"))
            self.assertGreaterEqual(len(logs), 3)
            for log in logs:
                self.assertNotIn("secret", log.read_text())
                self.assertNotIn("example", log.read_text())
