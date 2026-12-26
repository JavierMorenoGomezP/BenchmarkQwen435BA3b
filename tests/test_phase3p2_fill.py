"""Offline checks for long input generation, scoring, telemetry and local sizing."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import time
import unittest
from unittest.mock import MagicMock, Mock, patch

from llmbench import desktop, llama, phase3p2_fill, profile, runner, workload
from llmbench.__main__ import main
from test_phase1_load import packet


class Phase3P2Fill(unittest.TestCase):
    def setUp(self):
        self.plan = phase3p2_fill.preview(16384)

    def test_previews_are_offline_and_live_arguments_are_narrow(self):
        with patch("llmbench.__main__.preflight") as inspect, patch.object(runner, "run") as run, \
             patch("socket.socket") as sock, patch("subprocess.run") as process:
            for size in profile.WORKLOAD_CONTEXTS:
                with redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(main(["workload", "--engine", "llama.cpp", "--context", str(size)]), 0)
                data = json.loads(output.getvalue())
                self.assertEqual(data["target_prompt_tokens"], size * 3 // 4)
                self.assertEqual(data["command"], profile.llama_preview(context=size)["command"])
                self.assertTrue(data["offline"])
                self.assertEqual(data["max_chat_requests"], 1)
            for args in ([], ["--context", "16384"], ["--engine", "llama.cpp", "--context", "8192"],
                         ["--engine", "llama.cpp", "--context", "16384", "--weights", "ud-iq4-xs"],
                         ["--engine", "llama.cpp", "--context", "16384", "--run-three"]):
                with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                    main(["workload", "--run-once", *args])
            for mock in (inspect, run, sock, process):
                mock.assert_not_called()

    def test_target_sizing_and_distribution(self):
        common = None
        for size in profile.WORKLOAD_CONTEXTS:
            plan = phase3p2_fill.preview(size)
            def count(body):
                return body["messages"][0]["content"].count(" | ") * 14 + 220
            data = workload.prepare(plan, count)
            actual = data["prompt_tokens"]
            self.assertLessEqual(abs(actual - 3 * size // 4), size // 100)
            self.assertLessEqual(actual + 1024 + 512, size)
            self.assertGreater(len(data["rounds"]), 1)
            self.assertLessEqual(len(data["rounds"]), 4)
            if common is not None:
                self.assertEqual(data["expected"], common)
            common = data["expected"]
            prompt = data["body"]["messages"][0]["content"]
            lines = prompt.split("\n\n")[1].splitlines()
            self.assertEqual(len(lines), len(set(line.split(" | ")[0] for line in lines)))
            for i, (row, pos) in enumerate(zip(common, data["positions"])):
                self.assertTrue(lines[pos].startswith(row["id"]))
                self.assertAlmostEqual(pos / len(lines), (i + 0.5) / 12, delta=0.005)

    def test_invalid_tokenization_reserve_and_failed_sizing(self):
        for value in (None, False, 0, -1):
            with self.assertRaises(ValueError):
                workload.prepare(self.plan, lambda body: value)
        with self.assertRaisesRegex(ValueError, "reserve"):
            workload.prepare(dict(self.plan, margin_tokens=4096), lambda body: 12288)
        count = Mock(return_value=12000)
        with self.assertRaisesRegex(RuntimeError, "target range"):
            workload.prepare(self.plan, count)
        self.assertEqual(count.call_count, 4)
        count = Mock(side_effect=TimeoutError("timeout"))
        with self.assertRaises(TimeoutError):
            workload.prepare(self.plan, count)
        count.assert_called_once()

    def test_strict_scoring(self):
        _, answers, _ = workload.fixture(self.plan, 400)
        correct = json.dumps(answers)
        self.assertTrue(workload.score(correct, answers)["correct"])
        for bad in ("{}", "null", "[]", "extra " + correct, "NaN", json.dumps(answers[::-1]),
                    correct.replace('{"id":', '{"id":"duplicate","id":', 1),
                    json.dumps([dict(answers[0], minutes=float(answers[0]["minutes"])), *answers[1:]]),
                    json.dumps([dict(answers[0], extra=True), *answers[1:]])):
            self.assertFalse(workload.score(bad, answers)["correct"])

    def test_sizing_rejects_bad_template_tokens_redirect_or_oversized_data(self):
        body = {"messages": [{"role": "user", "content": "record"}]}
        for replies in ([{"prompt": "other"}], [{"prompt": "record"}, {"tokens": [True]}],
                        [{"prompt": "record"}, {"tokens": []}]):
            server = Mock(plan=self.plan)
            server._format_request.side_effect = replies
            with self.assertRaises(ValueError):
                llama.Server.count_tokens(server, body)
        for status in (302, 500, 200):
            server = Mock()
            conn = server.connection.return_value
            conn.getresponse.return_value.status = status
            conn.getresponse.return_value.read.return_value = b"x" * (2 * 1024**2 + 1)
            with self.assertRaises((ValueError, RuntimeError)):
                llama.Server._format_request(server, "/tokenize", {})
            conn.close.assert_called_once()

    def test_failed_sizing_never_dispatches_a_chat(self):
        server = Mock()
        server.count_tokens.side_effect = ValueError("invalid tokens")
        watcher = Mock()
        watcher.next.side_effect = lambda record: packet(time.monotonic())
        with patch.object(runner, "request") as send, redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "invalid tokens"):
                runner.prepare_workload(self.plan, Mock(), {"samples": 0, "max": {}, "min": {},
                                                        "diagnostics": []}, watcher, server)
            send.assert_not_called()

    def test_sizing_stops_on_a_watchdog_warning_before_dispatch(self):
        watcher, server, record = Mock(), Mock(), MagicMock()
        server.count_tokens.return_value = 12288
        watch = packet(time.monotonic())
        watch["warnings"] = ["Free VRAM warning"]
        watcher.next.return_value = watch
        with patch("llmbench.evidence.save"), redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "Resource warning"):
                runner.prepare_workload(self.plan, record, {"samples": 0, "max": {}, "min": {},
                                                          "diagnostics": []}, watcher, server)
        server.idle.assert_not_called()

    def test_supplemental_worker_readings_keep_unknowns_and_units(self):
        files = {"status": "VmRSS: 800 kB\nRssFile: 600 kB\nRssAnon: 200 kB\n",
                 "io": "rchar: 27000\nread_bytes: 4096\n", "gpu_busy_percent": "83"}
        with patch.object(desktop, "read", side_effect=lambda path: files.get(path.name)):
            sample = desktop.worker_readings(42)
        self.assertEqual(sample["rss_bytes"], 800 * 1024)
        self.assertEqual(sample["file_backed_bytes"], 600 * 1024)
        self.assertEqual(sample["storage_read_bytes"], 4096)
        self.assertEqual(sample["gpu_busy_pct"], 83)
        self.assertIsNone(sample["swap_bytes"])
        self.assertIsNone(sample["vram_used_bytes"])
