"""Phase 5 · Check synthetic keys and reject incorrect tool arguments."""

import json
import re
import unittest

from llmbench import phase5_tasks


class Phase5Tasks(unittest.TestCase):
    def test_keys_derived_from_source(self):
        for task in phase5_tasks.TASKS:
            files,question,expected=phase5_tasks.example(task,514011)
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
            self.assertFalse(phase5_tasks.score(answer,target)["correct"])
        self.assertTrue(phase5_tasks.score(json.dumps(target),target)["correct"])
