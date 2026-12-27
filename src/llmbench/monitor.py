"""Independent one-second sampling and read-only fault detection throughout each worker session."""

import json
import os
import re
import shutil
import signal
import subprocess
import time

from . import desktop, ollama

FAULT = re.compile(
    r"VK_ERROR_|vk::(?:DeviceLost|OutOfDeviceMemory)Error|Vulkan.*device lost|"
    r"oom[-._ ]kill|out of memory|killed process|hardware error\]|machine check exception|"
    r"kernel panic|(?:soft|hard) lockup|critical temperature reached|thermal shutdown|"
    r"PCIe Bus Error|AER:.*(?:uncorrected|fatal)|device lost from bus|VM_L2_PROTECTION_FAULT|"
    r"GPU (?:reset|hang|fault)|ring .*timeout|amdgpu.*\b(?:timeouts?|faults?|errors?)\b|"
    r"SMU (?:is in hanged state|bus error)|SMU: bus error|MES (?:failed|might be in unrecoverable)|"
    r"REG_WAIT|failed to quiesce KFD|dpcd_set_link_settings.*failed|failed to export SMU|"
    r"failed to pin framebuffer|not enough memory for command submission|page fault.*gpu|"
    r"truncat(?:ing|ed).*(?:input|prompt)|unable to allocate|failed to allocate|"
    r"runner process has terminated|level=ERROR", re.I)
DETAIL = re.compile(r"offload|layer.*GPU|ROCm|Vulkan|library=|flash.att|KV cache|buffer size|"
                    r"model weights|lazy read|warning|error|failed|amdgpu|runner started", re.I)
IGPU_INIT = re.compile(r"\[drm\] Initialized amdgpu 3\.64\.0 for 0000:0e:00\.0 on minor \d+")
IGPU_DISPLAY = ("amdgpu 0000:0e:00.0: [drm] REG_WAIT timeout 1us * 100000 tries "
                "- optc31_disable_crtc line:145")
IGPU_INIT_WINDOW_S = 15
IGPU_MIN_AGE_S = 120


def boot_id():
    return (desktop.PROC / "sys/kernel/random/boot_id").read_text().strip().replace("-", "")


class Journal:
    def __init__(self):
        self.boot = boot_id()
        self.start = time.monotonic()
        self.cursor = None

    def poll(self, events):
        args = ["journalctl", "--no-pager", "-q", "-b", "0", "-o", "json",
                "--output-fields=MESSAGE,_SYSTEMD_UNIT,_TRANSPORT,_COMM,PRIORITY"]
        if self.cursor:
            args += ["--after-cursor", self.cursor]
        args += ["_TRANSPORT=kernel", "+", "_SYSTEMD_UNIT=ollama.service", "+", "_COMM=ollama",
                 "+", "_SYSTEMD_UNIT=systemd-oomd.service", "+", "_COMM=gnome-shell"]
        proc = subprocess.run(args, timeout=2 if self.cursor else 8, check=True,
                              capture_output=True, text=True, errors="replace")
        if proc.stderr.strip():
            raise RuntimeError("Journal coverage uncertain")
        last = self.cursor
        initialized = None
        display_warning = None
        faults = 0
        for line in proc.stdout.splitlines():
            row = json.loads(line)
            if row["_BOOT_ID"] != self.boot:
                raise RuntimeError("Journal boot changed")
            last = row["__CURSOR"]
            stamp = int(row["__MONOTONIC_TIMESTAMP"]) / 1e6
            kernel = row.get("_TRANSPORT") == "kernel"
            if not kernel and stamp < self.start - 120:
                continue
            message = str(row.get("MESSAGE", ""))
            if kernel and IGPU_INIT.fullmatch(message):
                initialized = stamp
            fatal = bool(FAULT.search(message)) or (kernel and int(row.get("PRIORITY", 7)) <= 2)
            if fatal or (stamp >= self.start and DETAIL.search(message)):
                events.append({"monotonic": stamp, "source": "kernel" if kernel else row.get("_COMM"),
                               "message": message[:1200], "fatal": fatal})
                faults += int(fatal)
                # Only the isolated, historical display warning observed just after
                # Raphael initialization. Never reclassify a live or repeated event.
                if (self.cursor is None and kernel and row.get("PRIORITY") == "4"
                        and message == IGPU_DISPLAY and initialized is not None
                        and 0 <= stamp - initialized <= 0.5 and 0 < stamp <= IGPU_INIT_WINDOW_S
                        and self.start - stamp >= IGPU_MIN_AGE_S):
                    display_warning = events[-1]
                    display_warning.update(priority=4, igpu_initialized_s=initialized)
        if not last:
            raise RuntimeError("No current boot journal cursor")
        if display_warning and faults == 1:
            display_warning.update(fatal=False, advisory="integrated GPU display initialization")
        self.cursor = last


def screen_journal(blockers, advisories=None):
    """Run the same journal screen before file hashing, without sharing a cursor."""
    events = []
    try:
        Journal().poll(events)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        blockers.append(f"Cannot verify current boot journal ({type(error).__name__})")
        return []
    if advisories is not None:
        advisories.extend(event for event in events if event.get("advisory"))
    faults = [event for event in events if event["fatal"]]
    if faults:
        latest = faults[-1]
        blockers.append(f"Journal fault before loading at {latest['monotonic']:.3f}s since boot "
                        f"({latest['source']}): {latest['message']}")
        if len(faults) > 1:
            blockers.append(f"{len(faults)} journal faults. See the report for earlier events")
    return faults


def placement(target=ollama.DEFAULT_TARGET):
    rows = ollama.models("/api/ps")
    if not rows:
        return None
    if len(rows) != 1:
        raise RuntimeError("Competing loaded models")
    row = rows[0]
    ollama.check_local(row, target.model)
    if (row.get("model", row.get("name")) != target.model
            or row.get("digest") not in (target.digest, "sha256:" + target.digest)):
        raise RuntimeError("Unexpected running model identity")
    size, vram = row.get("size"), row.get("size_vram")
    if type(size) is not int or type(vram) is not int or not 0 <= vram <= size or size == 0:
        raise RuntimeError("Unknown placement")
    if row.get("context_length") != target.context:
        raise RuntimeError("Unverified or different effective context")
    return {"size_bytes": size, "gpu_bytes": vram, "non_vram_bytes": size - vram,
            "gpu_percent": round(100 * vram / size, 2), "context": target.context,
            "placement": "gpu" if vram == size else "mixed" if vram else "cpu"}


def check_clients(port):
    # The listener is IPv4 only. Inspect established server-side rows, excluding our chat.
    rows = (desktop.PROC / "net/tcp").read_text().splitlines()
    if not rows or "local_address" not in rows[0]:
        raise RuntimeError("Cannot verify client activity")
    listening = False
    for line in rows[1:]:
        _, local, peer, state, *_ = line.split()
        if local != "0100007F:2CAA":
            continue
        if state == "0A":
            listening = True
        if state == "01" and int(peer.split(":")[1], 16) != port.value:
            raise RuntimeError("Another Ollama client connected")
    if not listening:
        raise RuntimeError("Loopback listener lost")


def streaks(previous, warnings):
    return {name: previous.get(name, 0) + 1 for name in warnings if name.endswith(" warning")}


def sample_loop(pipe, port, parent, caps, target=None):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    counts = {}
    packet = {}
    try:
        journal = Journal()
        while os.getppid() == parent:
            start = time.monotonic()
            packet = {"monotonic": start, "warnings": [], "faults": [], "events": []}
            faults = packet["faults"]
            packet["hardware"] = desktop.sample(faults, packet["warnings"], caps)
            counts = streaks(counts, packet["warnings"])
            faults.extend("Sustained " + key for key, n in counts.items() if n >= 3)
            if shutil.disk_usage(".local").free < 512 * 1024**2:
                faults.append("Low disk space")
            if not faults:
                journal.poll(packet["events"])
                if any(event["fatal"] for event in packet["events"]):
                    faults.append("Journal fault")
            if not faults:
                check_clients(port)
                packet["model"] = placement() if target is None else placement(target)
            pipe.send(packet)
            if faults or pipe.poll(max(0, start + 1 - time.monotonic())):
                return
    except Exception as exc:
        packet.setdefault("faults", []).append(f"Monitor {type(exc).__name__}: {exc}")
        pipe.send(packet)
    finally:
        pipe.close()
