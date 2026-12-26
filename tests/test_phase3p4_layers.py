"""Offline checks for placement authorization, prior evidence and paired screening."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from llmbench import desktop, evidence, pairs, phase3p3_fixed, phase3p4_layers, workload
from llmbench.__main__ import main


class Phase3P4Layers(unittest.TestCase):
    def test_preview_offline_and_live_flags_scoped(self):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(io.StringIO()), patch.object(pairs, "run") as run, \
                patch("socket.socket") as sock, patch("subprocess.run") as proc:
            self.assertEqual(main(["placement"]), 0)
            plan = json.loads(output.getvalue())
            self.assertTrue(plan["offline"])
            self.assertEqual(plan["gpu_layers_in_order"], [35, 36, 36, 35, 35, 36])
            self.assertEqual(plan["max_seconds"], 1200)
            with redirect_stdout(io.StringIO()) as next_preview:
                self.assertEqual(main(["placement", "--candidate", "37"]), 0)
            self.assertEqual(json.loads(next_preview.getvalue())["gpu_layers_in_order"], [35, 37, 37, 35, 35, 37])
            for args in (["compare", "--run-six"], ["smoke", "--run-six"],
                         ["compare", "--candidate", "37"], ["placement", "--candidate", "38", "--run-six"],
                         ["placement", "--run-five"], ["placement", "--run-s"],
                         ["placement", "--run-six", "--run-once"], ["placement", "--run-six", "--run-three"],
                         ["placement", "--run-six", "--context", "32768"], ["placement", "--engine", "ollama"],
                         ["placement", "--run-six", "--weights", "ud-iq4-xs"]):
                with self.assertRaises(SystemExit):
                    main(args)
            for mocked in (run, sock, proc):
                mocked.assert_not_called()

    def test_only_gpu_layer_count_changes(self):
        baseline = phase3p3_fixed.fixed_input(32768)
        for layers in (35, 36, 37):
            plan = phase3p4_layers.placement_plan(layers, candidate=37 if layers == 37 else 36)
            self.assertEqual(plan["gpu_layers"], layers)
            self.assertEqual(plan["body"], baseline["body"])
            command = baseline["command"].copy()
            command[command.index("-ngl") + 1] = str(layers)
            self.assertEqual(plan["command"], command)
        with self.assertRaises(ValueError):
            phase3p4_layers.placement_plan(37)

    def test_control_must_match_prior_build_and_answer(self):
        Path(".local").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=".local") as tmp, patch.object(evidence, "ROOT", Path(tmp)):
            refs = {16384: "source", 32768: "prior"}
            with self.assertRaises(RuntimeError):
                phase3p4_layers.control(refs)
            directory = Path(tmp) / "smoke-example"
            directory.mkdir()
            plan = phase3p3_fixed.fixed_input(32768)
            plan.update(offline=False, comparison_id="compare-example", comparison_index=4,
                        source_workload="source", prior_workload="prior")
            data = workload.request_data(plan, 368)
            answer = dict(prompt_tokens=12292, evaluated_prompt_tokens=12292, cached_tokens=0,
                          reasoning_seen=False, answer=json.dumps(data["expected"]))
            result = dict(run_id=directory.name, comparison_id="compare-example", requested_context=32768,
                          status="passed", release="verified", model=dict(context=32768, gpu_layers=35),
                          input=dict(prompt_sha256=data["prompt_sha256"]), response=answer)
            evidence.save(directory / "manifest.json", dict(plan=plan))
            evidence.save(directory / "result.json", result)
            self.assertEqual(phase3p4_layers.control(refs), directory.name)
            evidence.save(directory / "manifest.json", dict(plan=dict(plan, gpu_layers=36)))
            with self.assertRaises(RuntimeError):
                phase3p4_layers.control(refs)
            evidence.save(directory / "manifest.json", dict(plan=plan))
            answer["answer"] = "[]"
            evidence.save(directory / "result.json", result)
            with self.assertRaises(RuntimeError):
                phase3p4_layers.control(refs)

    def test_screen_requires_median_gain_and_paired_wins(self):
        def evaluate(times):
            rows = [dict(observed_gpu_layers=n, status="passed", release="verified",
                         free_vram_bytes=5 * desktop.GIB, elapsed_s=t)
                    for n, t in zip(phase3p4_layers.placement_order(36), times)]
            return phase3p4_layers.evaluate(rows)
        winner = evaluate([20, 19, 18, 20, 20, 21])
        self.assertEqual(winner["wins_36"], 2)
        self.assertEqual(winner["pair_seconds_saved"], [1, 2, -1])
        self.assertAlmostEqual(winner["median_reduction_pct"], 5)
        self.assertIn("Review 36", winner["decision"])
        self.assertIn("Keep 35", evaluate([20, 19.5] * 3)["decision"])
        self.assertIn("Keep 35", evaluate([10, 11, 12, 20, 20, 21])["decision"])
        with self.assertRaises(RuntimeError):
            evaluate([20, 18])

    def test_37_requires_same_margin_and_pair_wins(self):
        times = [16, 15.3, 15.3, 16, 16, 15.3]
        rows = [dict(observed_gpu_layers=n, status="passed", release="verified",
                     free_vram_bytes=5 * desktop.GIB, elapsed_s=t)
                for n, t in zip(phase3p4_layers.placement_order(37), times)]
        screen = phase3p4_layers.evaluate(rows, 37)
        self.assertEqual(screen["wins_37"], 3)
        self.assertIn("Keep 35", screen["decision"])
        rows[1]["elapsed_s"] = rows[2]["elapsed_s"] = 15
        self.assertIn("Review 37", phase3p4_layers.evaluate(rows, 37)["decision"])
        rows[2]["free_vram_bytes"] = 3 * desktop.GIB
        with self.assertRaises(RuntimeError):
            phase3p4_layers.evaluate(rows, 37)

    def test_worker_cpu_counter_in_seconds(self):
        stat = "42 (worker ) name) S " + "0 " * 10 + "120 30 0"
        with patch.object(desktop, "read", side_effect=lambda p: stat if p.name == "stat" else None), \
                patch("os.sysconf", return_value=100):
            self.assertEqual(desktop.worker_readings(42)["cpu_s"], 1.5)
