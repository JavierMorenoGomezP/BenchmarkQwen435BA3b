"""Offline checks for the two non-JSON drafting tasks."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest
from unittest.mock import patch

from llmbench import pairs, phase3p7_mtp, phase3p8_tasks, workload
from llmbench.__main__ import main


class Phase3P8Tasks(unittest.TestCase):
    def test_only_fixed_twelve_and_offline_preview(self):
        with patch.object(pairs, "run") as run, patch("socket.socket") as sock, patch("subprocess.run") as proc, \
                redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
            self.assertEqual(main(["mtp-tasks"]), 0)
            preview = json.loads(output.getvalue())
            self.assertTrue(preview["offline"])
            self.assertEqual(preview["draft_max_in_order"], [0, 2, 2, 0, 0, 2, 2, 0, 0, 2, 2, 0])
            self.assertEqual(preview["max_chats"], 12)
            for args in (["--run-six"], ["--run-three"], ["--run-once"], ["--run-five"],
                         ["--run-twelve", "--candidate", "37"], ["--run-twelve", "--context", "131072"],
                         ["--run-twelve", "--engine", "ollama"], ["--run-twelve", "--weights", "ud-iq4-xs"]):
                with self.assertRaises(SystemExit):
                    main(["mtp-tasks", *args])
            for method in (run, proc, sock):
                method.assert_not_called()

    def test_fixtures_share_the_log_and_pin_actual_count(self):
        cases = phase3p8_tasks.plans()
        for i in range(0, 12, 2):
            left, right = cases[i:i+2]
            data = workload.request_data(left, 743)
            self.assertEqual(data, workload.request_data(right, 743))
            self.assertEqual(data["expected"], workload.request_data(phase3p7_mtp.plans()[i % 6], 743)["expected"])
            self.assertNotEqual(data["prompt_sha256"], cases[(i+6) % 12]["expected_prompt_sha256"])
            row = dict(left, prompt_sha256=data["prompt_sha256"], prompt_tokens=24604)
            with self.assertRaises(RuntimeError):
                phase3p7_mtp.match_pair(right, dict(row, output_style="json"))
            phase3p7_mtp.match_pair(right, row)
            with self.assertRaisesRegex(RuntimeError, "No chat sent"):
                workload.prepare(right, lambda _: 24605)

    def test_literal_assertion_only(self):
        target = dict(id="INC-123456", service="search", team="jade", minutes=62, action="rotate")
        line = """assert lookup('INC-123456') == ("search", 'jade', 62, "rotate")"""
        self.assertTrue(workload.score(line, [target], "code")["correct"])
        for bad in (line + "; print('extra')", line + "\n# comment", " " + line, line.replace("62", "6+56"),
                    line.replace("jade", "amber"), line + "\n" + line, line.replace("lookup", "other")):
            self.assertFalse(workload.score(bad, [target], "code")["correct"])

    def test_prose_requires_ordered_markers_and_exact_duration(self):
        target = dict(id="INC-123456", service="search", team="jade", minutes=62, action="rotate")
        line = "INC-123456 Team jade used rotate to restore search after 62 minutes."
        self.assertTrue(workload.score(line, [target], "prose")["correct"])
        for bad in (line.replace("search", "searching"), line.replace("62", "162"), line.replace("62", "62.0"),
                    line.replace("62", "-62"),
                    line.replace("minutes", "hours"), line.replace("jade", "jade and amber"),
                    line.replace("rotate", "restart"), "1. " + line, line + "\nExtra", line.replace("123456", "123457")):
            self.assertFalse(workload.score(bad, [target], "prose")["correct"])
        second = line.replace("123456", "654321")
        swapped = workload.score(second + "\n" + line, [target, dict(target, id="INC-654321")], "prose")
        self.assertEqual(swapped["records_correct"], 0)
