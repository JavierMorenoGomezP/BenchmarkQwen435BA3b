"""Review gate, CLI isolation and constrained natural-language scoring."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from llmbench import evidence, pairs, phase3p2_fill, phase3p7_mtp, profile, workload
from llmbench.__main__ import main


class Phase3P9Prose(unittest.TestCase):
    def test_only_explicit_six_and_offline_preview(self):
        with patch.object(pairs, "run") as run, patch("socket.socket") as sock, patch("subprocess.run") as proc, \
                redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
            self.assertEqual(main(["mtp-prose"]), 0)
            preview = json.loads(output.getvalue())
            self.assertTrue(preview["offline"])
            self.assertEqual(preview["draft_max_in_order"], [2, 0, 0, 2, 2, 0])
            self.assertEqual(preview["max_chats"], 6)
            for args in (["--run-twelve"], ["--run-three"], ["--run-once"], ["--run-five"],
                         ["--run-six", "--candidate", "37"], ["--run-six", "--context", "131072"],
                         ["--run-six", "--engine", "ollama"], ["--run-six", "--weights", "ud-iq4-xs"]):
                with self.assertRaises(SystemExit):
                    main(["mtp-prose", *args])
            for method in (run, proc, sock):
                method.assert_not_called()

    def test_old_action_rule_remains_literal(self):
        for action, forms in workload.ACTION_FORMS.items():
            target = dict(id="INC-123456", service="search", team="jade", minutes=62, action=action)
            for form in (action, *forms):
                line = f"INC-123456 Team jade restored search after 62 minutes by {form}."
                with self.subTest(form=form):
                    result = workload.score(line, [target], "prose-v2")
                    self.assertTrue(result["correct"])
                    self.assertEqual(result["literal_records"], int(form == action))
                    self.assertEqual(workload.score(line, [target], "prose")["correct"], form == action)

    def test_reject_extra_missing_negated_or_incorrect_fields(self):
        target = dict(id="INC-123456", service="search", team="jade", minutes=62, action="rollback")
        line = "INC-123456 Team jade restored search after 62 minutes by rolling back."
        for bad in (line.replace("jade", "amber"), line.replace("search", "catalog"),
                    line.replace("62", "162"), line.replace("123456", "123457"),
                    line.replace("rolling back", "rolling back and restarting"),
                    line.replace("rolling back", "restarting"), line.replace("rolling back", "not rolling back"),
                    line.replace("rolling back", "rolling backwards"), line + "\nextra", ""):
            with self.subTest(bad=bad):
                self.assertFalse(workload.score(bad, [target], "prose-v2")["correct"])

    def test_same_targets_new_instructions(self):
        for old, new in zip(phase3p7_mtp.plans("prose"), phase3p7_mtp.plans("prose-v2"), strict=True):
            self.assertEqual(old["command"], new["command"])
            self.assertEqual(workload.fixture(old, 743)[1:], workload.fixture(new, 743)[1:])
            self.assertNotEqual(old["expected_prompt_sha256"], new["expected_prompt_sha256"])
            self.assertEqual(new["fixture"], "incident-prose-v2")

    def test_review_gate_preserves_failure_and_blocks_changed_or_newer_evidence(self):
        Path(".local").mkdir(exist_ok=True)
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=".local")))
        self.enterContext(patch.object(evidence, "ROOT", root))
        directory = root / "smoke"
        directory.mkdir()
        with patch("llmbench.__main__.preflight") as inspect, redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                main(["mtp-prose", "--run-six"])
            inspect.assert_not_called()
        paths = [directory / f"smoke-{i}" for i in range(9)]
        summary = directory / (profile.P3P8_REVIEW_BATCH + ".json")
        evidence.save(summary, dict(status="stopped", id=profile.P3P8_REVIEW_BATCH,
                                    runs=[dict(run_id=p.name) for p in paths]))
        digest = hashlib.sha256(summary.read_bytes())
        for path in paths:
            path.mkdir()
            result = dict(status="failed", output_style="prose", release="verified", requested_context=32768,
                          reason="RuntimeError: Incident handoff did not match the requested records")
            for name in ("manifest.json", "inventory.json", "result.json", "workload.json", "events.jsonl", "server.log"):
                data = json.dumps(result).encode() if name == "result.json" else b"fixture"
                (path / name).write_bytes(data)
                digest.update(hashlib.sha256(data).digest())
        self.enterContext(patch.object(profile, "P3P8_REVIEW_SHA256", digest.hexdigest()))
        self.assertEqual(evidence.reviewed_prose_stop(), paths[-1])
        with self.assertRaisesRegex(RuntimeError, "Latest attempt"):
            evidence.passing_smoke(phase3p2_fill.preview(32768), scaling=True)
        log = paths[-1] / "server.log"
        log.write_text("changed")
        with self.assertRaises(RuntimeError):
            evidence.reviewed_prose_stop()
        log.write_text("fixture")
        (directory / "smoke-new").mkdir()
        with self.assertRaises(RuntimeError):
            evidence.reviewed_prose_stop()
