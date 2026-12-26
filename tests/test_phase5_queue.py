"""Phase 5 · Check authorization, interruption and shutdown."""

from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from llmbench import evidence, phase5_queue
from llmbench.__main__ import main


class Phase5Queue(unittest.TestCase):
    def setUp(self):
        Path(".local").mkdir(exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=".local")))
        self.enterContext(patch.object(evidence, "ROOT", self.root))

    def test_strict_cli_and_offline_preview(self):
        with patch("subprocess.Popen") as proc, patch("socket.socket") as sock, \
                patch.object(phase5_queue,"prerequisites") as prereq, redirect_stderr(io.StringIO()), \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["phase5","--part1","--part","2"]),0)
            design = json.loads(output.getvalue())
            self.assertEqual([p["chats"] for p in design["parts"]], [135,108])
            self.assertEqual(design["max_chats"],243)
            self.assertEqual(design["max_seconds"],32400)
            self.assertEqual(design["retries"],0)
            for args in ([],["--part1Bis","--part3"],["--part3Bis"],["--part2","--part1"],
                         ["--part1","--part1Bis"],["--part3","--part2"],["--part1Bis","--part1Bis"],
                         ["--part1","--part1"],["--part2","--short"],["--part1","--json"],
                         ["--part1","--retry-wrong"],["--part1","--engine","llama.cpp"]):
                with self.assertRaises(SystemExit):
                    main(["phase5","--run",*args])
            for endpoint in (proc,sock,prereq):
                endpoint.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_followup_preview_and_order(self):
        with patch("subprocess.Popen") as proc, patch("socket.socket") as sock, redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["phase5","--part1Bis","--part2","--part3"]),0)
            plan = json.loads(output.getvalue())
            self.assertEqual([p["chats"] for p in plan["parts"]], [60, 108, 18])
            self.assertEqual((plan["max_chats"],plan["max_seconds"]), (186, 25200))
            proc.assert_not_called()
            sock.assert_not_called()
        original = dict(part=1, summary=dict(winner=None))
        revised = dict(part=phase5_queue.BIS, summary=dict(winner="xhigh"))
        warm = dict(part=2, summary=dict(profile="xhigh"))
        self.assertIsNone(phase5_queue.require_next(phase5_queue.BIS, original))
        self.assertEqual(phase5_queue.require_next(2, revised), "xhigh")
        self.assertEqual(phase5_queue.require_next(3, warm), "xhigh")
        for part, previous in ((3, revised), (2, original), (phase5_queue.BIS, revised), (2, warm), (3, None)):
            with self.assertRaises(RuntimeError):
                phase5_queue.require_next(part, previous)

    def test_missing_history_no_winner_and_stopped_summaries_block(self):
        with self.assertRaisesRegex(RuntimeError,"requires"):
            phase5_queue.prerequisites([2])
        with patch.object(phase5_queue,"prerequisites",return_value=(None,"source",{"summary":{"winner":None}})), \
                patch.object(phase5_queue.monitor,"boot_id",return_value="test"), redirect_stdout(io.StringIO()), \
                self.assertRaisesRegex(RuntimeError,"Neither"):
            phase5_queue.run(None,[2])
        self.assertFalse(list(self.root.glob("smoke/phase5-*.json")))
        evidence.save(self.root/"smoke/phase5-p1-test.json",dict(id="phase5-p1-test",part=1,status="stopped"))
        for parts in ([1],[2],[1,2]):
            with self.assertRaises(RuntimeError):
                phase5_queue.prerequisites(parts)

    def test_poweroff_countdown_is_cancellable_and_unprivileged(self):
        with patch.object(phase5_queue.time, "sleep") as delay, patch("subprocess.run") as run, \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertTrue(phase5_queue.poweroff())
            delay.assert_called_once_with(120)
            self.assertEqual(run.call_args.args[0],["/usr/bin/systemctl","--no-ask-password","poweroff"])
            run.reset_mock()
            delay.side_effect = KeyboardInterrupt
            phase5_queue.poweroff()
            run.assert_not_called()
            delay.side_effect = None
            run.side_effect = PermissionError("denied")
            self.assertFalse(phase5_queue.poweroff())

    def test_sleep_requires_explicit_live_run_and_started_queue(self):
        def finish(*args):
            args[-1].started = True
            return status
        with patch.object(phase5_queue,"poweroff",return_value=True) as off, redirect_stderr(io.StringIO()), \
                redirect_stdout(io.StringIO()), patch("subprocess.run") as proc:
            for args in (["phase5","--part2","--sleep"], ["phase5","--part2","--resume"],
                         ["preflight","--sleep"], ["mega3","--run","--part3","--sleep"],
                         ["phase5","--part2","--sleep","--run"], ["phase5","--part2","--resume","--run"]):
                with self.assertRaises(SystemExit):
                    main(args)
            off.assert_not_called()
            proc.assert_not_called()
            with patch.object(phase5_queue, "prerequisites",return_value=(None,"source",None)), \
                    patch.object(phase5_queue, "dispatch",side_effect=finish):
                for status in (0,1,130):
                    self.assertEqual(main(["phase5","--part1","--run","--sleep"]),status)
                    off.assert_called_once()
                    off.reset_mock()
                    self.assertEqual(main(["phase5","--part1","--run"]),status)
                    off.assert_not_called()
