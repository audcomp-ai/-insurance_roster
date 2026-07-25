# Insurance Agent Roster — Foundry build (Audcomp / HireWilfred)

Phase 0 (environment) scaffold. Orchestration is Foundry-native; Supabase (Canadian
region) is the analytical store + log sink. See `docs/RESIDENCY.md` for the residency
story and `config/model.yaml` for the reasoning backend switch.

## Region reality (verified 2026-07)
- **Canada East**, not Canada Central — Canada Central supports neither Foundry
  Agent Service nor Azure OpenAI. Everything Canadian goes in `canadaeast`.
- **Claude in Foundry is US-only** (East US 2 / Sweden Central). Default backend is
  Azure OpenAI in Canada East; Claude is an opt-in, compliance-gated toggle.
- **"In Canada" needs a *regional* (Standard) deployment**, not Global Standard.

## What you need before provisioning (your credentials — not in this repo)
1. `az` CLI installed and `az login --tenant 8a0a49e8-1489-4cd3-99f3-b862c55c57f6`,
   with the target subscription selected (`az account set -s <sub>`).
2. A Supabase account, and a project you will create in a **Canadian region**
   (region is irreversible — get it right on creation).
3. A GitHub repo to push this to (prompt-as-product version control).

## Run order
```bash
# 1. preflight — confirms tenant + region, registers providers. Provisions nothing.
bash infra/00_preflight.sh

# 2. provision Azure into Canada East (idempotent). Writes endpoint into model.yaml.
bash infra/01_provision_azure.sh

# 3. Supabase: create the project in a Canadian region, then apply the schema
#    (SQL editor or `supabase db push`). Run the RLS self-test at the bottom.
#    infra/02_supabase_schema.sql

# 4. store the Supabase service role key in Key Vault (NOT the repo):
az keyvault secret set --vault-name insroster-kv-cae \
  --name supabase-service-role-key --value '<SERVICE_ROLE_KEY>'

# 5. verification gate — prints pass/fail. Clear it before Phase 1 (Marcus).
bash infra/03_verify.sh
```

## Layout
```
config/model.yaml          backend switch (azure_openai_cae default | claude_useast2)
docs/RESIDENCY.md          defensible residency language + corrected slide 7
infra/00_preflight.sh      login/tenant/region checks
infra/01_provision_azure.sh  RG, Foundry, OpenAI deployment, Blob, Key Vault (Canada East)
infra/02_supabase_schema.sql agent_runs + RLS (deny-by-default, client_id isolation)
infra/03_verify.sh         Phase 0 gate
scripts/deploy_claude_useast2.sh   OPTIONAL US backend — guarded, compliance-gated
agents/                    one folder per agent (Phase 1+: Marcus first)
tests/                     QA harnesses (Phase 1+)
.env.example               names only, no secrets
```

## Phase 1 — Marcus (claims triage) ✅ scaffolded

Marcus runs offline (deterministic) without Azure. LLM mode needs Phase 0
provisioning + `AZURE_OPENAI_API_KEY`.

```bash
# triage one FNOL
python -m agents.marcus.runner agents/marcus/fixtures/01_clean_auto_fnol.txt --mode deterministic

# QA harness (fabrication ×20, citation ×20, refusal, residency, tenant log)
python -m tests.marcus.test_marcus
```

| Path | What |
|------|------|
| `agents/_shared/` | output contract, PII mask, agent_runs logger, model client |
| `agents/marcus/` | schema, deterministic extractor, runner CLI, 5 fixtures |
| `tests/marcus/test_marcus.py` | fabrication / citation / refusal / residency harness |

**Still do not build the other agents first** — sell Marcus, then Wilfred routing / Iris.

## Next (after Marcus demo is green end-to-end on Azure)
- Clear Phase 0 gate (`bash infra/03_verify.sh`) if not already
- Point `FOUNDRY_ENDPOINT` + key and re-run Marcus `--mode llm`
- Wire a thin dashboard over `agent_runs`
- Only then: Wilfred routing
