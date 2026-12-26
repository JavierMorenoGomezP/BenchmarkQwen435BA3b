"""Phase 4 Mega 2 · Validate the schedule, cooling and deferred retries."""

import hashlib
import json
import re
from unittest.mock import Mock, patch

from llmbench import (conditions, console, desktop, evidence, llama, metrics, monitor, phase4_score,
                     phase4m2_mix, runner, workload)
from llmbench.__main__ import main
from test_phase4m1_matrix import reading, tokens
from worker_harness import WorkerHarness


class Phase4M2Mix(WorkerHarness):
    def test_strict_cli_offline_and_prerequisite(self):
        with patch("subprocess.Popen") as proc, patch("socket.socket") as sock, \
                patch("llmbench.__main__.preflight") as pf:
            self.assertEqual(main(["mega2", "--short", "--retry-wrong"]), 0)
            design = json.loads(self.output.getvalue())
            self.assertEqual((design["cases"], design["max_chats"], design["max_seconds"]), (11, 14, 1200))
            self.assertEqual(list(self.root.iterdir()), [])
            for args in (["smoke", "--short"], ["mega", "--run"], ["mega2", "--run-48"],
                         ["mega2", "--run", "--context", "16384"], ["mega2", "--run", "--weights", "installed"],
                         ["mega2", "--run"], ["mega2", "--short", "--run"]):
                with self.assertRaises(SystemExit):
                    main(args)
            for method in (proc,sock,pf):
                method.assert_not_called()

    def test_complete_grid_and_controls(self):
        rows = phase4m2_mix.schedule()
        self.assertEqual(len(set(rows)), 268)
        self.assertTrue(set(phase4m2_mix.SHORT) <= set(rows))
        self.assertEqual(phase4m2_mix.preview()["max_seconds"], 24 * 3600)
        self.assertEqual(phase4m2_mix.preview(retry=True)["max_chats"], 538)
        for size in (16,24,32,48,64):
            for fill in (20,40,60,75,85):
                for task in ("ledger","trace"):
                    for effort in ("off","low","high","xhigh"):
                        self.assertIn((size,fill,task,effort,"base"), rows)
        anchors = {}
        for spec in rows:
            plan = phase4m2_mix.plan_for(spec, False)
            cmd = plan["command"]
            kv = "f16" if spec[-1] == "fp16" else "q8_0"
            self.assertEqual(cmd[cmd.index("-ngl")+1], "35" if spec[-1]=="35-layers" else "37")
            for flag in ("-ctk","-ctv","--spec-draft-type-k","--spec-draft-type-v"):
                if flag in cmd:
                    self.assertEqual(cmd[cmd.index(flag)+1], kv)
            self.assertEqual("--spec-draft-n-max" in cmd, spec[-1] not in ("no-mtp","resident"))
            target = plan["target_prompt_tokens"]
            self.assertLessEqual(target + plan["context"]//100 + plan["body"]["max_tokens"] + 512, plan["context"])
            key = spec[2], target
            conditions.match_input(plan, {target: anchors[key]} if key in anchors else {})
            data = workload.prepare(plan, tokens)
            ref = anchors.setdefault(key, dict(data, records=data["rounds"][-1]["records"]))
            self.assertEqual(ref["prompt_sha256"], data["prompt_sha256"])
            self.assertEqual(ref["expected"], data["expected"])
            self.assertTrue(phase4_score.score(json.dumps(data["expected"]),data["expected"])["correct"])

    def test_shared_target_is_sized_for_smallest_later_window(self):
        first = phase4m2_mix.plan_for((48,20,"trace","low","base"), False)
        target = first["target_prompt_tokens"]
        counts = iter([target + 200, target + 155])
        data = workload.prepare(first, lambda body: next(counts))
        self.assertEqual(len(data["rounds"]), 2)
        later = phase4m2_mix.plan_for((16,60,"trace","off","base"), False)
        conditions.match_input(later, {target: dict(data, records=data["rounds"][-1]["records"])})
        self.assertEqual(workload.prepare(later, lambda body: target + 163)["prompt_sha256"],
                         data["prompt_sha256"])
        with self.assertRaises(RuntimeError):
            workload.prepare(later, lambda body: target + 164)

    def test_reconstruct_scores_from_text(self):
        for task in ("ledger","trace","export"):
            plan = phase4m2_mix.plan_for((32,60,task,"low","base"), True)
            text, expected, positions = workload.fixture(plan, 310)
            self.assertGreater(positions[-1], 285)
            if task == "ledger":
                who, initial = re.search(r"For warehouse (\d+) only, start with (\d+)", text).groups()
                records = re.findall(r"warehouse="+who+r" event=(\w+) delta=([+-]\d+)", text)
                stock = int(initial)
                history = [stock]
                duplicates = rejected = 0
                for i,(ident,delta) in enumerate(records):
                    if ident in dict(records[:i]):
                        duplicates += 1
                    elif stock + int(delta) >= 0:
                        stock += int(delta)
                        history.append(stock)
                    else:
                        rejected += 1
                self.assertEqual(expected, dict(first_delta=int(records[0][1]),last_delta=int(records[-1][1]),
                                                final_stock=stock, minimum_stock=min(history),
                                                rejected=rejected, duplicates=duplicates))
            elif task == "trace":
                who = re.search(r"for tenant (\d+) only",text)[1]
                keys = [int(x) for x in re.findall(r"tenant="+who+r" request=\w+ key=(\d+)",text)]
                cache = {}
                hits = 0
                for key in keys:
                    hits += key in cache
                    cache.pop(key,None)
                    cache[key] = True
                    if len(cache)>4:
                        del cache[next(iter(cache))]
                self.assertEqual(expected, dict(first_key=keys[0],last_key=keys[-1],hits=hits,misses=22-hits,
                                                evictions=22-hits-len(cache),oldest=next(iter(cache)),newest=keys[-1]))
            else:
                found = re.findall(r"(INC-\d+) \| audit=yes \| (\w+) .*?Team (\w+) restored service "
                                   r"after (\d+) minutes. Action: (\w+)", text)
                self.assertEqual(len(found), 96)
                self.assertEqual(expected, {k:[a,b,int(c),d] for k,a,b,c,d in found})
                bad = json.loads(json.dumps(expected))
                bad[found[0][0]][2] = True
                self.assertEqual(phase4_score.score(json.dumps(bad),expected)["fields_correct"], 95)
                self.assertFalse(phase4_score.score(json.dumps(bad),expected)["schema_valid"])

    def wait(self, cool_at=0, hot=60, fault=None):
        clock, watcher, record = Mock(), Mock(), Mock()
        now = 0
        def tick(_):
            nonlocal now
            now += 1
            packet = reading(now, hot if now < cool_at else 59.9)
            if fault == "memory":
                packet["hardware"]["memory"]["MemAvailable_bytes"] -= 2*desktop.GIB
            if fault == "sensor":
                packet["hardware"]["dedicated"]["temperature_c"]["mem"] = None
            if fault == "warning":
                packet["warnings"].append("Free VRAM warning")
            return packet
        watcher.next.side_effect = tick
        clock.monotonic.side_effect = lambda: now
        result = dict(release="verified", idle_limits_c=conditions.IDLE_BELOW_C, baseline=runner.readings(reading(0)["hardware"]))
        with patch.object(runner,"time",clock):
            runner.thermal_wait(record,result,watcher)
        self.assertEqual(watcher.next.call_count,now)
        return [c.kwargs["elapsed_s"] for c in record.event.call_args_list if c.args[0]=="thermal_check"]

    def test_exact_cooling_schedule(self):
        self.assertEqual(self.wait(),[10])
        self.assertEqual(self.wait(11),[10,30])
        for hot in (60, 70):
            self.assertEqual(self.wait(121, hot),[10,30,50,70,90,110,120])
        self.assertEqual(self.wait(120,71)[-1],120)
        with self.assertRaisesRegex(RuntimeError, "Excessive heat"):
            self.wait(121,70.1)
        for fault in ("warning","sensor","memory"):
            with self.assertRaises(RuntimeError):
                self.wait(fault=fault)

    def test_rebound_reports_only_extra_wait(self):
        watcher = Mock()
        packet = reading(91)
        packet["hardware"]["dedicated"]["temperature_c"]["mem"] = 58
        watcher.next.return_value = packet
        result = dict(idle_limits_c=conditions.IDLE_BELOW_C, baseline=runner.readings(packet["hardware"]))
        with patch.object(runner, "time") as clock:
            clock.monotonic.return_value = 71
            runner.thermal_wait(Mock(), result, watcher, started=0)
        self.assertIn("20 s before load (91 s total rest)  |  hottest 58°C", self.output.getvalue())
        self.assertEqual(result["thermal_checks"][0]["hottest_sensor"], "gpu_mem_c")
        self.assertEqual(result["thermal_checks"][0]["wait_s"],20)

    def test_rest_shows_hottest_of_all_sensors(self):
        self.wait(11, 64.5)  # CPU is hotter than both GPUs
        self.assertIn("hottest 64.5°C  |  next check at 30 s", self.output.getvalue())
        self.assertIn("hottest 59.9°C", self.output.getvalue())

    def test_resident_summary_and_budget_reason(self):
        cold = dict(case="cold", correct=False, schema_valid=False, generation_tokens=681,
                    fields_correct=0, fields_total=6, first_visible_s=3.9, cached_tokens=0)
        warm = dict(cold, case="warm_1", cached_tokens=6545, first_visible_s=0.08, generation_tokens=697)
        console.result(dict(status="scored", experiment="workload", response=warm, responses=[cold,warm]),
                       self.root)
        console.result(dict(status="scored", response=dict(done_reason="length",answer="")), self.root)
        text = self.output.getvalue()
        self.assertIn("cold  |  wrong JSON",text)
        self.assertIn("681 generated  |  0 cached  |  first text 3.90 s",text)
        self.assertIn("697 generated  |  6,545 cached  |  first text 0.08 s",text)
        self.assertNotIn("Score   ",text)
        self.assertIn("output budget exhausted (no visible answer)",text)

    def test_vetted_budget_stop(self):
        response = dict(done_reason="length",generation_tokens=2048,answer="",reasoning_seen=True,
                        occupancy_verified=True)
        runner.check_answer(response,2048,"high",score_budget=True)
        with self.assertRaises(RuntimeError):
            runner.check_answer(response,2048,"high")
        for change in (dict(occupancy_verified=False), dict(generation_tokens=2047),
                       dict(reasoning_seen=False), dict(unverified_reasoning=True)):
            with self.assertRaises(RuntimeError):
                runner.check_answer({**response,**change},2048,"high",score_budget=True)

    def test_short_workers_reuse_and_one_deferred_retry(self):
        batch,plans,calls=self.simulate()
        self.assertEqual(len(calls),14)
        self.assertEqual(len(plans),12)
        self.assertEqual(calls[-1],1)
        self.assertEqual(batch["retry_queue"],[1])
        self.assertEqual(batch["screening"]["effort"]["off"]["exact"],1)
        self.assertEqual([x["cached_tokens"] for x in batch["runs"][9]["chats"]],[0,8,8])
        self.assertEqual(batch["runs"][0]["prompt_sha256"],batch["runs"][-1]["prompt_sha256"])
        self.assertNotIn("PRIVATE",json.dumps(batch))
        self.assertEqual(phase4m2_mix.short_history(evidence.runs())[0],[])
        (evidence.runs()[0]/"workload.json").write_text("{}")
        with self.assertRaises(RuntimeError):
            phase4m2_mix.short_history(evidence.runs())

    def test_bad_cache_no_retry(self):
        batch,plans,calls=self.simulate("cache")
        self.assertEqual(calls,[1])
        self.assertEqual(batch["status"],"stopped")

    def test_review_binds_both_source_trees_and_exact_batch(self):
        batch, _, _ = self.simulate()
        history = evidence.runs()
        path = self.root / "smoke" / (batch["id"]+".json")
        code = evidence.read(history[-1]/"manifest.json")["source_sha256"]
        changed = dict(code, **{"phase4m2_mix.py": "changed"})
        review = self.root / "review.json"
        pins = dict(batch_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    short_source_sha256=evidence.source_digest(code),
                    full_source_sha256=evidence.source_digest(changed))
        with patch.object(phase4m2_mix, "REVIEW", review), patch.object(evidence, "current_sources", return_value=changed):
            for key in pins:
                review.write_text(json.dumps({**pins, key:"different"}))
                with self.assertRaises(RuntimeError):
                    phase4m2_mix.short_history(history)
            review.write_text(json.dumps(pins))
            self.assertEqual(phase4m2_mix.short_history(history)[1],batch["id"])
            path.write_bytes(path.read_bytes()+b" ")
            with self.assertRaises(RuntimeError):
                phase4m2_mix.short_history(history)

    def test_kv_mismatch_stops_before_chat(self):
        batch,plans,calls=self.simulate("kv")
        self.assertEqual(len(plans),6)
        self.assertEqual(len(calls),5)
        self.assertEqual(batch["status"],"stopped")

    def test_deadline_no_dispatch(self):
        clock=Mock()
        clock.monotonic.side_effect=[200,200,1380,1380]
        with patch.object(phase4m2_mix,"prerequisites",return_value=("prior",{},"mtp",{},None)), \
                patch.object(phase4m2_mix,"time",clock), patch.object(monitor,"boot_id",return_value="boot"), \
                patch.object(runner,"attempt") as dispatch:
            self.assertEqual(main(["mega2","--run","--short"]),1)
            dispatch.assert_not_called()

    def test_full_schedule_primary_coverage_and_time_limited_retry(self):
        clock = Mock()
        now = 500
        clock.monotonic.side_effect = lambda: now
        calls = []

        def fake_attempt(plan, inspect, prior):
            nonlocal now
            calls.append(plan["case_number"])
            self.assertFalse(inspect()["inventory_blockers"])
            now += 60
            if len(calls) == 269:
                now = 500 + 24 * 3600 - 90
            return dict(run_id=str(len(calls)), status="scored", release="verified",
                        cooldown=dict(started=now-10))

        def measurements(path, plan, result):
            return dict(records=111, prompt_sha256="test", prompt_tokens=plan["target_prompt_tokens"],
                        correct=plan["case_number"] > 2, exhausted=False,
                        chats=[dict(elapsed_s=3)] * plan["max_chat_requests"])

        with patch.object(phase4m2_mix, "prerequisites", return_value=("prev", {}, "mtp", {}, "short")), \
                patch.object(phase4m2_mix, "time", clock), patch.object(monitor, "boot_id", return_value="boot"), \
                patch.object(conditions, "environment", return_value={}), patch.object(llama, "verify_files"), \
                patch.object(runner, "attempt", side_effect=fake_attempt), \
                patch.object(evidence, "worker_hash", return_value="digest"), \
                patch.object(metrics, "measure", side_effect=measurements), \
                patch("llmbench.__main__.preflight", return_value={"llama.cpp": {}, "inventory_blockers": []}):
            self.assertEqual(main(["mega2", "--run", "--retry-wrong"]), 0)
        batch = json.loads(next(self.root.glob("smoke/mega2-full-*.json")).read_text())
        self.assertEqual(calls, list(range(1,269)) + [1])
        self.assertEqual(batch["retries_skipped_for_time"], 1)
        self.assertEqual(batch["completed_cases"], 268)
        self.assertEqual(batch["chat_count"], 273)
        self.assertEqual(sum(r["n"] for r in batch["screening"]["effort"].values()), 260)
