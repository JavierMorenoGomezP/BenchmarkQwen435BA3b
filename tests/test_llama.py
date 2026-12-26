"""Synthetic fixtures only. No server, model files or live endpoint required."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from llmbench import (chat, desktop, evidence, llama, monitor, phase2_repeat, phase3p2_fill, profile,
                      runner, workload)
from llmbench.__main__ import main, preflight
from test_phase1_load import inventory, packet

LOG = """add: tensor per_layer_token_embd.weight (size = 9999 MiB) lazy read enabled
load_tensors: offloaded 35/42 layers to GPU
load_tensors:   CPU_Mapped model buffer size = 9999.95 MiB
load_tensors:        ROCm0 model buffer size = 18000.10 MiB
"""


def stream(model="qwen4-35b-a3b-q4-k-m", delta=None, end=True, prompt=25, generated=2, cache=None, drafting=None):
    rows = [
        {"choices": [{"delta": delta or {"content": "42"}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": {"prompt_tokens": prompt, "completion_tokens": generated},
         "timings": {"prompt_n": prompt, "predicted_n": generated, "prompt_ms": 100, "predicted_ms": 50}},
    ]
    if drafting is not None:
        rows[-1]["timings"].update(drafting)
    if cache is not None:
        rows[-1]["timings"]["cache_n"] = cache
    data = "".join("data: " + json.dumps(dict(row, model=model)) + "\n\n" for row in rows)
    response = io.BytesIO((data + ("data: [DONE]\n\n" if end else "")).encode())
    response.status = 200
    return response


class Standalone(unittest.TestCase):
    def setUp(self):
        Path(".local").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=".local")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(evidence, "ROOT", self.root))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.output = io.StringIO()
        self.enterContext(redirect_stdout(self.output))

    def test_preview_offline(self):
        with patch("subprocess.run") as run, patch("socket.socket") as sock:
            self.assertEqual(main(["dry-run", "--engine", "llama.cpp"]), 0)
            run.assert_not_called()
            sock.assert_not_called()
        plan = json.loads(self.output.getvalue())
        cmd = plan["command"]
        self.assertIn("--offline", cmd)
        self.assertEqual(cmd[cmd.index("--spec-type") + 1], "none")
        self.assertEqual(cmd[cmd.index("-ot") + 1], "per_layer_token_embd=CPU")
        self.assertEqual(cmd[cmd.index("-c") + 1], "4096")
        self.assertEqual(cmd[cmd.index("-ngl") + 1], "35")
        path = cmd[cmd.index("-m") + 1]
        self.assertEqual(path, "/usr/share/ollama/.ollama/models/blobs/sha256-" + profile.MODEL_LAYER)
        self.assertEqual(plan["gguf_sha256"], {path: profile.MODEL_LAYER})
        self.assertNotEqual(profile.MODEL_LAYER, profile.DIGEST)
        self.assertEqual(plan["body"]["max_tokens"], 512)
        self.assertEqual(plan["max_chat_requests"], 1)

    def test_optional_shards_are_separate_and_shared(self):
        self.assertEqual(main(["dry-run", "--engine", "llama.cpp", "--weights", "ud-iq4-xs"]), 0)
        plan = json.loads(self.output.getvalue())
        self.assertEqual(len(plan["gguf_sha256"]), 2)
        for path in plan["gguf_sha256"]:
            self.assertEqual(Path(path).parent, profile.MODEL_STORE / "gguf" / "UD-IQ4_XS")
        with self.assertRaisesRegex(ValueError, "Unexpected llama.cpp"):
            chat.receive_llama(stream(), plan, chat.Chat(plan, None).stats, time.monotonic())
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["dry-run", "--weights", "ud-iq4-xs"])

    def test_direct_model_hash_includes_unaligned_tail(self):
        blob = b"abcd" * 1024**2 + b"tail" * 264
        path = self.root / "model"
        path.write_bytes(blob)
        info = {}
        with patch.object(desktop, "memory", return_value=inventory()["desktop"]["memory"]):
            self.assertEqual(llama.direct_digest(path, len(blob), info), hashlib.sha256(blob).hexdigest())
        scan = info["model_scans"][str(path)]
        self.assertEqual(scan["bytes"], len(blob))
        self.assertGreaterEqual(scan["samples"], 2)
        self.assertEqual(scan["peak_psi_full_avg10_pct"], 0)

    def test_scan_blocks_pressure_missing_sensor_and_short_reads(self):
        path = self.root / "model"
        path.write_bytes(b"fixture")
        idle = inventory()["desktop"]["memory"]
        for psi in (5, 20, 51.32, None):
            with patch.object(desktop, "memory", return_value=dict(idle, psi_full_avg10_pct=psi)), \
                    patch.object(llama.os, "open") as op, self.assertRaisesRegex(ValueError, "PSI"):
                llama.direct_digest(path, 7, {})
            op.assert_not_called()
        info = {}
        with patch.object(desktop, "memory", side_effect=[idle, dict(idle, psi_full_avg10_pct=51.32)]), \
                self.assertRaisesRegex(ValueError, "51.32%"):
            llama.direct_digest(path, 7, info)
        self.assertEqual(info["model_scans"][str(path)]["bytes"], 7)
        with patch.object(desktop, "memory", return_value=idle), \
                self.assertRaisesRegex(ValueError, "read length"):
            llama.direct_digest(path, 8, {})
        with patch.object(desktop, "memory", return_value=idle), \
                patch.object(llama.os, "open", side_effect=OSError("unsupported")) as op, \
                self.assertRaisesRegex(OSError, "unsupported"):
            llama.direct_digest(path, 7, {})
        op.assert_called_once()

    def test_installed_tag_required_before_hashing(self):
        service = dict(inventory()["service"], verified_listener=True)
        with patch.object(desktop, "service", return_value=service), \
             patch.object(desktop, "snapshot", return_value={}), \
             patch.object(llama, "inventory") as scan, \
             patch.object(llama.ollama, "inventory", return_value={"weight_quantization": "Q8_0"}):
            report = preflight("llama.cpp")
        scan.assert_not_called()
        self.assertTrue(report["inventory_blockers"])
        self.assertIn("skipped", report["llama.cpp"])

    def test_installed_layer_is_hashed_in_place_without_fallback(self):
        blob = b"GGUF fixture"
        digest = hashlib.sha256(blob).hexdigest()
        with patch.object(profile, "MODEL_STORE", self.root), patch.object(profile, "MODEL_LAYER", digest):
            plan = profile.llama_preview()
        layer = self.root / "blobs" / ("sha256-" + digest)
        layer.parent.mkdir()
        layer.write_bytes(blob)
        files = ("llama-server", "libllama-server-impl.so", "libggml-hip.so")
        for name in files:
            (self.root / name).write_bytes(b"mock")
        runtime = {name: hashlib.sha256(b"mock").hexdigest() for name in files}
        with patch.object(llama, "RUNTIME", runtime), patch.object(llama, "LIB", self.root), \
             patch.object(llama, "SERVER", str(self.root / "llama-server")), \
             patch.object(llama, "HIP", self.root), \
             patch("subprocess.run", return_value=SimpleNamespace(stdout="ROCm0: AMD Radeon RX 7900 XTX")):
            errors = []
            before = llama.identity(layer)
            info = llama.inventory(errors, plan)
            self.assertEqual(errors, [])
            llama.verify_files(info, plan)
            self.assertEqual(llama.identity(layer), before)
            with patch.object(llama, "fingerprint", wraps=llama.fingerprint) as scan:
                again = llama.inventory(errors, plan, verified=info)
            self.assertEqual(errors, [])
            self.assertEqual(scan.call_count, 3)
            self.assertNotIn(layer, [call.args[0] for call in scan.call_args_list])
            llama.verify_files(again, plan)
            with self.assertRaises(RuntimeError):
                llama.verify_files(info, profile.llama_preview("ud-iq4-xs"))
            layer.write_bytes(b"wrong")
            changed = []
            llama.inventory(changed, plan, verified=info)
            self.assertIn("identity changed", changed[0])
            llama.inventory(errors, plan)
            self.assertIn("SHA-256 mismatch", errors[0])

    def test_inventory_missing_wrong_hash_wrong_device(self):
        with patch.object(profile, "MODEL_STORE", self.root):
            plan = profile.llama_preview("ud-iq4-xs")
        part = Path(next(iter(plan["gguf_sha256"])))
        part.parent.mkdir(parents=True)
        part.write_bytes(b"partial")
        runtime = {name: hashlib.sha256(b"mock").hexdigest()
                   for name in ("libllama-server-impl.so", "libggml-hip.so")}
        runtime[part.name] = hashlib.sha256(b"partial").hexdigest()
        with patch.object(llama, "RUNTIME", runtime), \
             patch.object(llama, "SERVER", str(part)), \
             patch.object(llama, "LIB", self.root), patch.object(llama, "HIP", self.root), \
             patch("subprocess.run", return_value=SimpleNamespace(stdout="ROCm0: iGPU")) as run:
            for name in ("libllama-server-impl.so", "libggml-hip.so"):
                (self.root / name).write_bytes(b"mock")
            errors = []
            info = llama.inventory(errors, plan)
            self.assertEqual(len(info["gguf_sha256"]), 1)
            self.assertEqual(len(errors), 3)
            self.assertIn("ROCm0", errors[0])
            self.assertIn("mismatch", errors[1])
            self.assertIn("Missing", errors[2])
            self.assertEqual([call.args[0][-1] for call in run.call_args_list],
                             ["--version", "--list-devices"])
            with self.assertRaises(RuntimeError):
                llama.verify_files(info, plan)
            other = Path(list(plan["gguf_sha256"])[1])
            other.write_bytes(b"fixture")
            info["files"][str(other)] = llama.identity(other)
            info["gguf_sha256"] = plan["gguf_sha256"]
            llama.verify_files(info, plan)
            part.write_bytes(b"replaced")
            with self.assertRaisesRegex(RuntimeError, "changed"):
                llama.verify_files(info, plan)

    def test_read_only_preflight_busy(self):
        service = dict(inventory()["service"], verified_listener=True)
        with patch.object(desktop, "service", return_value=service), \
             patch.object(desktop, "snapshot", return_value={}), \
             patch.object(llama, "inventory", return_value={}), \
             patch.object(llama.ollama, "models", return_value=[{}]) as models:
            report = preflight("llama.cpp", "ud-iq4-xs")
        models.assert_called_once_with("/api/ps")
        self.assertTrue(report["inventory_blockers"])
        self.assertFalse(report["live_enabled"])

    def test_wrong_peer(self):
        with patch("socket.socket") as socket:
            sock = socket.return_value
            sock.getsockopt.return_value = struct.pack("3i", 456, 0, 0)
            with self.assertRaisesRegex(RuntimeError, "owner"):
                llama.LocalConnection(self.root / "server.sock", 123, 1).connect()
            sock.close.assert_called_once()

    def test_readiness_and_placement(self):
        server = llama.Server(SimpleNamespace(path=self.root), profile.llama_preview())
        server.process = Mock()
        server.process.poll.return_value = None
        server.socket.touch()
        server.log.touch()
        with patch.object(server, "connection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 503
            self.assertFalse(server.idle())
            response.status = 200
            response.read.return_value = b'[{"n_ctx": 4096, "is_processing": false}]'
            self.assertTrue(server.idle())
            response.read.return_value = b'[{"n_ctx": 8192, "is_processing": false}]'
            with self.assertRaises(RuntimeError):
                server.idle()
        server.log.write_text(LOG)
        self.assertEqual(server.placement()["gpu_layers"], 35)
        for log in ("", LOG.replace("35/42", "42/42"), LOG.replace("lazy read enabled", ""),
                    LOG + "failed to allocate"):
            server.log.write_text(log)
            with self.assertRaises(RuntimeError):
                server.placement()
        with self.assertRaisesRegex(RuntimeError, "Worker fault"):
            server.check()

    def test_decode_timer_excludes_first_token(self):
        usage = {"prompt_tokens": 39, "completion_tokens": 3}
        timings = {"prompt_n": 26, "prompt_ms": 206.317, "cache_n": 13,
                   "predicted_n": 3, "predicted_ms": 59.70}
        data = chat.llama_metrics(usage, timings)
        self.assertEqual(data["generation_tokens"], 3)
        self.assertEqual(data["timed_generation_tokens"], 2)
        self.assertAlmostEqual(data["generation_tok_s"], 33.50, places=2)
        self.assertAlmostEqual(data["prompt_tok_s"], 126.02, places=2)
        self.assertEqual(data["cached_tokens"], 13)
        data = chat.llama_metrics(dict(usage, completion_tokens=1), dict(timings, predicted_n=1))
        self.assertIsNone(data["generation_tok_s"])
        with self.assertRaises(ValueError):
            chat.llama_metrics(usage, dict(timings, cache_n=40))

    def test_fail_closed_streams(self):
        plan = profile.llama_preview()
        for response in (stream(model="wrong"), stream(end=False),
                         stream(delta={"tool_calls": ["ignore"]})):
            with self.assertRaises((ValueError, RuntimeError)):
                chat.receive_llama(response, plan, chat.Chat(plan, None).stats, time.monotonic())
        stats = chat.Chat(plan, None).stats
        chat.receive_llama(stream(delta={"reasoning_content": "secret"}), plan, stats, time.monotonic())
        self.assertNotIn("secret", json.dumps(stats))
        with self.assertRaisesRegex(RuntimeError, "Reasoning"):
            runner.check_answer(stats)

    def test_phase2_repeat_is_offline_until_authorized_and_requires_verified_pass(self):
        args = ["repeat", "--engine", "llama.cpp"]
        with patch("llmbench.__main__.preflight") as inspect, redirect_stderr(io.StringIO()):
            self.assertEqual(main(args), 0)
            plan = json.loads(self.output.getvalue())
            self.assertTrue(plan["offline"])
            self.assertEqual(plan["max_chat_requests"], 3)
            self.assertEqual(plan["cases"][0]["body"], plan["cases"][1]["body"])
            self.assertNotEqual(plan["cases"][0]["body"], plan["cases"][2]["body"])
            for invalid in (args + ["--run-three"], args + ["--run-once"],
                            args + ["--weights", "ud-iq4-xs"], ["smoke", "--run-three"]):
                with self.assertRaises(SystemExit):
                    main(invalid)
            inspect.assert_not_called()

    def test_phase3p1_alloc_preview_changes_only_context(self):
        with patch("llmbench.__main__.preflight") as inspect, redirect_stderr(io.StringIO()):
            for size in (8192, 16384, 32768, 65536, 98304, 131072):
                with self.subTest(size=size), redirect_stdout(io.StringIO()) as output:
                    args = ["--engine", "llama.cpp", "--context", str(size)]
                    self.assertEqual(main(["dry-run", *args]), 0)
                    actual = json.loads(output.getvalue())
                    expected = profile.llama_preview()
                    expected["command"][expected["command"].index("-c") + 1] = str(size)
                    self.assertEqual(actual, dict(expected, context=size, experiment="allocation"))
            args = ["--engine", "llama.cpp", "--context", "131072"]
            for invalid in (["smoke", *args], ["repeat", *args, "--run-three"],
                            ["dry-run", "--context", "8192"], ["dry-run", *args, "--weights", "ud-iq4-xs"],
                            ["smoke", *args, "--run-once"], ["dry-run", "--engine", "llama.cpp",
                                                            "--context", "262144"]):
                with self.assertRaises(SystemExit):
                    main(invalid)
            inspect.assert_not_called()

    def test_large_context_preflight_checks_advertised_limit(self):
        service = dict(inventory()["service"], verified_listener=True)
        model = dict(inventory()["ollama"], context_limit=65536)
        with patch.object(desktop, "service", return_value=service), \
             patch.object(desktop, "snapshot", return_value={}), \
             patch.object(monitor, "Journal") as journal, redirect_stderr(io.StringIO()) as progress, \
             patch.object(llama, "inventory", return_value={}) as scan, \
             patch.object(llama.ollama, "inventory", return_value=model):
            report = preflight("llama.cpp", context=98304)
            self.assertIn("98304", report["inventory_blockers"][0])
            scan.assert_not_called()
            report = preflight("llama.cpp", context=65536)
            self.assertEqual(report["inventory_blockers"], [])
            journal.return_value.poll.assert_called_once()
            self.assertIn("SHA-256", progress.getvalue())
            self.assertEqual(scan.call_args.args[1]["context"], 65536)
            self.assertEqual(report["llama.cpp"]["requested_context"], 65536)

    def test_old_igpu_timeout_blocks_before_hashing_or_worker_launch(self):
        service = dict(inventory()["service"], verified_listener=True)
        model = dict(inventory()["ollama"], context_limit=65536, digest=profile.DIGEST)
        row = {"_BOOT_ID": "boot", "__MONOTONIC_TIMESTAMP": 8259100, "__CURSOR": "first",
               "_TRANSPORT": "kernel", "PRIORITY": "4",
               "MESSAGE": "amdgpu 0000:0e:00.0: [drm] REG_WAIT timeout - optc31_disable_crtc"}
        with patch.object(desktop, "service", return_value=service), \
             patch.object(desktop, "snapshot", return_value=inventory()["desktop"]), \
             patch.object(desktop, "command", return_value="fixture"), \
             patch.object(monitor, "boot_id", return_value="boot"), \
             patch.object(monitor.time, "monotonic", return_value=1318), \
             patch("subprocess.run", return_value=SimpleNamespace(stdout=json.dumps(row), stderr="")), \
             patch.object(llama.ollama, "inventory", return_value=model), \
             patch.object(llama, "inventory") as scan, patch.object(runner, "Watchdog") as watcher, \
             patch.object(llama, "Server") as server:
            report = preflight("llama.cpp", context=16384)
            self.assertIn("8.259s since boot", report["inventory_blockers"][0])
            self.assertIn("skipped", report["llama.cpp"])
            self.assertEqual(runner.run(lambda: report, "llama.cpp"), 1)
            scan.assert_not_called()
            watcher.assert_not_called()
            server.assert_not_called()
        result = json.loads((evidence.runs()[0] / "result.json").read_text())
        self.assertIn("REG_WAIT", result["reason"])
        self.assertEqual(result["diagnostics"][0]["message"], row["MESSAGE"])
        self.assertEqual(result["release"], "not requested")

    def test_journal_screen_fails_closed_on_timeout(self):
        blockers = []
        with patch.object(monitor, "Journal") as journal:
            journal.return_value.poll.side_effect = subprocess.TimeoutExpired("journalctl", 8)
            self.assertEqual(monitor.screen_journal(blockers), [])
        self.assertIn("Cannot verify current boot journal", blockers[0])

    def test_watchdog_must_independently_confirm_boot_advisory(self):
        watcher = Mock()
        watcher.next.return_value = packet(200)
        report = {"journal_advisories": [{"advisory": "display", "monotonic": 7.757}]}
        result = {"engine": "llama.cpp", "diagnostics": [], "samples": 0, "min": {}, "max": {}}
        with patch.object(runner, "standalone") as launch, patch.object(llama, "verify_files"):
            with self.assertRaisesRegex(RuntimeError, "disagree"):
                runner.supervise({"engine": "llama.cpp"}, Mock(), result, watcher, report)
            launch.assert_not_called()
            watcher.next.return_value["events"] = report["journal_advisories"]
            report["llama.cpp"] = {}
            runner.supervise({"engine": "llama.cpp"}, Mock(), result, watcher, report)
            launch.assert_called_once()

    def test_phase3p1_alloc_slot_and_budget(self):
        server = llama.Server(SimpleNamespace(path=self.root), profile.llama_preview(context=8192))
        server.process = Mock()
        server.process.poll.return_value = None
        server.socket.touch()
        server.log.touch()
        with patch.object(server, "connection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'[{"n_ctx":4096,"is_processing":false}]'
            with self.assertRaisesRegex(RuntimeError, "8192"):
                server.idle()
            response.read.return_value = b'[{"n_ctx":8192,"is_processing":false}]'
            self.assertTrue(server.idle())
        timings = dict(prompt_n=1, prompt_ms=20, predicted_n=2, predicted_ms=20)
        usage = dict(prompt_tokens=7680, completion_tokens=2)
        chat.llama_metrics(usage, timings, 8192)
        with self.assertRaises(ValueError):
            chat.llama_metrics(usage, timings)
        with self.assertRaises(ValueError):
            chat.llama_metrics(dict(usage, prompt_tokens=7681), timings, 8192)

    def simulate(self, failure=None, repeat=False, context=None, long_input=False):
        report = inventory()
        report["ollama"]["digest"] = profile.DIGEST
        with patch.object(profile, "MODEL_STORE", self.root):
            plan = profile.llama_preview()
        layer = Path(next(iter(plan["gguf_sha256"])))
        layer.parent.mkdir(exist_ok=True)
        layer.write_bytes(b"fixture")
        report["llama.cpp"] = {
            "weights": "installed", "gguf_sha256": plan["gguf_sha256"], "runtime_sha256": profile.RUNTIME,
            "files": {str(layer): llama.identity(layer)},
        }
        if context:
            report["llama.cpp"]["requested_context"] = context
        if failure == "build":
            report["llama.cpp"]["gguf_sha256"] = {}
        tick = 0

        def observe(record):
            nonlocal tick
            if long_input:
                time.sleep(0.001)
            tick += 1
            row = packet(time.monotonic() + tick)
            if tick == 2:
                if failure == "critical":
                    row["faults"] = ["Free VRAM critical"]
                if failure == "competing":
                    row["model"] = {"placement": "mixed"}
            if tick == 3 and failure == "warning":
                row["warnings"] = ["Free VRAM warning"]
            if tick > 3 and failure == "between":
                row["warnings"] = ["Memory PSI warning"]
            record.event("sample", **row)
            return row

        def launch(args, **kwargs):
            self.assertEqual(args[:3], ["/usr/bin/setpriv", "--pdeathsig", "KILL"])
            self.assertEqual(args[args.index("-m") + 1], str(layer))
            self.assertNotIn("LLAMA_API_KEY", str(args))
            log = LOG + "out of memory" if failure == "allocation" else LOG
            if context:
                self.assertEqual(args[args.index("-c") + 1], str(context))
                size = 4096 if failure == "slot" else context
                log += f"initializing, n_slots = 1, n_ctx_slot = {size}, kv_unified = 'false'\n"
                log += "ROCm0 KV buffer size = 76.50 MiB\nCPU KV buffer size = 8.50 MiB\n"
            kwargs["stdout"].write(log.encode())
            kwargs["stdout"].flush()
            return process

        process = Mock(pid=99999, returncode=0)
        if failure == "timeout":
            plan["load_timeout_seconds"] = 0
        process.poll.return_value = 1 if failure == "exit" else None
        if failure == "kill":
            process.wait.side_effect = [subprocess.TimeoutExpired("test", 3), -9]
            process.returncode = -9
        with patch.object(monitor, "Journal"), patch.object(monitor, "boot_id", return_value="boot"), \
             patch.object(desktop, "storage_reads", side_effect=[100, 500]), \
             patch.object(desktop, "worker_readings", return_value={"storage_read_bytes": 60,
                          "rss_bytes": 2048, "gpu_busy_pct": 45}), \
             patch.object(desktop, "command", return_value="fixture"), \
             patch("llmbench.__main__.preflight", return_value=report), \
             patch("llmbench.phase1_load.plan", return_value=plan), \
             patch.object(runner, "Watchdog") as watchdog, \
             patch.object(llama.Server, "idle", return_value=True), \
             patch.object(llama, "LocalConnection") as conn, \
             patch("subprocess.Popen", side_effect=launch) as popen:
            watchdog.return_value.next.side_effect = observe
            seed_history = (repeat or context) and not evidence.runs()
            if seed_history:
                evidence.ROOT.mkdir(exist_ok=True)
                previous = evidence.Record({**plan, "offline": False})
                evidence.save(previous.path / "result.json", {
                    "status": "passed", "release": "verified", "load_observed": True,
                    "response": {"correct": True},
                })
            if long_input:
                proposal = phase3p2_fill.preview(context)
                target = proposal["target_prompt_tokens"]
                prompt, expected, _ = workload.fixture(proposal, target // 32)
                if failure == "wrong":
                    expected[3]["team"] = "wrong"
                def response(data):
                    reply = io.BytesIO(json.dumps(data).encode())
                    reply.status = 200
                    return reply
                conn.return_value.getresponse.side_effect = [
                    response({"prompt": "formatted " + prompt}),
                    response({"tokens": [10] * target}),
                    stream(delta={"content": json.dumps(expected)}, generated=604,
                           prompt=target - int(failure == "mismatch")),
                ]
                args = ["workload", "--engine", "llama.cpp", "--run-once"]
            elif repeat:
                conn.return_value.getresponse.side_effect = [
                    stream(), stream(delta={"content": "41" if failure == "wrong" else "42"},
                                     end=failure != "partial"), stream(delta={"content": "63"})]
                args = ["repeat", "--engine", "llama.cpp", "--run-three"]
            else:
                conn.return_value.getresponse.return_value = stream()
                args = ["smoke", "--engine", "llama.cpp", "--run-once"]
            with patch.object(profile, "MODEL_STORE", self.root):
                if context:
                    args.extend(["--context", str(context)])
                if context and seed_history:
                    previous_plan = dict(phase2_repeat.preview(), offline=False, prior_smoke=previous.path.name)
                    prior = evidence.Record(previous_plan)
                    evidence.save(prior.path / "result.json", {
                        "status": "passed", "release": "verified", "load_observed": True,
                        "response": {"correct": True},
                        "responses": [{"case": c["case"], "correct": True} for c in previous_plan["cases"]],
                    })
                self.assertEqual(main(args), int(bool(failure)))
        self.assertEqual(popen.call_count, int(failure != "build"))
        if long_input:
            calls = conn.return_value.request.call_args_list
            self.assertEqual([call.args[1] for call in calls],
                             ["/apply-template", "/tokenize", "/v1/chat/completions"])
            body = json.loads(calls[-1].args[2])
            self.assertEqual(body["messages"][0]["content"], prompt)
            self.assertEqual(body["max_tokens"], 1024)
        elif repeat:
            expected = {"wrong": 2, "partial": 2, "between": 1, None: 3}
            self.assertEqual(conn.return_value.request.call_count, expected[failure])
        else:
            self.assertEqual(conn.return_value.request.call_count, int(failure in (None, "kill")))
        if failure not in ("exit", "build"):
            process.terminate.assert_called_once()
        if failure == "kill":
            process.kill.assert_called_once()
        path = evidence.runs()[-1]
        return json.loads((path / "result.json").read_text())

    def test_phase3p2_fill_sequence_uses_distinct_prerequisites_and_one_chat(self):
        self.simulate(context=8192)
        anchor = self.simulate(context=16384)
        previous = None
        for size in profile.WORKLOAD_CONTEXTS:
            result = self.simulate(context=size, long_input=True)
            self.assertEqual(result["prior_allocation"], anchor["run_id"])
            self.assertEqual(result["prior_workload"], previous)
            self.assertEqual(result["response"]["records_correct"], 12)
            self.assertEqual(result["response"]["prompt_tokens"], size * 3 // 4)
            self.assertEqual(result["release"], "verified")
            self.assertEqual(result["worker_samples"]["chat"]["max"]["gpu_busy_pct"], 45)
            self.assertEqual(result["preflight_read_bytes"], 400)
            fixture = json.loads((evidence.runs()[-1] / "workload.json").read_text())
            self.assertEqual(fixture["prompt_sha256"], result["input"]["prompt_sha256"])
            previous = result["run_id"]
        self.assertIn("12/12 records correct", self.output.getvalue())

    def test_phase3p2_fill_cannot_skip_or_scale_after_bad_retrieval_or_count(self):
        self.simulate(context=8192)
        args = ["workload", "--engine", "llama.cpp", "--run-once", "--context"]
        with patch.object(profile, "MODEL_STORE", self.root), patch("llmbench.__main__.preflight") as inspect:
            with self.assertRaises(SystemExit):
                main([*args, "16384"])
            inspect.assert_not_called()
        self.simulate(context=16384)
        self.simulate(context=16384, long_input=True)
        for failure in ("wrong", "mismatch"):
            result = self.simulate(failure, context=16384, long_input=True)
            self.assertEqual(result["release"], "verified")
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["response"]["records_correct"], 11 if failure == "wrong" else 12)
            with patch.object(profile, "MODEL_STORE", self.root), patch("llmbench.__main__.preflight") as inspect:
                for size in ("32768", "65536"):
                    with self.assertRaises(SystemExit):
                        main([*args, size])
                with self.assertRaises(SystemExit):
                    main(["smoke", *args[1:], "32768"])
                inspect.assert_not_called()

    def test_phase3p1_alloc_one_request_and_release(self):
        result = self.simulate(context=8192)
        self.assertEqual(result["release"], "verified")
        self.assertEqual(result["model"]["context"], 8192)
        self.assertEqual(result["model"]["kv_buffers_mib"], {"ROCm0": [76.5], "CPU": [8.5]})
        self.assertEqual(result["prior_repeat"], evidence.runs()[-2].name)

    def test_phase3p1_alloc_wrong_log_stops_before_chat(self):
        result = self.simulate("slot", context=8192)
        self.assertIn("Worker log", result["reason"])
        self.assertEqual(result["release"], "unverified")

    def test_phase3p1_manual_sequence_one_call_at_a_time(self):
        result = self.simulate(context=8192)
        for size in (16384, 32768, 65536, 98304, 131072):
            with self.subTest(size=size):
                previous = result["run_id"]
                result = self.simulate(context=size)
                self.assertEqual(result["prior_allocation"], previous)
                self.assertEqual(result["requested_context"], size)
                self.assertEqual(result["model"]["context"], size)
                self.assertEqual(result["release"], "verified")

    def test_phase3p1_no_skip_or_scaling_after_failure_or_mismatched_evidence(self):
        result = self.simulate(context=8192)
        args = ["smoke", "--engine", "llama.cpp", "--run-once", "--context"]
        with patch.object(profile, "MODEL_STORE", self.root), redirect_stderr(io.StringIO()), \
             patch("llmbench.__main__.preflight") as inspect:
            with self.assertRaises(SystemExit):
                main([*args, "32768"])
            path = evidence.runs()[-1]
            for changes in ({"status": "failed", "release": "reviewed-idle"},
                            {"model": {"context": 4096}}, {"response": {"correct": False}}):
                evidence.save(path / "result.json", {**result, **changes})
                with self.assertRaises(SystemExit):
                    main([*args, "16384"])
            inspect.assert_not_called()

    def test_phase2_repeat_stops_before_next_call_on_error(self):
        for fault in ("wrong", "partial", "between"):
            with self.subTest(fault=fault), patch.object(evidence, "ROOT", self.root / fault):
                result = self.simulate(fault, repeat=True)
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["release"], "verified" if fault == "wrong" else "unverified")
                self.assertTrue(result["responses"][0]["correct"])

    def test_phase2_repeat_one_worker_three_individually_scored_calls(self):
        result = self.simulate(repeat=True)
        self.assertEqual(result["release"], "verified")
        self.assertEqual([r["answer"] for r in result["responses"]], ["42", "42", "63"])
        self.assertEqual([r["case"] for r in result["responses"]], ["cold", "warm_same", "warm_changed"])
        self.assertEqual(result["prior_smoke"], evidence.runs()[0].name)

    def test_one_chat_then_release(self):
        result = self.simulate()
        self.assertEqual(result["weights"], "installed")
        self.assertEqual(result["release"], "verified")
        self.assertTrue(result["response"]["correct"])
        self.assertEqual(result["response"]["generation_tok_s"], 20)
        self.assertEqual(result["response"]["prompt_tok_s"], 250)
        self.assertGreaterEqual(result["load_to_first_visible_s"], result["load_s"])

    def test_stops_and_never_retries(self):
        for fault in ("critical", "competing", "exit", "warning", "kill", "build", "timeout", "allocation"):
            with self.subTest(fault=fault), patch.object(evidence, "ROOT", self.root / fault):
                result = self.simulate(fault)
                self.assertEqual(result["status"], "failed")
                if fault == "timeout":
                    self.assertIn("loading deadline", result["reason"])
                if fault == "allocation":
                    self.assertIn("Worker fault", result["reason"])
                if fault != "build":
                    self.assertEqual(result["release"], "unverified")
                    with self.assertRaisesRegex(RuntimeError, "Unresolved"), evidence.locked():
                        self.fail()

    def test_unconfirmed_worker_blocks_resolution_and_review_respects_lock(self):
        self.simulate("critical")
        path, = evidence.runs()
        (path / "events.jsonl").write_text("")
        with patch.object(monitor, "boot_id", return_value="boot"):
            self.assertEqual(main(["review", "--resolve"]), 1)
        self.assertIn("exit unverified", self.output.getvalue())
        with evidence.locked(review=True), self.assertRaisesRegex(RuntimeError, "lock"):
            evidence.resolve_unverified()
