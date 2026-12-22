"""Offline schedules, synthetic evidence, effort budgets and escalation boundaries."""
import io
import json
import re
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from unittest.mock import patch

from llmbench import chat, desktop, mega3, quality, workload
from llmbench.__main__ import main
from test_llama import stream


class Limits(unittest.TestCase):
    def test_strict_offline_cli(self):
        with patch("subprocess.Popen") as proc, patch("socket.socket") as sock, \
                patch.object(mega3, "prior_parts") as history, redirect_stderr(io.StringIO()), \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["mega3","--part4","--part","5","--part6"]),0)
            design = json.loads(output.getvalue())
            self.assertEqual((design["max_chats"],design["estimated_hours"],design["retries"]), (207,12,0))
            for flags in ([], ["--part3","--part2"], ["--part1","--part","1"], ["--short","--part1"],
                          ["--retry-wrong","--part2"], ["--part1","--part4"], ["--part","7"],
                          ["--part1","--context","16384"], ["--part1","--run-once"]):
                with self.assertRaises(SystemExit):
                    main(["mega3","--run",*flags])
            with self.assertRaises(SystemExit):
                main(["mega2","--part1"])
            for method in (proc,sock,history):
                method.assert_not_called()

    def test_order_and_headroom(self):
        mega3.require_parts([1,2,3], {})
        mega3.require_parts([4,5,6], {1:{},2:{}})
        mega3.require_parts([3,6], {})
        for parts in ([2],[4],[5]):
            with self.assertRaises(RuntimeError):
                mega3.require_parts(parts,{})
        for part, previous in ((4,2),(5,4)):
            rows = [dict(case=asdict(c), free_vram_bytes=5*desktop.GIB, correct=True)
                    for c in mega3.cases(previous)]
            known = {previous:{"runs":rows}}
            mega3.capacity_check(part, known)
            rows[-1]["free_vram_bytes"] = 4.5*desktop.GIB
            for r in rows:
                if r["case"]["kv"]=="q4_0":
                    r["free_vram_bytes"]=4.5*desktop.GIB
            with self.assertRaisesRegex(RuntimeError, "4.5 GiB"):
                mega3.capacity_check(part, known)
            for r in rows:
                r.update(free_vram_bytes=5*desktop.GIB, correct=r["case"]["task"]!="trace")
            with self.assertRaises(RuntimeError):
                mega3.capacity_check(part, known)

    def test_schedules_and_control_flags(self):
        cases = [list(mega3.cases(p)) for p in range(1,7)]
        self.assertEqual(list(map(len,cases)), [90,108,120,60,45,102])
        self.assertEqual(len(set(sum(cases,[]))),525)
        self.assertEqual({(c.effort,c.output_k) for c in cases[2]},
                         {(e,n) for e in ("low","high","xhigh") for n in (4,8,16)} | {("xhigh",32)})
        self.assertEqual({c.old_case for c in cases[2]}, {0,136,139,188})
        self.assertEqual({(c.layers,c.kv,c.mtp) for c in cases[1]},set(mega3.CONFIGS))
        for group in cases:
            for c in group:
                if c.old_case or (c.width and c.width<96):
                    continue
                plan = mega3.plan_for(c,{},None)
                self.assertEqual(plan["max_chat_requests"],1)
                self.assertFalse(plan["retry"])
                self.assertEqual(plan["cooldown_checks_s"],[10,30,50,70,90,110,120])
                self.assertLessEqual(c.target+plan["tolerance_tokens"]+plan["body"]["max_tokens"]+512,
                                     plan["context"])
                self.assertLessEqual(plan["timeout_seconds"],900)
                cmd = plan["command"]
                for key,val in (("-c",c.window_k*1024),("-ngl",c.layers),("-ctk",c.kv),("-ctv",c.kv),
                                ("--spec-type","draft-mtp" if c.mtp else "none")):
                    self.assertEqual(cmd[cmd.index(key)+1],str(val))
                if c.mtp:
                    for key in ("--spec-draft-type-k","--spec-draft-type-v"):
                        self.assertEqual(cmd[cmd.index(key)+1],c.kv)

    def test_answers_independent_of_padding_and_dependency_chain(self):
        for task in mega3.TASKS:
            plan=mega3.plan_for(mega3.Case(1,64,32768,task,31001),{},None)
            text,expected,positions=workload.fixture(plan,240)
            longer,key,_=workload.fixture(plan,7600)
            self.assertEqual(key,expected)
            self.assertNotEqual(text,longer)
            self.assertTrue(quality.score(json.dumps(key),expected)["correct"])
            self.assertGreater(positions[-1],210)
            if task=="imports":
                files=dict(re.findall(r"# m(\d+)\.py\n(.+?)(?=\n\n)",text,re.S))
                entry=re.search(r"Follow imports from m(\d+)",text)[1]
                worker,n=re.search(r"from m(\d+) import dispatch\nresult = dispatch\((\d+)\)",files[entry]).groups()
                cfg,helper=re.findall(r"from m(\d+) import",files[worker])
                policy=re.search(r"from m(\d+) import",files[helper])[1]
                retries=int(files[cfg].split(" = ")[1])
                rate,fee=map(int,re.findall(r"= (\d+)",files[policy]))
                self.assertEqual(expected,dict(worker=int(worker),policy=int(policy),retries=retries,
                                               rate=rate,fee=fee,result=(rate*int(n)+fee)*(retries+1),
                                               after=(rate*int(n)+fee+1)*(retries+1)))
            if task=="audit":
                actual=re.findall(r"(INC-\d+) \| audit=(?!000)\d+ \| (\w+) .*?Team (\w+) restored service "
                                  r"after (\d+) minutes. Action: (\w+)",text)
                self.assertEqual(len(actual),12)
                self.assertEqual({k:[a,b,int(c),d] for k,a,b,c,d in actual},expected)

    def test_export_slices_partition_identical_input(self):
        anchors, logs, jobs = {}, set(), {}
        for case in mega3.cases(6):
            if case.seed!=36001:
                break
            plan=mega3.plan_for(case,anchors,None)
            data=workload.prepare(plan,lambda body: case.target)
            logs.add(data["body"]["messages"][0]["content"].rsplit("\n",1)[0])
            anchors.setdefault(case.anchor,dict(data,records=data["rounds"][-1]["records"]))
            job=jobs.setdefault((case.width,case.effort),{})
            self.assertTrue(job.keys().isdisjoint(data["expected"]))
            self.assertEqual(len(data["expected"]),case.width)
            job.update(data["expected"])
        self.assertEqual(len(logs),1)
        self.assertEqual(len(jobs),6)
        for job in jobs.values():
            self.assertEqual(len(job),96)
            self.assertEqual(job,jobs[96,"off"])

    def test_wrong_and_exhausted_are_not_retried_or_double_counted(self):
        rows=[]
        for c in list(mega3.cases(6))[1:5]:
            rows.append(dict(case=asdict(c),correct=c.first!=25,exhausted=c.first==25,
                             chats=[dict(elapsed_s=15,fields_correct=0 if c.first==25 else 24)],
                             free_vram_bytes=4*desktop.GIB))
        stats=mega3.summarize(rows)
        self.assertEqual(stats["total"]["exact"],3)
        self.assertEqual(stats["exports"]["36001/off/24"],dict(exact=False,records=72,request_s=60))

    def test_long_stream_is_bounded_and_reasoning_is_private(self):
        case=next(c for c in mega3.cases(3) if c.output_k==32)
        plan=mega3.plan_for(case,{},None)
        plan.update(expected={"x":1},prompt_tokens=25)
        def receive(chunks):
            payload=stream(delta={"content":" "*40000, "reasoning_content":"PRIVATE"},generated=20000,cache=0)
            first,rest=payload.read().split(b"\n\n",1)
            response=io.BytesIO((first+b"\n\n")*chunks+rest)
            response.status=200
            stats={"first_visible_s":None,"answer":"","reasoning_seen":False,"done_reason":None}
            chat.receive_llama(response,plan,stats,time.monotonic())
            return stats
        self.assertNotIn("PRIVATE",json.dumps(receive(2)))
        with self.assertRaisesRegex(ValueError,"visible output"):
            receive(4)

    def test_missing_or_changed_history_cannot_dispatch(self):
        with self.assertRaises(RuntimeError):
            mega3.reviewed_mega2([])
        with patch.object(mega3.evidence,"reviewed_batch",side_effect=RuntimeError("changed")), \
                self.assertRaisesRegex(RuntimeError,"changed"):
            mega3.reviewed_mega2([None]*360)
