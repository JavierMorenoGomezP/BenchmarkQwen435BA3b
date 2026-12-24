"""Phase 5 · Simulate worker execution, pause, recovery and release."""

import json
import signal
import time
from unittest.mock import Mock, patch

from llmbench import evidence, phase4m3_limits, phase5_queue, phase5_tasks, runner
from worker_harness import WorkerHarness


class Phase5Workers(WorkerHarness):
    def mock_resident(self):
        controls = ("prior", {}, "mtp", {}, "short")
        previous = dict(id="comparison", part=1, summary=dict(winner="low"))
        self.enterContext(patch.object(phase5_queue, "prerequisites", return_value=(controls,"source",previous)))
        self.enterContext(patch.object(phase5_queue, "trials", side_effect=lambda *args: iter(
            [phase5_tasks.Trial(2, 1, "api", 550003, 8, "low")])))
        original = phase5_queue.plan_for
        self.enterContext(patch.object(phase5_queue,"plan_for",side_effect=lambda *args:
                                       dict(original(*args), minimum_resident_s=0)))

    def test_phase5_resident_dispatch_and_release(self):
        self.mock_resident()
        batch,plans,calls = self.simulate(parts=["--part2"], action="phase5")
        self.assertEqual(len(plans), 1)
        self.assertEqual(calls, [1]*9)
        self.assertEqual(batch["summary"]["exact"], 9)
        self.assertEqual(batch["summary"]["perfect_sessions"], 1)
        self.assertEqual(batch["runs"][0]["release"], "verified")
        self.assertEqual(batch["runs"][0]["draft_n"],450)
        self.assertEqual(batch["runs"][0]["chats"][6]["prompt_tokens"],8196)
        self.assertNotIn("PRIVATE", json.dumps(batch))

    def test_phase5_fault_stops_inside_session(self):
        self.mock_resident()
        batch,_,calls = self.simulate("draft",parts=["--part2"], action="phase5")
        self.assertEqual(calls,[1,1,1])
        self.assertEqual(batch["status"],"stopped")
        self.assertIn("draft counts",batch["reason"])

    def test_operator_pause_preserves_partial_and_resumes_only_incomplete_session(self):
        controls = ("prior", {}, "mtp", {}, "short")
        known = {part:dict(id=f"source-{part}") for part in phase4m3_limits.TITLES}
        cold = list(phase5_queue.trials(1))[:2]
        warm = list(phase5_queue.trials(2,"xhigh"))[:2]
        original, send, summarize = phase5_queue.plan_for, runner.request, phase5_queue.summarize
        def shorten(*args):
            return dict(original(*args), minimum_resident_s=0)
        def pause(plan,*args):
            send(plan,*args)
            if plan["case_number"] == 2 and plan["case"] == "repeat":
                signal.raise_signal(signal.SIGINT)
        def scores(part,rows):
            summary = summarize(part,rows)
            if part == 1:
                summary["winner"] = "xhigh"
            return summary
        with patch.object(phase4m3_limits, "prior_parts", return_value=(controls,None,known,{})), \
                patch.object(phase5_queue,"plan_for",side_effect=shorten),patch.object(phase5_queue,"summarize",side_effect=scores), \
                patch.object(phase5_queue, "trials", side_effect=lambda part,*args: iter(cold if part==1 else warm)):
            self.simulate(parts=["--part1"],action="phase5")
            with patch.object(runner,"request",side_effect=pause):
                paused,_,calls=self.simulate("pause",parts=["--part2"], action="phase5")
            self.assertEqual(calls, [1]*9+[2]*2)
            self.assertEqual(paused["status"],"paused")
            self.assertEqual(paused["partial"][0]["turns"],2)
            self.assertEqual(phase5_queue.prerequisites([2])[-1],paused)
            with self.assertRaisesRegex(RuntimeError,"paused"):
                phase5_queue.run(None,[2])
            complete,_,calls=self.simulate(parts=["--part2","--resume"],action="phase5")
            self.assertEqual(calls,[2]*9)
            self.assertEqual(complete["summary"]["exact"],18)
            self.assertEqual(complete["partial"],paused["partial"])
            self.assertEqual(complete["runs"][0],paused["runs"][0])
            self.assertEqual(phase5_queue.prerequisites([3])[-1],complete)
            with self.assertRaisesRegex(RuntimeError,"manual pause"):
                phase5_queue.run(None,[2],resume=True)
            (self.root/"smoke"/paused["partial"][0]["run_id"]/"server.log").write_text("different")
            with self.assertRaisesRegex(RuntimeError,"Changed Phase 5 worker"):
                phase5_queue.prerequisites([3])

    def test_phase5_bad_block_stops_queue(self):
        controls = ("prior", {}, "mtp", {}, "short")
        previous = dict(id="original",part=1,summary=dict(winner=None))
        with patch.object(phase5_queue,"prerequisites",return_value=(controls,"source",previous)):
            batch,plans,calls = self.simulate("mandatory",parts=["--part1Bis","--part2","--part3"],action="phase5")
        self.assertEqual(len(plans),12)
        self.assertEqual(calls,list(range(1,13)))
        self.assertEqual(batch["status"],"stopped")
        self.assertEqual(batch["summary"]["exact"],11)
        self.assertEqual(batch["summary"]["blocks"][0]["mandatory"],5)
        self.assertIsNone(batch["summary"]["winner"])
        self.assertEqual(len(list(self.root.glob("smoke/phase5-*.json"))),1)

    def test_phase5_sustained_worker_releases_after_three_cycles(self):
        controls = ("prior", {}, "mtp", {}, "short")
        previous = dict(id="resident",part=2,summary=dict(profile="xhigh"))
        clock = Mock(wraps=time)
        offset = 0
        clock.monotonic.side_effect = lambda: time.monotonic()+offset
        wait = runner.resident_wait
        def advance(until,*args):
            nonlocal offset
            offset += max(0,until-clock.monotonic())
            wait(until,*args)
        with patch.object(phase5_queue,"prerequisites",return_value=(controls,"source",previous)), \
                patch.object(runner,"time",clock), patch.object(runner,"resident_wait",side_effect=advance):
            batch,plans,calls = self.simulate(parts=["--part3"],action="phase5")
        self.assertEqual(len(plans),1)
        self.assertEqual(calls,[1]*18)
        self.assertEqual(batch["summary"]["exact"],18)
        self.assertGreaterEqual(batch["summary"]["resident_s"],2700)
        self.assertTrue(all(c["idle_s"] >= 240 for c in batch["summary"]["cycles"]))
        self.assertEqual(batch["runs"][0]["release"], "verified")

    def test_phase5_compares_matched_cold_prompts_and_revalidates_part1(self):
        controls = ("prior", {}, "mtp", {}, "short")
        known = {part:dict(id=f"source-{part}") for part in phase4m3_limits.TITLES}
        sequence = list(phase5_queue.trials(1))
        with patch.object(phase4m3_limits, "prior_parts", return_value=(controls,None,known,{})), \
                patch.object(phase5_queue, "trials", side_effect=lambda *args: iter(sequence[:2]+sequence[24:25])):
            batch,plans,calls = self.simulate(parts=["--part1"],action="phase5")
            self.assertEqual(calls, [1,2,3])
            self.assertEqual(plans[1]["expected_prompt_sha256"],batch["runs"][0]["prompt_sha256"])
            self.assertEqual(batch["summary"]["exact"],3)
            self.assertEqual(phase5_queue.prerequisites([2])[-1],batch)
            (evidence.runs()[1]/"server.log").write_text("different")
            with self.assertRaisesRegex(RuntimeError,"Changed Phase 5 worker"):
                phase5_queue.prerequisites([2])
