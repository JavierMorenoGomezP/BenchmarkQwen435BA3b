"""Console-only formatting, including replays of incomplete results."""

from contextlib import redirect_stdout
import io
import os
import unittest
from unittest.mock import patch

from llmbench import console


class Terminal(io.StringIO):
    def isatty(self):
        return True


class Console(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"TERM": "xterm-256color"}))
        os.environ.pop("NO_COLOR", None)
        self.terminal = self.enterContext(redirect_stdout(Terminal()))

    def test_score_colors_and_boundaries(self):
        for hits, code in ((10, 32), (9, 33), (8, 91), (7, 91), (0, 31)):
            self.assertEqual(console.score_text(hits, 10), f"\033[{code}m{hits}/10\033[0m")
        # A schema violation can leave every expected field present.
        self.assertIn("\033[91m", console.score_text(7, 7, passed=False))
        self.assertEqual(console.score_text(0, 0), "0/0")

    def test_each_answer_and_speed_including_budget_stop(self):
        answer = dict(correct=True, fields_correct=7, fields_total=7, generation_tokens=155,
                      prompt_tok_s=1212.3456, generation_tok_s=19.01, schema_valid=True)
        for changes, text, code in (({}, "correct", 32), (dict(correct=False), "wrong values", 31),
                                    (dict(schema_valid=False, correct=False), "wrong JSON format, keys or types", 31),
                                    (dict(done_reason="length", correct=False),
                                     "output budget exhausted (no visible answer)", 31)):
            console.result(dict(status="scored", experiment="workload", response=answer | changes), ".")
            self.assertIn(f"Answer  \033[{code}m{text}\033[0m", self.terminal.getvalue())
        output = self.terminal.getvalue()
        self.assertIn("Score   \033[32m7/7\033[0m fields", output)
        self.assertEqual(output.count("Speed   prompt 1,212.35 tok/s  |  generation 19.01 tok/s"), 4)

    def test_plain_streams_and_opt_out(self):
        redirected = io.StringIO()
        self.assertEqual(console.score_text(9, 10, file=redirected), "9/10")
        with redirect_stdout(redirected):
            console.result(dict(status="scored", response={"correct": False}), ".")
        self.assertNotIn("\033", redirected.getvalue())
        for env in ({"TERM": "dumb"}, {"NO_COLOR": "1"}):
            with patch.dict(os.environ, env):
                self.assertEqual(console.score_text(0, 10), "0/10")

    def test_medians_skip_missing_timings_independently(self):
        console.speeds([{}])
        self.assertFalse(self.terminal.getvalue())
        console.speeds([dict(prompt_tok_s=200, generation_tok_s=None),
                        dict(prompt_tok_s=400, generation_tok_s=21)], summary=True)
        self.assertIn("Median  prompt 300.00 tok/s  |  generation 21.00 tok/s", self.terminal.getvalue())
