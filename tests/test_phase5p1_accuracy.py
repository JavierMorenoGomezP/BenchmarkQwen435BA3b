"""Phase 5 Part 1 · Confirm cold prompt matching and qualification."""

from dataclasses import asdict
import json
import re
import unittest

from llmbench import phase5_queue, phase5_tasks, workload


class Phase5P1Accuracy(unittest.TestCase):
    def test_cold_schedule_and_matched_prompts(self):
        anchors = {}
        order = list(phase5_queue.trials(1))
        self.assertEqual(len(set(order)),135)
        for i,c in enumerate(order,1):
            plan=phase5_queue.plan_for(c,anchors,i)
            self.assertEqual((plan["gpu_layers"],plan["kv_type"],plan["draft_max"]),(37,"q8_0",2))
            self.assertEqual(plan["cooldown_checks_s"],[10,30,50,70,90,110,120])
            self.assertFalse(plan["retry"])
            self.assertLess(plan["body"]["max_tokens"]+plan["target_prompt_tokens"]+1024,65536)
            data=workload.prepare(plan,lambda _: c.input_k*1024)
            self.assertTrue(phase5_tasks.score(json.dumps(data["expected"]),data["expected"])["correct"])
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

    def test_qualification_requires_all_mandatory_and_each_block(self):
        rows=[dict(trial=asdict(t),prompt_sha256=str(t.seed),correct=True,free_vram_bytes=5*1024**3,
                   chats=[dict(correct=True,done_reason="stop",elapsed_s=20 if t.effort=="low" else 30)])
              for t in phase5_queue.trials(1)]
        def miss(task,effort,number):
            for r in [r for r in rows if r["trial"]["task"]==task and r["trial"]["effort"]==effort][:number]:
                r["correct"]=r["chats"][0]["correct"]=False
        miss("audit","low",1)
        miss("patch","low",2)
        result=phase5_queue.summarize(1,rows)
        self.assertEqual(result["winner"],"low")
        self.assertFalse(result["exports"]["qualified"])
        self.assertEqual(result["paired_exact"],58)
        miss("patch","low",3)
        self.assertEqual(phase5_queue.summarize(1,rows)["winner"],"xhigh")
        miss("api","xhigh",1)
        self.assertIsNone(phase5_queue.summarize(1,rows)["winner"])
