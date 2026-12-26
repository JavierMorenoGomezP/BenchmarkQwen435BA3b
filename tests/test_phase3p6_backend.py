"""Offline Vulkan selection, device isolation and controlled 32K comparisons."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from llmbench import (desktop, evidence, llama, monitor, pairs, phase3p5_confirm, phase3p6_backend, profile,
                      workload)
from llmbench.__main__ import main


class Phase3P6Backend(unittest.TestCase):
    def test_scoped_live_flag_and_offline_preview(self):
        with patch.object(pairs, "run") as run, patch("socket.socket") as sock, patch("subprocess.run") as proc, \
                redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
            self.assertEqual(main(["backend"]), 0)
            preview = json.loads(output.getvalue())
            self.assertTrue(preview["offline"])
            self.assertEqual(preview["devices"], ["ROCm0", "Vulkan0", "Vulkan0", "ROCm0", "ROCm0", "Vulkan0"])
            for args in (["--run-twelve"], ["--run-three"], ["--run-once"], ["--run-five"],
                         ["--run-six", "--candidate", "37"], ["--run-six", "--context", "131072"],
                         ["--run-six", "--engine", "ollama"], ["--run-six", "--weights", "ud-iq4-xs"]):
                with self.assertRaises(SystemExit):
                    main(["backend", *args])
            for method in (run, proc, sock):
                method.assert_not_called()

    def test_runtime_discovery_rejects_wrong_and_extra_adapters(self):
        ok = "Available devices:\n  Vulkan0: AMD Radeon RX 7900 XTX (RADV NAVI31) (24560 MiB)"
        with patch("subprocess.run", return_value=SimpleNamespace(stdout=ok)) as run:
            llama.discover("Vulkan0")
            env = run.call_args.kwargs["env"]
            self.assertEqual(env["DRI_PRIME"], "pci-0000_03_00_0!")
            self.assertIn(env["VK_DRIVER_FILES"], profile.VULKAN_FILES)
            self.assertIn(env["GGML_BACKEND_PATH"], profile.VULKAN_FILES)
            self.assertNotIn("DRI_PRIME", llama.environment("ROCm0"))
            for listing in (ok.replace("Vulkan0", "ROCm0"), ok.replace("RX 7900 XTX", "Graphics"),
                            ok + "\n Vulkan1: AMD Radeon Graphics", "Vulkan0: llvmpipe"):
                run.return_value.stdout = listing
                with self.assertRaises(ValueError):
                    llama.discover("Vulkan0")
        self.assertTrue(monitor.FAULT.search("vkQueueSubmit failed VK_ERROR_DEVICE_LOST"))

    def test_both_runtimes_pinned_before_model_scan(self):
        plan = phase3p6_backend.plans()[0]
        errors = []
        def mock_hash(path, info):
            self.assertNotIn(str(path), plan["gguf_sha256"])
            if path.name == "libggml-vulkan.so":
                return "changed"
            return llama.runtime_hashes(plan)[path.name]
        with patch.object(llama, "fingerprint", side_effect=mock_hash), patch.object(llama, "discover") as scan, \
                patch.object(Path, "resolve", return_value=Path("/usr/lib/x86_64-linux-gnu/libvulkan.so.1.4.341")):
            info = llama.inventory(errors, plan)
            self.assertTrue(errors)
            self.assertEqual(info["gguf_sha256"], {})
            scan.assert_not_called()

    def test_32k_source_block_requires_all_three_verified_pairs(self):
        Path(".local").mkdir(exist_ok=True)
        refs = {32768: "prior"}
        with tempfile.TemporaryDirectory(dir=".local") as tmp, patch.object(evidence, "ROOT", Path(tmp)):
            with self.assertRaises(RuntimeError):
                phase3p6_backend.controls(refs)
            for i, p in enumerate(phase3p5_confirm.plans()[:6], 1):
                d = Path(tmp) / f"smoke-{i}"
                d.mkdir()
                p.update(offline=False, prior_control="control", prior_placement="prior-placement",
                         comparison_id="confirm-test", comparison_index=i, prior_workload="prior", source_workload="prior")
                if i % 2 == 0:
                    p["tolerance_tokens"] = 0
                w = workload.request_data(p, p["fixed_records"])
                a = dict(prompt_tokens=24576, evaluated_prompt_tokens=24576, cached_tokens=0, done_reason="stop",
                         reasoning_seen=False, elapsed_s=9 if p["gpu_layers"] == 37 else 10,
                         answer=json.dumps(w["expected"]))
                r = dict(requested_context=32768, status="passed", release="verified", run_id=d.name,
                         comparison_id="confirm-test", input=dict(prompt_sha256=w["prompt_sha256"]),
                         response=a, model=dict(context=32768, gpu_layers=p["gpu_layers"]),
                         min=dict(free_vram_bytes=5 * desktop.GIB))
                evidence.save(d / "manifest.json", dict(plan=p))
                evidence.save(d / "result.json", r)
            other = Path(tmp) / "smoke-7"
            other.mkdir()
            evidence.save(other / "result.json", dict(requested_context=131072, status="failed", release="verified"))
            self.assertEqual(len(phase3p6_backend.controls(refs)), 6)
            a["answer"] = "[]"
            evidence.save(d / "result.json", r)
            with self.assertRaises(RuntimeError):
                phase3p6_backend.controls(refs)

    def test_only_device_changes_between_matched_workers(self):
        plans = phase3p6_backend.plans()
        for a,b in zip(plans[::2], plans[1::2]):
            self.assertEqual(workload.request_data(a, a["fixed_records"]),
                             workload.request_data(b, b["fixed_records"]))
            self.assertEqual([x if x != a["device"] else b["device"] for x in a["command"]], b["command"])
            self.assertEqual(a["gpu_layers"], 37)
            self.assertEqual(a["context"], 32768)
        rows = [dict(context=p["context"], seed=p["seed"], prompt_sha256=p["expected_prompt_sha256"],
                     device=p["device"], observed_device=p["device"], observed_gpu_layers=37,
                     status="passed", release="verified", free_vram_bytes=5 * desktop.GIB, load_s=3,
                     launch_to_answer_s=14, elapsed_s=10 if p["device"] == "ROCm0" else 9,
                     first_visible_s=5, generation_tok_s=40, prompt_tok_s=1550,
                     prompt_tokens=24576, records_correct=12, cached_tokens=0) for p in plans]
        self.assertEqual(phase3p6_backend.evaluate(rows)["vulkan_wins"], 3)
        rows[1]["elapsed_s"] = rows[2]["elapsed_s"] = 11
        self.assertEqual(phase3p6_backend.evaluate(rows)["decision"], "Keep ROCm for 32K")
        rows[-1]["prompt_tokens"] += 1
        with self.assertRaises(RuntimeError):
            phase3p6_backend.evaluate(rows)
