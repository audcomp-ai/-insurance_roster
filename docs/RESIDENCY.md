# Data residency — the defensible statement

> Use this language. It survives a compliance officer's first question, which the
> "everything inside your Microsoft tenant boundary" version does not.

## What is true

- **Operational logging** resides in a Canadian-region database (Supabase, which
  runs on **AWS ca-central-1**). Canadian-resident.
- **Documents** (claims, policy, underwriting files) reside in **Azure Blob,
  Canada East**, inside your Azure tenant.
- **Inference** on the default backend runs in **Azure Canada East**.
  - If a **Standard (regional)** deployment is used, inference is processed in
    Canada East.
  - If a **Global Standard** deployment is used, inference **may be processed
    outside Canada**, and that is disclosed rather than hidden.
- The optional **Claude** backend runs in the **US (East US 2)**. It must not be
  enabled for a Canadian-residency engagement without written compliance sign-off.

## What is NOT true (do not say it)

- ❌ "Everything runs inside your Microsoft tenant boundary."
  Supabase is a second provider (AWS ca-central-1). Both are Canadian-resident,
  but they are **not the same tenant**. Say two Canadian providers, not one boundary.
- ❌ "Inference runs in Canada Central." Canada Central supports neither Azure
  OpenAI nor Foundry Agent Service. The Canadian region here is **Canada East**.
- ❌ "No data crosses the border" — only true when the reasoning backend is a
  **regional** Canada East deployment. Under Global Standard, or under the Claude
  backend, inference can leave Canada. Match the sentence to the deployment.

## The corrected slide 7 (copy this)

> All operational and document data resides in Canada. Documents are stored in your
> Azure tenant (Canada East). Operational logging resides in a Canadian-region
> database (AWS ca-central-1). Inference runs in Azure Canada East. Azure and the
> logging database are both Canadian-resident but are separate providers, not a
> single tenant boundary.

## Single-tenant upgrade path (named, not default)

If a prospect's procurement hard-requires single-tenant, Azure-only: swap Supabase
for **Azure Postgres Flexible Server, Canada East** — same `agent_runs` schema, same
dashboard, higher cost and more ops. Keep it as a priced upgrade, not the baseline.
