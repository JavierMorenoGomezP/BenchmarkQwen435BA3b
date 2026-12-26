"""Offline checks for the conservative matrix. No model or real waits."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from llmbench import (chat, conditions, desktop, evidence, llama, metrics, monitor, phase4_score,
                      phase4m1_matrix, profile, runner, workload)
from llmbench.__main__ import main
from test_llama import stream
from test_phase1_load import inventory, packet


def reading(stamp, cpu=48):
    p = packet(stamp)
    p["hardware"]["cpu_max_c"] = cpu
    p["hardware"]["dedicated"]["temperature_c"].update(junction=45, mem=50)
    return p


def tokens(body):
    return len(body["messages"][0]["content"].splitlines()) * 33 + 15


class Phase4M1Matrix(unittest.TestCase):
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
            for args in (["mega", "--resume-26", "--run-48"], ["smoke", "--resume-26"],
                         ["mega", "--resume-26"], ["mega", "--context", "16384", "--resume-26"],
                         ["smoke", "--run-48"], ["mega", "--run-six"], ["mega", "--run-4"],
                         ["mega", "--context", "16384", "--run-48"], ["mega", "--run-48"]):
                with self.assertRaises(SystemExit):
                    main(args)
            for call in (preflight, sock, proc):
                call.assert_not_called()

    def prelaunch(self, *, extra_event=False, **changes):
        root = self.root / "smoke"
        path = root / "smoke-07"
        path.mkdir(parents=True)
        for i in range(1, 7):
            (root / f"smoke-0{i}").mkdir()
        batch = dict(id=profile.P4M1_PRELOAD_BATCH, status="stopped", pilot=profile.P4_PILOT_BATCH,
                     runs=[dict(run_id=path.name)])
        raw = json.dumps(batch).encode()
        (root / (batch["id"] + ".json")).write_bytes(raw)
        result = dict(status="failed", comparison_id=batch["id"], comparison_index=1,
                      response=None, samples=0, release="not requested", load_observed=False)
        events = '{"event":"created"}\n'
        if extra_event:
            events += '{"event":"worker_started"}\n'
        digest = hashlib.sha256(raw)
        for name, data in (("manifest.json", "{}"), ("inventory.json", "{}"),
                           ("result.json", json.dumps({**result, **changes})), ("events.jsonl", events)):
            (path / name).write_text(data)
            digest.update(hashlib.sha256(data.encode()).digest())
        self.enterContext(patch.object(profile, "P4M1_PRELOAD_SHA256", digest.hexdigest()))
        return path

    def test_reviewed_zero_chat_stop_preserves_six_pilot_paths(self):
        path = self.prelaunch()
        self.assertEqual(phase4m1_matrix.reviewed_history(), [path.parent / f"smoke-0{i}" for i in range(1, 7)])
        with self.assertRaises(FileNotFoundError):
            phase4m1_matrix.pilot()  # The pilot itself must also be verified.
        (path / "inventory.json").write_text('{"changed":true}')
        with self.assertRaisesRegex(RuntimeError, "Changed evidence"):
            phase4m1_matrix.reviewed_history()

    def test_no_later_activity_or_extra_artifacts(self):
        path = self.prelaunch()
        (path / "server.log").touch()
        with self.assertRaisesRegex(RuntimeError, "Unexpected artifacts"):
            phase4m1_matrix.reviewed_history()
        later = path.parent / "smoke-08"
        later.mkdir()
        (later / "result.json").write_text('{"release":"verified"}')
        with redirect_stderr(io.StringIO()) as err, patch("llmbench.__main__.preflight") as pf:
            with self.assertRaises(SystemExit):
                main(["mega", "--run-48"])
            self.assertIn("Batch blocked", err.getvalue())
            self.assertNotIn("usage:", err.getvalue())
            pf.assert_not_called()

    def test_worker_launch_cannot_be_reviewed_as_preflight(self):
        self.prelaunch(extra_event=True, load_observed=True)
        with self.assertRaisesRegex(RuntimeError, "before loading"):
            phase4m1_matrix.reviewed_history()

    def test_only_final_case_may_lack_worker_artifacts(self):
        root = self.root / "smoke"
        paths = [root / name for name in ("smoke-01", "smoke-02")]
        summary = dict(id="partial", status="stopped", runs=[dict(run_id=p.name) for p in paths])
        raw = json.dumps(summary).encode()
        digest = hashlib.sha256(raw)
        for i, path in enumerate(paths):
            path.mkdir(parents=True)
            for name in ("manifest.json", "inventory.json", "result.json", "workload.json", "events.jsonl", "server.log"):
                if i == 1 and name in ("server.log", "workload.json"):
                    continue
                (path / name).write_bytes(name.encode())
                digest.update(hashlib.sha256(name.encode()).digest())
        (root / "partial.json").write_bytes(raw)
        def verify():
            return evidence.reviewed_batch(paths, "partial", digest.hexdigest(), "stopped", 2, last_prelaunch=True)
        self.assertEqual(verify(), summary)
        (paths[0] / "server.log").write_text("changed")
        with self.assertRaisesRegex(RuntimeError, "Changed evidence"):
            verify()
        (paths[1] / "workload.json").touch()
        with self.assertRaisesRegex(RuntimeError, "Unexpected artifacts"):
            verify()

    def test_pressure_stop_must_have_exact_carried_rows_and_no_load(self):
        root = self.root / "smoke"
        path = root / "smoke-23"
        path.mkdir(parents=True)
        carried = [dict(run_id=str(i)) for i in range(22)]
        source = dict(id="original", runs=carried)
        batch = dict(id=profile.P4M1_PSI_BATCH, status="stopped", source_batch="original",
                     carried_cases=22, runs=carried + [dict(run_id=path.name)])
        raw = json.dumps(batch).encode()
        (root / (batch["id"] + ".json")).write_bytes(raw)
        result = dict(status="failed", comparison_id=batch["id"], comparison_index=23, samples=0,
                      response=None, release="not requested", load_observed=False)
        inventory = dict(inventory_blockers=["Memory PSI critical"],
                         desktop=dict(memory=dict(psi_full_avg10_pct=51.32)))
        for event in ("created", "worker_started"):
            digest = hashlib.sha256(raw)
            for name, data in (("manifest.json", {}), ("inventory.json", inventory),
                               ("result.json", result), ("events.jsonl", dict(event=event))):
                content = json.dumps(data).encode()
                (path / name).write_bytes(content)
                digest.update(hashlib.sha256(content).digest())
            with patch.object(profile, "P4M1_PSI_SHA256", digest.hexdigest()):
                if event == "created":
                    phase4m1_matrix.reviewed_pressure_stop(path, source)
                    with self.assertRaisesRegex(RuntimeError, "reviewed batch"):
                        phase4m1_matrix.reviewed_pressure_stop(path, dict(source, runs=carried[::-1]))
                else:
                    with self.assertRaisesRegex(RuntimeError, "memory pressure stop"):
                        phase4m1_matrix.reviewed_pressure_stop(path, source)

    def test_early_boot_wait_and_unchanged_journal_screen(self):
        # Reproduce the observed start at 65 s and display timeout at 7.044013 s.
        clock = Mock()
        clock.monotonic.return_value = 65
        def sleep(seconds):
            clock.monotonic.return_value += seconds
        clock.sleep.side_effect = sleep
        row = dict(_BOOT_ID="abc", _TRANSPORT="kernel", __CURSOR="c1", PRIORITY="4",
                   __MONOTONIC_TIMESTAMP=7044013, MESSAGE=monitor.IGPU_DISPLAY)
        init = dict(row, __MONOTONIC_TIMESTAMP=6852102, __CURSOR="c0",
                    MESSAGE="[drm] Initialized amdgpu 3.64.0 for 0000:0e:00.0 on minor 2")
        def attempt(plan, inspect, prior):
            self.assertEqual(clock.monotonic(), 135)
            self.assertEqual(plan["comparison_index"], 1)
            blockers, notes = [], []
            self.assertEqual(monitor.screen_journal(blockers, notes), [])
            self.assertEqual(len(notes), 1)
            self.assertFalse(blockers)
            journal.return_value.stdout += "\n" + json.dumps(row)
            self.assertTrue(monitor.screen_journal([]))  # A repeat remains fatal.
            return dict(run_id="blocked", status="failed", release="not requested", reason="fault")
        with patch.object(phase4m1_matrix, "pilot", return_value=("prior", {}, "mtp")), \
                patch.object(monitor, "boot_id", return_value="abc"), patch.object(phase4m1_matrix, "time", clock), \
                patch.object(monitor, "time", clock), patch("subprocess.run") as journal, \
                patch.object(runner, "attempt", side_effect=attempt) as dispatch:
            journal.return_value.stderr = ""
            journal.return_value.stdout = "\n".join(map(json.dumps, [init, row]))
            self.assertTrue(monitor.screen_journal([]))
            self.assertEqual(main(["mega", "--run-48"]), 1)
            clock.sleep.assert_called_once_with(70)
            dispatch.assert_called_once()
        batch = json.loads(next(self.root.glob("smoke/mega-*.json")).read_text())
        self.assertEqual(batch["boot_wait_s"], 70)
        self.assertEqual(batch["status"], "stopped")

    def test_interrupt_during_boot_wait(self):
        clock = Mock()
        clock.monotonic.return_value = 65
        clock.sleep.side_effect = KeyboardInterrupt
        with patch.object(phase4m1_matrix, "pilot", return_value=("prior", {}, "mtp")), \
                patch.object(monitor, "boot_id", return_value="abc"), patch.object(phase4m1_matrix, "time", clock), \
                patch.object(runner, "attempt") as dispatch:
            self.assertEqual(main(["mega", "--run-48"]), 130)
            dispatch.assert_not_called()
        batch = json.loads(next(self.root.glob("smoke/mega-*.json")).read_text())
        self.assertEqual(batch["runs"], [])
        self.assertEqual(batch["status"], "stopped")

    def test_grid_rotations_and_equal_inputs(self):
        plans = phase4m1_matrix.plans()
        self.assertEqual(len(plans), 48)
        efforts = ("off", "low", "high", "xhigh")
        self.assertEqual({(p["context"], p["fill_pct"], p["effort"]) for p in plans},
                         {(c, f, e) for c in (12288, 16384, 24576, 32768)
                          for f in (20, 40, 60) for e in efforts})
        self.assertEqual([p["effort"] for p in plans[::4]], list(efforts) * 3)
        anchors = {}
        for i, p in enumerate(plans):
            self.assertEqual(p["rest_s"], 30 if i < 47 else 0)
            self.assertEqual(p["max_rest_s"], 120)
            self.assertEqual((p["gpu_layers"], p["draft_max"], p["body"]["max_tokens"]), (37, 2, 4096))
            self.assertLessEqual(p["target_prompt_tokens"] + p["context"] // 100 + 4096 + 512, p["context"])
            conditions.match_input(p, anchors)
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
        for p in phase4m1_matrix.plans()[:4]:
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
            runner.check_answer(stats, 4096, effort)
            for changes in (dict(reasoning_seen=not enabled), dict(generation_tokens=4096),
                            dict(occupancy_verified=False), dict(answer="")):
                with self.assertRaises(RuntimeError):
                    runner.check_answer({**stats, **changes}, 4096, effort)

    def test_long_reasoning_worker_through_release_and_rest(self):
        plan = dict(phase4m1_matrix.plans()[3], prior_workload=None, prior_mtp="mtp", comparison_index=4,
                    comparison_id="mega-test", source_workload="incident-matrix-v1")
        data = workload.prepare(plan, tokens)
        report = inventory()
        report["ollama"]["digest"] = profile.DIGEST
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
        with patch.object(runner, "Watchdog", return_value=watcher), patch.object(llama, "verify_files"), \
                patch.object(llama, "Server", side_effect=worker), patch.object(desktop, "command"), \
                patch.object(monitor, "boot_id", return_value="boot"), patch.object(desktop, "storage_reads"), \
                patch.object(desktop, "worker_readings", return_value=dict(storage_read_bytes=0)):
            desktop.command.return_value = "test"
            desktop.storage_reads.return_value = 0
            result = runner.attempt(plan, lambda: report, "repeat")
        server.stop.assert_called_once()
        server.connection.assert_called_once()
        self.assertEqual(result["status"], "scored", result.get("reason"))
        self.assertEqual(result["release"], "verified")
        self.assertEqual(result["idle_limits_c"]["cpu_c"], 60)
        path = self.root / "smoke" / result["run_id"]
        row = phase4m1_matrix.measurements(path, plan, result)
        self.assertEqual((row["retrieved"], row["derived"]), (4, 3))
        self.assertNotIn("PRIVATE", (path / "events.jsonl").read_text())
        self.assertNotIn("PRIVATE", (path / "result.json").read_text())

    def test_hot_load_blocked(self):
        watcher = Mock()
        watcher.next.return_value = reading(0, 66)
        result = dict(samples=0, min={}, max={}, diagnostics=[])
        with patch.object(runner, "standalone") as launch, self.assertRaisesRegex(RuntimeError, "idle"):
            runner.supervise(phase4m1_matrix.plans()[0], Mock(), result, watcher, {})
        launch.assert_not_called()

    def check_idle(self, temps, *, new_session=False, warning=False):
        clock, watcher, record = Mock(), Mock(), Mock()
        now = 0

        def sample(stamp, mem):
            row = reading(stamp)
            row["hardware"]["dedicated"]["temperature_c"]["mem"] = mem
            return row

        def next_packet(_):
            nonlocal now
            now += 1
            row = sample(now, temps[min(now, len(temps)-1)])
            if warning:
                row["warnings"].append("Free VRAM warning")
            return row

        clock.monotonic.side_effect = lambda: now
        watcher.next.side_effect = next_packet
        first = sample(0, temps[0])
        result = dict(samples=0, min={}, max={}, diagnostics=[], engine="llama.cpp", mtp_test=True)
        runner.observe(result, first)
        plan = phase4m1_matrix.plans()[22]
        if new_session:
            plan["initial_rest"] = True
        else:
            plan["rest_deadline"] = 6
        with patch.object(runner, "time", clock):
            runner.matrix_idle(plan, record, result, watcher, first)
        return result

    def test_idle_rebound_requires_three_clean_readings_before_deadline(self):
        result = self.check_idle([60, 59, 60, 59, 59, 59])
        self.assertEqual(result["idle_wait_s"], 5)
        self.assertEqual(result["idle_limits_c"]["gpu_mem_c"], 60)
        with self.assertRaisesRegex(TimeoutError, "gpu_mem_c"):
            self.check_idle([60])
        with self.assertRaisesRegex(RuntimeError, "warning"):
            self.check_idle([60, 59], warning=True)

    def test_session_uses_new_rest_and_strict_threshold(self):
        result = self.check_idle([53], new_session=True)
        self.assertEqual(result["idle_wait_s"], 30)
        self.assertNotIn("idle_wait_s", self.check_idle([59.9]))
        with self.assertRaisesRegex(TimeoutError, "60"):
            self.check_idle([60], new_session=True)
        for key in conditions.IDLE_BELOW_C:
            readings = dict.fromkeys(conditions.IDLE_BELOW_C, 59.9)
            self.assertTrue(runner.cool_enough(readings, conditions.IDLE_BELOW_C))
            readings[key] = 60
            self.assertFalse(runner.cool_enough(readings, conditions.IDLE_BELOW_C))
            readings[key] = None
            with self.assertRaisesRegex(RuntimeError, "Missing"):
                runner.cool_enough(readings, conditions.IDLE_BELOW_C)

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
        result = dict(release=release, baseline=runner.readings(reading(0)["hardware"]),
                      idle_limits_c=conditions.IDLE_BELOW_C)
        with patch.object(runner, "time", clock):
            runner.cooldown(phase4m1_matrix.plans()[0], Mock(), result, watcher)
        self.assertTrue(result["cooldown"]["verified"])
        return result["cooldown"]["elapsed_s"]

    def test_rest_minimum_extension_and_faults(self):
        self.assertEqual(self.rest(), 30)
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
        with patch.object(phase4m1_matrix, "pilot", return_value=("prior", {}, "mtp")), \
                patch.object(monitor, "boot_id", return_value="boot"), patch.object(phase4m1_matrix, "time", clock), \
                patch.object(runner, "attempt") as attempt:
            self.assertEqual(main(["mega", "--run-48"]), 1)
            attempt.assert_not_called()
        batch = json.loads(next(self.root.glob("smoke/mega-*.json")).read_text())
        self.assertEqual(batch["status"], "stopped")
        self.assertIn("Deadline", batch["reason"])

    def simulate(self, fail=False, source=None):
        calls = []
        offset = 22 if source else 0
        anchors = {}
        existing = set(self.root.glob("smoke/mega-*.json"))
        if source:
            for p, r in zip(phase4m1_matrix.plans()[:22], source["runs"][:22], strict=True):
                anchors.setdefault(p["target_prompt_tokens"], r)
        previous = ("prior", {}, "mtp")

        def attempt(p, inspect, prior):
            i = offset + len(calls) + 1
            calls.append(p)
            self.assertEqual(p["comparison_index"], i)
            self.assertFalse(inspect()["inventory_blockers"])
            self.assertEqual("rest_deadline" in p, len(calls) > 1)
            if source and i == 23:
                self.assertTrue(p["initial_rest"])
                self.assertEqual(p["rest_s"], 30)
                self.assertEqual(p["expected_prompt_sha256"], source["runs"][20]["prompt_sha256"])
                self.assertEqual((p["context"], p["fill_pct"], p["effort"]), (16384, 60, "xhigh"))
            if fail and len(calls) == 2:
                return dict(run_id=str(i), release="unverified", status="failed", reason="stop")
            data = workload.prepare(p, tokens)
            fill = 100 * data["prompt_tokens"] / p["context"]
            answer = dict(data["expected"])
            if i == 1:
                answer["spread"] = 0
            stats = phase4_score.score(json.dumps(answer), data["expected"])
            stats.update(prompt_tokens=data["prompt_tokens"], generation_tokens=70, prompt_tok_s=1600,
                         generation_tok_s=70, elapsed_s=2, first_visible_s=1, cached_tokens=0,
                         reasoning_seen=p["effort"] != "off")
            return dict(run_id=str(i), status="scored", release="verified", response=stats,
                        input=dict(data, actual_fill_pct=fill), drafting=dict(draft_n=50),
                        model=dict(device="ROCm0"), load_s=3, load_to_answer_end_s=5, recovery_s=4,
                        min=dict(free_vram_bytes=4*desktop.GIB), max=dict(conditions.IDLE_BELOW_C, gpu_w=124),
                        idle_limits_c=conditions.IDLE_BELOW_C,
                        cooldown=dict(verified=True, elapsed_s=p["rest_s"], started=510))

        with patch.object(phase4m1_matrix, "pilot", return_value=previous), \
                patch.object(phase4m1_matrix, "continuation", return_value=(previous, source, anchors, {})), \
                patch.object(conditions, "environment", return_value={}), \
                patch.object(monitor, "boot_id", return_value="boot"), \
                patch.object(phase4m1_matrix, "time", Mock(monotonic=lambda: 600)), \
                patch.object(llama, "verify_files"), patch.object(metrics, "power_stats", return_value={}), \
                patch.object(metrics, "observations", return_value=dict(observed_gpu_layers=37)), \
                patch.object(runner, "attempt", side_effect=attempt), \
                patch("llmbench.__main__.preflight", return_value={"llama.cpp": {}, "inventory_blockers": []}) as pf:
            self.assertEqual(main(["mega", "--resume-26" if source else "--run-48"]), int(fail))
            self.assertEqual(len(calls), 2 if fail else 48 - offset)
            self.assertEqual([c.kwargs["verified"] is None for c in pf.call_args_list],
                             [True] + [False] * (len(calls)-1))
        new, = set(self.root.glob("smoke/mega-*.json")) - existing
        batch = json.loads(new.read_text())
        self.assertEqual(len(batch["runs"]), offset + len(calls))
        return batch

    def test_continuation_merges_without_repeating_prefix(self):
        previous = self.simulate()
        batch = self.simulate(source=previous)
        self.assertEqual(batch["source_batch"], previous["id"])
        self.assertEqual(batch["max_new_chats"], 26)
        self.assertEqual(batch["runs"][:22], previous["runs"][:22])
        self.assertEqual(batch["screening"], previous["screening"])
        self.assertEqual([row["run_id"] for row in batch["runs"]], list(map(str, range(1,49))))
        self.assertEqual(batch["session_limit_s"], 7200)
        stopped = self.simulate(fail=True, source=previous)
        self.assertEqual(stopped["status"], "stopped")
        self.assertEqual(len(stopped["runs"]), 24)
        self.assertEqual(stopped["runs"][-1]["release"], "unverified")

    def test_complete_even_with_scored_error(self):
        batch = self.simulate()
        self.assertEqual(batch["status"], "completed")
        self.assertEqual(batch["screening"]["off"]["exact"], 11)
        self.assertEqual(batch["screening"]["off"]["retrieved"], 48)
        self.assertEqual(batch["screening"]["off"]["derived"], 35)
        self.assertEqual(batch["screening"]["xhigh"]["exact"], 12)
        self.assertEqual(sum(r["rest_s"] for r in batch["runs"]), 47 * 30)

    def test_persist_stop_no_retry(self):
        batch = self.simulate(fail=True)
        self.assertEqual(batch["status"], "stopped")
        self.assertEqual(batch["runs"][-1]["release"], "unverified")
        self.assertNotIn("screening", batch)
