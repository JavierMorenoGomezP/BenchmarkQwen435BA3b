"""Phase 5 Part 1Bis · Check revised questions and mandatory cases."""

from dataclasses import asdict
import unittest

from llmbench import phase5_queue, phase5_tasks, workload


class Phase5P1BisRecheck(unittest.TestCase):
    def test_revised_questions_and_block_gate(self):
        order = list(phase5_queue.trials(phase5_queue.BIS))
        self.assertEqual(len({t.seed for t in order}), 60)
        self.assertFalse({t.seed for t in order} & {t.seed for t in phase5_queue.trials(1)})
        ops = []
        rows = []
        for i, t in enumerate(order, 1):
            plan = phase5_queue.plan_for(t, {}, i)
            self.assertEqual((t.effort, plan["body"]["max_tokens"]), ("xhigh",8192))
            data = workload.prepare(plan,lambda _: t.input_k*1024)
            key = data["expected"]
            text = data["body"]["messages"][0]["content"]
            self.assertIn(phase5_tasks.SCHEMAS[t.task], text)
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
        self.assertIsNone(phase5_queue.summarize(phase5_queue.BIS,rows[:-12])["winner"])
        for i in [0,2]:
            rows[i]["correct"] = rows[i]["chats"][0]["correct"] = False
        self.assertEqual(phase5_queue.summarize(phase5_queue.BIS,rows)["winner"],"xhigh")
        rows[-1]["correct"] = rows[-1]["chats"][0]["correct"] = False
        self.assertIsNone(phase5_queue.summarize(phase5_queue.BIS,rows)["winner"])
