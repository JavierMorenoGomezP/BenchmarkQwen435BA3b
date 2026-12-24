"""Phase 5 Part 3 · Check matched cycles and time bounds."""

import unittest

from llmbench import phase5_queue, phase5p3_sustain, workload


class Phase5P3Sustain(unittest.TestCase):
    def test_sustained_turns_are_matched_and_bounded(self):
        trial = next(phase5_queue.trials(3,"xhigh"))
        plan = phase5_queue.plan_for(trial,{},1)
        first = workload.prepare(plan,lambda _:8192)
        counts = iter([49152,24576,49152,49152])
        turns = phase5p3_sustain.prepare(plan,first,lambda _:next(counts))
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
            phase5p3_sustain.prepare(plan,first,lambda _:next(counts))
