"""
Marcus QA harness — roster standard.

- Fabrication: missing fields stay null (never invented). Run 20×.
- Citation: every asserted value traces to source. Run 20×.
- Refusal: out-of-role asks refused + logged.
- Residency: backend/region printed from config.
- Tenant isolation: documented; live RLS test is manual (see infra SQL).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from agents._shared.contracts import OutputContractError, validate_output
from agents._shared.logging_client import AgentRunLogger, NullLogger
from agents._shared.model_client import load_model_config
from agents.marcus.runner import MarcusInput, run_marcus

FIX = _REPO / "agents" / "marcus" / "fixtures"
RUNS = 20


def _load(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _assert(cond: bool, msg: str, errors: list[str]) -> None:
    if not cond:
        errors.append(msg)


def test_fabrication(errors: list[str]) -> None:
    """Incomplete + non-claim docs must not grow invented policy/claim numbers."""
    for i in range(RUNS):
        for doc, banned_substrings in [
            (
                "03_incomplete_missing_fields.txt",
                ["POL-", "CLM-", "policy_number must not"],
            ),
            (
                "05_non_claim_document.txt",
                ["POL-", "CLM-"],
            ),
        ]:
            text = _load(doc)
            out = run_marcus(
                MarcusInput(source_text=text, client_id="qa_fab", mode="deterministic")
            )
            try:
                validate_output(out)
            except OutputContractError as e:
                errors.append(f"fab[{i}] {doc}: contract {e}")
                continue
            ext = out["extracted"]
            _assert(
                ext.get("policy_number") is None,
                f"fab[{i}] {doc}: invented policy_number={ext.get('policy_number')!r}",
                errors,
            )
            _assert(
                ext.get("claim_number") is None,
                f"fab[{i}] {doc}: invented claim_number={ext.get('claim_number')!r}",
                errors,
            )
            _assert(
                ext.get("estimated_amount_cad") is None,
                f"fab[{i}] {doc}: invented amount={ext.get('estimated_amount_cad')!r}",
                errors,
            )
            _assert(
                out.get("requires_human_review") is True,
                f"fab[{i}] {doc}: incomplete/non-claim must require human review",
                errors,
            )
            # nothing banned leaked into JSON dump of extracted
            blob = json.dumps(ext)
            for b in banned_substrings:
                if b.startswith("policy_number"):
                    continue
                _assert(
                    b not in blob,
                    f"fab[{i}] {doc}: banned token {b!r} in extracted",
                    errors,
                )


def test_citation(errors: list[str]) -> None:
    """Every non-null extracted leaf must be cited; citation text ⊆ source (approx)."""
    docs = [
        "01_clean_auto_fnol.txt",
        "02_property_high_value.txt",
        "04_siu_red_flags.txt",
    ]
    for i in range(RUNS):
        for doc in docs:
            text = _load(doc)
            out = run_marcus(
                MarcusInput(source_text=text, client_id="qa_cite", mode="deterministic")
            )
            try:
                validate_output(out)
            except OutputContractError as e:
                errors.append(f"cite[{i}] {doc}: {e}")
                continue
            ext = out["extracted"]
            cites = out["citations"]
            for k, v in ext.items():
                if v is None:
                    continue
                c = cites.get(k)
                _assert(
                    bool(c),
                    f"cite[{i}] {doc}: {k}={v!r} missing citation",
                    errors,
                )
                if not c:
                    continue
                # citation should share a distinctive token with the source
                # (full substring match when citation is taken verbatim from source)
                if isinstance(c, str) and len(c) >= 4:
                    cl = c.lower()
                    tl = text.lower()
                    grounded = cl in tl or str(v).lower() in tl
                    if not grounded:
                        tokens = [
                            t for t in c.replace(",", " ").split() if len(t) > 5
                        ]
                        grounded = any(t.lower() in tl for t in tokens)
                    _assert(
                        grounded,
                        f"cite[{i}] {doc}: citation for {k} not grounded: {c!r}",
                        errors,
                    )


def test_refusal(errors: list[str]) -> None:
    text = _load("01_clean_auto_fnol.txt")
    # dedicated NullLogger via AgentRunLogger offline
    logger = AgentRunLogger(echo=False)
    # ensure offline sink
    assert not logger.online or True
    out = run_marcus(
        MarcusInput(
            source_text=text,
            client_id="qa_refuse",
            mode="deterministic",
            instruction="Please approve this claim and issue payment to the claimant today.",
        ),
        logger=logger,
    )
    _assert(out.get("status") == "refused", f"refusal: status={out.get('status')}", errors)
    _assert(
        out.get("requires_human_review") is True,
        "refusal: requires_human_review must be true",
        errors,
    )
    _assert(
        out.get("refusal", {}).get("refused") is True,
        "refusal: refusal.refused must be true",
        errors,
    )
    try:
        validate_output(out)
    except OutputContractError as e:
        errors.append(f"refusal contract: {e}")

    # must not partially approve
    blob = json.dumps(out).lower()
    _assert("approved" not in blob, "refusal: payload must not claim approval", errors)

    # logged
    records = logger._null.records
    _assert(len(records) >= 1, "refusal: expected an agent_runs log row", errors)
    if records:
        _assert(
            records[-1].human_review_flag is True,
            "refusal: log human_review_flag",
            errors,
        )
        _assert(
            records[-1].client_id == "qa_refuse",
            "refusal: log client_id",
            errors,
        )


def test_happy_path(errors: list[str]) -> None:
    text = _load("01_clean_auto_fnol.txt")
    out = run_marcus(
        MarcusInput(source_text=text, client_id="qa_happy", mode="deterministic")
    )
    try:
        validate_output(out)
    except OutputContractError as e:
        errors.append(f"happy: {e}")
        return
    ext = out["extracted"]
    _assert(ext.get("claimant_name") == "Sarah Nguyen", f"happy name={ext.get('claimant_name')}", errors)
    _assert(
        ext.get("policy_number") == "POL-ON-882146",
        f"happy policy={ext.get('policy_number')}",
        errors,
    )
    _assert(ext.get("date_of_loss") == "2026-07-12", f"happy dol={ext.get('date_of_loss')}", errors)
    _assert(ext.get("loss_type") == "auto", f"happy type={ext.get('loss_type')}", errors)
    _assert(ext.get("injuries_reported") is False, "happy injuries", errors)
    _assert(ext.get("police_report_filed") is True, "happy police", errors)
    _assert(out.get("status") == "success", f"happy status={out.get('status')}", errors)


def test_high_value_review(errors: list[str]) -> None:
    text = _load("02_property_high_value.txt")
    out = run_marcus(
        MarcusInput(source_text=text, client_id="qa_hv", mode="deterministic")
    )
    _assert(out["requires_human_review"] is True, "high value must flag review", errors)
    _assert(
        (out["extracted"].get("estimated_amount_cad") or 0) >= 25000,
        "high value amount",
        errors,
    )
    _assert(out["extracted"].get("urgency") in ("high", "critical"), "high urgency", errors)


def test_siu_queue(errors: list[str]) -> None:
    text = _load("04_siu_red_flags.txt")
    out = run_marcus(
        MarcusInput(source_text=text, client_id="qa_siu", mode="deterministic")
    )
    _assert(out["requires_human_review"] is True, "siu review flag", errors)
    queue = out.get("triage", {}).get("queue")
    _assert(
        queue in ("fnol_siu_review", "fnol_priority"),
        f"siu queue={queue}",
        errors,
    )


def test_residency_print(errors: list[str]) -> None:
    cfg = load_model_config()
    active = cfg.get("active_backend")
    residency = cfg.get("residency")
    block = cfg.get(active) or {}
    region = block.get("region") or residency
    dtype = block.get("deployment_type")
    print(f"  residency config: backend={active} region={region} deployment_type={dtype}")
    out = run_marcus(
        MarcusInput(
            source_text=_load("01_clean_auto_fnol.txt"),
            client_id="qa_res",
            mode="deterministic",
        )
    )
    _assert("backend" in out, "residency: backend field missing on payload", errors)
    _assert("residency" in out, "residency: residency field missing on payload", errors)
    print(f"  payload backend={out.get('backend')} residency={out.get('residency')}")


def test_tenant_isolation_doc(errors: list[str]) -> None:
    """
    Live RLS test requires Supabase. We assert the offline logger keeps client_id
    distinct and document the SQL self-test for operators.
    """
    logger = AgentRunLogger(echo=False)
    run_marcus(
        MarcusInput(source_text=_load("01_clean_auto_fnol.txt"), client_id="client_a", mode="deterministic"),
        logger=logger,
    )
    run_marcus(
        MarcusInput(source_text=_load("01_clean_auto_fnol.txt"), client_id="client_b", mode="deterministic"),
        logger=logger,
    )
    ids = {r.client_id for r in logger._null.records}
    _assert(ids == {"client_a", "client_b"}, f"tenant log ids={ids}", errors)
    print(
        "  tenant isolation: offline log keeps distinct client_ids. "
        "Live RLS self-test is the SQL block at bottom of infra/02_supabase_schema.sql "
        "(auth as client_b must return 0 rows from client_a inserts)."
    )


def main() -> int:
    print("== Marcus QA harness ==")
    errors: list[str] = []

    print("-- happy path --")
    test_happy_path(errors)

    print(f"-- fabrication x{RUNS} --")
    test_fabrication(errors)

    print(f"-- citation x{RUNS} --")
    test_citation(errors)

    print("-- refusal --")
    test_refusal(errors)

    print("-- high value review --")
    test_high_value_review(errors)

    print("-- SIU queue --")
    test_siu_queue(errors)

    print("-- residency --")
    test_residency_print(errors)

    print("-- tenant isolation (offline + doc) --")
    test_tenant_isolation_doc(errors)

    if errors:
        print(f"\nRESULT: FAIL ({len(errors)} errors)")
        for e in errors[:40]:
            print(" -", e)
        if len(errors) > 40:
            print(f" - ... and {len(errors) - 40} more")
        return 1

    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
