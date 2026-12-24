"""Offline tests for embedded MTP mode, measurement and selection."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest
from unittest.mock import patch

from llmbench import desktop, metrics, pairs, phase3p7_mtp, profile, workload
from llmbench.__main__ import main


class Phase3P7Mtp(unittest.TestCase):
    def test_offline_preview_and_fixed_authorization(self):
        with patch.object(pairs, "run") as run, patch("socket.socket") as sock, patch("subprocess.run") as proc, \
                redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
            self.assertEqual(main(["mtp"]), 0)
            preview = json.loads(output.getvalue())
            self.assertTrue(preview["offline"])
            self.assertEqual(preview["draft_max_in_order"], [0, 2, 2, 0, 0, 2])
            for args in (["--run-twelve"], ["--run-three"], ["--run-once"], ["--run-five"],
                         ["--run-six", "--candidate", "37"], ["--run-six", "--context", "131072"],
                         ["--run-six", "--engine", "ollama"], ["--run-six", "--weights", "ud-iq4-xs"]):
                with self.assertRaises(SystemExit):
                    main(["mtp", *args])
            for method in (run, proc, sock):
                method.assert_not_called()

    def test_fixed_inputs_and_no_external_draft_model(self):
        plans = phase3p7_mtp.plans()
        for a, b in zip(plans[::2], plans[1::2]):
            self.assertEqual(workload.request_data(a, a["fixed_records"]),
                             workload.request_data(b, b["fixed_records"]))
            off, on = sorted((a, b), key=lambda p: p["draft_max"])
            cmd = off["command"].copy()
            cmd[cmd.index("--spec-type")+1] = "draft-mtp"
            self.assertEqual(on["command"], cmd + ["--spec-draft-n-max", "2", "--spec-draft-type-k",
                                                  "q8_0", "--spec-draft-type-v", "q8_0"])
            self.assertFalse(on["body"]["chat_template_kwargs"]["enable_thinking"])
            self.assertEqual(on["gguf_sha256"], profile.llama_preview()["gguf_sha256"])

    def test_counts_require_actual_proposals_and_agreement(self):
        log = "draft acceptance = 0.50000 (   10 accepted /    20 generated), mean len = 2.00"
        response = dict(generation_tokens=16)
        self.assertEqual(metrics.counters(response, log, 2)["acceptance_pct"], 50)
        self.assertEqual(metrics.counters(response, "", 0)["draft_n"], 0)
        for n, ok in ((0, 0), (1, 2), (20, 17), (20, None), (20, True), (20, -1), (20.0, 10)):
            with self.assertRaises(RuntimeError):
                metrics.counters(dict(response, draft_n=n, draft_n_accepted=ok), "", 2)
        with self.assertRaises(RuntimeError):
            metrics.counters(dict(response, draft_n=20, draft_n_accepted=9), log, 2)
        with self.assertRaises(RuntimeError):
            metrics.counters(response, log, 0)

    def test_screen_requires_paired_request_savings(self):
        rows = [dict(context=p["context"], seed=p["seed"], prompt_sha256=p["expected_prompt_sha256"],
                     observed_device="ROCm0", observed_gpu_layers=37, draft_max=p["draft_max"],
                     draft_n=400 if p["draft_max"] else 0, draft_n_accepted=290 if p["draft_max"] else 0,
                     status="passed", release="verified", free_vram_bytes=5 * desktop.GIB, load_s=3,
                     launch_to_answer_s=14, elapsed_s=9 if p["draft_max"] else 10,
                     first_visible_s=5, generation_tok_s=40, prompt_tok_s=1550, generation_tokens=358,
                     prompt_tokens=24576, records_correct=12, cached_tokens=0) for p in phase3p7_mtp.plans()]
        self.assertEqual(phase3p7_mtp.evaluate(rows)["mtp_wins"], 3)
        self.assertTrue(phase3p7_mtp.evaluate(rows)["decision"].startswith("Review"))
        rows[1]["elapsed_s"] = rows[2]["elapsed_s"] = 9.9
        self.assertTrue(phase3p7_mtp.evaluate(rows)["decision"].startswith("Keep"))
        rows[-1]["prompt_tokens"] += 1
        with self.assertRaises(RuntimeError):
            phase3p7_mtp.evaluate(rows)
