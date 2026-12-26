"""Offline Phase 4 pilot, answer keys and reasoning separation."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from llmbench import chat, evidence, pairs, phase4_pilot, phase4_score, profile, runner
from llmbench.__main__ import main
from test_llama import stream


class Phase4Pilot(unittest.TestCase):
    def test_scoped_live_authorization_and_offline_preview(self):
        with patch.object(pairs, "run") as run, patch("socket.socket") as sock, patch("subprocess.run") as proc, \
                redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
            self.assertEqual(main(["thinking"]), 0)
            preview = json.loads(output.getvalue())
            self.assertTrue(preview["offline"])
            self.assertEqual(preview["max_chats"], 6)
            self.assertEqual(preview["max_output_tokens"], 2048)
            for args in (["--run-twelve"], ["--run-three"], ["--run-once"], ["--run-five"],
                         ["--run-six", "--candidate", "37"], ["--run-six", "--context", "131072"],
                         ["--run-six", "--engine", "ollama"], ["--run-six", "--weights", "ud-iq4-xs"]):
                with self.assertRaises(SystemExit):
                    main(["thinking", *args])
            for method in (run, proc, sock):
                method.assert_not_called()

    def test_missing_evidence_blocks_before_preflight(self):
        Path(".local").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=".local") as root, patch.object(evidence, "ROOT", Path(root)), \
                patch("llmbench.__main__.preflight") as preflight, redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                main(["thinking", "--run-six"])
            preflight.assert_not_called()

    def test_pairs_only_change_reasoning(self):
        plans = phase4_pilot.plans()
        self.assertEqual([p["effort"] for p in plans], ["off", "low", "low", "off", "off", "low"])
        for a,b in zip(plans[::2], plans[1::2]):
            self.assertEqual(a["expected_prompt_sha256"], b["expected_prompt_sha256"])
            self.assertEqual(a["body"]["messages"], b["body"]["messages"])
            self.assertEqual(a["expected"], b["expected"])
            for p in (a,b):
                self.assertEqual(p["body"]["max_tokens"], phase4_pilot.OUTPUT)
                self.assertEqual(p["gpu_layers"], 37)
                self.assertEqual(p["gguf_sha256"], profile.llama_preview()["gguf_sha256"])
                self.assertEqual(p["draft_max"], 2)
                self.assertEqual(p["body"]["chat_template_kwargs"]["enable_thinking"], p["effort"]=="low")
                self.assertIn("deepseek", p["command"])
                with self.assertRaises(RuntimeError):
                    phase4_pilot.prepare(p, lambda _: 4097)
                with self.assertRaises(RuntimeError):
                    phase4_pilot.prepare(dict(p, expected_prompt_sha256="changed"), lambda _: 123)

    def test_reviewed_answer_keys(self):
        # Independent arithmetic and cache simulation. No execution of prompt or response text.
        stock = 41
        seen = set()
        duplicates = rejected = 0
        lowest = stock
        for key, delta in zip("ABACBDEFGEH", [-19, -28, -19, 17, -28, -32, 14, -21, 9, 14, -11], strict=True):
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            if stock + delta < 0:
                rejected += 1
            else:
                stock += delta
                lowest = min(stock, lowest)
        self.assertEqual(phase4_pilot.CASES["inventory"][1], dict(final_stock=stock, minimum_stock=lowest,
                                                            rejected_count=rejected, duplicate_count=duplicates))
        cache = {}
        hits = evictions = 0
        for key in [4,2,7,4,8,2,8,7,7,4,2,4]:
            hits += key in cache
            cache.pop(key, None)
            cache[key] = True
            if len(cache)>3:
                del cache[next(iter(cache))]
                evictions += 1
        self.assertEqual(phase4_pilot.CASES["python"][1], dict(hits=hits, evictions=evictions,
                                                         oldest=next(iter(cache)), newest=next(reversed(cache))))
        def build(b):
            start_f = max(7+9, b+4)
            end_g = max(max(b,7)+5, b+4)+6
            return start_f, end_g, max(start_f+8, end_g)+3
        f,g,h = build(12)
        self.assertEqual(phase4_pilot.CASES["schedule"][1], dict(start_F=f, finish_G=g, finish_H=h,
                                                           delayed_finish_H=build(15)[-1]))

    def test_strict_field_types_and_schema(self):
        expected = phase4_pilot.CASES["inventory"][1]
        answer = json.dumps(expected)
        self.assertTrue(phase4_score.score(answer, expected)["correct"])
        for bad in (answer.replace(" 0", " false"), answer.replace(" 9", " 9.0"), "[]", "not JSON",
                    answer[:-1] + ', "final_stock":9}', answer[:-1] + ', "extra":1}'):
            self.assertFalse(phase4_score.score(bad, expected)["correct"])

    def test_discard_reasoning_and_reject_leaks(self):
        off, low = phase4_pilot.plans()[:2]
        for plan, delta, valid in (
                (low, dict(reasoning_content="PRIVATE", content="{}"), True),
                (low, dict(content="<think>PRIVATE</think>{}"), False),
                (low, dict(content="{}"), False),
                (off, dict(reasoning_content="PRIVATE", content="{}"), False)):
            response = stream(delta=delta, cache=0)
            stats = dict(answer="", done_reason=None, first_visible_s=None, reasoning_seen=False)
            chat.receive_llama(response, dict(plan, prompt_tokens=25), stats, time.monotonic())
            self.assertNotIn("PRIVATE", json.dumps(stats))
            if valid:
                runner.check_answer(stats, 2048, plan["effort"])
                with self.assertRaises(RuntimeError):
                    runner.check_answer(dict(stats, done_reason="length"), 2048, plan["effort"])
            else:
                with self.assertRaises(RuntimeError):
                    runner.check_answer(stats, 2048, plan["effort"])
