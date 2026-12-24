"""Offline Mega 2 experiments, sensor schedule and private-worker simulation."""

import hashlib
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import re
import signal
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from llmbench import (console, desktop, evidence, llama, mega, mega3, monitor, phase5, profile,
                      quality, realistic, smoke, workload)
from llmbench.__main__ import main
from test_llama import LOG, stream
from test_mega import reading, tokens
from test_smoke import inventory


class Realistic(unittest.TestCase):
    def setUp(self):
        Path(".local").mkdir(exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=".local")))
        self.enterContext(patch.object(evidence, "ROOT", self.root))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))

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
        rows = realistic.schedule()
        self.assertEqual(len(set(rows)), 268)
        self.assertTrue(set(realistic.SHORT) <= set(rows))
        self.assertEqual(realistic.preview()["max_seconds"], 24 * 3600)
        self.assertEqual(realistic.preview(retry=True)["max_chats"], 538)
        for size in (16,24,32,48,64):
            for fill in (20,40,60,75,85):
                for task in ("ledger","trace"):
                    for effort in ("off","low","high","xhigh"):
                        self.assertIn((size,fill,task,effort,"base"), rows)
        anchors = {}
        for spec in rows:
            plan = realistic.plan_for(spec, False)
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
            mega.match_input(plan, {target: anchors[key]} if key in anchors else {})
            data = workload.prepare(plan, tokens)
            ref = anchors.setdefault(key, dict(data, records=data["rounds"][-1]["records"]))
            self.assertEqual(ref["prompt_sha256"], data["prompt_sha256"])
            self.assertEqual(ref["expected"], data["expected"])
            self.assertTrue(quality.score(json.dumps(data["expected"]),data["expected"])["correct"])

    def test_shared_target_is_sized_for_smallest_later_window(self):
        first = realistic.plan_for((48,20,"trace","low","base"), False)
        target = first["target_prompt_tokens"]
        counts = iter([target + 200, target + 155])
        data = workload.prepare(first, lambda body: next(counts))
        self.assertEqual(len(data["rounds"]), 2)
        later = realistic.plan_for((16,60,"trace","off","base"), False)
        mega.match_input(later, {target: dict(data, records=data["rounds"][-1]["records"])})
        self.assertEqual(workload.prepare(later, lambda body: target + 163)["prompt_sha256"],
                         data["prompt_sha256"])
        with self.assertRaises(RuntimeError):
            workload.prepare(later, lambda body: target + 164)

    def test_reconstruct_scores_from_text(self):
        for task in ("ledger","trace","export"):
            plan = realistic.plan_for((32,60,task,"low","base"), True)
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
                self.assertEqual(quality.score(json.dumps(bad),expected)["fields_correct"], 95)
                self.assertFalse(quality.score(json.dumps(bad),expected)["schema_valid"])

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
        result = dict(release="verified", idle_limits_c=mega.IDLE_BELOW_C, baseline=smoke.readings(reading(0)["hardware"]))
        with patch.object(smoke,"time",clock):
            smoke.thermal_wait(record,result,watcher)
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
        result = dict(idle_limits_c=mega.IDLE_BELOW_C, baseline=smoke.readings(packet["hardware"]))
        with patch.object(smoke, "time") as clock:
            clock.monotonic.return_value = 71
            smoke.thermal_wait(Mock(), result, watcher, started=0)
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
        smoke.check_answer(response,2048,"high",score_budget=True)
        with self.assertRaises(RuntimeError):
            smoke.check_answer(response,2048,"high")
        for change in (dict(occupancy_verified=False), dict(generation_tokens=2047),
                       dict(reasoning_seen=False), dict(unverified_reasoning=True)):
            with self.assertRaises(RuntimeError):
                smoke.check_answer({**response,**change},2048,"high",score_budget=True)

    def simulate(self, fault=None, parts=None, action="mega3"):
        plans = []
        calls = []
        active = {}
        def preflight(engine, weights, *, context, verified):
            self.assertEqual(verified is None, not plans)
            report = inventory()
            report["ollama"]["digest"] = profile.DIGEST
            report["llama.cpp"] = dict(weights="installed", requested_context=context)
            return report
        def worker(record, plan):
            plans.append(plan)
            server = Mock()
            server.start_time = smoke.time.monotonic()
            server.process.returncode = 0
            active.update(server=server,tick=0)
            kv = plan["kv_type"]
            log = LOG.replace("9999 MiB","13428 MiB").replace("9999.95","13428.04")
            log = log.replace("35/42",f"{plan['gpu_layers']}/42")
            log += f"n_slots = 1, n_ctx_slot = {plan['context']}\n"
            log += f"chat template, thinking = {int(plan['effort'] != 'off')}\n"
            log += "using device ROCm0 (AMD Radeon RX 7900 XTX) (0000:03:00.0)\n"
            log += "flash_attn = enabled\nCPU KV buffer size = 8.50 MiB\nROCm0 KV buffer size = 76.50 MiB\n"
            log += f"K ({kv}): 170 MiB, V ({kv}): 170 MiB\n" * 2
            log += "qwen4exp.nextn_predict_layers u32 = 1\n"
            log += ("adding speculative implementation 'draft-mtp'\n" if plan["draft_max"]
                    else "no implementations specified for speculative decoding\n")
            if fault=="kv" and kv=="f16":
                log = log.replace("f16","q8_0")
            server.log = record.path/"server.log"
            server.log.write_text(log)
            server.plan = plan
            server.placement.side_effect = lambda: place(server)
            server.count_tokens.side_effect = (lambda body: plan["target_prompt_tokens"] +
                                               len(body["messages"])-1) if plan.get("phase5") else tokens
            if plan.get("phase5") == 3:
                server.count_tokens.side_effect = [8192, 49152, 24576, 49152, 49152]
            def connect(timeout):
                calls.append(plan["case_number"])
                data = json.loads((record.path/"workload.json").read_text())
                turn = server.connection.call_count - 1
                if "turns" in data:
                    data = data["turns"][turn]
                answer = data["expected"]
                if fault == "mandatory" and plan["case_number"] == 2:
                    answer = {}
                if plan["case_number"] == 1 and not plan.get("phase5"):
                    answer["duplicates"] = 999
                delta = {"content": json.dumps(answer)}
                if plan["effort"]!="off":
                    delta["reasoning_content"]="PRIVATE"
                cache = 8 if plan.get("resident") and turn else 0
                if fault=="cache":
                    cache=7
                drafting = dict(draft_n=50,draft_n_accepted=30) if plan["draft_max"] else None
                if fault == "draft" and turn == 2:
                    drafting = None
                payload = stream(prompt=data["prompt_tokens"]-cache,generated=100,cache=cache,
                                 drafting=drafting,delta=delta)
                raw = payload.read().replace(f'"prompt_tokens": {data["prompt_tokens"]-cache}'.encode(),
                                             f'"prompt_tokens": {data["prompt_tokens"]}'.encode())
                response = io.BytesIO(raw)
                response.status = 200
                connection = Mock()
                connection.getresponse.return_value = response
                return connection
            server.connection.side_effect=connect
            return server
        def tick(record):
            time.sleep(0.001)
            active["tick"] += 1
            server = active.get("server")
            row=reading(smoke.time.monotonic()+active["tick"])
            if server and not server.stop.called:
                row["hardware"]["dedicated"]["vram_free_bytes"]=5*desktop.GIB
            row["hardware"]["dedicated"]["power_cap_w"]=272
            record.event("sample",**row)
            return row
        place = llama.Server.placement
        active["tick"]=0
        watcher=Mock()
        watcher.next.side_effect=tick
        with patch.object(realistic,"prerequisites",return_value=("prior",{},"mtp",{},"test")), \
                patch.object(mega,"environment",return_value={}), patch.object(monitor,"boot_id",return_value="boot"), \
                patch.object(smoke,"Watchdog",return_value=watcher),patch.object(llama,"verify_files"), \
                patch.object(llama,"Server",side_effect=worker),patch.object(desktop,"command",return_value="test"), \
                patch.object(desktop,"storage_reads",return_value=0),patch.object(monitor,"Journal"), \
                patch.object(desktop,"worker_readings",return_value=dict(storage_read_bytes=0)), \
                patch("llmbench.__main__.preflight",side_effect=preflight),patch.object(monitor,"IGPU_MIN_AGE_S",-20):
            command = ([action, "--run", *parts] if parts else ["mega2","--run","--short","--retry-wrong"])
            expected = 130 if fault == "pause" else int(bool(fault))
            self.assertEqual(main(command),expected,self.output.getvalue()[-600:])
        pattern = "mega3-p1-*.json" if parts else "mega2-short-*.json"
        if action == "phase5":
            pattern = f"phase5-p{parts[0][6:].lower()}-*.json"
        batch=json.loads(next(self.root.glob("smoke/"+pattern)).read_text())
        return batch,plans,calls

    def mock_resident(self):
        controls = ("prior", {}, "mtp", {}, "short")
        previous = dict(id="comparison", part=1, summary=dict(winner="low"))
        self.enterContext(patch.object(phase5, "prerequisites", return_value=(controls,"source",previous)))
        self.enterContext(patch.object(phase5, "trials", side_effect=lambda *args: iter(
            [phase5.Trial(2, 1, "api", 550003, 8, "low")])))
        original = phase5.plan_for
        self.enterContext(patch.object(phase5,"plan_for",side_effect=lambda *args:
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
        known = {part:dict(id=f"source-{part}") for part in mega3.TITLES}
        cold = list(phase5.trials(1))[:2]
        warm = list(phase5.trials(2,"xhigh"))[:2]
        original, send, summarize = phase5.plan_for, smoke.request, phase5.summarize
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
        with patch.object(mega3, "prior_parts", return_value=(controls,None,known,{})), \
                patch.object(phase5,"plan_for",side_effect=shorten),patch.object(phase5,"summarize",side_effect=scores), \
                patch.object(phase5, "trials", side_effect=lambda part,*args: iter(cold if part==1 else warm)):
            self.simulate(parts=["--part1"],action="phase5")
            with patch.object(smoke,"request",side_effect=pause):
                paused,_,calls=self.simulate("pause",parts=["--part2"], action="phase5")
            self.assertEqual(calls, [1]*9+[2]*2)
            self.assertEqual(paused["status"],"paused")
            self.assertEqual(paused["partial"][0]["turns"],2)
            self.assertEqual(phase5.prerequisites([2])[-1],paused)
            with self.assertRaisesRegex(RuntimeError,"paused"):
                phase5.run(None,[2])
            complete,_,calls=self.simulate(parts=["--part2","--resume"],action="phase5")
            self.assertEqual(calls,[2]*9)
            self.assertEqual(complete["summary"]["exact"],18)
            self.assertEqual(complete["partial"],paused["partial"])
            self.assertEqual(complete["runs"][0],paused["runs"][0])
            self.assertEqual(phase5.prerequisites([3])[-1],complete)
            with self.assertRaisesRegex(RuntimeError,"manual pause"):
                phase5.run(None,[2],resume=True)
            (self.root/"smoke"/paused["partial"][0]["run_id"]/"server.log").write_text("different")
            with self.assertRaisesRegex(RuntimeError,"Changed Phase 5 worker"):
                phase5.prerequisites([3])

    def test_phase5_bad_block_stops_queue(self):
        controls = ("prior", {}, "mtp", {}, "short")
        previous = dict(id="original",part=1,summary=dict(winner=None))
        with patch.object(phase5,"prerequisites",return_value=(controls,"source",previous)):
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
        wait = smoke.resident_wait
        def advance(until,*args):
            nonlocal offset
            offset += max(0,until-clock.monotonic())
            wait(until,*args)
        with patch.object(phase5,"prerequisites",return_value=(controls,"source",previous)), \
                patch.object(smoke,"time",clock), patch.object(smoke,"resident_wait",side_effect=advance):
            batch,plans,calls = self.simulate(parts=["--part3"],action="phase5")
        self.assertEqual(len(plans),1)
        self.assertEqual(calls,[1]*18)
        self.assertEqual(batch["summary"]["exact"],18)
        self.assertGreaterEqual(batch["summary"]["resident_s"],2700)
        self.assertTrue(all(c["idle_s"] >= 240 for c in batch["summary"]["cycles"]))
        self.assertEqual(batch["runs"][0]["release"], "verified")

    def test_phase5_compares_matched_cold_prompts_and_revalidates_part1(self):
        controls = ("prior", {}, "mtp", {}, "short")
        known = {part:dict(id=f"source-{part}") for part in mega3.TITLES}
        sequence = list(phase5.trials(1))
        with patch.object(mega3, "prior_parts", return_value=(controls,None,known,{})), \
                patch.object(phase5, "trials", side_effect=lambda *args: iter(sequence[:2]+sequence[24:25])):
            batch,plans,calls = self.simulate(parts=["--part1"],action="phase5")
            self.assertEqual(calls, [1,2,3])
            self.assertEqual(plans[1]["expected_prompt_sha256"],batch["runs"][0]["prompt_sha256"])
            self.assertEqual(batch["summary"]["exact"],3)
            self.assertEqual(phase5.prerequisites([2])[-1],batch)
            (evidence.runs()[1]/"server.log").write_text("different")
            with self.assertRaisesRegex(RuntimeError,"Changed Phase 5 worker"):
                phase5.prerequisites([2])

    def mock_parts(self):
        controls = (("prior", {}, "mtp", {}, "short"), {"id": "previous"})
        self.enterContext(patch.object(mega3, "reviewed_mega2", return_value=controls))
        def cases(part):
            yield mega3.Case(part, 64, 32768, "imports", 11)
            yield mega3.Case(part, 96, 32768, "imports", 11, 33, "q4_0")
        self.enterContext(patch.object(mega3, "cases", side_effect=cases))

    def test_multiple_parts_replay_and_refuse_changed_evidence(self):
        self.mock_parts()
        batch, plans, calls = self.simulate(parts=["--part1", "--part", "2"])
        self.assertEqual(calls, [1, 2, 1, 2])
        self.assertEqual(batch["screening"]["total"]["exact"], 1)
        self.assertEqual(batch["runs"][0]["prompt_sha256"],batch["runs"][1]["prompt_sha256"])
        self.assertEqual(plans[2]["rest_started"],realistic.read(evidence.runs()[1]/"result.json")["cooldown"]["started"])
        known = mega3.prior_parts()[2]
        self.assertEqual(list(known), [1, 2])
        with self.assertRaises(RuntimeError):
            mega3.require_parts([2], known)
        (evidence.runs()[1]/"server.log").write_text("different")
        with self.assertRaisesRegex(RuntimeError, "Changed Mega 3"):
            mega3.prior_parts()

    def test_mega3_fault_stops_queue_and_blocks_repeat(self):
        self.mock_parts()
        batch, plans, calls = self.simulate("cache", parts=["--part1", "--part2"])
        self.assertEqual((batch["status"], calls), ("stopped", [1]))
        self.assertFalse(list(self.root.glob("smoke/mega3-p2-*")))
        with self.assertRaisesRegex(RuntimeError, "Interrupted"):
            mega3.prior_parts()

    def test_qualification_and_conditional_scaling_replay(self):
        controls = (("prior", {}, "mtp", {}, "short"), {"id": "previous"})
        def cases(part):
            window = {1:64, 2:128, mega3.BIS:128, 4:192, 5:256}[part]
            # The simulated first answer is always wrong. Give each task a clean control.
            for seed,task in enumerate(("imports", *mega3.TASKS), 34001):
                yield mega3.Case(part,window,32768,task,seed,33,"q4_0")
        with patch.object(mega3, "reviewed_mega2",return_value=controls), \
                patch.object(mega3,"cases",side_effect=cases):
            self.simulate(parts=["--part1","--part2"])
            _,plans,calls=self.simulate(parts=["--part3Bis","--part4","--part5"])
            self.assertEqual(calls,[1,2,3,4]*3)
            self.assertEqual(plans[4]["rest_started"],
                             realistic.read(evidence.runs()[11]/"result.json")["cooldown"]["started"])
            known=mega3.prior_parts()[2]
            self.assertEqual(list(known),[1,2,mega3.BIS,4,5])
            self.assertEqual(known[mega3.BIS]["max_seconds"],5400)
            self.assertEqual(known[4]["screening"]["total"]["exact"],3)
            self.assertIn("Median  prompt", self.output.getvalue())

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
        self.assertEqual(realistic.short_history(evidence.runs())[0],[])
        (evidence.runs()[0]/"workload.json").write_text("{}")
        with self.assertRaises(RuntimeError):
            realistic.short_history(evidence.runs())

    def test_bad_cache_no_retry(self):
        batch,plans,calls=self.simulate("cache")
        self.assertEqual(calls,[1])
        self.assertEqual(batch["status"],"stopped")

    def test_review_binds_both_source_trees_and_exact_batch(self):
        batch, _, _ = self.simulate()
        history = evidence.runs()
        path = self.root / "smoke" / (batch["id"]+".json")
        code = realistic.read(history[-1]/"manifest.json")["source_sha256"]
        changed = dict(code, **{"realistic.py": "changed"})
        review = self.root / "review.json"
        pins = dict(batch_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    short_source_sha256=realistic.source_digest(code),
                    full_source_sha256=realistic.source_digest(changed))
        with patch.object(realistic, "REVIEW", review), patch.object(realistic, "current_sources", return_value=changed):
            for key in pins:
                review.write_text(json.dumps({**pins, key:"different"}))
                with self.assertRaises(RuntimeError):
                    realistic.short_history(history)
            review.write_text(json.dumps(pins))
            self.assertEqual(realistic.short_history(history)[1],batch["id"])
            path.write_bytes(path.read_bytes()+b" ")
            with self.assertRaises(RuntimeError):
                realistic.short_history(history)

    def test_kv_mismatch_stops_before_chat(self):
        batch,plans,calls=self.simulate("kv")
        self.assertEqual(len(plans),6)
        self.assertEqual(len(calls),5)
        self.assertEqual(batch["status"],"stopped")

    def test_deadline_no_dispatch(self):
        clock=Mock()
        clock.monotonic.side_effect=[200,200,1380,1380]
        with patch.object(realistic,"prerequisites",return_value=("prior",{},"mtp",{},None)), \
                patch.object(realistic,"time",clock), patch.object(monitor,"boot_id",return_value="boot"), \
                patch.object(smoke,"attempt") as dispatch:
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

        with patch.object(realistic, "prerequisites", return_value=("prev", {}, "mtp", {}, "short")), \
                patch.object(realistic, "time", clock), patch.object(monitor, "boot_id", return_value="boot"), \
                patch.object(mega, "environment", return_value={}), patch.object(llama, "verify_files"), \
                patch.object(smoke, "attempt", side_effect=fake_attempt), \
                patch.object(realistic, "worker_hash", return_value="digest"), \
                patch.object(realistic, "measure", side_effect=measurements), \
                patch("llmbench.__main__.preflight", return_value={"llama.cpp": {}, "inventory_blockers": []}):
            self.assertEqual(main(["mega2", "--run", "--retry-wrong"]), 0)
        batch = json.loads(next(self.root.glob("smoke/mega2-full-*.json")).read_text())
        self.assertEqual(calls, list(range(1,269)) + [1])
        self.assertEqual(batch["retries_skipped_for_time"], 1)
        self.assertEqual(batch["completed_cases"], 268)
        self.assertEqual(batch["chat_count"], 273)
        self.assertEqual(sum(r["n"] for r in batch["screening"]["effort"].values()), 260)
