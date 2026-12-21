"""Offline checks for the conservative matrix. No model or real waits."""
import io
import json
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from llmbench import chat, desktop, evidence, llama, mega, quality, smoke, workload
from llmbench.__main__ import main
from test_llama import stream
from test_smoke import inventory, packet


def reading(stamp, cpu=48):
    p = packet(stamp)
    p["hardware"]["cpu_max_c"] = cpu
    p["hardware"]["dedicated"]["temperature_c"].update(junction=45, mem=50)
    return p


def tokens(body):
    return len(body["messages"][0]["content"].splitlines()) * 33 + 15


class Conservative(unittest.TestCase):
    def setUp(self):
        Path(".local").mkdir(exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=".local")))
        self.enterContext(patch.object(evidence, "ROOT", self.root))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))

    def test_strict_cli_and_pilot_required(self):
        with patch("llmbench.__main__.preflight") as preflight, patch("socket.socket") as sock, \
                patch("subprocess.Popen") as proc:
            self.assertEqual(main(["mega"]), 0)
            preview = json.loads(self.output.getvalue())
            self.assertEqual((preview["max_chats"], preview["max_seconds"]), (48, 10800))
            self.assertTrue(preview["offline"])
            self.assertEqual(list(self.root.iterdir()), [])
            for args in (["smoke", "--run-48"], ["mega", "--run-six"], ["mega", "--run-4"],
                         ["mega", "--context", "16384", "--run-48"], ["mega", "--run-48"]):
                with self.assertRaises(SystemExit):
                    main(args)
            for call in (preflight, sock, proc):
                call.assert_not_called()

    def test_grid_rotations_and_equal_inputs(self):
        plans = mega.plans()
        self.assertEqual(len(plans), 48)
        efforts = ("off", "low", "high", "xhigh")
        self.assertEqual({(p["context"], p["fill_pct"], p["effort"]) for p in plans},
                         {(c, f, e) for c in (12288, 16384, 24576, 32768)
                          for f in (20, 40, 60) for e in efforts})
        self.assertEqual([p["effort"] for p in plans[::4]], list(efforts) * 3)
        anchors = {}
        for i, p in enumerate(plans):
            self.assertEqual(p["rest_s"], 90 if i < 47 else 0)
            self.assertEqual(p["max_rest_s"], 120)
            self.assertEqual((p["gpu_layers"], p["draft_max"], p["body"]["max_tokens"]), (37, 2, 4096))
            self.assertLessEqual(p["target_prompt_tokens"] + p["context"] // 100 + 4096 + 512, p["context"])
            mega.match_input(p, anchors)
            data = workload.prepare(p, tokens)
            self.assertEqual(data["expected"], dict(m1=10, m2=131, m3=174, m4=18, total=333, spread=164, over_90=2))
            anchor = anchors.setdefault(p["target_prompt_tokens"],
                                        dict(data, records=data["rounds"][-1]["records"]))
            self.assertEqual(data["body"]["messages"], anchor["body"]["messages"])
        with self.assertRaisesRegex(RuntimeError, "pinned"):
            workload.prepare(dict(p, expected_prompt_sha256="changed"), tokens)
        with self.assertRaisesRegex(RuntimeError, "Fixed input"):
            workload.prepare(p, lambda _: 1)

    def test_all_modes_render_stream_and_stop(self):
        for p in mega.plans()[:4]:
            effort = p["effort"]
            enabled = effort != "off"
            self.assertEqual(p["body"]["chat_template_kwargs"],
                             dict(enable_thinking=enabled, reasoning_effort=effort))
            if enabled:
                self.assertEqual(p["command"][p["command"].index("--reasoning-effort") + 1], effort)
            data = workload.prepare(p, tokens)
            prompt = (f"<|im_start|>system\nReasoning effort is set to {effort}.\n"
                      + data["body"]["messages"][0]["content"]
                      + "<|im_start|>assistant\n<think>" + ("" if enabled else "</think>"))
            server = Mock(plan=p)
            server._format_request.side_effect = [{"prompt": prompt}, {"tokens": [1, 2]},
                                                   {"prompt": prompt.replace(effort + ".", "other.", 1)}]
            self.assertEqual(llama.Server.count_tokens(server, data["body"]), 2)
            with self.assertRaises(RuntimeError):
                llama.Server.count_tokens(server, data["body"])
            delta = dict(content=json.dumps(data["expected"]))
            if enabled:
                delta.update(reasoning_content="PRIVATE")
            response = stream(prompt=data["prompt_tokens"], generated=320, cache=0, delta=delta)
            stats = dict(answer="", done_reason=None, first_visible_s=None, reasoning_seen=False)
            chat.receive_llama(response, {**p, **data}, stats, time.monotonic())
            self.assertTrue(stats["correct"])
            self.assertNotIn("PRIVATE", json.dumps(stats))
            smoke.check_answer(stats, 4096, effort)
            for changes in (dict(reasoning_seen=not enabled), dict(generation_tokens=4096),
                            dict(occupancy_verified=False), dict(answer="")):
                with self.assertRaises(RuntimeError):
                    smoke.check_answer({**stats, **changes}, 4096, effort)

    def test_long_reasoning_worker_through_release_and_rest(self):
        plan = dict(mega.plans()[3], prior_workload=None, prior_mtp="mtp", comparison_index=4,
                    comparison_id="mega-test", source_workload="incident-matrix-v1")
        data = workload.prepare(plan, tokens)
        report = inventory()
        report["ollama"]["digest"] = mega.profile.DIGEST
        report["llama.cpp"] = dict(weights="installed", requested_context=plan["context"])
        watcher, server = Mock(), Mock()
        server.start_time = time.monotonic()
        server.process.returncode = 0
        server.placement.return_value = dict(gpu_layers=37, device="ROCm0")
        server.count_tokens.side_effect = tokens
        # Thousands of SSE events with blank delimiters and no visible text.
        event = stream(delta={"reasoning_content": "PRIVATE"}).readline() + b"\n"
        final = stream(prompt=data["prompt_tokens"], generated=4050, cache=0,
                       drafting=dict(draft_n=1100, draft_n_accepted=700),
                       delta=dict(content=json.dumps(data["expected"])))
        payload = io.BytesIO(event * 4000 + final.read())
        payload.status = 200
        server.connection.return_value.getresponse.return_value = payload
        ticks = 0

        def next_packet(record):
            nonlocal ticks
            time.sleep(0.001)
            ticks += 1
            row = reading(time.monotonic() + ticks)
            if server.start.called and not server.stop.called:
                row["hardware"]["dedicated"]["vram_free_bytes"] = 5 * desktop.GIB
            return row

        def worker(record, plan):
            (record.path / "server.log").write_text("")
            return server

        watcher.next.side_effect = next_packet
        with patch.object(smoke, "Watchdog", return_value=watcher), patch.object(llama, "verify_files"), \
                patch.object(llama, "Server", side_effect=worker), patch.object(desktop, "command"), \
                patch.object(mega.monitor, "boot_id", return_value="boot"), patch.object(desktop, "storage_reads"), \
                patch.object(desktop, "worker_readings", return_value=dict(storage_read_bytes=0)):
            desktop.command.return_value = "test"
            desktop.storage_reads.return_value = 0
            result = smoke.attempt(plan, lambda: report, "repeat")
        server.stop.assert_called_once()
        server.connection.assert_called_once()
        self.assertEqual(result["status"], "scored", result.get("reason"))
        self.assertEqual(result["release"], "verified")
        self.assertEqual(result["idle_limits_c"]["cpu_c"], 58)
        path = self.root / "smoke" / result["run_id"]
        row = mega.measurements(path, plan, result)
        self.assertEqual((row["retrieved"], row["derived"]), (4, 3))
        self.assertNotIn("PRIVATE", (path / "events.jsonl").read_text())
        self.assertNotIn("PRIVATE", (path / "result.json").read_text())

    def test_hot_load_blocked(self):
        watcher = Mock()
        watcher.next.return_value = reading(0, 66)
        result = dict(samples=0, min={}, max={}, diagnostics=[])
        with patch.object(smoke, "standalone") as launch, self.assertRaisesRegex(RuntimeError, "idle"):
            smoke.supervise(mega.plans()[0], Mock(), result, watcher, {})
        launch.assert_not_called()

    def rest(self, hot_until=0, fault=None, release="verified"):
        watcher, clock = Mock(), Mock()
        now = 0

        def tick(record):
            nonlocal now
            now += 1
            if fault == "interrupt":
                raise KeyboardInterrupt
            p = reading(now, 60 if now < hot_until else 48)
            if fault == "warning":
                p["warnings"].append("test warning")
            if fault == "client":
                p["model"] = {"other": True}
            if fault == "memory":
                p["hardware"]["memory"]["MemAvailable_bytes"] -= 2 * desktop.GIB
            return p

        watcher.next.side_effect = tick
        clock.monotonic.side_effect = lambda: now
        result = dict(release=release, baseline=smoke.readings(reading(0)["hardware"]),
                      idle_limits_c=dict(mega.IDLE_CEILINGS, cpu_c=58))
        with patch.object(smoke, "time", clock):
            smoke.cooldown(mega.plans()[0], Mock(), result, watcher)
        self.assertTrue(result["cooldown"]["verified"])
        return result["cooldown"]["elapsed_s"]

    def test_rest_minimum_extension_and_faults(self):
        self.assertEqual(self.rest(), 90)
        self.assertEqual(self.rest(hot_until=95), 97)
        with self.assertRaises(TimeoutError):
            self.rest(hot_until=120)
        with self.assertRaises(TimeoutError):
            self.rest(fault="memory")
        with self.assertRaises(RuntimeError):
            self.rest(release="unverified")
        for fault in ("warning", "client"):
            with self.assertRaises(RuntimeError):
                self.rest(fault=fault)
        with self.assertRaises(KeyboardInterrupt):
            self.rest(fault="interrupt")

    def test_deadline_before_dispatch(self):
        clock = Mock()
        clock.monotonic.side_effect = [0, 10800, 10800]
        with patch.object(mega, "pilot", return_value=("prior", {}, "mtp")), \
                patch.object(mega.monitor, "boot_id", return_value="boot"), patch.object(mega, "time", clock), \
                patch.object(smoke, "attempt") as attempt:
            self.assertEqual(main(["mega", "--run-48"]), 1)
            attempt.assert_not_called()
        batch = json.loads(next(self.root.glob("smoke/mega-*.json")).read_text())
        self.assertEqual(batch["status"], "stopped")
        self.assertIn("Deadline", batch["reason"])

    def simulate(self, fail=False):
        calls = []

        def attempt(p, inspect, prior):
            i = len(calls) + 1
            calls.append(p)
            inspect()
            self.assertEqual("idle_limits_c" in p, i > 1)
            if fail and i == 2:
                return dict(run_id=str(i), release="unverified", status="failed", reason="stop")
            data = workload.prepare(p, tokens)
            fill = 100 * data["prompt_tokens"] / p["context"]
            answer = dict(data["expected"])
            if i == 1:
                answer["spread"] = 0
            stats = quality.score(json.dumps(answer), data["expected"])
            stats.update(prompt_tokens=data["prompt_tokens"], generation_tokens=70, prompt_tok_s=1600,
                         generation_tok_s=70, elapsed_s=2, first_visible_s=1, cached_tokens=0,
                         reasoning_seen=p["effort"] != "off")
            return dict(run_id=str(i), status="scored", release="verified", response=stats,
                        input=dict(data, actual_fill_pct=fill), drafting=dict(draft_n=50),
                        model=dict(device="ROCm0"), load_s=3, load_to_answer_end_s=5, recovery_s=4,
                        min=dict(free_vram_bytes=4*desktop.GIB), max=dict(mega.IDLE_CEILINGS, gpu_w=124),
                        idle_limits_c=mega.IDLE_CEILINGS,
                        cooldown=dict(verified=True, elapsed_s=p["rest_s"]))

        with patch.object(mega, "pilot", return_value=("prior", {}, "mtp")), \
                patch.object(mega.monitor, "boot_id", return_value="boot"), \
                patch.object(mega.llama, "verify_files"), patch.object(mega.compare, "power_stats", return_value={}), \
                patch.object(mega.placement, "observations", return_value=dict(observed_gpu_layers=37)), \
                patch.object(smoke, "attempt", side_effect=attempt), \
                patch("llmbench.__main__.preflight", return_value={"llama.cpp": {}, "inventory_blockers": []}) as pf:
            self.assertEqual(main(["mega", "--run-48"]), int(fail))
            self.assertEqual(len(calls), 2 if fail else 48)
            self.assertEqual([c.kwargs["verified"] is None for c in pf.call_args_list],
                             [True] + [False] * (len(calls)-1))
        batch = json.loads(next(self.root.glob("smoke/mega-*.json")).read_text())
        self.assertEqual(len(batch["runs"]), len(calls))
        return batch

    def test_complete_even_with_scored_error(self):
        batch = self.simulate()
        self.assertEqual(batch["status"], "completed")
        self.assertEqual(batch["screening"]["off"]["exact"], 11)
        self.assertEqual(batch["screening"]["off"]["retrieved"], 48)
        self.assertEqual(batch["screening"]["off"]["derived"], 35)
        self.assertEqual(batch["screening"]["xhigh"]["exact"], 12)
        self.assertEqual(sum(r["rest_s"] for r in batch["runs"]), 47 * 90)

    def test_persist_stop_no_retry(self):
        batch = self.simulate(fail=True)
        self.assertEqual(batch["status"], "stopped")
        self.assertEqual(batch["runs"][-1]["release"], "unverified")
        self.assertNotIn("screening", batch)
