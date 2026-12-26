"""Phase 0 · Inspect the local service, desktop and pinned model without loading it."""

from datetime import datetime, timezone
import http.client
import sys
from uuid import uuid4

from . import desktop, llama, monitor, ollama
from .profile import CONTEXT, RESIDENT_BUILD, RESIDENT_OLLAMA, WORKER_CONTEXTS, llama_preview


def preflight(engine="ollama", weights="installed", *, context=CONTEXT, verified=None, device=None):
    blockers, warnings = [], []
    extra = {}
    service = desktop.service(blockers)
    model = None
    if service["verified_listener"]:
        if engine == "llama.cpp" and weights != "installed":
            try:
                model = {"loaded_count": len(ollama.models("/api/ps"))}
                if model["loaded_count"]:
                    blockers.append("Ollama already has a loaded model")
            except (OSError, ValueError, http.client.HTTPException) as error:
                blockers.append(f"Ollama idle check failed: {error}")
        else:
            model = ollama.inventory(blockers)
    if engine == "llama.cpp":
        if service["settings"].get("OLLAMA_NO_CLOUD") != "1":
            blockers.append("Local-only Ollama configuration unverified")
        if weights == "installed" and (model or {}).get("weight_quantization") != "Q4_K_M":
            blockers.append("Installed Q4_K_M weights unverified")
        if context in WORKER_CONTEXTS:
            limit = (model or {}).get("context_limit")
            if type(limit) is not int or limit < context:
                blockers.append(f"Cannot confirm advertised support for {context} tokens")
        if not blockers:
            extra["journal_advisories"] = []
            extra["journal_faults"] = monitor.screen_journal(blockers, extra["journal_advisories"])
        if blockers:
            extra["llama.cpp"] = {"weights": weights, "skipped": "Blocked before file verification"}
        else:
            plan = llama_preview(weights, context=context)
            if (context == 65536 and weights == "installed" and device is None
                    and model.get("version") == RESIDENT_OLLAMA):
                plan["runtime_build"] = RESIDENT_BUILD
            if device is not None:
                plan.update(backend_test=True, device=device)
                print("Verifying ROCm and Vulkan on the RX 7900 XTX.", file=sys.stderr, flush=True)
            if verified is None:
                print("Checking runtime and model SHA-256 on disk. Allow 1–3 minutes. No model loaded.",
                      file=sys.stderr, flush=True)
                extra["llama.cpp"] = llama.inventory(blockers, plan)
                for scan in extra["llama.cpp"].get("model_scans", {}).values():
                    if "peak_psi_full_avg10_pct" in scan:
                        print(f"Scan    {scan['bytes'] / desktop.GIB:.2f} GiB read directly  |  "
                              f"peak memory PSI {scan['peak_psi_full_avg10_pct']:.2f}%",
                              file=sys.stderr, flush=True)
            else:
                print("Rechecking runtime, model file identity and GPU.", file=sys.stderr, flush=True)
                extra["llama.cpp"] = llama.inventory(blockers, plan, verified=verified)
        extra["llama.cpp"]["requested_context"] = context
    host = desktop.snapshot(blockers, warnings, strict=engine == "llama.cpp")
    return {
        **extra,
        "run_id": "preflight-" + uuid4().hex,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "service": service,
        "ollama": model,
        "desktop": host,
        "inventory_blockers": blockers,
        "warnings": warnings,
        "live_enabled": False,
        "pending": ["Live watchdog checks run only inside an explicitly requested smoke test"],
    }
