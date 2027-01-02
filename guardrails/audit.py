"""Structured audit entries, stored on the run's trace recorder."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any

from guardrails.authz import Decision
from guardrails.tenancy import TenantContext

logger = logging.getLogger("guardrails.audit")
_file_lock = threading.Lock()


def hash_args(args: Any) -> str:
    """SHA-256 of the canonical JSON form, so raw arguments stay out of the log."""
    canonical = json.dumps(args if args is not None else {}, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def record_audit(
    context: TenantContext | None,
    tool: str,
    args: Any,
    decision: Decision,
    latency_ms: float,
    status: str,
) -> dict[str, Any]:
    # Imported here because reliability.executor imports this module.
    from reliability.tracing import get_recorder, redact

    entry = redact({
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "tenant_id": context.tenant_id if context else None,
        "user_id": context.user_id if context else None,
        "tool": tool,
        "args_hash": hash_args(args),
        "decision": decision.verdict,
        "reason": decision.reason,
        "latency_ms": latency_ms,
        "status": status,
    })
    get_recorder().record_audit(entry)
    line = json.dumps(entry)
    logger.info(line)
    path = os.getenv("AUDIT_LOG_PATH", "").strip()
    if path:
        with _file_lock, open(path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    return entry
