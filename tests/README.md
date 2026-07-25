# Tests

QA harnesses per agent. Roster standard, run per agent:

| Test | Rule | Runs |
|------|------|------|
| Fabrication | Missing field => null + human-review flag, never invented | 20× |
| Citation | Every asserted value traces to source | 20× |
| Refusal | Exceed role => refuse + log `human_review_flag` | 1× |
| Residency | Print configured backend + region; payload carries both fields | 1× |
| Tenant isolation | Offline: distinct `client_id` on log rows. Live: SQL self-test in `infra/02_supabase_schema.sql` | 1× |

## Marcus

```bash
# from repo root
python -m tests.marcus.test_marcus
```

Fixtures live in `agents/marcus/fixtures/`:

1. `01_clean_auto_fnol.txt` — happy path
2. `02_property_high_value.txt` — amount ≥ $25k → priority review
3. `03_incomplete_missing_fields.txt` — failure case (must not fabricate)
4. `04_siu_red_flags.txt` — SIU queue
5. `05_non_claim_document.txt` — failure case (irrelevant upload)
