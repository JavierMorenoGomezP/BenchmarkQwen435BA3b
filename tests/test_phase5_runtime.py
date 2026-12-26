"""Offline checks for the reviewed Phase 5 Part 2 preflight and runtime transition."""

from contextlib import redirect_stdout
from copy import deepcopy
import hashlib
import io
import unittest
from unittest.mock import Mock, patch

from llmbench import (conditions, desktop, evidence, llama, phase5_queue as queue,
                      phase5p2_resident, phase5p2_retry as retry, profile)
from llmbench.phase0_check import preflight
from test_phase1_load import inventory
from worker_harness import WorkerHarness


class ResidentRuntime(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.original = dict(kernel="7.0.0-48-generic", ollama=dict(version="0.40.21", digest="model"),
                             runtime=dict(runtime_sha256=profile.RUNTIME, gguf_sha256={"model": "same"}),
                             gpu=dict(power_cap_w=272), settings=dict(OLLAMA_NO_CLOUD="1"))

    def test_only_reviewed_changes_and_new_workers(self):
        before = deepcopy(self.original)
        current = retry.updated_environment(self.original)
        self.assertEqual(self.original, before)
        self.assertEqual(current["runtime"]["gguf_sha256"], before["runtime"]["gguf_sha256"])
        self.assertEqual(current["runtime"]["runtime_sha256"], profile.RESIDENT_RUNTIME)
        controls = (None, {}, "mtp", current, None)
        for part, n in [(2, 1), (2, 2), (2, 3), (2, 12), (3, 1)]:
            trial = list(queue.trials(part, "xhigh"))[n-1]
            plan = queue.worker_plan(trial, {}, n, "test", controls)
            new = part == 3 or n >= 3
            self.assertEqual(llama.runtime_hashes(plan), profile.RESIDENT_RUNTIME if new else profile.RUNTIME)
        with self.assertRaises(ValueError):
            llama.runtime_hashes(dict(plan, device="Vulkan0"))
        with self.assertRaises(RuntimeError):
            retry.updated_environment(dict(self.original, kernel="different"))
        report = {"inventory_blockers": []}
        with patch.object(conditions, "environment", return_value=dict(current, gpu=dict(power_cap_w=300))):
            queue.check_environment(report, current)
        self.assertIn("gpu", report["inventory_blockers"][0])

    def test_runtime_mismatch_stops_before_model_scan(self):
        plan = dict(profile.llama_preview(context=65536), runtime_build=profile.RESIDENT_BUILD)
        with patch.object(llama, "fingerprint", side_effect=lambda path, _: profile.RUNTIME[path.name]) as scan, \
                patch.object(llama, "discover") as discover:
            problems = []
            info = llama.inventory(problems, plan)
            self.assertEqual(scan.call_count, 3)
            discover.assert_not_called()
            self.assertIn("libggml-hip.so", problems[0])
            self.assertFalse(info["gguf_sha256"])

    def test_part2_timings_are_separate_for_each_runtime(self):
        def worker(n):
            row = dict(trial={"effort": "xhigh"}, correct=True, free_vram_bytes=4*desktop.GIB,
                       repeat_identical=True, return_identical=True, stale_answers=[], resident_s=120,
                       chats=[dict(case=name, correct=True, done_reason="stop", first_visible_s=1,
                                   cached_tokens=0, elapsed_s=n) for name in phase5p2_resident.TURNS])
            if n > 2:
                row["runtime_build"] = profile.RESIDENT_BUILD
            return row
        summary = queue.summarize(2, [worker(i) for i in range(1, 13)])
        self.assertEqual(summary["exact"], 108)
        old, current = summary["by_runtime"].values()
        self.assertEqual((old["chats"], current["chats"]), (18, 90))
        self.assertEqual(old["turns"]["cold"]["median_request_s"], 1.5)
        self.assertEqual(current["turns"]["cold"]["median_request_s"], 7.5)
        self.assertNotIn("turns", summary)

    def test_64k_installed_inventory_requires_reviewed_build(self):
        report = inventory()
        model = dict(report["ollama"], version=profile.RESIDENT_OLLAMA, context_limit=65536)
        pins = profile.RESIDENT_RUNTIME
        with patch.object(desktop, "service", return_value=dict(report["service"], verified_listener=True)), \
                patch.object(desktop, "snapshot", return_value=report["desktop"]), \
                patch("llmbench.phase0_check.monitor.screen_journal", return_value=[]), \
                patch("llmbench.phase0_check.ollama.inventory", return_value=model), \
                patch.object(llama, "fingerprint", side_effect=lambda path, _: pins[path.name]), \
                patch.object(llama, "discover", return_value={"version": "unreviewed"}):
            result = preflight("llama.cpp", context=65536)
            self.assertIn("Unexpected llama.cpp build", result["inventory_blockers"][0])

    def test_blocked_runtime_does_not_suppress_sensor_wake(self):
        observed = []
        def sample(blockers, warnings, caps, **kwargs):
            observed.extend(blockers)
            blockers.append("sensor fault")
            return {}
        problems = ["runtime mismatch"]
        with patch.object(desktop, "sample", side_effect=sample), patch.object(desktop, "command", return_value="ok"), \
                patch.object(desktop, "read", return_value="test"):
            desktop.snapshot(problems, [], strict=True)
        self.assertEqual(observed, [])
        self.assertEqual(problems, ["runtime mismatch", "sensor fault"])


class ReviewedPreload(WorkerHarness):
    def test_preflight_refusal_leaves_queue_unstarted(self):
        previous = dict(id=retry.STOP_ID, policy="xhigh", reviewed_block=retry.BLOCK_ID,
                        runs=[dict(trial={}, chats=[])], status="stopped")
        controls = ("prior", {}, "mtp", {"ollama": {"version": profile.RESIDENT_OLLAMA}}, None)
        check = Mock(return_value=dict(inventory(), run_id="preflight-test", inventory_blockers=["changed"]))
        with patch.object(queue, "prerequisites", return_value=(controls, "prior", previous)), \
                patch.object(retry, "carry_sessions"), patch.object(queue, "poweroff") as off, \
                patch.object(queue.runner, "attempt") as attempt, self.assertRaisesRegex(RuntimeError, "changed"):
            queue.run(check, [2,3], retry=True, sleep=True)
        off.assert_not_called()
        attempt.assert_not_called()
        self.assertTrue((self.root/"preflight/preflight-test.json").exists())
        self.assertFalse(list((self.root/"smoke").glob("phase5-*.json")))

    def test_only_the_exact_preload_block_is_accepted(self):
        root = self.root / "smoke"
        worker = root / "smoke-example"
        worker.mkdir(parents=True)
        path = root / (retry.BLOCK_ID+".json")
        original = dict(id=retry.STOP_ID, last_attempt="failed", runs=[1, 2],
                        policy="xhigh", order=[], source_batch="previous")
        block = dict(original, id=retry.BLOCK_ID, status="stopped", last_attempt=worker.name,
                     retry_of=retry.STOP_ID, restart_review=dict(previous_worker="failed",
                     previous_poweroff_verified=True, stable_observation_seconds=60))
        evidence.save(path, block)
        for name in retry.BLOCK_FILES:
            evidence.save(worker/name, {})
        result = dict(comparison_id=retry.BLOCK_ID, comparison_index=3, release="not requested",
                      load_observed=False, samples=0)
        evidence.save(worker/"result.json", result)
        self.enterContext(patch.object(retry, "BLOCK_SHA", hashlib.sha256(path.read_bytes()).hexdigest()))
        def pin():
            return hashlib.sha256(b"".join(hashlib.sha256((worker/n).read_bytes()).digest()
                                          for n in retry.BLOCK_FILES)).hexdigest()
        with patch.object(retry, "BLOCK_WORKER_SHA", pin()):
            retry.verify_preload_block(path, original, [worker])
            with self.assertRaises(RuntimeError):
                retry.verify_preload_block(path, original, [])
            evidence.save(worker/"manifest.json", {"changed": True})
            with self.assertRaises(RuntimeError):
                retry.verify_preload_block(path, original, [worker])
        evidence.save(worker/"result.json", dict(result, load_observed=True))
        with patch.object(retry, "BLOCK_WORKER_SHA", pin()), self.assertRaises(RuntimeError):
            retry.verify_preload_block(path, original, [worker])
