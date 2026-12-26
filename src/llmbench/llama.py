"""One private llama.cpp worker using pinned local Ollama libraries."""

import hashlib
import http.client
import json
import mmap
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess
import time

from . import desktop, monitor, ollama
from .profile import CONTEXT, RESIDENT_BUILD, RESIDENT_RUNTIME, RUNTIME, SERVER, VULKAN_FILES

LIB = Path(SERVER).parent
HIP = LIB / "rocm_v7_2"
ENV = {
    "PATH": "/usr/bin:/bin",
    "LD_LIBRARY_PATH": f"{LIB}:{HIP}",
    "GGML_BACKEND_PATH": str(HIP / "libggml-hip.so"),
}
VULKAN_ENV = {
    "PATH": "/usr/bin:/bin",
    "LD_LIBRARY_PATH": f"{LIB}:{LIB / 'vulkan'}",
    "GGML_BACKEND_PATH": str(LIB / "vulkan/libggml-vulkan.so"),
    "VK_DRIVER_FILES": "/usr/share/vulkan/icd.d/radeon_icd.json",
    "DRI_PRIME": "pci-0000_03_00_0!",
    "MESA_SHADER_CACHE_DISABLE": "true",
}


def environment(device):
    return {"ROCm0": ENV, "Vulkan0": VULKAN_ENV}[device]


def runtime_hashes(plan):
    if "runtime_build" in plan:
        if (plan["runtime_build"] != RESIDENT_BUILD or plan["weights"] != "installed"
                or plan.get("backend_test") or plan.get("device", "ROCm0") != "ROCm0"
                or plan.get("context") != 65536):
            raise ValueError("Unsupported runtime selection")
        return RESIDENT_RUNTIME
    if plan.get("backend_test"):
        return {**RUNTIME, **{Path(p).name: digest for p, digest in VULKAN_FILES.items()}}
    return RUNTIME


def discover(device):
    output = {}
    for option in ("--version", "--list-devices"):
        proc = subprocess.run(["/usr/bin/setpriv", "--pdeathsig", "KILL", SERVER,
                               "--offline", option], env=environment(device), check=True, timeout=15,
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output[option[2:]] = proc.stdout.strip()
    listing = output["list-devices"]
    if not re.search(rf"^\s*{device}:\s+AMD Radeon RX 7900 XTX\b", listing, re.M):
        raise ValueError(f"Cannot verify RX 7900 XTX as {device}")
    if device == "Vulkan0" and re.findall(r"^\s*((?:Vulkan|ROCm|CUDA)\d+):", listing, re.M) != [device]:
        raise ValueError("Vulkan discovery did not isolate the dedicated GPU")
    return output


def identity(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing regular file {path}")
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def scan_memory(scan):
    sample = desktop.memory()
    ram, psi = sample.get("MemAvailable_bytes"), sample.get("psi_full_avg10_pct")
    if ram is None or psi is None:
        raise ValueError("Missing RAM or memory PSI during model verification")
    scan.setdefault("before", sample)
    scan.update(last=sample, samples=scan.get("samples", 0) + 1,
                min_available_bytes=min(ram, scan.get("min_available_bytes", ram)),
                peak_psi_full_avg10_pct=max(psi, scan.get("peak_psi_full_avg10_pct", psi)))
    if ram <= desktop.RAM_WARN_BYTES or psi >= desktop.PSI_WARN_PCT:
        raise ValueError(f"Model verification stopped at {scan['bytes']} bytes. "
                         f"Available RAM {ram/desktop.GIB:.2f} GiB, memory PSI full avg10 {psi:.2f}%")


def direct_digest(path, size, info):
    """Read the entire GGUF without filling the Linux page cache. Never retry a failed scan."""
    scan = dict(method="O_DIRECT", bytes=0)
    info.setdefault("model_scans", {})[str(path)] = scan
    scan_memory(scan)
    digest = hashlib.sha256()
    block = 4 * 1024**2
    fd = os.open(path, os.O_RDONLY | os.O_DIRECT | os.O_NOFOLLOW)
    try:
        # Always issue an aligned read, even when the file ends partway through a page.
        with mmap.mmap(-1, block) as buf, memoryview(buf) as view:
            next_check = time.monotonic() + 1
            while scan["bytes"] < size:
                count = os.readv(fd, [buf])
                if count != min(block, size - scan["bytes"]):
                    raise ValueError("Unexpected read length during model verification")
                digest.update(view[:count])
                scan["bytes"] += count
                if time.monotonic() >= next_check:
                    scan_memory(scan)
                    next_check = time.monotonic() + 1
    finally:
        os.close(fd)
    scan_memory(scan)
    return digest.hexdigest()


def fingerprint(path, info, *, model=False):
    before = identity(path)
    if model and before[2] >= desktop.GIB:
        digest = direct_digest(path, before[2], info)
    else:
        with path.open("rb") as file:
            if hasattr(os, "POSIX_FADV_NOREUSE"):
                os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_NOREUSE)
            digest = hashlib.file_digest(file, "sha256").hexdigest()
    if identity(path) != before:
        raise ValueError(f"File changed while hashing {path}")
    info["files"][str(path)] = before
    return digest


def inventory(blockers, plan, *, verified=None):
    info = {"weights": plan["weights"], "runtime_sha256": {}, "gguf_sha256": {}, "files": {}}
    if verified is not None:
        # Only the first full scan held in memory under the same exclusive run lock.
        try:
            verify_files(verified, plan)
        except (OSError, ValueError, RuntimeError) as error:
            blockers.append(f"Comparison file identity changed: {error}")
            return info
    try:
        paths = [Path(SERVER), LIB / "libllama-server-impl.so", HIP / "libggml-hip.so"]
        if plan.get("backend_test"):
            paths.extend(map(Path, VULKAN_FILES))
            if Path("/usr/lib/x86_64-linux-gnu/libvulkan.so.1").resolve().as_posix() not in VULKAN_FILES:
                raise ValueError("Vulkan loader changed")
        for path in paths:
            info["runtime_sha256"][path.name] = fingerprint(path, info)
        expected = runtime_hashes(plan)
        if info["runtime_sha256"] != expected:
            changed = sorted(k for k in expected if info["runtime_sha256"].get(k) != expected[k])
            blockers.append("Unreviewed runtime files: " + ", ".join(changed))
            return info
        if plan.get("backend_test"):
            info["devices"] = {name: discover(name) for name in ("ROCm0", "Vulkan0")}
            info["requested_device"] = plan["device"]
            info.update(info["devices"][plan["device"]])
        else:
            info.update(discover("ROCm0"))
            if "runtime_build" in plan and f"commit {RESIDENT_BUILD})" not in info["version"]:
                blockers.append("Unexpected llama.cpp build for the reviewed resident runtime")
                return info
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        blockers.append(f"llama.cpp discovery failed: {error}")
        if plan.get("backend_test"):
            return info
    for name, expected in plan["gguf_sha256"].items():
        try:
            if verified is None:
                actual = fingerprint(Path(name), info, model=True)
            else:
                info["files"][name] = verified["files"][name]
                actual = verified["gguf_sha256"][name]
                info["gguf_check"] = "same-batch SHA-256 with unchanged file identity"
            info["gguf_sha256"][name] = actual
            if actual != expected:
                blockers.append(f"SHA-256 mismatch for {name}")
        except (ValueError, OSError) as error:
            blockers.append(str(error))
            break
    return info


def verify_files(info, plan):
    if (info.get("weights") != plan["weights"] or info.get("gguf_sha256") != plan["gguf_sha256"]
            or info.get("runtime_sha256") != runtime_hashes(plan)
            or not plan["gguf_sha256"].keys() <= info.get("files", {}).keys()):
        raise RuntimeError("Standalone build unverified")
    for path, before in info["files"].items():
        if identity(Path(path)) != before:
            raise RuntimeError(f"File changed after preflight {path}")


class LocalConnection(http.client.HTTPConnection):
    """Check kernel peer credentials before sending even the readiness probe."""

    def __init__(self, path, pid, timeout):
        super().__init__("localhost", timeout=timeout)
        self.path = path
        self.pid = pid

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(self.timeout)
            sock.connect(str(self.path))
            peer = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            pid, uid, _ = struct.unpack("3i", peer)
            if (pid, uid) != (self.pid, os.getuid()):
                raise RuntimeError("Unexpected llama-server socket owner")
            self.sock = sock
        except BaseException:
            sock.close()
            raise


class Server:
    def __init__(self, record, plan):
        self.socket = record.path / "server.sock"
        self.log = record.path / "server.log"
        self.record = record
        self.plan = plan
        self.process = None
        self.key = secrets.token_hex(32)
        self.checked_bytes = 0

    def start(self):
        device = self.plan.get("device", "ROCm0")
        args = [arg.replace("{run_dir}", str(self.record.path)) for arg in self.plan["command"]]
        if args[args.index("--device") + 1] != device:
            raise RuntimeError("Unexpected worker device")
        self.record.event("load_started", command=args)
        self.start_time = time.monotonic()
        with self.log.open("xb") as log:
            self.process = subprocess.Popen(
                ["/usr/bin/setpriv", "--pdeathsig", "KILL", *args],
                env={**environment(device), "LLAMA_API_KEY": self.key}, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )
        self.record.event("worker_started", pid=self.process.pid)

    def check(self):
        if self.process.poll() is not None:
            raise RuntimeError(f"llama-server exited {self.process.returncode}. Inspect server.log")
        # The private worker writes to a file, outside the Ollama service journal.
        size = self.log.stat().st_size
        if size < self.checked_bytes or size > 8 * 1024**2:
            raise RuntimeError("Unexpected server.log size")
        if size != self.checked_bytes:
            with self.log.open("rb") as log:
                # Include overlap in case a write split a fault message.
                log.seek(max(0, self.checked_bytes - 2048))
                data = log.read(size - log.tell())
            if monitor.FAULT.search(data.decode(errors="replace")):
                raise RuntimeError("Worker fault. Inspect server.log")
            self.checked_bytes = size

    def connection(self, timeout):
        self.check()
        return LocalConnection(self.socket, self.process.pid, timeout)

    def headers(self):
        return {"Content-Type": "application/json", "Authorization": "Bearer " + self.key}

    def _format_request(self, path, body):
        if path not in ("/apply-template", "/tokenize"):
            raise ValueError("Unexpected formatting endpoint")
        conn = self.connection(5)
        try:
            conn.request("POST", path, json.dumps(body), self.headers())
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"{path} returned HTTP {response.status}")
            data = response.read(2 * 1024**2 + 1)
            if len(data) > 2 * 1024**2:
                raise ValueError("Oversized formatting response")
            result = json.loads(data, parse_constant=ollama.reject_constant)
            if not isinstance(result, dict) or result.get("error"):
                raise ValueError(f"Invalid {path} response")
            return result
        finally:
            conn.close()

    def count_tokens(self, body):
        prompt = self._format_request("/apply-template", body).get("prompt")
        if not isinstance(prompt, str) or any(m["content"] not in prompt for m in body["messages"]):
            raise ValueError("Template omitted or changed the input")
        if self.plan.get("thinking_case"):
            effort = self.plan["effort"]
            start = f"<|im_start|>system\nReasoning effort is set to {effort}."
            end = "<|im_start|>assistant\n<think>" + ("</think>" if effort == "off" else "")
            if not prompt.startswith(start) or not prompt.rstrip().endswith(end):
                raise RuntimeError(f"Unverified {effort} reasoning template. No chat sent")
        tokens = self._format_request("/tokenize", {
            "content": prompt, "add_special": True, "parse_special": True,
        }).get("tokens")
        if not isinstance(tokens, list) or not tokens or any(type(t) is not int or t < 0 for t in tokens):
            raise ValueError("Invalid local tokenization")
        return len(tokens)

    def idle(self):
        self.check()
        if not self.socket.exists():
            return False
        conn = self.connection(1)
        try:
            conn.request("GET", "/slots", headers=self.headers())
            response = conn.getresponse()
            if response.status == 503:
                return False
            if response.status != 200:
                raise RuntimeError(f"Slot check returned HTTP {response.status}")
            slots = json.loads(response.read(65536), parse_constant=ollama.reject_constant)
            context = self.plan.get("context", CONTEXT)
            if (not isinstance(slots, list) or len(slots) != 1
                    or not isinstance(slots[0], dict) or slots[0].get("n_ctx") != context
                    or slots[0].get("is_processing") is not False):
                raise RuntimeError(f"Expected one idle {context}-token slot")
            return True
        finally:
            conn.close()

    def placement(self):
        logs = self.log.read_text(errors="replace")
        selected = self.plan.get("device", "ROCm0")
        layers = re.search(r"offloaded (\d+)/(\d+) layers to GPU", logs)
        gpu = re.search(rf"\b{selected} model buffer size\s*=\s*([\d.]+) MiB", logs)
        mapped = re.findall(r"CPU_Mapped model buffer size\s*=\s*([\d.]+) MiB", logs)
        if not layers or not int(layers[1]) or not gpu or not mapped:
            raise RuntimeError(f"Cannot verify {selected} and CPU mapping from server.log")
        if int(layers[1]) != min(self.plan["gpu_layers"], int(layers[2])):
            raise RuntimeError("Unexpected GPU layer count. Inspect server.log")
        if not re.search(r"per_layer_token_embd.*lazy read enabled", logs):
            raise RuntimeError("Lazy embedding reads unverified")
        if "fixed_records" in self.plan or self.plan.get("thinking_case"):
            if self.plan.get("thinking_case"):
                expected = "0" if self.plan["effort"] == "off" else "1"
                if re.findall(r"chat template, thinking = (\d+)\b", logs) != [expected]:
                    raise RuntimeError("Unexpected thinking mode in worker log")
            elif not re.search(r"chat template, thinking = 0\b", logs):
                raise RuntimeError("Thinking-off template unverified")
            if (not re.search(r"per_layer_token_embd\.weight \(size = 13428 MiB\) lazy read enabled", logs)
                    or "13428.04" not in mapped or int(layers[2]) != 42):
                raise RuntimeError("Embedding table or layer split differs from the 16K worker")
        if monitor.FAULT.search(logs):
            raise RuntimeError("Server reported a load fault. Inspect server.log")
        context = self.plan.get("context", CONTEXT)
        kv = {}
        for device, size in re.findall(r"\b(CPU|ROCm\d+|Vulkan\d+) KV buffer size\s*=\s*([\d.]+) MiB", logs):
            kv.setdefault(device, []).append(float(size))
        if self.plan.get("experiment") in ("allocation", "workload"):
            logged = re.search(r"n_slots = 1, n_ctx_slot = (\d+)", logs)
            if not logged or int(logged[1]) != context:
                raise RuntimeError("Worker log does not confirm the requested context")
        result = {"context": context, "kv_buffers_mib": kv,
                  "gpu_layers": int(layers[1]), "total_layers": int(layers[2]),
                  "cpu_mapped_mib": list(map(float, mapped)), "lazy_embeddings": True}
        if self.plan.get("backend_test") or self.plan.get("mtp_test"):
            devices = re.findall(r"using device (\S+) \(([^\n]+)", logs)
            buffers = re.findall(r"\b((?:ROCm|Vulkan|CUDA)\d+) model buffer size", logs)
            types = re.findall(r"\b[KV] \((\w+)\):", logs)
            drafting = bool(self.plan.get("draft_max"))
            # The embedded prediction layer can allocate additional K/V buffers.
            if self.plan.get("mtp_test"):
                off = "no implementations specified for speculative decoding" in logs
                active = ("adding speculative implementation 'draft-mtp'" in logs
                          or "creating MTP draft context against the target model" in logs)
                if (active != drafting or off == drafting
                        or not re.search(r"qwen4exp\.nextn_predict_layers\s+u32\s+=\s+1\b", logs)
                        or (drafting and "unused tensor blk.40.nextn." in logs)):
                    raise RuntimeError("Cannot verify requested MTP mode in server.log")
                result.update(mtp_enabled=drafting, kv_types=types)
            if (len(devices) != 1 or devices[0][0] != selected
                    or not re.match(r"AMD Radeon RX 7900 XTX\b", devices[0][1])
                    or any(pci != "0000:03:00.0" for pci in re.findall(r"\b\w{4}:\w\w:\w\w\.\d", devices[0][1]))
                    or buffers != [selected] or set(kv) != {"CPU", selected}
                    or not re.search(r"flash_attn\s*=\s*enabled", logs)
                    or len(types) < 4 or len(types) % 2 or (not drafting and len(types) != 4)
                    or set(types) != {self.plan.get("kv_type", "q8_0")}):
                raise RuntimeError(f"Unverified {selected} placement, Flash Attention or {self.plan.get('kv_type', 'q8_0')} KV")
            result.update(device=selected, gpu_model_mib=float(gpu[1]))
        else:
            result["rocm_model_mib"] = float(gpu[1])
        return result

    def stop(self):
        if self.process is None:
            return
        forced = False
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                forced = True
                self.process.kill()
                self.process.wait(timeout=2)
        self.record.event("worker_exited", pid=self.process.pid, returncode=self.process.returncode)
        if forced:
            raise RuntimeError("Owned llama-server required forced termination")
