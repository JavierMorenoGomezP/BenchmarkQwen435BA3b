"""Final placement comparisons never authorize a higher layer count or a backend switch."""

from contextlib import redirect_stdout, redirect_stderr
import io
import json
import unittest
from unittest.mock import patch

from llmbench import desktop, pairs, phase3p5_confirm, profile, workload
from llmbench.__main__ import main


class Phase3P5Confirm(unittest.TestCase):
    def test_explicit_authorization_and_offline_preview(self):
        with patch.object(pairs, "run") as run, patch("socket.socket") as sock, patch("subprocess.run") as proc, \
                redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
            self.assertEqual(main(["confirm"]), 0)
            preview = json.loads(output.getvalue())
            self.assertTrue(preview["offline"])
            self.assertEqual(preview["max_chats"], 12)
            self.assertEqual(preview["max_seconds"], 1200)
            for args in (["confirm", "--run-six"], ["confirm", "--run-once"], ["confirm", "--candidate", "37"],
                         ["placement", "--run-twelve"], ["compare", "--run-twelve"], ["confirm", "--run-tw"],
                         ["confirm", "--run-twelve", "--context", "32768"], ["confirm", "--engine", "ollama"],
                         ["confirm", "--run-twelve", "--weights", "ud-iq4-xs"]):
                with self.assertRaises(SystemExit):
                    main(args)
            for mocked in (run, proc, sock):
                mocked.assert_not_called()

    def test_fresh_matched_fixtures_and_unchanged_runtime(self):
        plans = phase3p5_confirm.plans()
        seen = set()
        for first, second in zip(plans[::2], plans[1::2]):
            data = workload.request_data(first, first["fixed_records"])
            self.assertEqual(data, workload.request_data(second, second["fixed_records"]))
            ids = {x["id"] for x in data["expected"]}
            self.assertEqual(len(ids), 12)
            self.assertFalse(seen & ids)
            seen.update(ids)
            self.assertEqual({first["gpu_layers"], second["gpu_layers"]}, {35, 37})
            for p in (first, second):
                cmd = profile.llama_preview(context=p["context"])["command"]
                cmd[cmd.index("-ngl") + 1] = str(p["gpu_layers"])
                self.assertEqual(p["command"], cmd)
                self.assertFalse(p["body"]["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(len(seen), 72)
        with self.assertRaisesRegex(RuntimeError, "No chat sent"):
            workload.prepare(plans[0], lambda _: 10)
        with self.assertRaisesRegex(RuntimeError, "Regenerated prompt"):
            workload.prepare(dict(plans[0], seed=73411), lambda _: 24576)

    def test_selection_requires_both_windows(self):
        rows = [dict(context=p["context"], seed=p["seed"], prompt_sha256=p["expected_prompt_sha256"],
                     gpu_layers=p["gpu_layers"], observed_gpu_layers=p["gpu_layers"], status="passed",
                     release="verified", free_vram_bytes=5 * desktop.GIB, elapsed_s=10 if p["gpu_layers"] == 35 else 9,
                     prompt_tokens=p["target_prompt_tokens"], records_correct=12, cached_tokens=0)
                for p in phase3p5_confirm.plans()]
        self.assertEqual(phase3p5_confirm.evaluate(rows)["selected_gpu_layers"], 37)
        for row in rows[6:]:
            if row["gpu_layers"] == 37:
                row["elapsed_s"] = 9.7
        decision = phase3p5_confirm.evaluate(rows)
        self.assertTrue(decision["windows"]["32768"]["qualified"])
        self.assertFalse(decision["windows"]["131072"]["qualified"])
        self.assertEqual(decision["selected_gpu_layers"], 35)
        with self.assertRaises(RuntimeError):
            phase3p5_confirm.evaluate(rows[:-1])
        for key, bad in (("prompt_tokens", 24575), ("records_correct", 11), ("cached_tokens", 1),
                         ("prompt_sha256", "changed"), ("release", "unverified")):
            with self.assertRaises(RuntimeError):
                phase3p5_confirm.evaluate([rows[0], dict(rows[1], **{key: bad}), *rows[2:]])
