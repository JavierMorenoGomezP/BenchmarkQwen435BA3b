"""Phase 4 Mega 3 · Simulate parts, history checks and safety stops."""

from unittest.mock import patch

from llmbench import evidence, phase4m3_limits
from worker_harness import WorkerHarness


class Phase4M3Workers(WorkerHarness):
    def mock_parts(self):
        controls = (("prior", {}, "mtp", {}, "short"), {"id": "previous"})
        self.enterContext(patch.object(phase4m3_limits, "reviewed_mega2", return_value=controls))
        def cases(part):
            yield phase4m3_limits.Case(part, 64, 32768, "imports", 11)
            yield phase4m3_limits.Case(part, 96, 32768, "imports", 11, 33, "q4_0")
        self.enterContext(patch.object(phase4m3_limits, "cases", side_effect=cases))

    def test_multiple_parts_replay_and_refuse_changed_evidence(self):
        self.mock_parts()
        batch, plans, calls = self.simulate(parts=["--part1", "--part", "2"])
        self.assertEqual(calls, [1, 2, 1, 2])
        self.assertEqual(batch["screening"]["total"]["exact"], 1)
        self.assertEqual(batch["runs"][0]["prompt_sha256"],batch["runs"][1]["prompt_sha256"])
        self.assertEqual(plans[2]["rest_started"],evidence.read(evidence.runs()[1]/"result.json")["cooldown"]["started"])
        known = phase4m3_limits.prior_parts()[2]
        self.assertEqual(list(known), [1, 2])
        with self.assertRaises(RuntimeError):
            phase4m3_limits.require_parts([2], known)
        (evidence.runs()[1]/"server.log").write_text("different")
        with self.assertRaisesRegex(RuntimeError, "Changed Mega 3"):
            phase4m3_limits.prior_parts()

    def test_mega3_fault_stops_queue_and_blocks_repeat(self):
        self.mock_parts()
        batch, plans, calls = self.simulate("cache", parts=["--part1", "--part2"])
        self.assertEqual((batch["status"], calls), ("stopped", [1]))
        self.assertFalse(list(self.root.glob("smoke/mega3-p2-*")))
        with self.assertRaisesRegex(RuntimeError, "Interrupted"):
            phase4m3_limits.prior_parts()

    def test_qualification_and_conditional_scaling_replay(self):
        controls = (("prior", {}, "mtp", {}, "short"), {"id": "previous"})
        def cases(part):
            window = {1:64, 2:128, phase4m3_limits.BIS:128, 4:192, 5:256}[part]
            # The simulated first answer is always wrong. Give each task a clean control.
            for seed,task in enumerate(("imports", *phase4m3_limits.TASKS), 34001):
                yield phase4m3_limits.Case(part,window,32768,task,seed,33,"q4_0")
        with patch.object(phase4m3_limits, "reviewed_mega2",return_value=controls), \
                patch.object(phase4m3_limits,"cases",side_effect=cases):
            self.simulate(parts=["--part1","--part2"])
            _,plans,calls=self.simulate(parts=["--part3Bis","--part4","--part5"])
            self.assertEqual(calls,[1,2,3,4]*3)
            self.assertEqual(plans[4]["rest_started"],
                             evidence.read(evidence.runs()[11]/"result.json")["cooldown"]["started"])
            known=phase4m3_limits.prior_parts()[2]
            self.assertEqual(list(known),[1,2,phase4m3_limits.BIS,4,5])
            self.assertEqual(known[phase4m3_limits.BIS]["max_seconds"],5400)
            self.assertEqual(known[4]["screening"]["total"]["exact"],3)
            self.assertIn("Median  prompt", self.output.getvalue())
