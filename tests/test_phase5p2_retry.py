"""Reviewed session-3 continuation and clean residual-swap observations."""

from contextlib import redirect_stdout, redirect_stderr
import hashlib
import io
import unittest
from unittest.mock import Mock, patch

from llmbench import evidence, phase4m3_limits, phase5_queue as queue, phase5p2_retry as retry, runner
from llmbench.__main__ import main, preflight
from test_phase4m1_matrix import reading
from worker_harness import WorkerHarness


class ResidentRelease(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.now = 0
        self.enterContext(patch.object(runner.time, "monotonic", side_effect=lambda: self.now))
        self.watcher = Mock()
        self.watcher.next.side_effect = self.tick
        self.change = lambda stamp, mem: None
        self.swap = 2756 * 1024
        self.result = dict(engine="llama.cpp", mtp_test=True, samples=0, min={}, max={}, diagnostics=[],
                           release="unverified", load_observed=True)
        runner.observe(self.result, self.tick(None))
        self.result["baseline"]["swap_used_bytes"] = 496 * 1024
        self.result["idle_limits_c"] = dict(cpu_c=60, gpu_edge_c=60, gpu_junction_c=60, gpu_mem_c=60, igpu_c=60)
        self.now = 0

    def tick(self, record):
        self.now += 1
        packet = reading(self.now)
        mem = packet["hardware"]["memory"]
        mem.update(SwapTotal_bytes=2**33, SwapFree_bytes=2**33-self.swap)
        self.change(self.now, mem)
        return packet

    def release(self, resident=True):
        runner.verify_release(Mock(), self.result, self.watcher, resident=resident)

    def test_strict_path_unchanged(self):
        self.swap = 0
        self.release()
        self.assertEqual(self.result["release"], "verified")
        self.assertLess(self.now, 10)
        self.assertNotIn("residual_review", self.result)

    def test_same_growth_still_stops_other_phases(self):
        with self.assertRaises(TimeoutError):
            self.release(resident=False)

    def test_stable_small_residual_is_recorded_and_monitored_through_rest(self):
        self.release()
        self.assertEqual(self.now, 105)
        review = self.result["residual_review"]
        self.assertEqual(review["growth_bytes"], 2260 * 1024)
        self.assertGreaterEqual(review["stable_s"], 60)
        runner.thermal_wait(Mock(), self.result, self.watcher)
        self.assertTrue(self.result["cooldown"]["verified"])

    def test_renewed_activity_during_rest_stops(self):
        self.release()
        self.change = lambda t, mem: mem.update(pswpout_pages=4)
        with self.assertRaisesRegex(RuntimeError, "Lost verified idle"):
            runner.thermal_wait(Mock(), self.result, self.watcher)

    def test_cap_and_active_paging_block(self):
        self.swap = runner.RESIDENT_SWAP_LIMIT
        with self.assertRaises(TimeoutError):
            self.release()
        self.assertEqual(self.result["release"], "unverified")

    def test_growth_during_initial_recovery_disallows_extra_review(self):
        self.change = lambda t, mem: mem.update(pswpout_pages=int(t >= 20))
        with self.assertRaises(TimeoutError):
            self.release()

    def test_secondary_review_rejects_all_adverse_samples(self):
        for key, value in (("pswpin_pages", 1), ("pswpout_pages", 1), ("psi_full_avg10_pct", 0.01),
                           ("MemAvailable_bytes", 2**30), ("SwapFree_bytes", 2**33-self.swap-4096)):
            with self.subTest(key=key):
                self.now = 0
                self.change = lambda t, mem: mem.update({key: value}) if t == 75 else None
                with self.assertRaisesRegex(RuntimeError, "during residual swap"):
                    self.release()
                self.assertEqual(self.result["release"], "unverified")


class ReviewedRetry(WorkerHarness):
    def test_selected_queue_and_preview_are_bounded(self):
        names = ["phase5p2_resident", "phase5p3_sustain", "--retry-3"]
        original = queue.preview([2, 3])
        design = retry.preview(original)
        self.assertEqual(original["parts"][0]["workers"], 12)
        self.assertEqual([p["workers"] for p in design["parts"]], [10, 1])
        self.assertEqual([p["chats"] for p in design["parts"]], [90, 18])
        self.assertEqual(design["max_chats"], 108)
        self.assertEqual(design["parts"][0]["sessions"][0], ("regression", 48))
        with patch.object(queue, "run", return_value=0) as run:
            self.assertEqual(main(names), 0)
            run.assert_not_called()
            self.assertEqual(main([*names, "--run", "--sleep"]), 0)
            run.assert_called_once_with(preflight, [2, 3], resume=False, sleep=True, retry=True)

    def test_retry_cannot_authorize_other_experiments_or_resume(self):
        with patch("llmbench.__main__.execute") as execute:
            for args in ("phase5p2_resident --resume", "phase5p3_sustain", "phase5p1_accuracy",
                         "phase5p1bis_recheck phase5p2_resident", "phase4m3p3_budget"):
                with self.subTest(args=args), self.assertRaises(SystemExit):
                    main([*args.split(), "--retry-3", "--run"])
            execute.assert_not_called()

    def test_one_retry_only_after_verified_shutdown_and_unchanged_evidence(self):
        controls = ("prior", {}, "mtp", {}, "short")
        known = {part:dict(id=f"source-{part}") for part in phase4m3_limits.TITLES}
        cold = list(queue.trials(1))[:2]
        warm = list(queue.trials(2, "xhigh"))[:3]
        original, summarize, verify = queue.plan_for, queue.summarize, runner.verify_release

        def scores(part, rows):
            summary = summarize(part, rows)
            if part == 1:
                summary["winner"] = "xhigh"
            return summary

        def fail_third(record, result, watcher, **kwargs):
            if result["comparison_index"] == 3:
                raise TimeoutError("Release or memory recovery unverified")
            verify(record, result, watcher, **kwargs)

        self.enterContext(patch.object(phase4m3_limits, "prior_parts", return_value=(controls,None,known,{})))
        self.enterContext(patch.object(queue, "plan_for", side_effect=lambda *args: dict(original(*args), minimum_resident_s=0)))
        self.enterContext(patch.object(queue, "summarize", side_effect=scores))
        self.enterContext(patch.object(queue, "trials", side_effect=lambda part,*args: iter(cold if part==1 else warm)))
        self.simulate(parts=["--part1"], action="phase5")
        with patch.object(runner, "verify_release", side_effect=fail_third):
            stopped, _, calls = self.simulate("timeout", parts=["--part2"], action="phase5")
        self.assertEqual(calls, [1]*9+[2]*9+[3]*9)
        self.assertEqual(stopped["status"], "stopped")
        root = self.root / "smoke"
        old = root / (stopped["id"]+".json")
        raw = old.read_bytes()
        failed = root / stopped["last_attempt"]
        self.enterContext(patch.object(retry, "STOP_ID", stopped["id"]))
        self.enterContext(patch.object(retry, "STOP_SHA", hashlib.sha256(raw).hexdigest()))
        self.enterContext(patch.object(retry, "FAILED_SHA", evidence.worker_hash(failed)))
        with self.assertRaisesRegex(RuntimeError, "retry-3"):
            queue.run(None, [2])
        with patch.object(queue, "poweroff") as off, \
                patch.object(evidence, "restart_review", side_effect=RuntimeError("busy")), \
                self.assertRaisesRegex(RuntimeError, "busy"):
            queue.run(None, [2], retry=True, sleep=True)
        off.assert_not_called()
        self.assertEqual(len(list(root.glob("phase5-p2-*.json"))), 1)
        review = dict(previous_worker=failed.name, previous_poweroff_verified=True, stable_observation_seconds=60)
        with patch.object(evidence, "restart_review", return_value=review):
            _, _, calls = self.simulate(parts=["--part2","--retry-3"], action="phase5")
        self.assertEqual(calls, [3]*9)
        self.assertEqual(old.read_bytes(), raw)
        complete = queue.prerequisites([3])[-1]
        self.assertEqual(complete["summary"]["exact"], 27)
        self.assertEqual(complete["runs"][:2], stopped["runs"])
        self.assertNotEqual(complete["id"], stopped["id"])
        self.assertEqual(complete["retry_of"], stopped["id"])
        self.assertNotEqual(complete["runs"][2]["run_id"], stopped["last_attempt"])
        with self.assertRaisesRegex(RuntimeError, "carried sessions"):
            retry.validate_link(dict(complete, runs=complete["runs"][1:]), stopped)
        with self.assertRaisesRegex(RuntimeError, "latest batch"):
            queue.run(None, [2], retry=True)
        (failed / "server.log").write_text("changed")
        with self.assertRaisesRegex(RuntimeError, "failed worker"):
            queue.prerequisites([3])
        old.write_bytes(raw + b" ")
        with self.assertRaisesRegex(RuntimeError, "reviewed archive"):
            queue.prerequisites([3])
