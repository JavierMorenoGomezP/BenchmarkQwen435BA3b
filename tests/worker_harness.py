"""Shared offline worker simulation for Phase 4 matrices and Phase 5 queues."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from llmbench import conditions, desktop, evidence, llama, monitor, phase4m2_mix, profile, runner
from llmbench.__main__ import main
from test_llama import LOG, stream
from test_phase4m1_matrix import reading, tokens
from test_phase1_load import inventory


class WorkerHarness(unittest.TestCase):
    def setUp(self):
        Path(".local").mkdir(exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=".local")))
        self.enterContext(patch.object(evidence, "ROOT", self.root))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))

    def simulate(self, fault=None, parts=None, action="mega3"):
        plans = []
        calls = []
        active = {}
        def preflight(engine, weights, *, context, verified):
            self.assertEqual(verified is None, not plans)
            report = inventory()
            report["ollama"]["digest"] = profile.DIGEST
            report["llama.cpp"] = dict(weights="installed", requested_context=context)
            return report
        def worker(record, plan):
            plans.append(plan)
            server = Mock()
            server.start_time = runner.time.monotonic()
            server.process.returncode = 0
            active.update(server=server,tick=0)
            kv = plan["kv_type"]
            log = LOG.replace("9999 MiB","13428 MiB").replace("9999.95","13428.04")
            log = log.replace("35/42",f"{plan['gpu_layers']}/42")
            log += f"n_slots = 1, n_ctx_slot = {plan['context']}\n"
            log += f"chat template, thinking = {int(plan['effort'] != 'off')}\n"
            log += "using device ROCm0 (AMD Radeon RX 7900 XTX) (0000:03:00.0)\n"
            log += "flash_attn = enabled\nCPU KV buffer size = 8.50 MiB\nROCm0 KV buffer size = 76.50 MiB\n"
            log += f"K ({kv}): 170 MiB, V ({kv}): 170 MiB\n" * 2
            log += "qwen4exp.nextn_predict_layers u32 = 1\n"
            log += ("adding speculative implementation 'draft-mtp'\n" if plan["draft_max"]
                    else "no implementations specified for speculative decoding\n")
            if fault=="kv" and kv=="f16":
                log = log.replace("f16","q8_0")
            server.log = record.path/"server.log"
            server.log.write_text(log)
            server.plan = plan
            server.placement.side_effect = lambda: place(server)
            server.count_tokens.side_effect = (lambda body: plan["target_prompt_tokens"] +
                                               len(body["messages"])-1) if plan.get("phase5") else tokens
            if plan.get("phase5") == 3:
                server.count_tokens.side_effect = [8192, 49152, 24576, 49152, 49152]
            def connect(timeout):
                calls.append(plan["case_number"])
                data = json.loads((record.path/"workload.json").read_text())
                turn = server.connection.call_count - 1
                if "turns" in data:
                    data = data["turns"][turn]
                answer = data["expected"]
                if fault == "mandatory" and plan["case_number"] == 2:
                    answer = {}
                if plan["case_number"] == 1 and not plan.get("phase5"):
                    answer["duplicates"] = 999
                delta = {"content": json.dumps(answer)}
                if plan["effort"]!="off":
                    delta["reasoning_content"]="PRIVATE"
                cache = 8 if plan.get("resident") and turn else 0
                if fault=="cache":
                    cache=7
                drafting = dict(draft_n=50,draft_n_accepted=30) if plan["draft_max"] else None
                if fault == "draft" and turn == 2:
                    drafting = None
                payload = stream(prompt=data["prompt_tokens"]-cache,generated=100,cache=cache,
                                 drafting=drafting,delta=delta)
                raw = payload.read().replace(f'"prompt_tokens": {data["prompt_tokens"]-cache}'.encode(),
                                             f'"prompt_tokens": {data["prompt_tokens"]}'.encode())
                response = io.BytesIO(raw)
                response.status = 200
                connection = Mock()
                connection.getresponse.return_value = response
                return connection
            server.connection.side_effect=connect
            return server
        def tick(record):
            time.sleep(0.001)
            active["tick"] += 1
            server = active.get("server")
            row=reading(runner.time.monotonic()+active["tick"])
            if server and not server.stop.called:
                row["hardware"]["dedicated"]["vram_free_bytes"]=5*desktop.GIB
            row["hardware"]["dedicated"]["power_cap_w"]=272
            record.event("sample",**row)
            return row
        place = llama.Server.placement
        active["tick"]=0
        watcher=Mock()
        watcher.next.side_effect=tick
        with patch.object(phase4m2_mix,"prerequisites",return_value=("prior",{},"mtp",{},"test")), \
                patch.object(conditions, "environment",return_value={}), patch.object(monitor,"boot_id",return_value="boot"), \
                patch.object(runner,"Watchdog",return_value=watcher),patch.object(llama,"verify_files"), \
                patch.object(llama,"Server",side_effect=worker),patch.object(desktop,"command",return_value="test"), \
                patch.object(desktop,"storage_reads",return_value=0),patch.object(monitor,"Journal"), \
                patch.object(desktop,"worker_readings",return_value=dict(storage_read_bytes=0)), \
                patch("llmbench.__main__.preflight",side_effect=preflight),patch.object(monitor,"IGPU_MIN_AGE_S",-20):
            command = ([action, "--run", *parts] if parts else ["mega2","--run","--short","--retry-wrong"])
            expected = 130 if fault == "pause" else int(bool(fault))
            self.assertEqual(main(command),expected,self.output.getvalue()[-600:])
        pattern = "mega3-p1-*.json" if parts else "mega2-short-*.json"
        if action == "phase5":
            pattern = f"phase5-p{parts[0][6:].lower()}-*.json"
        batch=json.loads(next(self.root.glob("smoke/"+pattern)).read_text())
        return batch,plans,calls
