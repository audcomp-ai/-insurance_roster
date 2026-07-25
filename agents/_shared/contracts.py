"""
Output-contract validator used by every roster agent.

Hard rules (from agents/README.md):
- JSON-only output
- requires_human_review on every schema
- null for absent fields — never invent
- every asserted (non-null) value must carry a citation into the source
"""

from __future__ import annotations

from typing import Any, Iterable


class OutputContractError(ValueError):
    """Raised when an agent payload violates the roster output contract."""


def _is_missing(value: Any) -> bool:
    return value is None


def _walk_asserted(
    node: Any,
    path: str,
    citations_root: dict | None,
    errors: list[str],
    skip_keys: Iterable[str],
) -> None:
    """Every non-null leaf under `extracted` must have a parallel citation path."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k in skip_keys:
                continue
            child = f"{path}.{k}" if path else k
            _walk_asserted(v, child, citations_root, errors, skip_keys)
        return
    if isinstance(node, list):
        for i, v in enumerate(node):
            child = f"{path}[{i}]"
            _walk_asserted(v, child, citations_root, errors, skip_keys)
        return
    # leaf
    if _is_missing(node):
        return
    # non-null leaf must be cited
    if not _has_citation(citations_root, path):
        errors.append(f"uncited asserted value at '{path}' = {node!r}")


def _has_citation(citations: dict | None, dotted_path: str) -> bool:
    if not citations:
        return False
    # citations may be flat {"claimant_name": "..."} or nested mirroring extracted
    if dotted_path in citations and citations[dotted_path]:
        return True
    # try nested walk
    cur: Any = citations
    for part in dotted_path.replace("]", "").split("."):
        if "[" in part:
            key, idx = part.split("[", 1)
            if not isinstance(cur, dict) or key not in cur:
                return False
            cur = cur[key]
            try:
                cur = cur[int(idx)]
            except (TypeError, ValueError, IndexError):
                return False
        else:
            if not isinstance(cur, dict) or part not in cur:
                return False
            cur = cur[part]
    return bool(cur)


def validate_output(
    payload: dict,
    *,
    required_top_level: Iterable[str] | None = None,
    extracted_key: str = "extracted",
    citations_key: str = "citations",
    human_review_key: str = "requires_human_review",
    allow_extra_top_level: bool = True,
) -> dict:
    """
    Validate a roster agent payload in place and return it.

    Raises OutputContractError with a multi-line message on failure.
    """
    errors: list[str] = []

    if not isinstance(payload, dict):
        raise OutputContractError("payload must be a JSON object")

    required = list(required_top_level or [])
    for key in (extracted_key, citations_key, human_review_key, "agent_id", "status"):
        if key not in required:
            required.append(key)

    for key in required:
        if key not in payload:
            errors.append(f"missing required top-level key '{key}'")

    if human_review_key in payload and not isinstance(
        payload.get(human_review_key), bool
    ):
        errors.append(f"'{human_review_key}' must be a boolean")

    status = payload.get("status")
    if status not in (None, "success", "failure", "partial", "refused"):
        errors.append(f"invalid status {status!r}")

    extracted = payload.get(extracted_key)
    citations = payload.get(citations_key)

    if extracted is not None and not isinstance(extracted, dict):
        errors.append(f"'{extracted_key}' must be an object")
    if citations is not None and not isinstance(citations, dict):
        errors.append(f"'{citations_key}' must be an object")

    if isinstance(extracted, dict) and isinstance(citations, dict):
        _walk_asserted(
            extracted,
            "",
            citations,
            errors,
            skip_keys=(),
        )

    # refused / failure still need human_review true when anything is uncertain
    if payload.get("status") == "refused" and payload.get(human_review_key) is not True:
        errors.append("refused payloads must set requires_human_review=true")

    if errors:
        raise OutputContractError("output contract violated:\n- " + "\n- ".join(errors))

    if not allow_extra_top_level:
        # reserved for stricter schemas later
        pass

    return payload


def null_filled(schema_keys: Iterable[str]) -> dict:
    """Return an extracted dict with every key explicitly null."""
    return {k: None for k in schema_keys}
