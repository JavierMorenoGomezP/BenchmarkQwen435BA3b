"""Read-only desktop discovery and resource sampling."""

from operator import ge, le
import os
from pathlib import Path
import platform
import re
import shlex
import stat
import subprocess

SYS = Path("/sys")
PROC = Path("/proc")
GIB = 1024**3
RAM_WARN_BYTES = 6 * GIB
PSI_WARN_PCT = 5
PSI_CRITICAL_PCT = 20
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


def resume_for_sensors(pci):
    """A suspended AMDGPU returns EBUSY for hwmon. Open only its own DRM render node."""
    root = SYS / "bus/pci/devices" / pci
    if read(root / "power/runtime_status") != "suspended":
        return None
    nodes = list((root / "drm").glob("renderD[0-9]*"))
    if (len(nodes) != 1 or read(root / "vendor") != "0x1002" or read(root / "device") != "0x744c"
            or (root / "driver").resolve().name != "amdgpu"):
        raise OSError("Cannot identify the suspended RX 7900 XTX render device")
    node = nodes[0]
    device = Path("/dev/dri") / node.name
    info = device.lstat()
    if (not stat.S_ISCHR(info.st_mode)
            or read(node / "dev") != f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}"):
        raise OSError("Unexpected DRM render device")
    # Opening wakes the card. Even a persistent descriptor does not prevent autosuspend.
    os.close(os.open(device, os.O_RDONLY | os.O_NOFOLLOW))
    return node.name


def sample(blockers, warnings, caps, *, inventory=False, strict=True):
    mem = memory()
    pci = "0000:03:00.0"
    resumed = None
    if strict and not blockers:
        try:
            resumed = resume_for_sensors(pci)
        except OSError as error:
            blockers.append(f"Cannot wake suspended dedicated GPU for telemetry: {error}")
    dedicated = gpu(pci, ("edge", "junction", "mem"), inventory=inventory)
    if resumed:
        dedicated["resumed_for_sensors"] = resumed
        if dedicated["runtime_status"] != "active":
            blockers.append("Dedicated GPU did not resume for telemetry")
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
    if None in cpu_temps or (strict and not any(
            read(path.with_name(path.name.replace("_input", "_label"))) == "Tctl" for path in sensors)):
        blockers.append("CPU monitoring incomplete")
    if strict and dedicated.get("power_w") is None:
        blockers.append("Dedicated GPU power unavailable")
    if strict and dedicated["power_cap_w"] != 272:
        blockers.append("GPU power cap differs from Phase 0")
    if strict and (dedicated.get("fan_mode") != 2 or dedicated.get("clock_mode") != "auto"):
        blockers.append("Automatic cooling and clocks unverified")
    if strict and not {"pswpin_pages", "pswpout_pages"} <= mem.keys():
        blockers.append("Swap activity unavailable")
    if cpu_peak is None:
        blockers.append("CPU temperature unavailable")
    if not dedicated["power_cap_w"]:
        blockers.append("Dedicated GPU power cap unknown")
    if None in (mem["SwapTotal_bytes"], mem["SwapFree_bytes"]):
        blockers.append("Swap monitoring unavailable")

    for key, value, breached, warn, stop in (
        ("Available RAM", mem["MemAvailable_bytes"], le, RAM_WARN_BYTES, 4 * GIB),
        ("Free VRAM", dedicated["vram_free_bytes"], le, 3 * GIB, 2 * GIB),
        ("Memory PSI", mem["psi_full_avg10_pct"], ge, PSI_WARN_PCT, PSI_CRITICAL_PCT),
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
                if strict and device is dedicated:
                    idle = False
                (warnings if idle else blockers).append(f"{pci} {label} unavailable")
            elif value >= stop:
                blockers.append(f"{pci} {label} critical")
            elif value >= min(warn, stop - 1):
                warnings.append(f"{pci} {label} warning")

    return {"cpu_max_c": cpu_peak, "cpu_stop_c": caps.get("cpu", 85),
            "memory": mem, "dedicated": dedicated, "integrated": integrated}


def snapshot(blockers, warnings, *, strict=False):
    # A software mismatch must not suppress the PCI-verified wake for sensor reads.
    hardware_blockers = []
    data = sample(hardware_blockers, warnings, {}, inventory=True, strict=strict)
    blockers.extend(hardware_blockers)
    journals = {name: bool(command("journalctl", "--no-pager", "-q", "-b", "-n", "1",
                                   "-o", "json", "--output-fields=PRIORITY", *args))
                for name, args in {"kernel": ["-k"], "ollama": ["-u", "ollama.service"]}.items()}
    if not all(journals.values()):
        blockers.append("Current boot journal access unverified")
    cpu = re.search(r"^model name\s*:\s*(.+)$", read(PROC / "cpuinfo") or "", re.M)
    return {**data, "kernel": platform.release(), "cpu": cpu[1] if cpu else None,
            "bios": read(SYS / "class/dmi/id/bios_version"),
            "journal_entry_visible": journals}


def storage_reads(pid):
    """Linux task I/O accounting, distinct from logical file bytes read from cache."""
    match = re.search(r"^read_bytes:\s*(\d+)$", read(PROC / str(pid) / "io") or "", re.M)
    return int(match[1]) if match else None


def worker_readings(pid):
    """Extra observations for the owned worker. Never replace watchdog measurements."""
    status = read(PROC / str(pid) / "status") or ""
    fields = re.findall(r"^(VmRSS|RssAnon|RssFile|VmSwap):\s+(\d+) kB$", status, re.M)
    values = {k: int(v) * 1024 for k, v in fields}
    # /proc/<pid>/stat fields 14 and 15 cover all threads. The name can contain spaces and ')'.
    fields = (read(PROC / str(pid) / "stat") or "").rpartition(") ")[2].split()
    cpu_s = None
    if len(fields) >= 13 and fields[11].isdigit() and fields[12].isdigit():
        cpu_s = (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
    gpu = SYS / "bus/pci/devices/0000:03:00.0"
    return {"cpu_s": cpu_s, "rss_bytes": values.get("VmRSS"), "anonymous_bytes": values.get("RssAnon"),
            "file_backed_bytes": values.get("RssFile"), "swap_bytes": values.get("VmSwap"),
            "storage_read_bytes": storage_reads(pid), "gpu_busy_pct": number(gpu / "gpu_busy_percent"),
            "vram_used_bytes": number(gpu / "mem_info_vram_used")}
