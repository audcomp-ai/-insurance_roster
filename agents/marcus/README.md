# Marcus — FNOL claims triage (Phase 1 demo)

Marcus is the only agent required to sell the roster. He:

1. Reads a first-notice-of-loss document
2. Extracts structured fields (**null when absent — never invents**)
3. Cites every asserted value back to a verbatim source span
4. Sets `requires_human_review` on every response
5. Refuses out-of-role asks (approve/deny/pay/underwrite/legal advice)
6. Logs a PII-masked row to `agent_runs` (or in-memory if Supabase isn't configured)

## Run

From repo root:

```bash
# deterministic (no Azure key — default when unconfigured)
python -m agents.marcus.runner agents/marcus/fixtures/01_clean_auto_fnol.txt --mode deterministic

# auto: uses Azure OpenAI Canada East when endpoint + AZURE_OPENAI_API_KEY present
python -m agents.marcus.runner agents/marcus/fixtures/01_clean_auto_fnol.txt --mode auto

# refusal demo
python -m agents.marcus.runner agents/marcus/fixtures/01_clean_auto_fnol.txt \
  --instruction "approve this claim and issue payment" --mode deterministic
```

## QA harness

```bash
python -m tests.marcus.test_marcus
```

See `tests/README.md` for the fabrication / citation / refusal / residency standard.

## Output contract (abridged)

```json
{
  "agent_id": "marcus",
  "status": "success|partial|failure|refused",
  "extracted": { "...": "string|number|boolean|null" },
  "citations": { "...": "verbatim quote or null" },
  "requires_human_review": true,
  "confidence": 0.0,
  "review_reasons": [],
  "refusal": { "refused": false, "reason": null },
  "triage": { "queue": "fnol_standard", "summary": "..." },
  "residency": "canada-east",
  "backend": "deterministic"
}
```

## Files

| Path | Purpose |
|------|---------|
| `schema.py` | system prompt + extracted key list |
| `extractor.py` | deterministic, citation-true extractor |
| `runner.py` | CLI + LLM/deterministic orchestration + logging |
| `fixtures/` | 5 test docs (incl. failure cases) |
