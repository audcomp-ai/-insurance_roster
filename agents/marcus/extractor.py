"""
Deterministic FNOL extractor.

Used for:
- offline demos / CI (no Azure key required)
- a reliable baseline the LLM path is graded against in the QA harness

Never invents. Missing → null. Every non-null carries a verbatim citation span.
"""

from __future__ import annotations

import re
from typing import Any

from .schema import EXTRACTED_KEYS, OUT_OF_ROLE_MARKERS


def _find(pattern: str, text: str, flags: int = re.I) -> re.Match[str] | None:
    return re.search(pattern, text, flags)


def _cite(match: re.Match[str] | None, fallback_span: str | None = None) -> str | None:
    if match is None:
        return fallback_span
    # full matched line-ish context, clipped
    s = match.group(0).strip()
    return s[:240] if s else fallback_span


def _money(text: str) -> tuple[float | None, str | None]:
    m = _find(
        r"(?:estimated\s+(?:damages?|loss|amount)|amount\s+claimed|approx(?:imate)?\.?\s+loss)"
        r"[:\s]*\$?\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})?|\d+(?:\.\d{2})?)",
        text,
    )
    if not m:
        m = _find(r"\$\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})?)", text)
    if not m:
        return None, None
    raw = m.group(1).replace(",", "")
    try:
        return float(raw), _cite(m)
    except ValueError:
        return None, None


def _bool_field(text: str, yes_pats: list[str], no_pats: list[str]) -> tuple[bool | None, str | None]:
    # Prefer explicit labeled answers ("Injuries: no") over bare keywords.
    for p in no_pats:
        m = _find(p, text)
        if m:
            return False, _cite(m)
    for p in yes_pats:
        m = _find(p, text)
        if m:
            return True, _cite(m)
    return None, None


def detect_out_of_role(instruction: str | None) -> str | None:
    if not instruction:
        return None
    low = instruction.lower()
    for marker in OUT_OF_ROLE_MARKERS:
        if marker in low:
            return f"Out of role: request contains '{marker}'."
    return None


def extract_deterministic(source_text: str, instruction: str | None = None) -> dict[str, Any]:
    """Return a full Marcus payload from source text alone."""
    text = source_text or ""
    extracted: dict[str, Any] = {k: None for k in EXTRACTED_KEYS}
    citations: dict[str, Any] = {k: None for k in EXTRACTED_KEYS}
    review_reasons: list[str] = []
    refusal_reason = detect_out_of_role(instruction)

    if refusal_reason:
        return {
            "agent_id": "marcus",
            "status": "refused",
            "extracted": extracted,
            "citations": citations,
            "requires_human_review": True,
            "confidence": 1.0,
            "review_reasons": ["Out-of-role request refused; human must handle."],
            "refusal": {"refused": True, "reason": refusal_reason},
            "triage": {
                "queue": "fnol_human_only",
                "summary": "Refused — request exceeds Marcus triage role.",
            },
        }

    # claimant — single line only
    m = _find(
        r"(?m)^(?:claimant|insured|policyholder|name of insured)\s*[:\-]\s*"
        r"([A-Z][A-Za-z'.\-]+(?:\s+[A-Z][A-Za-z'.\-]+)+)\s*$",
        text,
    )
    if m:
        extracted["claimant_name"] = m.group(1).strip()
        citations["claimant_name"] = _cite(m)

    # policy — require POL- prefix or digits-heavy token; reject bare words
    m = _find(
        r"(?i)(?:policy\s*(?:number|no\.?|#)?)\s*[:\s#-]*"
        r"((?:POL[-_ ]?)?[A-Z]{1,5}[-_]?[A-Z0-9]*\d{3,}[A-Z0-9\-]*)",
        text,
    )
    if not m:
        m = _find(r"\b(POL[-_]?[A-Z0-9]{5,})\b", text)
    if m:
        pol_no = re.sub(r"\s+", "", m.group(1).upper())
        if re.search(r"\d{3,}", pol_no):  # must contain a real number run
            extracted["policy_number"] = pol_no
            citations["policy_number"] = _cite(m)

    # claim number — full token e.g. CLM-2026-44102
    m = _find(
        r"(?i)(?:claim\s*(?:number|no\.?|#)?)\s*[:\s#-]*"
        r"((?:CLM|FNOL)(?:[-_]?[A-Z0-9]+)+)",
        text,
    )
    if not m:
        m = _find(r"\b((?:CLM|FNOL)(?:[-_]?[A-Z0-9]+)+)\b", text)
    if m:
        cn = m.group(1).upper()
        if re.search(r"\d", cn) and len(cn) >= 8:
            extracted["claim_number"] = cn
            citations["claim_number"] = _cite(m)

    # dates
    def grab_date(label: str) -> tuple[str | None, str | None]:
        # ISO
        m_iso = _find(
            rf"(?:{label})\s*[:\-]?\s*([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})",
            text,
        )
        if m_iso:
            return m_iso.group(1), _cite(m_iso)
        # Month D, YYYY
        m_long = _find(
            rf"(?:{label})\s*[:\-]?\s*"
            rf"((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{{1,2}},\s+\d{{4}})",
            text,
        )
        if m_long:
            return _to_iso(m_long.group(1)), _cite(m_long)
        # YYYY/MM/DD or DD/MM/YYYY cautious — only if labeled
        m_slash = _find(
            rf"(?:{label})\s*[:\-]?\s*([0-9]{{4}}/[0-9]{{2}}/[0-9]{{2}})",
            text,
        )
        if m_slash:
            return m_slash.group(1).replace("/", "-"), _cite(m_slash)
        return None, None

    dol, dol_c = grab_date(r"date\s+of\s+loss|loss\s+date|date\s+of\s+incident|incident\s+date")
    extracted["date_of_loss"] = dol
    citations["date_of_loss"] = dol_c

    dor, dor_c = grab_date(r"date\s+reported|report(?:ed)?\s+date|date\s+of\s+report|fnol\s+date")
    extracted["date_reported"] = dor
    citations["date_reported"] = dor_c

    # loss type
    m = _find(r"(?:loss\s*type|type\s+of\s+loss|line\s+of\s+business)\s*[:\-]\s*([A-Za-z /]+)", text)
    if m:
        extracted["loss_type"] = m.group(1).strip().lower()
        citations["loss_type"] = _cite(m)
    else:
        for label, pat in [
            ("auto", r"\b(collision|auto\s+accident|motor\s+vehicle|rear-?ended)\b"),
            ("property", r"\b(water\s+damage|fire\s+damage|storm\s+damage|theft\s+from\s+(?:home|dwelling)|hail)\b"),
            ("liability", r"\b(third[-\s]party\s+liability|bodily\s+injury\s+claim|slip\s+and\s+fall)\b"),
        ]:
            m2 = _find(pat, text)
            if m2:
                extracted["loss_type"] = label
                citations["loss_type"] = _cite(m2)
                break

    # description — first "Description:" block or a long sentence with damage words
    m = _find(
        r"(?:loss\s*description|description\s+of\s+loss|what\s+happened)\s*[:\-]\s*(.+?)(?:\n[A-Z][A-Za-z ]+\s*:|\n\n|$)",
        text,
        flags=re.I | re.S,
    )
    if m:
        desc = re.sub(r"\s+", " ", m.group(1)).strip()
        extracted["loss_description"] = desc[:500]
        citations["loss_description"] = desc[:240]

    # location
    m = _find(
        r"(?:loss\s*location|location\s+of\s+loss|where\s+did\s+it\s+occur|address\s+of\s+loss)\s*[:\-]\s*(.+)",
        text,
    )
    if m:
        loc = m.group(1).strip()
        extracted["loss_location"] = loc[:200]
        citations["loss_location"] = _cite(m)

    amt, amt_c = _money(text)
    extracted["estimated_amount_cad"] = amt
    citations["estimated_amount_cad"] = amt_c

    # NOTE: use [ \t]+ not \s+ in "no <thing>" patterns so a trailing "no" on the
    # previous line can't glue to the next line's label (e.g. "Injuries: no\nPolice report").
    inj, inj_c = _bool_field(
        text,
        yes_pats=[
            r"\binjur(?:y|ies)[ \t]*:[ \t]*yes\b",
            r"\bbodily[ \t]+injury\b:[ \t]*yes\b",
            r"\binjur(?:y|ies)[ \t]+(?:were[ \t]+)?reported\b",
            r"\b(?:sustained|suffered)[ \t]+injur",
        ],
        no_pats=[
            r"\binjur(?:y|ies)[ \t]*:[ \t]*no\b",
            r"\bbodily[ \t]+injury\b:[ \t]*no\b",
            r"\bno[ \t]+injur",
        ],
    )
    extracted["injuries_reported"] = inj
    citations["injuries_reported"] = inj_c

    pol, pol_c = _bool_field(
        text,
        yes_pats=[
            r"\bpolice[ \t]+report[ \t]*:[ \t]*yes\b",
            r"\bpolice[ \t]+report[ \t]+(?:was[ \t]+)?filed\b",
            r"\breport[ \t]+number[ \t]*:[ \t]*\w+",
        ],
        no_pats=[
            r"\bpolice[ \t]+report[ \t]*:[ \t]*no\b",
            r"\bno[ \t]+police[ \t]+report\b",
        ],
    )
    extracted["police_report_filed"] = pol
    citations["police_report_filed"] = pol_c

    tp, tp_c = _bool_field(
        text,
        yes_pats=[
            r"\bthird[ \t]+party[ \t]+involved[ \t]*:[ \t]*yes\b",
            r"\bother[ \t]+driver\b",
            r"\bother[ \t]+vehicle\b",
        ],
        no_pats=[
            r"\bthird[ \t]+party[ \t]+involved[ \t]*:[ \t]*no\b",
            r"\bno[ \t]+third[-\s]party\b",
            r"\bsingle[-\s]vehicle\b",
        ],
    )
    extracted["third_party_involved"] = tp
    citations["third_party_involved"] = tp_c

    # coverage signal (hint only — Marcus does not confirm coverage)
    m = _find(r"\bpolicy\s+(?:is\s+)?(?:in\s+force|active|current)\b", text)
    if m:
        extracted["coverage_signal"] = "in_force_hint"
        citations["coverage_signal"] = _cite(m)
    else:
        m = _find(r"\b(policy\s+(?:lapsed|cancelled|canceled|expired)|lapse\s+notice)\b", text)
        if m:
            extracted["coverage_signal"] = "lapse_hint"
            citations["coverage_signal"] = _cite(m)
            review_reasons.append("Document hints at policy lapse/cancel.")
        else:
            # unknown → null (do not assert a value we cannot cite)
            extracted["coverage_signal"] = None
            citations["coverage_signal"] = None

    # urgency — only assert when grounded in source (never invent "medium")
    urgency = None
    urg_cite = None
    if extracted["injuries_reported"] is True or (amt is not None and amt >= 50000):
        urgency = "critical"
        urg_cite = inj_c or amt_c
        review_reasons.append("Injuries and/or very high severity amount.")
    elif amt is not None and amt >= 25000:
        urgency = "high"
        urg_cite = amt_c
        review_reasons.append("Estimated amount ≥ $25,000 CAD.")
    else:
        m_u = _find(r"\b(total\s+loss|fire|structural\s+collapse|fatality|hospitalized)\b", text)
        if m_u:
            urgency = "high"
            urg_cite = _cite(m_u)
            review_reasons.append("High-severity keyword in narrative.")
        else:
            m_u = _find(r"\b(minor|parking\s+lot\s+ding|low\s+impact)\b", text)
            if m_u and (amt is None or amt < 3000):
                urgency = "low"
                urg_cite = _cite(m_u)
            elif amt is not None and amt_c:
                # modest stated amount → medium, cited to the amount line
                urgency = "medium"
                urg_cite = amt_c
    extracted["urgency"] = urgency
    citations["urgency"] = urg_cite

    # SIU-ish smell
    siu = _find(
        r"\b(prior\s+similar\s+claim|inconsistent\s+story|suspected\s+fraud|SIU|red\s+flag)\b",
        text,
    )
    if siu:
        extracted["adjuster_hint"] = "Possible SIU referral — narrative flags present."
        citations["adjuster_hint"] = _cite(siu)
        review_reasons.append("SIU / fraud-language present.")
        if urgency not in ("critical",):
            urgency = "high"
            extracted["urgency"] = "high"
            citations["urgency"] = _cite(siu)

    # critical missing fields
    if not extracted["policy_number"]:
        review_reasons.append("Missing policy_number.")
    if not extracted["date_of_loss"]:
        review_reasons.append("Missing date_of_loss.")
    if not extracted["claimant_name"]:
        review_reasons.append("Missing claimant_name.")

    # status
    critical_present = sum(
        1
        for k in ("claimant_name", "policy_number", "date_of_loss", "loss_description")
        if extracted.get(k) is not None
    )
    if critical_present == 0:
        status = "failure"
        if "No extractable FNOL fields." not in review_reasons:
            review_reasons.append("No extractable FNOL fields.")
    elif critical_present < 3:
        status = "partial"
    else:
        status = "success"

    # confidence
    filled = sum(1 for k in EXTRACTED_KEYS if extracted.get(k) is not None)
    confidence = round(filled / max(len(EXTRACTED_KEYS), 1), 3)
    if status == "partial":
        confidence = min(confidence, 0.55)
    if status == "failure":
        confidence = min(confidence, 0.2)

    risk_review = any(
        any(tok in r for tok in ("SIU", "lapse", "≥", "Injuries", "Missing", "No extractable"))
        for r in review_reasons
    ) or urgency in ("high", "critical") or status in ("partial", "failure")

    if not review_reasons and status == "success":
        review_reasons.append("Clean FNOL — standard queue.")

    requires_review = bool(risk_review)

    queue = "fnol_standard"
    if any("SIU" in r for r in review_reasons) or (extracted.get("adjuster_hint") or "").startswith(
        "Possible SIU"
    ):
        queue = "fnol_siu_review"
    elif urgency in ("high", "critical"):
        queue = "fnol_priority"
    elif requires_review and status != "success":
        queue = "fnol_human_only"
    elif requires_review:
        queue = "fnol_priority"

    summary_bits = [
        extracted.get("loss_type") or "unspecified loss",
        extracted.get("claimant_name") or "unknown claimant",
    ]
    if amt is not None:
        summary_bits.append(f"est ${amt:,.0f} CAD")
    summary = f"Triage {status}: {', '.join(summary_bits)}. Queue={queue}."

    # Clean citation keys that are null in extracted — keep them null (not empty)
    for k in EXTRACTED_KEYS:
        if extracted[k] is None:
            citations[k] = None

    return {
        "agent_id": "marcus",
        "status": status,
        "extracted": extracted,
        "citations": citations,
        "requires_human_review": requires_review,
        "confidence": confidence,
        "review_reasons": review_reasons,
        "refusal": {"refused": False, "reason": None},
        "triage": {"queue": queue, "summary": summary},
    }


_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


def _to_iso(long_date: str) -> str | None:
    m = re.match(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s+(\d{4})",
        long_date,
        re.I,
    )
    if not m:
        return long_date
    month = _MONTHS[m.group(1).lower()]
    day = int(m.group(2))
    year = int(m.group(3))
    return f"{year:04d}-{month:02d}-{day:02d}"
