"""Fixed loopback metadata requests only. Direct HTTP ignores proxy settings."""

import hashlib
import http.client
import json
import re
from typing import NamedTuple

from .profile import CONTEXT, DIGEST, DIGEST_PREFIX, MODEL

MAX_BYTES = 8 * 1024 * 1024


class Target(NamedTuple):
    model: str
    digest: str
    context: int


DEFAULT_TARGET = Target(MODEL, DIGEST, CONTEXT)


def metadata(path, *, model=MODEL):
    if path not in ("/api/version", "/api/tags", "/api/show", "/api/ps"):
        raise ValueError("Unsupported metadata path")
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=4)
    try:
        if path == "/api/show":
            connection.request("POST", path, json.dumps({"model": model}),
                               {"Content-Type": "application/json"})
        else:
            connection.request("GET", path)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"{path} HTTP {response.status}")
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError(f"{path} response too large")
        result = json.loads(raw, parse_constant=reject_constant)
        if not isinstance(result, dict) or result.get("error"):
            raise ValueError(f"{path} invalid metadata")
        return result
    finally:
        connection.close()


def reject_constant(value):
    raise ValueError("Non-finite JSON number in metadata")


def models(path):
    rows = metadata(path).get("models")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"{path} invalid model list")
    return rows


def check_local(row, model=MODEL):
    if any(row.get(key) for key in ("remote_host", "remote_model", "remote", "cloud")):
        raise ValueError("Remote model metadata refused")
    if any(row[key] != model for key in ("model", "name") if key in row):
        raise ValueError("Conflicting model names")


def describe(show, tag, observed, blockers):
    check_local(show)
    info = show.get("model_info") or {}
    arch = info.get("general.architecture")
    limit = info.get(f"{arch}.context_length") if arch else None
    template = show.get("template")
    capabilities = show.get("capabilities")
    quant = (show.get("details") or {}).get("quantization_level")
    tag_quant = (tag.get("details") or {}).get("quantization_level")
    thinking = show.get("thinking") or {}
    values = thinking.get("values") if isinstance(thinking, dict) else None

    observed.update(architecture=arch, context_limit=limit, weight_quantization=quant,
                    capabilities=capabilities, thinking_values=values, template_sha256=None)
    if isinstance(template, str) and template.strip():
        observed["template_sha256"] = hashlib.sha256(template.encode()).hexdigest()
    else:
        blockers.append("Missing model template")
    if not isinstance(quant, str) or not quant.strip() or (tag_quant and tag_quant != quant):
        blockers.append("Missing or conflicting weight quantization")
    if type(limit) is not int or limit < CONTEXT:
        blockers.append("Unverified or insufficient advertised context")
    if not isinstance(capabilities, list) or "completion" not in capabilities:
        blockers.append("Completion capability unverified")
    if not isinstance(values, list) or not any(value is False for value in values):
        blockers.append("Proposed think=false unverified. Review advertised thinking.values")


def inventory(blockers):
    observed = {"target": MODEL, "expected_prefix": DIGEST_PREFIX, "digest": None,
                "prefix_matches": None, "loaded_count": None}
    try:
        version = metadata("/api/version").get("version")
        if not isinstance(version, str) or not version.strip():
            raise ValueError("Missing Ollama version")
        observed["version"] = version
        matches = [row for row in models("/api/tags")
                   if MODEL in (row.get("model"), row.get("name"))]
        if len(matches) != 1:
            raise ValueError("Expected one exact local tag")
        tag = matches[0]
        check_local(tag)
        digest = tag.get("digest")
        if not isinstance(digest, str) or not re.fullmatch(r"(sha256:)?[0-9a-f]{64}", digest):
            raise ValueError("Invalid full SHA-256 digest")
        observed.update(digest=digest, size_bytes=tag.get("size"),
                        prefix_matches=digest.removeprefix("sha256:").startswith(DIGEST_PREFIX))
        if not observed["prefix_matches"]:
            raise ValueError("Digest prefix mismatch. Reconcile the installed build")
        if digest.removeprefix("sha256:") != DIGEST:
            raise ValueError("Full digest differs from the Phase 0 build")
        describe(metadata("/api/show"), tag, observed, blockers)
        loaded = models("/api/ps")
        observed["loaded_count"] = len(loaded)
        if loaded:
            blockers.append("Ollama already has a loaded model")
    except (OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeError,
            RecursionError, AttributeError) as exc:
        blockers.append(f"Metadata unavailable or malformed ({type(exc).__name__})")
    except ValueError as exc:
        blockers.append(str(exc))
    return observed
