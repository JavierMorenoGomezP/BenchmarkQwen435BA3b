"""One fixed prompt across fresh, fully simulated, serialized workers."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from llmbench import (desktop, evidence, llama, metrics, monitor, pairs, phase3p3_fixed, phase3p4_layers,
                      phase3p5_confirm, phase3p6_backend, phase3p7_mtp, phase3p8_tasks, phase4_pilot, profile, runner,
                      workload)
from llmbench.__main__ import main
from test_llama import LOG, stream
from test_phase1_load import inventory, packet


class Comparison(unittest.TestCase):
    def setUp(self):
        Path(".local").mkdir(exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=".local")))
        self.enterContext(patch.object(evidence, "ROOT", self.root))
        self.enterContext(patch.object(profile, "MODEL_STORE", self.root))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.plan = phase3p3_fixed.fixed_input(131072)

    def test_preview_offline_and_authorization(self):
        with patch.object(pairs, "run") as run, patch("socket.socket") as sock, patch("subprocess.run") as proc:
            self.assertEqual(main(["compare"]), 0)
            self.assertTrue(json.loads(self.output.getvalue())["offline"])
            for args in (["smoke", "--run-five"], ["compare", "--run-three"], ["compare", "--run-f"],
                         ["compare", "--run-five", "--context", "65536"],
                         ["compare", "--run-once", "--run-five"], ["compare", "--engine", "ollama"],
                         ["compare", "--weights", "ud-iq4-xs"]):
                with self.assertRaises(SystemExit):
                    main(args)
            for method in (run, sock, proc):
                method.assert_not_called()

    def test_exact_input_and_no_resizing(self):
        prepared = workload.prepare(self.plan, lambda _: 12292)
        for size in profile.COMPARISON_WINDOWS:
            plan = phase3p3_fixed.fixed_input(size)
            self.assertEqual(workload.prepare(plan, lambda _: 12292), prepared)
            self.assertEqual(plan["command"], profile.llama_preview(context=size)["command"])
            self.assertFalse(plan["body"]["chat_template_kwargs"]["enable_thinking"])
        wrong = Mock(return_value=12291)
        with self.assertRaisesRegex(RuntimeError, "No chat sent"):
            workload.prepare(self.plan, wrong)
        wrong.assert_called_once()
        with self.assertRaisesRegex(RuntimeError, "Regenerated prompt"):
            workload.prepare(dict(self.plan, seed=10), wrong)
        wrong.assert_called_once()

    def test_missing_or_changed_reference_cannot_launch(self):
        with patch("llmbench.__main__.preflight") as inspect:
            with self.assertRaises(SystemExit):
                main(["compare", "--run-five"])
            inspect.assert_not_called()
        directory = self.root / "smoke-test"
        directory.mkdir()
        data = workload.prepare(self.plan, lambda _: 12292)
        answer = {"prompt_tokens": 12292, "evaluated_prompt_tokens": 12292, "cached_tokens": 0,
                  "reasoning_seen": False, "answer": json.dumps(data["expected"])}
        evidence.save(directory / "result.json", {"input": data, "response": answer})
        evidence.save(directory / "workload.json", data)
        with patch.object(evidence, "passing_smoke", return_value=directory.name):
            phase3p3_fixed.references()
            data["body"]["messages"][0]["content"] = "changed"
            evidence.save(directory / "workload.json", data)
            with self.assertRaisesRegex(RuntimeError, "16K source"):
                phase3p3_fixed.references()

    def simulate(self, fault=None, five=True, *, placement=False, candidate=None, confirm=False,
                 backend=False, mtp=False, tasks=False, prose=False, thinking=False):
        tasks = tasks or prose
        mtp = mtp or tasks or thinking
        order = profile.MTP_ORDER + profile.MTP_ORDER[::-1] if tasks else profile.MTP_ORDER
        if prose:
            order = profile.MTP_ORDER[::-1]
        if thinking:
            order = (2,) * 6
        layer = Path(next(iter(self.plan["gguf_sha256"])))
        if not layer.exists():
            layer.parent.mkdir()
            layer.write_bytes(b"mock")
        ids = {n: f"source-{n}" for n in profile.COMPARISON_WINDOWS}
        calls, starts, requests, exits = [], [], [], []
        data = workload.prepare(self.plan, lambda _: 12292)
        fixtures = []
        if thinking:
            fixtures = [phase4_pilot.prepare(plan, lambda _: 217) for plan in phase4_pilot.plans()]
        elif confirm or backend or mtp:
            suite = phase3p7_mtp if mtp else phase3p6_backend if backend else phase3p5_confirm
            cases = suite.plans("prose-v2") if prose else phase3p8_tasks.plans() if tasks else suite.plans()
            for plan in cases:
                fixtures.append(workload.prepare(plan, lambda _: plan["target_prompt_tokens"] + 20))
        current = {}
        gpu_layers = []
        def inspect(engine, weights, *, context, verified, device=None):
            nonlocal data
            calls.append(context)
            if confirm or backend or mtp:
                data = fixtures[len(calls) - 1]
            self.assertEqual(verified is None, len(calls) == 1)
            report = inventory()
            report["ollama"]["digest"] = profile.DIGEST
            report["llama.cpp"] = dict(weights=weights, gguf_sha256=self.plan["gguf_sha256"],
                                       runtime_sha256=llama.runtime_hashes({"backend_test": backend}),
                                       requested_device=device, files={str(layer): llama.identity(layer)},
                                       requested_context=context)
            current["context"] = context
            current["tick"] = 0
            return report
        def launch(args, **kw):
            self.assertEqual(starts, exits)
            context = current["context"]
            self.assertEqual(args[args.index("-c") + 1], str(context))
            starts.append(context)
            layers = int(args[args.index("-ngl") + 1])
            gpu_layers.append(layers)
            log = LOG.replace("9999 MiB", "13428 MiB").replace("9999.95", "13428.04")
            if fault != "split":
                log = log.replace("35/42", f"{layers}/42")
            log += f"n_slots = 1, n_ctx_slot = {context}\n"
            active = args[args.index("--reasoning") + 1] == "on"
            log += f"chat template, thinking = {int(active or fault == 'thinking')}\n"
            if backend or mtp:
                device = "ROCm0" if mtp else profile.BACKEND_ORDER[len(starts)-1]
                self.assertEqual(args[args.index("--device") + 1], device)
                self.assertEqual(kw["env"]["GGML_BACKEND_PATH"], llama.environment(device)["GGML_BACKEND_PATH"])
                if fault == "fallback":
                    device = "ROCm0"
                log = log.replace("ROCm0", device)
                log += f"using device {device} (AMD Radeon RX 7900 XTX) (0000:03:00.0)\n"
                log += "flash_attn = enabled\nCPU KV buffer size = 8.50 MiB\n"
                log += f"{device} KV buffer size = 76.50 MiB\n"
                log += "K (q8_0): 170 MiB, V (q8_0): 170 MiB\n" * 2
            if mtp:
                depth = order[len(starts) - 1]
                self.assertEqual(args[args.index("--spec-type")+1], "draft-mtp" if depth else "none")
                log += "qwen4exp.nextn_predict_layers u32 = 1\n"
                if depth and fault != "no-mtp":
                    self.assertEqual(args[args.index("--spec-draft-n-max")+1], "2")
                    log += "adding speculative implementation 'draft-mtp'\n"
                    log += "K (q8_0): 17 MiB, V (q8_0): 17 MiB\n"
                    if fault == "draft-kv":
                        log = log.replace("V (q8_0): 17 MiB", "V (f16): 17 MiB")
                else:
                    log += "no implementations specified for speculative decoding\n"
            kw["stdout"].write(log.encode())
            kw["stdout"].flush()
            process = Mock(pid=99999, returncode=0)
            process.poll.return_value = None
            process.wait.side_effect = lambda **kwargs: exits.append(context)
            return process
        def tick(record):
            time.sleep(.002)
            current["tick"] += 1
            row = packet(time.monotonic() + current["tick"])
            if (backend or mtp) and len(starts) > len(exits) and fault != "residency":
                row["hardware"]["dedicated"]["vram_free_bytes"] = 5 * desktop.GIB
            if fault == "warning" and len(starts) == 2 and current["tick"] == 2:
                row["warnings"].append("Memory PSI warning")
            if fault == "margin" and len(starts) == 7 and current["tick"] == 2:
                row["hardware"]["dedicated"]["vram_free_bytes"] = 4 * desktop.GIB
            row["hardware"]["dedicated"]["power_cap_w"] = 272
            record.event("sample", **row)
            return row
        def post(method, path, body, headers):
            if path == "/apply-template":
                current["response"] = {"prompt": data["body"]["messages"][0]["content"]}
                if thinking:
                    effort = phase4_pilot.ORDER[len(starts)-1]
                    if fault == "wrong-template" and effort == "low":
                        effort = "high"
                    prefix = f"<|im_start|>system\nReasoning effort is set to {effort}.<|im_end|>\n"
                    suffix = "<|im_start|>assistant\n<think>" + ("</think>" if effort == "off" else "")
                    current["response"]["prompt"] = prefix + current["response"]["prompt"] + suffix
            elif path == "/tokenize":
                count = data["prompt_tokens"] + int(fault == "mismatch" and len(starts) == 2)
                current["response"] = {"tokens": [5] * count}
            else:
                self.assertEqual(path, "/v1/chat/completions")
                requests.append(json.loads(body))
                current["response"] = None
        def response():
            if current["response"] is None:
                bad = len(requests) == 2 and fault == "wrong"
                drafting = None
                if mtp and order[len(starts) - 1] and fault != "no-count":
                    drafting = dict(draft_n=400, draft_n_accepted=270)
                text = json.dumps(data["expected"])
                if tasks:
                    template = ('assert lookup("{id}") == ("{service}", "{team}", {minutes}, "{action}")'
                                if len(starts) <= 6 and not prose else
                                "{id} Team {team} restored {service} after {minutes} minutes using {action}.")
                    text = "\n".join(template.format(**row) for row in data["expected"])
                    if prose:
                        text = text.replace("using rollback", "using rolling back")
                    bad |= fault == "bad-prose" and len(starts) == 7
                delta = {"content": "[]" if bad else text}
                if thinking and phase4_pilot.ORDER[len(starts)-1] == "low" and fault != "no-reasoning":
                    delta["reasoning_content"] = "PRIVATE_TEST_MARKER"
                if thinking and not fault and len(starts) == 1:
                    delta["content"] = json.dumps(dict(data["expected"], final_stock=999))
                return stream(drafting=drafting, delta=delta,
                              prompt=data["prompt_tokens"], generated=358, cache=None if fault == "cache" else 0)
            reply = io.BytesIO(json.dumps(current["response"]).encode())
            reply.status = 200
            return reply
        with patch.object(phase3p3_fixed, "references", return_value=("repeat", ids)), \
             patch.object(phase3p4_layers, "control", return_value="control-32K"), \
             patch("llmbench.__main__.preflight", side_effect=inspect), \
             patch.object(desktop, "command", return_value="fixture"), \
             patch.object(desktop, "storage_reads", return_value=0), \
             patch.object(desktop, "worker_readings", return_value={"storage_read_bytes": 1}), \
             patch.object(monitor, "Journal"), patch.object(monitor, "boot_id", return_value="boot"), \
             patch.object(runner, "Watchdog") as watcher, patch("subprocess.Popen", side_effect=launch), \
             patch.object(llama.Server, "idle", return_value=True), patch.object(llama, "LocalConnection") as conn:
            watcher.return_value.next.side_effect = tick
            conn.return_value.request.side_effect = post
            conn.return_value.getresponse.side_effect = response
            args = ["placement", "--run-six"] if placement else ["compare", "--run-five" if five else "--run-once"]
            if confirm:
                args = ["confirm", "--run-twelve"]
            if backend:
                args = ["backend", "--run-six"]
            if mtp:
                args = ["mtp-tasks", "--run-twelve"] if tasks else ["mtp", "--run-six"]
            if prose:
                args = ["mtp-prose", "--run-six"]
            if thinking:
                args = ["thinking", "--run-six"]
            if candidate is not None:
                args.extend(["--candidate", str(candidate)])
            old = set((self.root / "smoke").glob(args[0] + "-*.json"))
            code = main(args)
        self.assertEqual(code, int(fault is not None))
        self.assertEqual(starts, exits)
        self.assertEqual(starts, calls)
        blocked = fault in ("thinking", "warning", "split", "mismatch", "fallback", "residency", "no-mtp",
                            "draft-kv", "wrong-template")
        expected = fixtures if confirm or backend or mtp else [data] * len(starts)
        self.assertEqual(requests, [f["body"] for f in expected[:len(starts) - int(blocked)]])
        batch, = set((self.root / "smoke").glob(args[0] + "-*.json")) - old
        summary = json.loads(batch.read_text())
        self.assertEqual(summary["status"], "stopped" if fault else "completed" if thinking else "passed")
        self.assertEqual(len(summary["runs"]), len(starts))
        if thinking:
            if not fault:
                self.assertEqual(summary["screening"]["off"]["exact"], 2)
                self.assertEqual(summary["screening"]["off"]["fields"], 11)
                self.assertEqual(summary["screening"]["low"]["exact"], 3)
                for path in (self.root / "smoke").rglob("*"):
                    if path.is_file():
                        self.assertNotIn(b"PRIVATE_TEST_MARKER", path.read_bytes())
            return calls
        if mtp:
            self.assertEqual(gpu_layers, [37] * len(starts))
            self.assertEqual("screening" in summary, not fault)
            if tasks and not fault:
                self.assertEqual(set(summary["screening"]), {"prose-v2"} if prose else {"code", "prose"})
                if prose:
                    self.assertLess(sum(r["literal_records"] for r in summary["runs"]), 72)
                    self.assertEqual(summary["reviewed_stop"], "reviewed")
                for style, screen in summary["screening"].items():
                    self.assertEqual(screen["identical_pairs"], 3)
                    self.assertEqual(screen["acceptance_pct"], 67.5)
                    rows = [r for r in summary["runs"] if r["output_style"] == style]
                    rows[0]["answer_sha256"] = "different"
                    self.assertIn("differing", phase3p7_mtp.evaluate(rows, style)["decision"])
            elif not fault:
                self.assertEqual(summary["screening"]["acceptance_pct"], 67.5)
            if fault == "no-count":
                self.assertEqual(summary["runs"][-1]["release"], "verified")
        if backend:
            self.assertEqual(gpu_layers, [37] * len(starts))
            self.assertEqual("screening" in summary, not fault)
            if not fault:
                self.assertEqual(set(summary["screening"]["by_device"]), {"ROCm0", "Vulkan0"})
        if confirm:
            self.assertEqual(gpu_layers, list((phase3p4_layers.placement_order(37) * 2)[:len(starts)]))
            self.assertEqual("screening" in summary, not fault)
            if not fault:
                self.assertEqual(set(summary["screening"]["windows"]), {"32768", "131072"})
                self.assertEqual(len({r["prompt_sha256"] for r in summary["runs"]}), 6)
        if placement:
            order = phase3p4_layers.placement_order(candidate or 36)
            self.assertEqual(gpu_layers, list(order[:len(starts)]))
            self.assertEqual("screening" in summary, not fault)
            self.assertEqual(summary["control"], "control-32K")
            if candidate == 37:
                self.assertIn(batch.with_name(summary["prior_placement"] + ".json"), old)
                if not fault:
                    self.assertIn("wins_37", summary["screening"])
                    self.assertEqual(set(summary["screening"]["by_layer"]), {"35", "37"})
        return calls

    def test_thinking_batch_and_stops(self):
        reviewed = Path("v1"), Path("v2")
        with patch.object(phase3p7_mtp, "task_source", return_value=("mtp-test", {})), \
                patch.object(evidence, "thinking_prerequisites", return_value=reviewed):
            self.assertEqual(self.simulate(thinking=True), [32768] * 6)
            for fault, count in (("wrong-template", 2), ("no-reasoning", 2), ("warning", 2),
                                 ("no-mtp", 1), ("residency", 1), ("thinking", 1)):
                with self.subTest(fault=fault), patch.object(self, "root", self.root / fault), \
                        patch.object(evidence, "ROOT", self.root):
                    self.assertEqual(self.simulate(fault, thinking=True), [32768] * count)

    def test_six_serial_prose_chats_and_stops(self):
        sources = {seed: f"prior-{seed}" for seed in profile.CONFIRMATION_CASES[0][2]}
        with patch.object(phase3p7_mtp, "task_source", return_value=("mtp-test", sources)), \
                patch.object(evidence, "reviewed_prose_stop", return_value=Path("reviewed")):
            self.assertEqual(self.simulate(prose=True), [32768] * 6)
            for fault, count in (("no-count", 1), ("wrong", 2), ("mismatch", 2), ("warning", 2)):
                with self.subTest(fault=fault), patch.object(self, "root", self.root / fault), \
                        patch.object(evidence, "ROOT", self.root):
                    self.assertEqual(self.simulate(fault, prose=True), [32768] * count)

    def test_twelve_serial_task_chats_and_stops(self):
        sources = {seed: f"prior-{seed}" for seed in profile.CONFIRMATION_CASES[0][2]}
        with patch.object(phase3p7_mtp, "task_source", return_value=("mtp-test", sources)):
            self.assertEqual(self.simulate(tasks=True), [32768] * 12)
            for fault, count in (("bad-prose", 7), ("wrong", 2), ("mismatch", 2), ("warning", 2)):
                with self.subTest(fault=fault), patch.object(self, "root", self.root / fault), \
                        patch.object(evidence, "ROOT", self.root):
                    self.assertEqual(self.simulate(fault, tasks=True), [32768] * count)

    def set_fixture_timings(self, kind, seconds):
        # A simulated GPU comparison should not depend on host thread scheduling.
        summary, = (self.root / "smoke").glob(kind + "-*.json")
        batch = json.loads(summary.read_text())
        for path, row in zip(evidence.runs(), batch["runs"], strict=True):
            result = json.loads((path / "result.json").read_text())
            row["elapsed_s"] = result["response"]["elapsed_s"] = seconds(row)
            evidence.save(path / "result.json", result)
        suite = phase3p7_mtp if kind == "mtp" else phase3p6_backend
        batch["screening"] = suite.evaluate(batch["runs"])
        evidence.save(summary, batch)
        return batch["id"]

    def test_task_source_requires_qualifying_json_and_checks_answers(self):
        controls = [dict(prompt_tokens=24596, run_id="ref")] * 6
        refs = {32768: "source-32768"}
        with patch.object(phase3p7_mtp, "controls", return_value=("backend-test", controls)):
            with self.assertRaises(RuntimeError):
                phase3p7_mtp.task_source(refs)
            self.simulate(mtp=True)
            self.set_fixture_timings("mtp", lambda row: 10)
            with self.assertRaisesRegex(RuntimeError, "did not qualify"):
                phase3p7_mtp.task_source(refs)
            batch = self.set_fixture_timings("mtp", lambda row: 9 if row["draft_max"] else 10)
            self.assertEqual(phase3p7_mtp.task_source(refs)[0], batch)
            path = evidence.runs()[-1]
            result = json.loads((path / "result.json").read_text())
            result["response"]["answer"] = "[]"
            evidence.save(path / "result.json", result)
            with self.assertRaisesRegex(RuntimeError, "Inconsistent JSON"):
                phase3p7_mtp.task_source(refs)

    def test_six_serial_mtp_chats(self):
        controls = [dict(prompt_tokens=24596, run_id="ref")] * 6
        with patch.object(phase3p7_mtp, "controls", return_value=("backend-test", controls)):
            self.assertEqual(self.simulate(mtp=True), [32768] * 6)
        self.assertIn("Drafts accepted 67.5%", self.output.getvalue())

    def test_mtp_stops_without_retry(self):
        controls = [dict(prompt_tokens=24596, run_id="ref")] * 6
        with patch.object(phase3p7_mtp, "controls", return_value=("backend-test", controls)):
            for fault in ("no-mtp", "draft-kv", "no-count", "wrong", "warning"):
                with self.subTest(fault=fault), patch.object(self, "root", self.root / fault), \
                        patch.object(evidence, "ROOT", self.root):
                    self.assertEqual(self.simulate(fault, mtp=True), [32768] * 2)

    def test_mtp_prerequisite_verifies_saved_backend_pairs(self):
        controls = [dict(prompt_tokens=24596, run_id=f"fixture-{i}") for i in range(6)]
        refs = {32768: "source-32768"}
        with patch.object(phase3p6_backend, "controls", return_value=controls):
            with self.assertRaises(RuntimeError):
                phase3p7_mtp.controls(refs)
            self.simulate(backend=True)
            self.set_fixture_timings("backend", lambda row: 9 if row["device"] == "ROCm0" else 10)
            batch, rows = phase3p7_mtp.controls(refs)
            self.assertTrue(batch.startswith("backend-"))
            self.assertEqual([r["device"] for r in rows], ["ROCm0"] * 6)
            path = evidence.runs()[1] / "result.json"
            result = json.loads(path.read_text())
            result["response"]["answer"] = "[]"
            evidence.save(path, result)
            with self.assertRaisesRegex(RuntimeError, "Inconsistent Phase 3 Part 6"):
                phase3p7_mtp.controls(refs)

    def test_six_serial_backend_chats(self):
        controls = [dict(prompt_tokens=24596, run_id=f"fixture-{i}") for i in range(6)]
        with patch.object(phase3p6_backend, "controls", return_value=controls):
            self.assertEqual(self.simulate(backend=True), [32768] * 6)
        self.assertIn("Vulkan won", self.output.getvalue())

    def test_backend_fallback_cannot_chat(self):
        with patch.object(phase3p6_backend, "controls", return_value=[dict(prompt_tokens=24596, run_id="ref")] * 6):
            self.assertEqual(self.simulate("fallback", backend=True), [32768] * 2)

    def test_backend_missing_dedicated_residency_cannot_chat(self):
        with patch.object(phase3p6_backend, "controls", return_value=[dict(prompt_tokens=24596, run_id="ref")] * 6):
            self.assertEqual(self.simulate("residency", backend=True), [32768])

    def test_final_confirmation_runs_all_pairs(self):
        with patch.object(phase3p4_layers, "prior_placement", side_effect=["prior-36", "prior-37"]):
            self.assertEqual(self.simulate(confirm=True), [32768] * 6 + [131072] * 6)
        self.assertIn("ROCm baseline", self.output.getvalue())

    def test_final_confirmation_mismatched_token_count_stops_before_chat(self):
        with patch.object(phase3p4_layers, "prior_placement", side_effect=["prior-36", "prior-37"]):
            self.assertEqual(self.simulate("mismatch", confirm=True), [32768] * 2)

    def test_final_confirmation_headroom_stops_before_37_at_128k(self):
        with patch.object(phase3p4_layers, "prior_placement", side_effect=["prior-36", "prior-37"]):
            self.assertEqual(self.simulate("margin", confirm=True), [32768] * 6 + [131072])

    def test_six_serial_placement_requests(self):
        self.assertEqual(self.simulate(placement=True), [32768] * 6)
        self.assertIn("pairs faster", self.output.getvalue())

    def test_37_uses_complete_prior_placement_and_fresh_workers(self):
        self.simulate(placement=True)
        self.assertEqual(self.simulate(placement=True, candidate=37), [32768] * 6)
        self.assertIn("37 layers   ", self.output.getvalue())

    def test_confirm_rejects_missing_or_unqualified_37_series(self):
        self.simulate(placement=True)
        ids = {n: f"source-{n}" for n in profile.COMPARISON_WINDOWS}
        prior = phase3p4_layers.prior_placement(ids, "control-32K")
        with self.assertRaisesRegex(RuntimeError, "Missing complete"):
            phase3p4_layers.prior_placement(ids, "control-32K", candidate=37, previous=prior)
        self.simulate(placement=True, candidate=37)
        directory = evidence.runs()[-1]
        batch_id = json.loads((directory / "result.json").read_text())["comparison_id"]
        path = directory.parent / (batch_id + ".json")
        batch = json.loads(path.read_text())
        for row in batch["runs"]:
            result_path = directory.parent / row["run_id"] / "result.json"
            result = json.loads(result_path.read_text())
            result["response"]["elapsed_s"] = row["elapsed_s"] = 10
            evidence.save(result_path, result)
        batch["screening"] = phase3p4_layers.evaluate(batch["runs"], 37)
        evidence.save(path, batch)
        with self.assertRaisesRegex(RuntimeError, "did not qualify"):
            phase3p4_layers.prior_placement(ids, "control-32K", candidate=37, previous=prior)

    def test_37_wrong_layer_count_blocks_second_request(self):
        self.simulate(placement=True)
        self.assertEqual(self.simulate("split", placement=True, candidate=37), [32768] * 2)

    def test_37_rejects_bad_prior_answer_before_preflight(self):
        self.simulate(placement=True)
        path = evidence.runs()[-1] / "result.json"
        result = json.loads(path.read_text())
        result["response"]["answer"] = "[]"
        evidence.save(path, result)
        ids = {n: f"source-{n}" for n in profile.COMPARISON_WINDOWS}
        with patch.object(phase3p3_fixed, "references", return_value=("repeat", ids)), \
                patch.object(phase3p4_layers, "control", return_value="control-32K"), \
                patch.object(monitor, "boot_id", return_value="boot"), patch("llmbench.__main__.preflight") as inspect:
            with self.assertRaises(SystemExit):
                main(["placement", "--candidate", "37", "--run-six"])
            inspect.assert_not_called()

    def test_first_resource_warning_blocks_second_chat(self):
        self.assertEqual(self.simulate("warning", placement=True), [32768] * 2)

    def test_wrong_reported_gpu_split_blocks_second_chat(self):
        self.assertEqual(self.simulate("split", placement=True), [32768] * 2)

    def test_placement_wrong_answer_stops_before_third_worker(self):
        self.assertEqual(self.simulate("wrong", placement=True), [32768] * 2)

    def test_five_fresh_workers_one_chat_each(self):
        self.assertEqual(self.simulate(), list(profile.COMPARISON_WINDOWS))
        self.assertIn("Free VRAM", self.output.getvalue())

    def test_single_authorization(self):
        self.assertEqual(self.simulate(five=False), [131072])

    def test_incorrect_second_answer_stops_batch(self):
        self.assertEqual(self.simulate("wrong"), [131072, 98304])

    def test_thinking_on_blocks_chat(self):
        self.assertEqual(self.simulate("thinking"), [131072])

    def test_missing_cache_count_stops_batch(self):
        self.assertEqual(self.simulate("cache"), [131072])

    def test_unverified_release_stops_batch(self):
        with patch.object(runner, "verify_release", side_effect=TimeoutError("Unverified")):
            self.assertEqual(self.simulate("release"), [131072])

    def test_power_by_phase_excludes_load_and_release(self):
        rows = [{"event": "request_started", "monotonic": 10}]
        for at, watts in [(9, 400), (10, 270), (11, 280), (12, 150), (13, 400)]:
            rows.append({"event": "sample", "monotonic": at,
                         "hardware": {"dedicated": {"power_w": watts, "power_cap_w": 272}}})
        rows.append({"event": "request_ended", "monotonic": 14})
        (self.root / "events.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        stats = metrics.power_stats(self.root, {"first_visible_s": 2, "elapsed_s": 3})
        self.assertEqual(stats["prompt"], dict(peak_w=280, mean_w=275, samples=2, above_cap=1))
        self.assertEqual(stats["decode"], dict(peak_w=150, mean_w=150, samples=1, above_cap=0))
