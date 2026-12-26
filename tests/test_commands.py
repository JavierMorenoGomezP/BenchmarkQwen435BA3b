"""Public phase names, legacy previews and live authorization boundaries."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest
from unittest.mock import patch

from llmbench import commands, phase5_queue
from llmbench.__main__ import main, preflight


class Commands(unittest.TestCase):
    def preview(self, *args):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(args), 0)
        return json.loads(out.getvalue())

    def test_phase_previews_preserve_legacy_plans(self):
        options = {
            "phase2_repeat": ("--engine", "llama.cpp"),
            "phase3p2_fill": ("--engine", "llama.cpp", "--context", "16384"),
        }
        for name, alias in commands.ACTIONS.items():
            if alias in {"review", "smoke", "preflight"}:
                continue
            with self.subTest(name=name):
                args = options.get(name, ())
                self.assertEqual(self.preview(name, *args), self.preview(alias, *args))

    def test_part_names_match_saved_order_and_work_offline(self):
        with patch("socket.socket", side_effect=AssertionError), \
                patch("subprocess.Popen", side_effect=AssertionError), \
                patch("llmbench.evidence.output_dir", side_effect=AssertionError):
            for name, (action, part) in commands.PARTS.items():
                with self.subTest(name=name):
                    self.assertEqual(self.preview(name), self.preview(action, "--part", str(part)))
            plan = self.preview("phase5p2_resident", "phase5p3_sustain")
            self.assertEqual(plan, self.preview("phase5", "--part2", "--part3"))
            self.assertEqual(plan["max_chats"], 126)
            self.assertEqual([p["max_seconds"] for p in plan["parts"]], [10800, 3600])

    def test_only_the_requested_workers_receive_sleep(self):
        with patch.object(phase5_queue, "run", return_value=0) as run:
            self.assertEqual(main(["phase5p2_resident", "phase5p3_sustain", "--run", "--sleep"]), 0)
            run.assert_called_once_with(preflight, [2, 3], resume=False, sleep=True, retry=False)
            run.reset_mock()
            self.assertEqual(main(["phase5p2_resident", "--resume", "--run"]), 0)
            run.assert_called_once_with(preflight, [2], resume=True, sleep=False, retry=False)

    def test_reject_ambiguous_or_unauthorized_requests(self):
        with redirect_stderr(io.StringIO()), patch("llmbench.__main__.execute") as execute:
            for args in (
                "phase5p2_resident phase5p2_resident --run",
                "phase5p3_sustain phase5p2_resident --run",
                "phase5p2_resident phase4m3p3_budget --run",
                "phase5p2_resident --part3 --run",
                "phase5p2_resident --sleep",
                "phase4m3p2_memory --run --sleep",
                "phase3p4_layers phase3p5_confirm",
                "phase1_load --engine llama.cpp --context 8192 --run-once",
                "phase3p1_alloc --engine llama.cpp --run-once",
                "phase5p2_res --run",
            ):
                with self.subTest(args=args), self.assertRaises(SystemExit) as caught:
                    main(args.split())
                self.assertEqual(caught.exception.code, 2)
            execute.assert_not_called()
