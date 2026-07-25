"""
Lightweight PII masker for prompts + agent_runs logging.

Mask BEFORE writing prompt_sent / model_response into Supabase.
This is intentionally conservative regex-based masking — good enough for the
Phase 1 demo and the fabrication harness. Tighten before production SIN / health.
"""

from __future__ import annotations

import re
from typing import Iterable

# Order matters: more specific patterns first.
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Canadian SIN: 123-456-789 or 123 456 789
    (re.compile(r"\b\d{3}[-\s]?\d{3}[-\s]?\d{3}\b"), "[SIN]"),
    # Policy / claim ids we treat as sensitive-ish identifiers in logs
    (re.compile(r"\b(?:POL|CLM|FNOL)[-_]?[A-Z0-9]{5,}\b", re.I), "[ID]"),
    # Emails
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[EMAIL]"),
    # NA phones
    (
        re.compile(
            r"\b(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}\b"
        ),
        "[PHONE]",
    ),
    # Dates keep structure but redacting full DOB-looking ones is optional;
    # leave ISO dates alone for triage usefulness in the demo.
    # Dollar amounts stay (claims context).
]


def mask_pii(text: str | None, extra_patterns: Iterable[tuple[str, str]] | None = None) -> str:
    if not text:
        return ""
    out = text
    for pat, repl in _PATTERNS:
        out = pat.sub(repl, out)
    if extra_patterns:
        for pat_s, repl in extra_patterns:
            out = re.sub(pat_s, repl, out)
    return out
