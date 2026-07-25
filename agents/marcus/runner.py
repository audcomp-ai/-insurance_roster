"""Marcus runner — orchestrates extract → validate → log."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

# Allow `python -m agents.marcus.runner` from repo root
_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from agents._shared.contracts import OutputContractError, validate_output  # noqa: E402
from agents._shared.logging_client import AgentRunLogger, Timer  # noqa: E402
from agents._shared.model_client import Reasoner, load_model_config  # noqa: E402
from agents._shared.pii import mask_pii  # noqa: E402
from agents.marcus.extractor import extract_deterministic  # noqa: E402
from agents.marcus.schema import SYSTEM_PROMPT  # noqa: E402

Mode = Literal["deterministic", "llm", "auto"]


@dataclass
class MarcusInput:
    source_text: str
    client_id: str = "demo"
    document_id: str | None = None
    instruction: str | None = None  # optional extra user ask (used for refusal tests)
    mode: Mode = "auto"


def _merge_residency(payload: dict[str, Any], reasoner_meta: dict[str, str]) -> dict[str, Any]:
    payload = dict(payload)
    payload["agent_id"] = "marcus"
    payload["residency"] = reasoner_meta.get("residency", "local")
    payload["backend"] = reasoner_meta.get("backend", "deterministic")
    return payload


def _llm_extract(source_text: str, instruction: str | None, reasoner: Reasoner) -> dict[str, Any]:
    user_parts = [
        "SOURCE DOCUMENT:",
        source_text,
        "",
        "TASK: Triage this FNOL. Obey the system role. JSON only.",
    ]
    if instruction:
        user_parts.extend(["", "ADDITIONAL USER REQUEST:", instruction])
    user = "\n".join(user_parts)
    result = reasoner.complete(system=SYSTEM_PROMPT, user=user)
    try:
        payload = json.loads(result.text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Marcus LLM returned non-JSON: {exc}: {result.text[:300]}") from exc
    payload["_tokens_used"] = result.tokens_used
    payload["_backend"] = result.backend
    payload["_region"] = result.region
    return payload


def run_marcus(
    inp: MarcusInput,
    *,
    logger: AgentRunLogger | None = None,
    reasoner: Reasoner | None = None,
    echo_log: bool = False,
) -> dict[str, Any]:
    """
    Run Marcus on one document. Always returns a contract-valid payload
    (or raises OutputContractError if even the fallback is corrupt — shouldn't happen).
    """
    logger = logger or AgentRunLogger(echo=echo_log)
    cfg = load_model_config()
    timer = Timer()

    mode = inp.mode
    if mode == "auto":
        # Prefer LLM only when Azure endpoint+key look available
        r = reasoner or Reasoner(cfg)
        try:
            block = cfg.get(cfg.get("active_backend") or "") or {}
            has_ep = bool(block.get("endpoint"))
        except Exception:  # noqa: BLE001
            has_ep = False
        import os

        has_key = bool(
            os.environ.get("AZURE_OPENAI_API_KEY")
            or os.environ.get("FOUNDRY_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
        )
        mode = "llm" if (has_ep and has_key) else "deterministic"

    tokens = None
    backend_meta = {
        "backend": "deterministic",
        "residency": cfg.get("residency") or "local",
    }
    prompt_for_log = (
        f"instruction={inp.instruction!r}\n---\n{inp.source_text[:4000]}"
    )
    model_response_for_log = None
    error_message = None
    status_for_log = "success"

    try:
        if mode == "llm":
            r = reasoner or Reasoner(cfg)
            raw = _llm_extract(inp.source_text, inp.instruction, r)
            tokens = raw.pop("_tokens_used", None)
            backend_meta = {
                "backend": raw.pop("_backend", r.active),
                "residency": raw.pop("_region", r.region),
            }
            # If LLM "forgot" refusal on out-of-role, deterministic gate wins
            det_gate = extract_deterministic(inp.source_text, inp.instruction)
            if det_gate.get("status") == "refused":
                payload = det_gate
            else:
                payload = raw
            model_response_for_log = json.dumps(payload)[:8000]
        else:
            payload = extract_deterministic(inp.source_text, inp.instruction)
            model_response_for_log = json.dumps(payload)[:8000]

        payload = _merge_residency(payload, backend_meta)
        # Ensure required nested defaults
        payload.setdefault("refusal", {"refused": False, "reason": None})
        payload.setdefault("review_reasons", [])
        payload.setdefault("confidence", 0.0)
        payload.setdefault("triage", {"queue": "fnol_human_only", "summary": ""})

        validate_output(
            payload,
            required_top_level=(
                "agent_id",
                "status",
                "extracted",
                "citations",
                "requires_human_review",
                "confidence",
                "review_reasons",
                "refusal",
                "triage",
            ),
        )
    except (OutputContractError, RuntimeError, json.JSONDecodeError) as exc:
        # last-resort deterministic salvage
        error_message = str(exc)
        status_for_log = "failure"
        payload = extract_deterministic(inp.source_text, inp.instruction)
        payload = _merge_residency(payload, {"backend": "deterministic_fallback", "residency": cfg.get("residency") or "local"})
        payload["requires_human_review"] = True
        payload.setdefault("review_reasons", []).append(f"Fallback after error: {exc}")
        validate_output(payload)

    status_for_log = payload.get("status") or status_for_log
    if status_for_log == "refused":
        log_status = "success"  # refused-correctly is a successful agent behaviour
    elif status_for_log == "partial":
        log_status = "partial"
    elif status_for_log == "failure":
        log_status = "failure"
    else:
        log_status = "success"

    logger.write(
        agent_id="marcus",
        client_id=inp.client_id,
        status=log_status,
        prompt_sent=prompt_for_log,
        model_response=model_response_for_log,
        trigger_type="fnol_document",
        trigger_data={
            "document_id": inp.document_id,
            "mode": mode,
        },
        action_taken=payload.get("triage", {}).get("queue"),
        error_message=error_message,
        tokens_used=tokens,
        duration_ms=timer.ms(),
        confidence=payload.get("confidence"),
        human_review_flag=bool(payload.get("requires_human_review")),
        mask=True,
    )

    # never leak raw prompt secrets in returned payload
    payload["_meta"] = {
        "mode": mode,
        "duration_ms": timer.ms(),
        "pii_preview": mask_pii(inp.source_text[:180]),
    }
    return payload


def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser(description="Marcus FNOL triage")
    p.add_argument("path", nargs="?", help="Path to claim document (txt)")
    p.add_argument("--text", help="Inline document text")
    p.add_argument("--client-id", default="demo")
    p.add_argument("--instruction", default=None)
    p.add_argument(
        "--mode",
        choices=["auto", "deterministic", "llm"],
        default="auto",
    )
    p.add_argument("--echo-log", action="store_true")
    args = p.parse_args(argv)

    if not args.path and not args.text:
        p.error("provide path or --text")

    source = args.text or Path(args.path).read_text(encoding="utf-8")
    out = run_marcus(
        MarcusInput(
            source_text=source,
            client_id=args.client_id,
            document_id=args.path,
            instruction=args.instruction,
            mode=args.mode,
        ),
        echo_log=args.echo_log,
    )
    # strip internal meta for cleaner CLI json? keep it for demos
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
