"""One private llama.cpp worker using the local Ollama distribution's HIP libraries."""

import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess
import time

from . import monitor, ollama
from .profile import CONTEXT, RUNTIME, SERVER

LIB = Path(SERVER).parent
HIP = LIB / "rocm_v7_2"
ENV = {
    "PATH": "/usr/bin:/bin",
    "LD_LIBRARY_PATH": f"{LIB}:{HIP}",
    "GGML_BACKEND_PATH": str(HIP / "libggml-hip.so"),
}


def identity(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing regular file {path}")
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def fingerprint(path, info):
    before = identity(path)
    with path.open("rb") as file:
        # Keep the integrity scan from promoting the entire model in the file cache.
        if hasattr(os, "POSIX_FADV_NOREUSE"):
            os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_NOREUSE)
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    if identity(path) != before:
        raise ValueError(f"File changed while hashing {path}")
    info["files"][str(path)] = before
    return digest


def inventory(blockers, plan):
    info = {"weights": plan["weights"], "runtime_sha256": {}, "gguf_sha256": {}, "files": {}}
    try:
        for path in (Path(SERVER), LIB / "libllama-server-impl.so", HIP / "libggml-hip.so"):
            info["runtime_sha256"][path.name] = fingerprint(path, info)
        if info["runtime_sha256"] != RUNTIME:
            raise ValueError("Installed llama.cpp or ROCm build changed. Review before running")
        for option in ("--version", "--list-devices"):
            proc = subprocess.run(["/usr/bin/setpriv", "--pdeathsig", "KILL", SERVER,
                                   "--offline", option], env=ENV, check=True, timeout=15,
                                  text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            info[option[2:]] = proc.stdout.strip()
        if not re.search(r"^\s*ROCm0:\s+AMD Radeon RX 7900 XTX\b", info["list-devices"], re.M):
            blockers.append("Cannot verify RX 7900 XTX as ROCm0")
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        blockers.append(f"llama.cpp discovery failed: {error}")
    for name, expected in plan["gguf_sha256"].items():
        try:
            actual = fingerprint(Path(name), info)
            info["gguf_sha256"][name] = actual
            if actual != expected:
                blockers.append(f"SHA-256 mismatch for {name}")
        except (ValueError, OSError) as error:
            blockers.append(str(error))
    return info


def verify_files(info, plan):
    if (info.get("weights") != plan["weights"] or info.get("gguf_sha256") != plan["gguf_sha256"]
            or info.get("runtime_sha256") != RUNTIME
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
        args = [arg.replace("{run_dir}", str(self.record.path)) for arg in self.plan["command"]]
        self.record.event("load_started", command=args)
        self.start_time = time.monotonic()
        with self.log.open("xb") as log:
            self.process = subprocess.Popen(
                ["/usr/bin/setpriv", "--pdeathsig", "KILL", *args],
                env={**ENV, "LLAMA_API_KEY": self.key}, stdin=subprocess.DEVNULL,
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
        if not isinstance(prompt, str) or body["messages"][0]["content"] not in prompt:
            raise ValueError("Template omitted or changed the incident log")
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
        layers = re.search(r"offloaded (\d+)/(\d+) layers to GPU", logs)
        gpu = re.search(r"ROCm0 model buffer size\s*=\s*([\d.]+) MiB", logs)
        mapped = re.findall(r"CPU_Mapped model buffer size\s*=\s*([\d.]+) MiB", logs)
        if not layers or not int(layers[1]) or not gpu or not mapped:
            raise RuntimeError("Cannot verify ROCm and CPU mapping from server.log")
        if int(layers[1]) != min(self.plan["gpu_layers"], int(layers[2])):
            raise RuntimeError("Unexpected GPU layer count. Inspect server.log")
        if not re.search(r"per_layer_token_embd.*lazy read enabled", logs):
            raise RuntimeError("Lazy embedding reads unverified")
        if monitor.FAULT.search(logs):
            raise RuntimeError("Server reported a load fault. Inspect server.log")
        context = self.plan.get("context", CONTEXT)
        kv = {}
        for device, size in re.findall(r"(CPU|ROCm0) KV buffer size\s*=\s*([\d.]+) MiB", logs):
            kv.setdefault(device, []).append(float(size))
        if self.plan.get("experiment") in ("allocation", "workload"):
            logged = re.search(r"n_slots = 1, n_ctx_slot = (\d+)", logs)
            if not logged or int(logged[1]) != context:
                raise RuntimeError("Worker log does not confirm the requested context")
        return {"context": context, "kv_buffers_mib": kv,
                "gpu_layers": int(layers[1]), "total_layers": int(layers[2]),
                "rocm_model_mib": float(gpu[1]), "cpu_mapped_mib": list(map(float, mapped)),
                "lazy_embeddings": True}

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
