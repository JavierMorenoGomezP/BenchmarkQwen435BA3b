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
        revised = dict(part=phase5.BIS, summary=dict(winner="xhigh"))
        warm = dict(part=2, summary=dict(profile="xhigh"))
        self.assertIsNone(phase5.require_next(phase5.BIS, original))
        self.assertEqual(phase5.require_next(2, revised), "xhigh")
        self.assertEqual(phase5.require_next(3, warm), "xhigh")
        for part, previous in ((3, revised), (2, original), (phase5.BIS, revised), (2, warm), (3, None)):
            with self.assertRaises(RuntimeError):
                phase5.require_next(part, previous)

    def test_revised_questions_and_block_gate(self):
        order = list(phase5.trials(phase5.BIS))
        self.assertEqual(len({t.seed for t in order}), 60)
        self.assertFalse({t.seed for t in order} & {t.seed for t in phase5.trials(1)})
        ops = []
        rows = []
        for i, t in enumerate(order, 1):
            plan = phase5.plan_for(t, {}, i)
            self.assertEqual((t.effort, plan["body"]["max_tokens"]), ("xhigh",8192))
            data = workload.prepare(plan,lambda _: t.input_k*1024)
            key = data["expected"]
            text = data["body"]["messages"][0]["content"]
            self.assertIn(applications.SCHEMAS[t.task], text)
            if t.task == "patch":
                self.assertNotEqual(key["before"], key["after"])
                self.assertIn("defines FEE",text)
            if t.task == "regression":
                ops.append(key["operator"])
                self.assertIn("CURRENT", text)
                self.assertIn("SPECIFICATION", text)
                self.assertNotEqual(key["observed"], key["required"])
            rows.append(dict(trial=asdict(t), correct=True, free_vram_bytes=5*1024**3,
                             chats=[dict(correct=True,done_reason="stop")]))
        self.assertEqual(sorted(ops.count(op) for op in set(ops)),[3,4,4,4])
        self.assertIsNone(phase5.summarize(phase5.BIS,rows[:-12])["winner"])
        for i in [0,2]:
            rows[i]["correct"] = rows[i]["chats"][0]["correct"] = False
        self.assertEqual(phase5.summarize(phase5.BIS,rows)["winner"],"xhigh")
        rows[-1]["correct"] = rows[-1]["chats"][0]["correct"] = False
        self.assertIsNone(phase5.summarize(phase5.BIS,rows)["winner"])

    def test_sustained_turns_are_matched_and_bounded(self):
        trial = next(phase5.trials(3,"xhigh"))
        plan = phase5.plan_for(trial,{},1)
        first = workload.prepare(plan,lambda _:8192)
        counts = iter([49152,24576,49152,49152])
        turns = applications.sustained(plan,first,lambda _:next(counts))
        self.assertEqual(len(turns),18)
        self.assertEqual(plan["minimum_resident_s"],2700)
        for i in range(0,18,6):
            group = turns[i:i+6]
            self.assertEqual([x["prompt_tokens"]//1024 for x in group],[8,48,48,48,24,24])
            self.assertEqual([x["messages_sha256"] for x in group],[x["messages_sha256"] for x in turns[:6]])
            self.assertEqual(group[-1]["min_idle_s"],240)
            self.assertEqual(group[-1]["body"],group[-2]["body"])
            self.assertEqual(len({x["messages_sha256"] for x in group}),5)
        counts = iter([49152,24576,65536])
        with self.assertRaisesRegex(ValueError,"reserve"):
            applications.sustained(plan,first,lambda _:next(counts))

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
            self.assertEqual(len(trials),12)
            self.assertEqual({(c.task,c.input_k) for c in trials},
                             {(task,size) for task in applications.TASKS for size in (8,24,48)})
            for i,c in enumerate(trials,1):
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

    def test_poweroff_countdown_is_cancellable_and_unprivileged(self):
        with patch.object(phase5.time, "sleep") as delay, patch("subprocess.run") as run, \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertTrue(phase5.poweroff())
            delay.assert_called_once_with(120)
            self.assertEqual(run.call_args.args[0],["/usr/bin/systemctl","--no-ask-password","poweroff"])
            run.reset_mock()
            delay.side_effect = KeyboardInterrupt
            phase5.poweroff()
            run.assert_not_called()
            delay.side_effect = None
            run.side_effect = PermissionError("denied")
            self.assertFalse(phase5.poweroff())

    def test_sleep_requires_explicit_live_run_and_started_queue(self):
        def finish(*args):
            args[-1].started = True
            return status
        with patch.object(phase5,"poweroff",return_value=True) as off, redirect_stderr(io.StringIO()), \
                redirect_stdout(io.StringIO()), patch("subprocess.run") as proc:
            for args in (["phase5","--part2","--sleep"], ["phase5","--part2","--resume"],
                         ["preflight","--sleep"], ["mega3","--run","--part3","--sleep"],
                         ["phase5","--part2","--sleep","--run"], ["phase5","--part2","--resume","--run"]):
                with self.assertRaises(SystemExit):
                    main(args)
            off.assert_not_called()
            proc.assert_not_called()
            with patch.object(phase5, "prerequisites",return_value=(None,"source",None)), \
                    patch.object(phase5, "dispatch",side_effect=finish):
                for status in (0,1,130):
                    self.assertEqual(main(["phase5","--part1","--run","--sleep"]),status)
                    off.assert_called_once()
                    off.reset_mock()
                    self.assertEqual(main(["phase5","--part1","--run"]),status)
                    off.assert_not_called()
