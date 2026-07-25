# Agents

One folder per agent. Build order (from the spec): **Marcus → dashboard → Wilfred
routing → Iris → the rest.** Marcus alone is the demo — don't build seven agents
before you've sold one.

## Shared (`_shared/`)

| Module | Role |
|--------|------|
| `contracts.py` | JSON output contract: `requires_human_review`, nulls, citations |
| `pii.py` | Mask SIN/email/phone/ids before `agent_runs` writes |
| `logging_client.py` | Supabase `agent_runs` writer (offline NullLogger fallback) |
| `model_client.py` | Reads `config/model.yaml`; Azure OpenAI CAE or offline |

Every agent: JSON-only output, `requires_human_review` on every schema, `null` for
absent (never a guess), every asserted value cited.

## Marcus (Phase 1 — live)

See `marcus/README.md`. Deterministic extractor runs without Azure; LLM mode
activates when `config/model.yaml` has an endpoint and `AZURE_OPENAI_API_KEY` is set.

```bash
python -m agents.marcus.runner agents/marcus/fixtures/01_clean_auto_fnol.txt --mode deterministic
python -m tests.marcus.test_marcus
```
