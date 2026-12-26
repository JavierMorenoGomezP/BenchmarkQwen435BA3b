"""Phase 1 · Simulate initial load, streaming and release guards."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from llmbench import chat, desktop, evidence, monitor, runner
from llmbench.__main__ import main
from llmbench.profile import DIGEST, MODEL, TEMPLATE, smoke_preview


def hardware():
    return {
        "memory": {"MemAvailable_bytes": 20 * desktop.GIB, "SwapTotal_bytes": 0,
                   "SwapFree_bytes": 0, "pswpin_pages": 0, "pswpout_pages": 0,
                   "psi_full_avg10_pct": 0},
        "cpu_max_c": 40, "cpu_stop_c": 85, "cpu": "7900X3D", "bios": "4.43",
        "dedicated": {"vram_free_bytes": 22 * desktop.GIB, "power_w": 50, "busy_pct": 0,
                      "gtt_used_bytes": 1, "temperature_c": {"edge": 40}, "stop_c": {}},
        "integrated": {"temperature_c": {"edge": 39}, "stop_c": {}},
    }


def inventory():
    return {"inventory_blockers": [], "warnings": [], "desktop": hardware(),
            "service": {"settings": {"OLLAMA_KV_CACHE_TYPE": "q4_0", "OLLAMA_NO_CLOUD": "1"}},
            "ollama": {"version": "0.40.21", "weight_quantization": "Q4_K_M",
                       "template_sha256": TEMPLATE, "loaded_count": 0}}


def final(**kwargs):
    row = dict(model=MODEL, done=True, done_reason="stop", load_duration=1000000000,
               total_duration=3000000000, prompt_eval_count=24, prompt_eval_cached_count=4,
               prompt_eval_duration=1000000000, eval_count=2, eval_duration=500000000,
               message={"content": "42"})
    return {**row, **kwargs}


class Response(io.BytesIO):
    status = 200

    def __init__(self, *rows):
        super().__init__(b"".join(json.dumps(row).encode() + b"\n" for row in rows))


def packet(stamp, model=None):
    return {"monotonic": stamp, "model": model, "events": [], "warnings": [],
            "faults": [], "hardware": hardware()}


def fake_process(pipe, port, parent, caps):
    # Runs in a real spawned process with synthetic observations and zero HTTP.
    pipe.send(packet(time.monotonic()))
    pipe.poll(5)


def fixture_sampler(pipe, port, parent, caps):
    models = iter([None, {"placement": "mixed"}])
    with patch.object(monitor, "Journal"), patch.object(monitor, "check_clients"), \
         patch.object(monitor, "placement", side_effect=lambda: next(models, None)), \
         patch.object(desktop, "sample", return_value=hardware()), \
         patch("shutil.disk_usage", return_value=SimpleNamespace(free=desktop.GIB)):
        real_sample_loop(pipe, port, parent, caps)


real_sample_loop = monitor.sample_loop


class Guards(unittest.TestCase):
    def test_watchdog_process_and_staleness(self):
        with patch.object(monitor, "sample_loop", fake_process):
            watcher = runner.Watchdog({})
        try:
            sample = None
            while sample is None:
                sample = watcher.next(Mock())
            self.assertIsNone(sample["model"])
            watcher.deadline = 0
            with self.assertRaisesRegex(TimeoutError, "Stale"):
                watcher.next(Mock())
        finally:
            watcher.close()
        self.assertFalse(watcher.process.is_alive())

    def test_three_per_signal_and_reset(self):
        ram, vram = "Available RAM warning", "Free VRAM warning"
        counts = monitor.streaks({}, [ram, vram])
        counts = monitor.streaks(counts, [ram])
        counts = monitor.streaks(counts, [ram, vram, "sleeping sensor unavailable"])
        self.assertEqual(counts, {ram: 3, vram: 1})

    def test_real_sampler_loop_stops_at_three(self):
        def sample(faults, warnings, caps):
            warnings.append("Free VRAM warning")
            return hardware()

        pipe = Mock()
        pipe.poll.return_value = False
        with patch.object(monitor, "Journal"), patch.object(monitor, "check_clients"), \
             patch.object(monitor, "placement", return_value=None), patch("signal.signal"), \
             patch.object(desktop, "sample", side_effect=sample), \
             patch("shutil.disk_usage", return_value=SimpleNamespace(free=desktop.GIB)):
            monitor.sample_loop(pipe, Mock(), os.getppid(), {})
        self.assertEqual(pipe.send.call_count, 3)
        self.assertEqual(pipe.send.call_args.args[0]["faults"], ["Sustained Free VRAM warning"])

    def test_journal_fault_and_monotonic_cursor(self):
        with patch.object(monitor, "boot_id", return_value="abc"):
            journal = monitor.Journal()
        row = {"_BOOT_ID": "abc", "__MONOTONIC_TIMESTAMP": 5, "__CURSOR": "c1",
               "_TRANSPORT": "kernel", "MESSAGE": "amdgpu GPU reset begin"}
        events = []
        with patch("subprocess.run", return_value=SimpleNamespace(
                stdout=json.dumps(row), stderr="")) as run:
            journal.poll(events)
            journal.poll([])
            self.assertIn("--after-cursor", run.call_args.args[0])
        self.assertTrue(events[0]["fatal"])
        for message in ("oom-kill", "Hardware Error]", "truncating input prompt",
                        "ring gfx timeout", "unable to allocate ROCm0 buffer"):
            self.assertRegex(message, monitor.FAULT)

    def test_only_isolated_historical_raphael_display_initialization_is_advisory(self):
        row = {"_BOOT_ID": "abc", "__MONOTONIC_TIMESTAMP": 7757022, "__CURSOR": "c1",
               "_TRANSPORT": "kernel", "PRIORITY": "4",
               "MESSAGE": "amdgpu 0000:0e:00.0: [drm] REG_WAIT timeout 1us * 100000 tries "
                          "- optc31_disable_crtc line:145"}
        init = dict(row, __MONOTONIC_TIMESTAMP=7540978, __CURSOR="c0",
                    MESSAGE="[drm] Initialized amdgpu 3.64.0 for 0000:0e:00.0 on minor 2")
        with patch.object(monitor, "boot_id", return_value="abc"), \
             patch.object(monitor.time, "monotonic", return_value=600), \
             patch("subprocess.run") as run:
            run.return_value.stderr = ""
            run.return_value.stdout = "\n".join(map(json.dumps, [init, row]))
            blockers, notes = [], []
            self.assertEqual(monitor.screen_journal(blockers, notes), [])
            self.assertEqual(blockers, [])
            self.assertEqual(notes[0]["message"], row["MESSAGE"])
            self.assertEqual(notes[0]["igpu_initialized_s"], 7.540978)
            journal = monitor.Journal()
            events = []
            journal.poll(events)
            self.assertFalse(events[0]["fatal"])
            journal.poll(events)
            self.assertTrue(events[-1]["fatal"])
            for rows in ([row], [init, row, row], [init, row, dict(row, MESSAGE="GPU reset")],
                         [init, dict(row, PRIORITY="3")], [init, dict(row, MESSAGE=row["MESSAGE"] + "!")],
                         [init, dict(row, MESSAGE=row["MESSAGE"].replace("0e:", "03:"))],
                         [init, dict(row, __MONOTONIC_TIMESTAMP=9400000)],
                         [dict(init, __MONOTONIC_TIMESTAMP=25000000),
                          dict(row, __MONOTONIC_TIMESTAMP=25200000)]):
                with self.subTest(rows=rows):
                    run.return_value.stdout = "\n".join(map(json.dumps, rows))
                    self.assertTrue(monitor.screen_journal([]))
            journal = monitor.Journal()
            journal.start = 100
            run.return_value.stdout = "\n".join(map(json.dumps, [init, row]))
            events = []
            journal.poll(events)
            self.assertTrue(events[0]["fatal"])

    def test_competing_connection(self):
        with patch.object(Path, "read_text", return_value=(
                "sl local_address rem_address st\n0: 0100007F:2CAA 00000000:0000 0A\n"
                "1: 0100007F:2CAA 0100007F:AABB 01\n")):
            monitor.check_clients(SimpleNamespace(value=0xAABB))
            with self.assertRaisesRegex(RuntimeError, "Another"):
                monitor.check_clients(SimpleNamespace(value=0))

    def test_placement_validation(self):
        model = dict(model=MODEL, digest=DIGEST, size=30, size_vram=20, context_length=4096)
        with patch.object(monitor.ollama, "models", return_value=[model]) as models:
            result = monitor.placement()
            self.assertEqual(result["non_vram_bytes"], 10)
            self.assertEqual(result["placement"], "mixed")
            for rows in ([model, model], [dict(model, digest="bad")], [dict(model, size_vram=40)],
                         [dict(model, context_length=8192)], [dict(model, model="other")]):
                models.return_value = rows
                with self.assertRaises((RuntimeError, ValueError)):
                    monitor.placement()

    def test_recovery_bounds(self):
        before = runner.readings(hardware())
        self.assertTrue(runner.recovered(before, before))
        for change in ({"available_ram_bytes": 0}, {"free_vram_bytes": 0}, {"swap_used_bytes": 1}):
            self.assertFalse(runner.recovered(before, {**before, **change}))


class Stream(unittest.TestCase):
    def test_timing_and_discarded_reasoning(self):
        stats = chat.Chat(smoke_preview(), Mock()).stats
        response = Response({"model": MODEL, "done": False, "message": {"thinking": "private"}},
                            final())
        chat.receive(response, smoke_preview(), stats, time.monotonic())
        self.assertEqual(stats["generation_tok_s"], 4)
        self.assertEqual(stats["prompt_tok_s"], 20)
        self.assertEqual(stats["load_s"], 1)
        self.assertIsNotNone(stats["first_visible_s"])
        self.assertNotIn("private", json.dumps(stats))
        with self.assertRaisesRegex(RuntimeError, "Reasoning"):
            runner.check_answer(stats)

    def test_bad_streams(self):
        for row in (final(done=False), final(model="different"), final(eval_count=513),
                    final(prompt_eval_count=4000), final(eval_count=None), final(error="bad"),
                    final(message={"tool_calls": ["never run"]})):
            stats = chat.Chat(smoke_preview(), Mock()).stats
            with self.assertRaises((RuntimeError, ValueError)):
                chat.receive(Response(row), smoke_preview(), stats, time.monotonic())


class Run(unittest.TestCase):
    def setUp(self):
        Path(".local").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=".local")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.patch(evidence, "ROOT", self.root)
        self.enterContext(redirect_stderr(io.StringIO()))
        self.patch(monitor, "boot_id", lambda: "testboot")
        self.patch(monitor, "Journal", Mock())
        self.patch(desktop, "command", lambda *args: "test")
        self.http = self.patch(chat.http.client, "HTTPConnection", Mock())
        self.conn = self.http.return_value
        self.conn.sock.getsockname.return_value = ("127.0.0.1", 50000)
        self.conn.getresponse.return_value = Response(final())
        self.watchdog_class = runner.Watchdog
        self.watch = self.patch(runner, "Watchdog", Mock()).return_value
        self.tick = 0
        self.watch.next.side_effect = self.next_packet
        self.output = io.StringIO()

    def patch(self, module, name, value):
        patcher = patch.object(module, name, value)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def next_packet(self, record):
        self.tick += 1
        data = packet(time.monotonic() + self.tick,
                      {"placement": "mixed"} if self.tick == 2 else None)
        record.event("sample", **data)
        return data

    def run_cli(self, code=1):
        with redirect_stdout(self.output), patch("llmbench.__main__.preflight", side_effect=inventory):
            self.assertEqual(main(["smoke", "--run-once"]), code)
        path, = evidence.runs()
        self.assertEqual(path.parent, evidence.ROOT / "smoke")
        self.assertTrue((path.parent / "smoke.lock").is_file())
        self.assertTrue((path / "manifest.json").is_file())
        self.assertTrue((path / "inventory.json").is_file())
        return json.loads((path / "result.json").read_text())

    def test_one_request_idle_release_and_review(self):
        result = self.run_cli(0)
        self.conn.request.assert_called_once()
        method, path, body, _ = self.conn.request.call_args.args
        self.assertEqual((method, path), ("POST", "/api/chat"))
        self.assertEqual(json.loads(body), smoke_preview()["body"])
        self.assertNotIn("num_gpu", json.loads(body)["options"])
        self.assertEqual(result["release"], "verified")
        self.assertTrue(result["response"]["correct"])
        timeline = (evidence.runs()[0] / "events.jsonl").read_text().splitlines()
        events = [json.loads(row)["event"] for row in timeline]
        self.assertLess(events.index("request_started"), events.index("request_ended"))
        with redirect_stdout(self.output):
            self.assertEqual(main(["review"]), 0)
        self.assertIn("PASSED", self.output.getvalue())
        self.assertIn("verified", self.output.getvalue())
        self.assertNotIn("diagnostics", self.output.getvalue())
        with redirect_stdout(io.StringIO()) as full:
            self.assertEqual(main(["review", "--json"]), 0)
        self.assertEqual(json.loads(full.getvalue()), result)
        self.http.assert_called_once()

    def test_cli_with_spawned_sampler_and_synthetic_stream(self):
        with patch.object(runner, "Watchdog", self.watchdog_class), \
             patch.object(monitor, "sample_loop", fixture_sampler):
            result = self.run_cli(0)
        self.assertGreaterEqual(result["samples"], 6)
        self.assertTrue(result["load_observed"])
        self.assertGreaterEqual(result["recovery_s"], 3)
        self.conn.request.assert_called_once()

    def test_explicit_opt_in(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["smoke"])
        self.http.assert_not_called()

    def test_preflight_block(self):
        report = inventory()
        report["inventory_blockers"].append("busy\x1b[31m")
        with redirect_stdout(self.output):
            self.assertEqual(runner.run(lambda: report), 1)
        self.assertIn("Zero requests", self.output.getvalue())
        self.assertNotIn("\x1b", self.output.getvalue())
        self.assertIn("\x1b", json.loads((evidence.runs()[0] / "result.json").read_text())["reason"])
        self.http.assert_not_called()

    def test_smoke_json_stdout_has_only_the_complete_result(self):
        with redirect_stdout(self.output), patch("llmbench.__main__.preflight", side_effect=inventory):
            self.assertEqual(main(["smoke", "--run-once", "--json"]), 0)
        saved = json.loads((evidence.runs()[0] / "result.json").read_text())
        self.assertEqual(json.loads(self.output.getvalue()), saved)

    def test_stop_sample_is_retained_and_included_in_peaks(self):
        critical = packet(time.monotonic())
        critical["hardware"]["dedicated"]["vram_free_bytes"] = desktop.GIB
        critical["faults"] = ["Free VRAM critical"]
        self.watch.next.side_effect = [packet(time.monotonic()), critical]
        result = self.run_cli()
        self.assertEqual(result["release"], "unverified")
        self.assertEqual(result["stop_sample"]["faults"], critical["faults"])
        self.assertEqual(result["resource_changes"]["peak_vram_increase_bytes"], 21 * desktop.GIB)
        self.conn.request.assert_called_once()

    def test_wrong_answer_separate_from_release(self):
        self.conn.getresponse.return_value = Response(final(message={"content": "41"}))
        result = self.run_cli()
        self.assertFalse(result["response"]["correct"])
        self.assertEqual(result["release"], "verified")

    def test_partial_stream_blocks_another_run(self):
        self.conn.getresponse.return_value = Response(final(done=False))
        result = self.run_cli()
        self.assertIn("Partial stream", result["reason"])
        self.assertEqual(result["release"], "unverified")
        with self.assertRaisesRegex(RuntimeError, "Unresolved"):
            runner.run(inventory)
        self.conn.request.assert_called_once()

    def test_review_explains_residual_swap_without_changing_the_verdict(self):
        with patch.object(runner, "RELEASE_SECONDS", 0):
            result = self.run_cli()
        path = evidence.runs()[0] / "result.json"
        result["last"]["swap_used_bytes"] = result["baseline"]["swap_used_bytes"] + 540 * 1024
        result["max"]["swap_used_bytes"] = 1024**2
        self.assertFalse(runner.recovered(result["baseline"], result["last"]))
        evidence.save(path, result)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["review"]), 1)
        self.assertIn("+540 KiB at timeout", out.getvalue())
        self.assertIn("zero net growth", out.getvalue())
        self.assertEqual(json.loads(path.read_text()), result)
        result["last"]["swap_used_bytes"] = result["baseline"]["swap_used_bytes"]
        evidence.save(path, result)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["review"]), 1)
        self.assertNotIn("zero net growth", out.getvalue())

    def test_unverified_release_requires_stable_idle_and_records_residual_swap(self):
        with patch.object(runner, "RELEASE_SECONDS", 0):
            result = self.run_cli()
        self.assertEqual(result["release"], "unverified")
        self.assertTrue(result["response"]["correct"])

        path, = evidence.runs()
        swapped = hardware()
        swapped["memory"]["SwapTotal_bytes"] = 8 * desktop.GIB
        swapped["memory"]["SwapFree_bytes"] = 8 * desktop.GIB - 283 * 1024**2
        swapped_out = hardware()
        swapped_out["memory"]["pswpout_pages"] = 1
        with patch.object(monitor, "boot_id", return_value="testboot"), \
             patch.object(monitor.ollama, "models", return_value=[]), \
             patch.object(monitor, "check_clients"), \
             patch.object(evidence, "RESOLUTION_SECONDS", 5), \
             patch.object(desktop, "sample", side_effect=[swapped, swapped_out]):
            unresolved = evidence.resolve_unverified()
        self.assertIn("Swap-out observed", unresolved)
        self.assertEqual(json.loads((path / "result.json").read_text())["release"], "unverified")

        swap_in_pages = evidence.MAX_SWAP_IN_BYTES // os.sysconf("SC_PAGE_SIZE") + 1
        excessive_swap_in = hardware()
        excessive_swap_in["memory"]["pswpin_pages"] = swap_in_pages
        with patch.object(monitor, "boot_id", return_value="testboot"), \
             patch.object(monitor.ollama, "models", return_value=[]), \
             patch.object(monitor, "check_clients"), \
             patch.object(evidence, "RESOLUTION_SECONDS", 5), \
             patch.object(desktop, "sample", side_effect=[swapped, excessive_swap_in]):
            unresolved = evidence.resolve_unverified()
        self.assertIn("exceeded the 1 MiB", unresolved)
        self.assertEqual(json.loads((path / "result.json").read_text())["release"], "unverified")

        bounded_swap_in = hardware()
        bounded_swap_in["memory"]["SwapTotal_bytes"] = swapped["memory"]["SwapTotal_bytes"]
        bounded_swap_in["memory"]["SwapFree_bytes"] = swapped["memory"]["SwapFree_bytes"]
        bounded_swap_in["memory"]["pswpin_pages"] = 64
        with patch.object(monitor, "boot_id", return_value="testboot"), \
             patch.object(monitor.ollama, "models", return_value=[]), \
             patch.object(monitor, "check_clients"), \
             patch.object(evidence, "RESOLUTION_SECONDS", 1.1), \
             patch.object(desktop, "sample", side_effect=[swapped, bounded_swap_in, bounded_swap_in]):
            resolution = evidence.resolve_unverified()
        self.assertIn("reviewed-idle", resolution)
        resolved = json.loads((path / "result.json").read_text())
        self.assertEqual(resolved["status"], "failed")
        self.assertEqual(resolved["release"], "reviewed-idle")
        self.assertEqual(resolved["resolution"]["residual_swap_used_bytes"], 283 * 1024**2)
        self.assertEqual(resolved["resolution"]["swap_in_bytes"], 64 * os.sysconf("SC_PAGE_SIZE"))
        with evidence.locked():
            pass

    def test_timeout_and_monitor_loss_cancel_active_stream(self):
        for failure in (TimeoutError("timeout"), RuntimeError("watchdog lost"), KeyboardInterrupt()):
            with self.subTest(failure=failure):
                started, cancelled = threading.Event(), threading.Event()

                def blocked():
                    started.set()
                    cancelled.wait(2)
                    raise OSError("closed")

                def fail(record):
                    self.assertTrue(started.wait(1))
                    raise failure

                self.conn.getresponse.side_effect = blocked
                self.conn.sock.shutdown.side_effect = lambda how: cancelled.set()
                first = iter([packet(time.monotonic())])
                self.watch.next.side_effect = lambda record: next(first, None) or fail(record)
                with patch.object(evidence, "ROOT", self.root / str(type(failure).__name__)):
                    result = self.run_cli()
                self.assertEqual(result["release"], "unverified")
                self.assertTrue(cancelled.is_set())
                self.conn.request.assert_called_once()
                self.conn.reset_mock()

    def test_legacy_attempts_are_visible_during_migration(self):
        self.run_cli(0)
        current, = evidence.runs()
        legacy = self.root / "smoke-20000101T000000.000000Z-00000000"
        legacy.mkdir()
        self.assertEqual(evidence.runs(), [legacy, current])
        with self.assertRaisesRegex(RuntimeError, "Unresolved"), evidence.locked():
            self.fail()
        with redirect_stdout(self.output):
            self.assertEqual(evidence.review(), 0)
        self.assertIn(str(current), self.output.getvalue())

    def test_lock_and_crash_history(self):
        with evidence.locked():
            with self.assertRaisesRegex(RuntimeError, "lock"), evidence.locked():
                self.fail()
            with redirect_stdout(self.output):
                record = evidence.Record(smoke_preview())
                record.event("request_started")
        with patch.object(monitor, "boot_id", return_value="newboot"), redirect_stdout(self.output):
            self.assertEqual(evidence.review(), 1)
        self.assertIn("Boot changed", self.output.getvalue())
        with self.assertRaisesRegex(RuntimeError, "Unresolved"), evidence.locked():
            self.fail()
        self.http.assert_not_called()
