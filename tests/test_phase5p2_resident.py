"""Phase 5 Part 2 · Check resident turns and draft counters."""

import unittest

from llmbench import metrics, phase5_queue, phase5_tasks, phase5p2_resident, workload


class Phase5P2Resident(unittest.TestCase):
    def test_resident_turns_and_reserve(self):
        for effort in phase5_queue.BUDGET:
            trials=list(phase5_queue.trials(2,effort))
            self.assertEqual(len(trials),12)
            self.assertEqual({(c.task,c.input_k) for c in trials},
                             {(task,size) for task in phase5_tasks.TASKS for size in (8,24,48)})
            for i,c in enumerate(trials,1):
                plan=phase5_queue.plan_for(c,{},i)
                self.assertEqual(plan["minimum_resident_s"],600 if i==1 else 0)
                count=lambda body: c.input_k*1024+len(body["messages"])-1
                first=workload.prepare(plan,count)
                turns=phase5p2_resident.prepare(plan,first,count)
                self.assertEqual(tuple(t["case"] for t in turns),phase5p2_resident.TURNS)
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
                    phase5p2_resident.prepare(plan,first,lambda _:65536)

    def test_resident_draft_counters(self):
        answers=[dict(generation_tokens=20,draft_n=10,draft_n_accepted=4),
                 dict(generation_tokens=21,draft_n=12,draft_n_accepted=7)]
        log="draft acceptance = 0.4 (4 accepted / 10 generated)\ndraft acceptance = 0.58 (7 accepted / 12 generated)"
        self.assertEqual(metrics.session_counters(answers,log,2)["draft_n_accepted"],11)
        with self.assertRaises(RuntimeError):
            metrics.session_counters(answers[::-1],log,2)
