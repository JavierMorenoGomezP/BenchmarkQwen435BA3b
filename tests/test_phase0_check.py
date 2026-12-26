"""Phase 0 · Verify service and desktop inventory offline."""

from contextlib import chdir, redirect_stdout
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch

from llmbench import desktop, ollama
from llmbench.__main__ import main, preflight
from llmbench.profile import DIGEST, DIGEST_PREFIX, MODEL


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.tag = {"model": MODEL, "digest": DIGEST}
        self.show = {"model_info": {"general.architecture": "fixture",
                                    "fixture.context_length": 8192},
                     "template": "synthetic", "details": {"quantization_level": "Q4_K_M"},
                     "capabilities": ["completion", "thinking"],
                     "thinking": {"values": [False, "low", "max"]}}
        self.data = {"/api/version": {"version": "fixture"}, "/api/tags": {"models": [self.tag]},
                     "/api/show": self.show, "/api/ps": {"models": []}}
        self.requests = []
        self.status = 200

        def connect(host, port, timeout):
            self.assertEqual((host, port), ("127.0.0.1", 11434))
            self.assertGreater(timeout, 0)
            conn = Mock()
            conn.request.side_effect = lambda *args: self.requests.append(args)
            response = conn.getresponse.return_value
            response.status = self.status
            response.read.side_effect = lambda size: json.dumps(self.data[self.requests[-1][1]]).encode()
            return conn

        client = patch("http.client.HTTPConnection", side_effect=connect)
        self.client = client.start()
        self.addCleanup(client.stop)

    def test_only_metadata_and_exact_tag(self):
        with patch.dict(os.environ, {"HTTP_PROXY": "http://invalid", "OLLAMA_HOST": "remote"}):
            blockers = []
            result = ollama.inventory(blockers)
        self.assertEqual(blockers, [])
        self.assertEqual(result["digest"], self.tag["digest"])
        self.assertTrue(result["prefix_matches"])
        self.assertEqual(result["thinking_values"], [False, "low", "max"])
        self.assertEqual(result["weight_quantization"], "Q4_K_M")
        self.assertEqual([r[:2] for r in self.requests], [
            ("GET", "/api/version"), ("GET", "/api/tags"), ("POST", "/api/show"), ("GET", "/api/ps")])
        self.assertEqual(json.loads(self.requests[2][2]), {"model": MODEL})
        for path in ("/api/chat", "/api/generate", "/api/pull", "http://example.org"):
            with self.assertRaises(ValueError):
                ollama.metadata(path)
        self.assertEqual(self.client.call_count, 4)

    def test_identity_failures_stop_before_show(self):
        for rows in ([], [self.tag, self.tag], [dict(self.tag, model=MODEL + "-other")],
                     [dict(self.tag, name="alias")], [dict(self.tag, remote_host="remote")],
                     [dict(self.tag, digest=DIGEST_PREFIX + "a" * 52)],
                     [dict(self.tag, digest=DIGEST_PREFIX)], [dict(self.tag, digest="f" * 64)]):
            with self.subTest(rows=rows):
                self.data["/api/tags"]["models"] = rows
                self.requests.clear()
                blockers = []
                ollama.inventory(blockers)
                self.assertTrue(blockers)
                self.assertEqual(len(self.requests), 2)

    def test_remote_show(self):
        self.show["remote_model"] = "elsewhere"
        blockers = []
        ollama.inventory(blockers)
        self.assertIn("Remote model metadata refused", blockers)

    def test_control_requires_explicit_boolean_false(self):
        for control in (None, {}, {"values": [0]}, {"values": ["low", "max"]}):
            with self.subTest(control=control):
                self.show["thinking"] = control
                blockers = []
                ollama.inventory(blockers)
                self.assertEqual(len(blockers), 1)
                self.assertIn("think=false", blockers[0])

    def test_nonfinite_metadata(self):
        self.tag["size"] = float("nan")
        blockers = []
        ollama.inventory(blockers)
        self.assertIn("Non-finite", blockers[0])

    def test_missing_metadata_and_busy(self):
        self.data["/api/ps"]["models"] = [self.tag]
        self.show.update(thinking={"values": [0, 1, "unknown"]}, template="", model_info={})
        blockers = []
        ollama.inventory(blockers)
        self.assertEqual(len(blockers), 4)

    def test_redirect_timeout_and_malformed_response(self):
        self.status = 307
        blockers = []
        ollama.inventory(blockers)
        self.assertEqual(len(self.requests), 1)
        self.assertIn("307", blockers[0])
        self.status = 200
        self.data["/api/tags"] = {"models": None}
        blockers = []
        ollama.inventory(blockers)
        self.assertTrue(blockers)
        self.client.side_effect = TimeoutError
        blockers = []
        ollama.inventory(blockers)
        self.assertIn("TimeoutError", blockers[0])

    def test_offline_preview(self):
        with patch.object(desktop, "command", side_effect=AssertionError), \
             patch.object(desktop, "read", side_effect=AssertionError), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["dry-run"]), 0)
        self.client.assert_not_called()
        preview = json.loads(out.getvalue())
        body = preview["body"]
        self.assertEqual(body["model"], MODEL)
        self.assertTrue(body["stream"])
        self.assertEqual(body["options"]["num_ctx"], 4096)
        self.assertEqual(body["options"]["num_predict"], 512)
        self.assertEqual(preview["expected_text"], "42")


class DesktopTests(unittest.TestCase):
    def setUp(self):
        Path(".local").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=".local")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for key in ("SYS", "PROC"):
            patcher = patch.object(desktop, key, self.root)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.write("42/comm", "ollama")
        self.write("meminfo", "MemAvailable: 8192000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB")
        self.write("pressure/memory", "full avg10=0.25 avg60=0.10")
        self.write("class/hwmon/hwmon7/name", "k10temp")
        self.write("class/hwmon/hwmon7/temp1_input", "43000")
        self.listener = "LISTEN 0 4096 127.0.0.1:11434 0.0.0.0:*"
        self.unit = ("MainPID=42\nActiveState=active\nEnvironment=SECRET=private "
                     "OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_KV_CACHE_TYPE=q4_0")
        fake = patch.object(desktop, "command", side_effect=self.command)
        fake.start()
        self.addCleanup(fake.stop)

    def command(self, name, *args):
        return {"systemctl": self.unit, "ss": self.listener, "journalctl": "{}"}.get(name)

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)

    def test_service_allowlist_and_listener(self):
        blockers = []
        service = desktop.service(blockers)
        self.assertEqual(blockers, [])
        self.assertEqual(service["settings"]["OLLAMA_KV_CACHE_TYPE"], "q4_0")
        self.assertNotIn("private", json.dumps(service))
        self.assertEqual(service["settings_source"], "systemd unit")
        self.listener = "LISTEN 0 4096 0.0.0.0:11434 0.0.0.0:*"
        with patch.object(ollama, "inventory") as inventory:
            report = preflight()
        inventory.assert_not_called()
        self.assertTrue(report["inventory_blockers"])
        self.assertFalse(report["live_enabled"])

    def test_sensor_mapping_and_limits(self):
        base = "bus/pci/devices/0000:03:00.0/"
        hw = base + "hwmon/hwmon9/"
        self.write(base + "mem_info_vram_total", str(24 * desktop.GIB))
        self.write(base + "mem_info_vram_used", str(22 * desktop.GIB))
        self.write(hw + "name", "amdgpu")
        self.write(hw + "temp3_label", "edge")
        self.write(hw + "temp3_input", "79000")
        self.write(hw + "temp3_crit", "78000")
        self.write(hw + "power1_cap", "272000000")
        blockers = []
        snap = desktop.snapshot(blockers, [])
        self.assertEqual(snap["memory"]["psi_full_avg10_pct"], 0.25)
        self.assertEqual(snap["cpu_max_c"], 43)
        self.assertEqual(snap["dedicated"]["power_cap_w"], 272)
        self.assertIn("Free VRAM critical", blockers)
        self.assertIn("0000:03:00.0 edge critical", blockers)
        self.assertIn("0000:03:00.0 junction unavailable", blockers)
        self.write(hw + "temp1_label", "edge")
        self.assertIsNone(desktop.gpu("0000:03:00.0", ("edge",))["temperature_c"]["edge"])

    def test_missing_telemetry(self):
        self.write("meminfo", "")
        self.write("pressure/memory", "")
        blockers = []
        with patch.object(desktop, "command", return_value=None):
            desktop.snapshot(blockers, [])
        for message in ("Available RAM unavailable", "Memory PSI unavailable",
                        "Free VRAM unavailable", "Current boot journal access unverified"):
            self.assertIn(message, blockers)

    def test_live_cpu_limit_and_lower_hardware_limit_persist(self):
        cpu = "class/hwmon/hwmon7/temp1_"
        self.write(cpu + "label", "Tctl")
        self.write(cpu + "input", "85000")
        caps = {}
        faults = []
        desktop.sample(faults, [], caps)
        self.assertIn("CPU critical", faults)
        self.assertIn("Dedicated GPU power unavailable", faults)
        self.write(cpu + "crit", "81000")
        self.write(cpu + "input", "82000")
        desktop.sample([], [], caps)
        self.write(cpu + "crit", "")
        faults = []
        desktop.sample(faults, [], caps)
        self.assertIn("CPU critical", faults)
        self.write(cpu + "input", "")
        faults = []
        desktop.sample(faults, [], caps)
        self.assertIn("CPU temperature unavailable", faults)

    def test_healthy_live_snapshot_and_boundary_warnings(self):
        self.write("class/hwmon/hwmon7/temp1_label", "Tctl")
        self.write("vmstat", "pswpin 0\npswpout 0\n")
        for pci, device in [("0000:03:00.0", "0x744c"), ("0000:0e:00.0", "0x164e")]:
            base = f"bus/pci/devices/{pci}/"
            self.write(base + "device", device)
            self.write(base + "vendor", "0x1002")
            self.write(base + "power_dpm_force_performance_level", "auto")
            self.write(base + "mem_info_vram_total", str(24 * desktop.GIB))
            self.write(base + "mem_info_vram_used", str(2 * desktop.GIB))
            hw = base + "hwmon/hwmon5/"
            self.write(hw + "name", "amdgpu")
            self.write(hw + "power1_average", "50000000")
            self.write(hw + "power1_cap", "272000000")
            self.write(hw + "pwm1_enable", "2")
            for n, label in enumerate(["edge", "junction", "mem"], 1):
                self.write(hw + f"temp{n}_label", label)
                self.write(hw + f"temp{n}_input", "40000")
        with patch.object(Path, "is_symlink", return_value=True), \
             patch.object(Path, "resolve", return_value=Path("amdgpu")):
            faults, warnings = [], []
            snap = desktop.sample(faults, warnings, {})
            self.assertEqual(faults + warnings, [])
            self.assertEqual(snap["dedicated"]["power_w"], 50)
            base = "bus/pci/devices/0000:03:00.0/"
            self.write(base + "mem_info_vram_used", str(21 * desktop.GIB))
            faults, warnings = [], []
            desktop.sample(faults, warnings, {})
            self.assertEqual(faults, [])
            self.assertEqual(warnings, ["Free VRAM warning"])
            self.write(base + "mem_info_vram_used", str(22 * desktop.GIB))
            faults, warnings = [], []
            desktop.sample(faults, warnings, {})
            self.assertIn("Free VRAM critical", faults)
            self.write(base + "mem_info_vram_used", "0")
            faults, warnings = [], []
            self.write("pressure/memory", "full avg10=5.00 avg60=2.00")
            self.write("meminfo", "MemAvailable: 6291456 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB")
            desktop.sample(faults, warnings, {})
            self.assertEqual(faults, [])
            self.assertCountEqual(warnings, ["Available RAM warning", "Memory PSI warning"])

    def test_suspended_card_opens_only_matching_render_node_read_only(self):
        pci = "0000:03:00.0"
        base = f"bus/pci/devices/{pci}/"
        self.write(base + "power/runtime_status", "suspended")
        self.write(base + "device", "0x744c")
        self.write(base + "vendor", "0x1002")
        self.write(base + "drm/renderD129/dev", "226:129")
        device = Mock(st_mode=stat.S_IFCHR, st_rdev=os.makedev(226, 128))
        with patch.object(Path, "resolve", return_value=Path("amdgpu")), \
             patch.object(Path, "lstat", return_value=device), \
             patch("os.open", return_value=80) as opened, patch("os.close") as closed:
            with self.assertRaisesRegex(OSError, "Unexpected DRM"):
                desktop.resume_for_sensors(pci)
            opened.assert_not_called()
            device.st_rdev = os.makedev(226, 129)
            self.assertEqual(desktop.resume_for_sensors(pci), "renderD129")
            opened.assert_called_once_with(Path("/dev/dri/renderD129"), os.O_RDONLY | os.O_NOFOLLOW)
            closed.assert_called_once_with(80)

    def test_failed_resume_or_missing_post_resume_telemetry_stops(self):
        self.write("bus/pci/devices/0000:03:00.0/power/runtime_status", "suspended")
        for error in (PermissionError("denied"), None):
            with patch.object(desktop, "resume_for_sensors", side_effect=error, return_value="renderD128"):
                faults = []
                desktop.sample(faults, [], {})
                self.assertIn("Dedicated GPU power unavailable", faults)
                self.assertIn("0000:03:00.0 edge unavailable", faults)
                self.assertIn("denied" if error else "did not resume", " ".join(faults))

    def test_cli_retains_blocked_reports_under_distinct_ids(self):
        self.listener = ""
        self.write("src/llmbench/__main__.py", "")
        self.write("docs/protocol.md", "")
        with chdir(self.root), patch.object(ollama, "inventory") as inventory:
            for _ in range(2):
                with redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main(["preflight", "--json"]), 1)
                report = json.loads(out.getvalue())
                saved = self.root / ".local" / "preflight" / (report["run_id"] + ".json")
                self.assertEqual(json.loads(saved.read_text()), report)
        self.assertEqual(len(list(self.root.glob(".local/preflight/preflight-*.json"))), 2)
        self.assertFalse(list(self.root.glob(".local/preflight-*.json")))
        inventory.assert_not_called()

    def test_default_preflight_is_concise_and_points_to_complete_report(self):
        self.listener = ""
        self.write("src/llmbench/__main__.py", "")
        self.write("docs/protocol.md", "")
        with chdir(self.root), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["preflight"]), 1)
        path, = self.root.glob(".local/preflight/preflight-*.json")
        self.assertIn("BLOCKED", out.getvalue())
        self.assertIn(path.name, out.getvalue())
        self.assertNotIn("inventory_blockers", out.getvalue())
        self.assertTrue(json.loads(path.read_text())["inventory_blockers"])
