"""
agent_runs logging client.

Uses Supabase REST when SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY are set;
otherwise records in-memory / stdout so local QA harnesses work offline.
Service role key must NEVER ship in front-end code (see docs/RESIDENCY.md).
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any

from .pii import mask_pii


@dataclass
class AgentRunRecord:
    agent_id: str
    client_id: str
    trigger_type: str | None = None
    trigger_data: dict | None = None
    prompt_sent: str | None = None
    claude_response: str | None = None  # column name kept for schema compat
    action_taken: str | None = None
    status: str = "success"  # success | failure | partial
    error_message: str | None = None
    tokens_used: int | None = None
    duration_ms: int | None = None
    routed_by: str | None = None
    confidence: float | None = None
    human_review_flag: bool = False
    pii_masked: bool = True
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class NullLogger:
    """In-memory logger used when Supabase isn't configured."""

    def __init__(self) -> None:
        self.records: list[AgentRunRecord] = []

    def write(self, record: AgentRunRecord) -> AgentRunRecord:
        self.records.append(record)
        return record


class AgentRunLogger:
    def __init__(
        self,
        *,
        supabase_url: str | None = None,
        service_role_key: str | None = None,
        echo: bool = False,
    ) -> None:
        self.url = (supabase_url or os.environ.get("SUPABASE_URL") or "").rstrip("/")
        self.key = (
            service_role_key
            or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
            or os.environ.get("SUPABASE_SERVICE_KEY")
            or ""
        )
        self.echo = echo
        self._null = NullLogger()

    @property
    def online(self) -> bool:
        return bool(self.url and self.key)

    def write(
        self,
        *,
        agent_id: str,
        client_id: str,
        status: str,
        prompt_sent: str | None = None,
        model_response: str | None = None,
        trigger_type: str | None = None,
        trigger_data: dict | None = None,
        action_taken: str | None = None,
        error_message: str | None = None,
        tokens_used: int | None = None,
        duration_ms: int | None = None,
        routed_by: str | None = None,
        confidence: float | None = None,
        human_review_flag: bool = False,
        mask: bool = True,
    ) -> AgentRunRecord:
        prompt = mask_pii(prompt_sent) if mask else (prompt_sent or "")
        resp = mask_pii(model_response) if mask else (model_response or "")
        rec = AgentRunRecord(
            agent_id=agent_id,
            client_id=client_id,
            trigger_type=trigger_type,
            trigger_data=trigger_data,
            prompt_sent=prompt,
            claude_response=resp,
            action_taken=action_taken,
            status=status,
            error_message=error_message,
            tokens_used=tokens_used,
            duration_ms=duration_ms,
            routed_by=routed_by,
            confidence=confidence,
            human_review_flag=human_review_flag,
            pii_masked=mask,
        )

        if self.echo:
            print(f"[agent_runs] {rec.agent_id} {rec.status} client={rec.client_id}", file=sys.stderr)

        if not self.online:
            return self._null.write(rec)

        # PostgREST insert
        try:
            import urllib.request

            body = asdict(rec)
            # trigger_data must be JSON-serializable
            payload = json.dumps(body).encode("utf-8")
            req = urllib.request.Request(
                f"{self.url}/rest/v1/agent_runs",
                data=payload,
                method="POST",
                headers={
                    "apikey": self.key,
                    "Authorization": f"Bearer {self.key}",
                    "Content-Type": "application/json",
                    "Prefer": "return=minimal",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp_http:
                _ = resp_http.read()
        except Exception as exc:  # noqa: BLE001 — log path must never crash agent
            rec.error_message = (rec.error_message or "") + f" | log_write_failed: {exc}"
            self._null.write(rec)
        return rec


class Timer:
    def __init__(self) -> None:
        self._t0 = time.perf_counter()

    def ms(self) -> int:
        return int((time.perf_counter() - self._t0) * 1000)
