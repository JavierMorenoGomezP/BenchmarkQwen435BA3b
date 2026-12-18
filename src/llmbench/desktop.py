"""Read-only desktop discovery and resource sampling."""

import platform
import re
import shlex
import subprocess
from operator import ge, le
from pathlib import Path

SYS = Path("/sys")
PROC = Path("/proc")
GIB = 1024**3
SETTINGS = ("HOST", "CONTEXT_LENGTH", "KEEP_ALIVE", "NUM_PARALLEL", "MAX_LOADED_MODELS",
            "KV_CACHE_TYPE", "FLASH_ATTENTION", "LLM_LIBRARY", "VULKAN", "NO_CLOUD")


def read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return None


def number(path, scale=1):
    try:
        value = int(read(path))
        return value if scale == 1 else value / scale
    except (ValueError, TypeError):
        return None


def command(*args):
    try:
        result = subprocess.run(args, timeout=4, capture_output=True, text=True, errors="replace")
        if result.returncode == 0:
            return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def service(blockers):
    raw = command("systemctl", "show", "ollama.service", "-p", "Environment",
                  "-p", "ActiveState", "-p", "MainPID")
    props = dict(line.split("=", 1) for line in (raw or "").splitlines() if "=" in line)
    pid = props.get("MainPID", "")
    active = (props.get("ActiveState") == "active" and pid.isdecimal()
              and read(PROC / pid / "comm") == "ollama")
    listeners = command("ss", "-H", "-ltn", "sport = :11434")
    rows = (listeners or "").splitlines()
    loopback = len(rows) == 1 and rows[0].split()[3:4] == ["127.0.0.1:11434"]
    if not active or not loopback:
        blockers.append("Cannot verify active Ollama and exclusive loopback listener")
    environ = read(PROC / pid / "environ") if active else None
    try:
        fields = environ.split("\0") if environ else shlex.split(props.get("Environment", ""))
    except ValueError:
        fields = []
        blockers.append("Cannot parse service settings")
    env = dict(field.split("=", 1) for field in fields if "=" in field)
    settings = {"OLLAMA_" + key: env.get("OLLAMA_" + key) for key in SETTINGS}
    for key in ("OLLAMA_NUM_PARALLEL", "OLLAMA_MAX_LOADED_MODELS"):
        if settings[key] != "1":
            blockers.append(f"{key} unverified or different from 1")
    return {"verified_listener": active and loopback,
            "settings_source": "process" if environ else "systemd unit" if raw else None,
            "settings": settings}


def memory():
    fields = dict(re.findall(r"^(\w+):\s+(\d+) kB", read(PROC / "meminfo") or "", re.M))
    data = {key + "_bytes": int(fields[key]) * 1024 if key in fields else None
            for key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")}
    full = re.search(r"^full avg10=(\d+(?:\.\d+)?)\s", read(PROC / "pressure/memory") or "", re.M)
    data["psi_full_avg10_pct"] = float(full[1]) if full else None
    for key, value in re.findall(r"^(pswpin|pswpout) (\d+)", read(PROC / "vmstat") or "", re.M):
        data[key + "_pages"] = int(value)
    return data


def gpu(pci, labels, *, inventory=True):
    root = SYS / "bus/pci/devices" / pci
    driver = root / "driver"
    total = number(root / "mem_info_vram_total")
    used = number(root / "mem_info_vram_used")
    free = total - used if total and used is not None and 0 <= used <= total else None
    data = {"pci": pci, "device": read(root / "device"), "vendor": read(root / "vendor"),
            "driver": driver.resolve().name if driver.is_symlink() else None,
            "description": command("lspci", "-Dnn", "-s", pci) if inventory else None,
            "vram_total_bytes": total, "vram_free_bytes": free,
            "gtt_used_bytes": number(root / "mem_info_gtt_used"),
            "runtime_status": read(root / "power/runtime_status"),
            "busy_pct": number(root / "gpu_busy_percent"), "power_cap_w": None,
            "temperature_c": dict.fromkeys(labels), "critical_c": dict.fromkeys(labels)}
    monitors = [p for p in root.glob("hwmon/hwmon*") if read(p / "name") == "amdgpu"]
    if len(monitors) != 1:
        return data
    hw = monitors[0]
    data["power_cap_w"] = number(hw / "power1_cap", 1_000_000)
    data["fan_mode"] = number(hw / "pwm1_enable")
    data["clock_mode"] = read(root / "power_dpm_force_performance_level")
    watts = number(hw / "power1_average", 1_000_000)
    data["power_w"] = watts if watts is not None else number(hw / "power1_input", 1_000_000)
    channels = {}
    for path in hw.glob("temp*_label"):
        label = (read(path) or "").lower()
        if label == "memory":
            label = "mem"
        channels.setdefault(label, []).append(path.name.removesuffix("_label"))
    for label in labels:
        matches = channels.get(label, [])
        if len(matches) == 1:
            channel = matches[0]
            data["temperature_c"][label] = number(hw / (channel + "_input"), 1000)
            data["critical_c"][label] = number(hw / (channel + "_crit"), 1000)
    return data


def sample(blockers, warnings, caps, *, inventory=False):
    mem = memory()
    dedicated = gpu("0000:03:00.0", ("edge", "junction", "mem"), inventory=inventory)
    integrated = gpu("0000:0e:00.0", ("edge",), inventory=inventory)
    sensors = [path for hw in (SYS / "class/hwmon").glob("hwmon*")
               if read(hw / "name") in ("k10temp", "zenpower") for path in hw.glob("temp*_input")]
    cpu_temps = [number(path, 1000) for path in sensors]
    cpu_peak = max((temp for temp in cpu_temps if temp is not None), default=None)
    for path in sensors:
        limit = number(path.with_name(path.name.replace("_input", "_crit")), 1000)
        if limit and limit > 0:
            caps["cpu"] = min(caps.get("cpu", 85), limit)
    if cpu_peak is not None and cpu_peak >= caps.get("cpu", 85):
        blockers.append("CPU critical")
    if None in cpu_temps or (not inventory and not any(
            read(path.with_name(path.name.replace("_input", "_label"))) == "Tctl" for path in sensors)):
        blockers.append("CPU monitoring incomplete")
    if not inventory and dedicated.get("power_w") is None:
        blockers.append("Dedicated GPU power unavailable")
    if not inventory and dedicated["power_cap_w"] != 272:
        blockers.append("GPU power cap differs from Phase 0")
    if not inventory and (dedicated.get("fan_mode") != 2 or dedicated.get("clock_mode") != "auto"):
        blockers.append("Automatic cooling and clocks unverified")
    if not inventory and not {"pswpin_pages", "pswpout_pages"} <= mem.keys():
        blockers.append("Swap activity unavailable")
    if cpu_peak is None:
        blockers.append("CPU temperature unavailable")
    if not dedicated["power_cap_w"]:
        blockers.append("Dedicated GPU power cap unknown")
    if None in (mem["SwapTotal_bytes"], mem["SwapFree_bytes"]):
        blockers.append("Swap monitoring unavailable")

    for key, value, breached, warn, stop in (
        ("Available RAM", mem["MemAvailable_bytes"], le, 6 * GIB, 4 * GIB),
        ("Free VRAM", dedicated["vram_free_bytes"], le, int(2.5 * GIB), 2 * GIB),
        ("Memory PSI", mem["psi_full_avg10_pct"], ge, 5, 20),
    ):
        if value is None:
            blockers.append(f"{key} unavailable")
        elif breached(value, stop):
            blockers.append(f"{key} critical")
        elif breached(value, warn):
            warnings.append(f"{key} warning")

    for device, expected, limits in (
        (dedicated, "0x744c", {"edge": (80, 90), "junction": (100, 105), "mem": (90, 100)}),
        (integrated, "0x164e", {"edge": (85, 95)}),
    ):
        pci = device["pci"]
        if (device["vendor"], device["driver"], device["device"]) != ("0x1002", "amdgpu", expected):
            blockers.append(f"Unexpected or missing AMD GPU at {pci}")
        for label, (warn, stop) in limits.items():
            value = device["temperature_c"][label]
            critical = device["critical_c"][label]
            if critical and critical > 0:
                caps[pci, label] = min(caps.get((pci, label), stop), critical)
            stop = caps.get((pci, label), stop)
            device.setdefault("stop_c", {})[label] = stop
            if value is None:
                idle = device["runtime_status"] == "suspended" and not device["busy_pct"]
                if not inventory and device is dedicated:
                    idle = False
                (warnings if idle else blockers).append(f"{pci} {label} unavailable")
            elif value >= stop:
                blockers.append(f"{pci} {label} critical")
            elif value >= min(warn, stop - 1):
                warnings.append(f"{pci} {label} warning")

    return {"cpu_max_c": cpu_peak, "cpu_stop_c": caps.get("cpu", 85),
            "memory": mem, "dedicated": dedicated, "integrated": integrated}


def snapshot(blockers, warnings):
    data = sample(blockers, warnings, {}, inventory=True)
    journals = {name: bool(command("journalctl", "--no-pager", "-q", "-b", "-n", "1",
                                   "-o", "json", "--output-fields=PRIORITY", *args))
                for name, args in {"kernel": ["-k"], "ollama": ["-u", "ollama.service"]}.items()}
    if not all(journals.values()):
        blockers.append("Current boot journal access unverified")
    cpu = re.search(r"^model name\s*:\s*(.+)$", read(PROC / "cpuinfo") or "", re.M)
    return {**data, "kernel": platform.release(), "cpu": cpu[1] if cpu else None,
            "bios": read(SYS / "class/dmi/id/bios_version"),
            "journal_entry_visible": journals}
