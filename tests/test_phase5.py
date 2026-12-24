"""Fresh application gates, cached turns and interruption guards, fully offline."""

from contextlib import redirect_stdout, redirect_stderr
from dataclasses import asdict
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from llmbench import applications, evidence, mega3, mtp, phase5, realistic, workload
from llmbench.__main__ import main


class Confirmation(unittest.TestCase):
    def setUp(self):
        Path(".local").mkdir(exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=".local")))
        self.enterContext(patch.object(evidence, "ROOT", self.root))

    def test_strict_cli_and_offline_preview(self):
        with patch("subprocess.Popen") as proc, patch("socket.socket") as sock, \
                patch.object(phase5,"prerequisites") as prereq, redirect_stderr(io.StringIO()), \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["phase5","--part1","--part","2"]),0)
            design = json.loads(output.getvalue())
            self.assertEqual([p["chats"] for p in design["parts"]], [135,270])
            self.assertEqual(design["max_chats"],405)
            self.assertEqual(design["max_seconds"],43200)
            self.assertEqual(design["retries"],0)
            for args in ([],["--part3"],["--part3Bis"],["--part2","--part1"],
                         ["--part1","--part1"],["--part2","--short"],["--part1","--json"],
                         ["--part1","--retry-wrong"],["--part1","--engine","llama.cpp"]):
                with self.assertRaises(SystemExit):
                    main(["phase5","--run",*args])
            for endpoint in (proc,sock,prereq):
                endpoint.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_cold_schedule_and_matched_prompts(self):
        anchors = {}
        order = list(phase5.trials(1))
        self.assertEqual(len(set(order)),135)
        for i,c in enumerate(order,1):
            plan=phase5.plan_for(c,anchors,i)
            self.assertEqual((plan["gpu_layers"],plan["kv_type"],plan["draft_max"]),(37,"q8_0",2))
            self.assertEqual(plan["cooldown_checks_s"],[10,30,50,70,90,110,120])
            self.assertFalse(plan["retry"])
            self.assertLess(plan["body"]["max_tokens"]+plan["target_prompt_tokens"]+1024,65536)
            data=workload.prepare(plan,lambda _: c.input_k*1024)
            self.assertTrue(applications.score(json.dumps(data["expected"]),data["expected"])["correct"])
            if c.task=="audit":
                self.assertEqual(len(data["expected"]),96)
                self.assertNotEqual(data["positions"], sorted(data["positions"]))
                self.assertEqual(plan["body"]["max_tokens"],16384)
                text=data["body"]["messages"][0]["content"]
                actual=re.findall(r"(INC-\d+) \| audit=(?!000)\d+ \| (\w+) .*?Team (\w+) restored service "
                                  r"after (\d+) minutes. Action: (\w+)",text)
                self.assertEqual({k:[a,b,int(v),d] for k,a,b,v,d in actual},data["expected"])
            elif c.anchor in anchors:
                self.assertEqual(plan["expected_prompt_sha256"], data["prompt_sha256"])
                self.assertEqual(anchors[c.anchor]["body"]["messages"],data["body"]["messages"])
                self.assertNotEqual(c.effort,order[i-2].effort)
            anchors.setdefault(c.anchor,dict(data,records=data["rounds"][-1]["records"]))
        self.assertEqual(len(anchors),75)

    def test_keys_derived_from_source(self):
        for task in applications.TASKS:
            files,question,expected=applications.example(task,514011)
            if task=="patch":
                rate=int(files[0].split(" = ")[1])
                fee=int(files[-1].split(" = ")[1].splitlines()[0])
                n=int(re.search(r"price\((\d+)\)",question)[1])
                signed=1 if "+" in files[-1] else -1
                self.assertEqual(expected["before"],rate*n+signed*fee)
                self.assertEqual(expected["after"],rate*n+signed*n)
                self.assertEqual(expected["replacement"],f"FEE = {n}")
            if task=="regression":
                op=files[-1].split("return v ")[1].split()[0]
                self.assertEqual(expected["operator"],{"<":"<=","<=":"<",">":">=",">=":">"}[op])
                self.assertNotEqual(expected["observed"],expected["required"])
            if task=="state":
                self.assertEqual(expected["duplicates"],2)
                self.assertGreaterEqual(expected["balance"],0)
            if task=="api":
                self.assertIn(str(expected["body"]["service"]),files[1])
                self.assertIn(str(expected["body"]["tenant"]),files[0])

    def test_tool_arguments_strict_and_non_executable(self):
        target={"body":{"id":1,"preview":True}}
        for answer in ('{"body":{"id":true,"preview":true}}','{"body":{"id":1,"preview":1}}',
                       '{"body":{"id":1,"preview":true,"id":1}}','{"body":{"id":1,"preview":true,"x":1}}',
                       'invalid','[]','{"body":{"id":NaN,"preview":true}}'):
            self.assertFalse(applications.score(answer,target)["correct"])
        self.assertTrue(applications.score(json.dumps(target),target)["correct"])

    def test_resident_turns_and_reserve(self):
        for effort in phase5.BUDGET:
            trials=list(phase5.trials(2,effort))
            self.assertEqual(len(trials),30)
            self.assertEqual([c.seed for c in trials[:10]],[c.seed for c in trials[20:]])
            for i,c in enumerate(trials[:10],1):
                plan=phase5.plan_for(c,{},i)
                self.assertEqual(plan["minimum_resident_s"],600 if i==1 else 0)
                count=lambda body: c.input_k*1024+len(body["messages"])-1
                first=workload.prepare(plan,count)
                turns=applications.session(plan,first,count)
                self.assertEqual(tuple(t["case"] for t in turns),applications.TURNS)
                self.assertEqual([len(t["body"]["messages"]) for t in turns],[1,1,1,1,1,3,5,1,1])
                self.assertEqual(turns[0]["body"],turns[1]["body"])
                self.assertEqual(turns[0]["body"],turns[-1]["body"])
                self.assertNotEqual(turns[7]["expected"],turns[0]["expected"])
                for index in (2,3,4,5):
                    self.assertNotEqual(turns[index-1]["expected"],turns[index]["expected"])
                texts=[t["body"]["messages"][0]["content"] for t in turns]
                self.assertEqual(texts[1].rsplit("\n\n",1)[0],texts[2].rsplit("\n\n",1)[0])
                self.assertEqual(texts[2][:len(texts[2])//2],texts[3][:len(texts[2])//2])
                self.assertEqual(texts[3][-1000:],texts[4][-1000:])
                self.assertNotEqual(texts[3][:20000],texts[4][:20000])
                with self.assertRaisesRegex(ValueError,"reserve"):
                    applications.session(plan,first,lambda _:65536)

    def test_resident_draft_counters(self):
        answers=[dict(generation_tokens=20,draft_n=10,draft_n_accepted=4),
                 dict(generation_tokens=21,draft_n=12,draft_n_accepted=7)]
        log="draft acceptance = 0.4 (4 accepted / 10 generated)\ndraft acceptance = 0.58 (7 accepted / 12 generated)"
        self.assertEqual(mtp.session_counters(answers,log,2)["draft_n_accepted"],11)
        with self.assertRaises(RuntimeError):
            mtp.session_counters(answers[::-1],log,2)

    def test_qualification_requires_all_mandatory_and_each_block(self):
        rows=[dict(trial=asdict(t),prompt_sha256=str(t.seed),correct=True,free_vram_bytes=5*1024**3,
                   chats=[dict(correct=True,done_reason="stop",elapsed_s=20 if t.effort=="low" else 30)])
              for t in phase5.trials(1)]
        def miss(task,effort,number):
            for r in [r for r in rows if r["trial"]["task"]==task and r["trial"]["effort"]==effort][:number]:
                r["correct"]=r["chats"][0]["correct"]=False
        miss("audit","low",1)
        miss("patch","low",2)
        result=phase5.summarize(1,rows)
        self.assertEqual(result["winner"],"low")
        self.assertFalse(result["exports"]["qualified"])
        self.assertEqual(result["paired_exact"],58)
        miss("patch","low",3)
        self.assertEqual(phase5.summarize(1,rows)["winner"],"xhigh")
        miss("api","xhigh",1)
        self.assertIsNone(phase5.summarize(1,rows)["winner"])

    def test_missing_history_no_winner_and_stopped_summaries_block(self):
        with self.assertRaisesRegex(RuntimeError,"requires"):
            phase5.prerequisites([2])
        with patch.object(phase5,"prerequisites",return_value=(None,"source",{"summary":{"winner":None}})), \
                patch.object(phase5.monitor,"boot_id",return_value="test"), redirect_stdout(io.StringIO()), \
                self.assertRaisesRegex(RuntimeError,"Neither"):
            phase5.run(None,[2])
        self.assertFalse(list(self.root.glob("smoke/phase5-*.json")))
        evidence.save(self.root/"smoke/phase5-p1-test.json",dict(id="phase5-p1-test",part=1,status="stopped"))
        for parts in ([1],[2],[1,2]):
            with self.assertRaises(RuntimeError):
                phase5.prerequisites(parts)
