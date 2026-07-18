#!/usr/bin/env bash
# Phase 0 — provision Azure into Canada East. Idempotent: safe to re-run.
# Provisions: resource group, Foundry (AI Services) account + managed identity,
# Azure OpenAI deployment (default Canadian reasoner), Blob storage + containers,
# Key Vault. Does NOT create the Claude/US deployment (see scripts/deploy_claude_useast2.sh).
set -euo pipefail

# ---- names (edit prefix if you like; keep region = canadaeast) ----------------
REGION="canadaeast"
RG="rg-insurance-roster-cae"
FOUNDRY="insroster-foundry-cae"
STORAGE="insrosterblobcae"          # 3-24 lowercase alnum, globally unique — adjust if taken
KV="insroster-kv-cae"               # globally unique — adjust if taken
OPENAI_MODEL="gpt-4.1-mini"         # see config/model.yaml notes on residency vs model
OPENAI_MODEL_VERSION="2025-04-14"
OPENAI_DEPLOYMENT="reasoner-cae"
OPENAI_SKU="Standard"               # Standard (regional, in-Canada) | GlobalStandard
OPENAI_CAPACITY="20"                # TPM in thousands; tune to quota
TAGS="project=insurance-roster client=audcomp env=dev residency=canada-east"

echo "== Resource group =="
az group create -n "$RG" -l "$REGION" --tags $TAGS -o none
echo "  $RG"

echo "== Foundry / AI Services account (+ system-assigned identity) =="
if ! az cognitiveservices account show -n "$FOUNDRY" -g "$RG" >/dev/null 2>&1; then
  az cognitiveservices account create \
    -n "$FOUNDRY" -g "$RG" -l "$REGION" \
    --kind AIServices --sku S0 \
    --custom-domain "$FOUNDRY" \
    --assign-identity \
    --tags $TAGS -o none
fi
FOUNDRY_ENDPOINT=$(az cognitiveservices account show -n "$FOUNDRY" -g "$RG" --query properties.endpoint -o tsv)
echo "  endpoint: $FOUNDRY_ENDPOINT"

echo "== Azure OpenAI model deployment: $OPENAI_DEPLOYMENT ($OPENAI_MODEL / $OPENAI_SKU) =="
if ! az cognitiveservices account deployment show -n "$FOUNDRY" -g "$RG" --deployment-name "$OPENAI_DEPLOYMENT" >/dev/null 2>&1; then
  az cognitiveservices account deployment create \
    -n "$FOUNDRY" -g "$RG" \
    --deployment-name "$OPENAI_DEPLOYMENT" \
    --model-name "$OPENAI_MODEL" \
    --model-version "$OPENAI_MODEL_VERSION" \
    --model-format OpenAI \
    --sku-name "$OPENAI_SKU" --sku-capacity "$OPENAI_CAPACITY" -o none || {
      echo "WARN: deployment failed. If '$OPENAI_SKU' regional isn't available for"
      echo "      '$OPENAI_MODEL' in $REGION, either pick a model that supports a"
      echo "      regional deployment, or set OPENAI_SKU=GlobalStandard and ACCEPT"
      echo "      that inference may leave Canada (record it in config/model.yaml)."
      exit 1
    }
fi
if [[ "$OPENAI_SKU" == "GlobalStandard" ]]; then
  echo "  !! GlobalStandard: inference is NOT guaranteed to stay in Canada. Disclose it."
fi

echo "== Blob storage (Canada East) + containers =="
if ! az storage account show -n "$STORAGE" -g "$RG" >/dev/null 2>&1; then
  az storage account create \
    -n "$STORAGE" -g "$RG" -l "$REGION" \
    --sku Standard_LRS --kind StorageV2 \
    --min-tls-version TLS1_2 \
    --allow-blob-public-access false \
    --tags $TAGS -o none
fi
# soft delete for blobs
az storage account blob-service-properties update \
  --account-name "$STORAGE" -g "$RG" \
  --enable-delete-retention true --delete-retention-days 14 -o none || true
for c in claims policies underwriting test-docs; do
  az storage container create --name "$c" --account-name "$STORAGE" \
    --auth-mode login -o none 2>/dev/null || true
  echo "  container: $c"
done

echo "== Key Vault (holds Supabase service role key — never the repo) =="
if ! az keyvault show -n "$KV" -g "$RG" >/dev/null 2>&1; then
  az keyvault create -n "$KV" -g "$RG" -l "$REGION" \
    --enable-rbac-authorization true --tags $TAGS -o none
fi
echo "  vault: $KV"
echo "  (store secrets AFTER creating Supabase, e.g.:"
echo "     az keyvault secret set --vault-name $KV --name supabase-service-role-key --value <KEY>)"

# ---- write endpoint back into config/model.yaml -------------------------------
CFG="$(dirname "$0")/../config/model.yaml"
if [[ -f "$CFG" ]]; then
  python3 - "$CFG" "$FOUNDRY_ENDPOINT" <<'PY'
import sys, re
cfg, ep = sys.argv[1], sys.argv[2]
s = open(cfg).read()
s = re.sub(r'(azure_openai_cae:\n(?:.*\n)*?\s+endpoint:\s*).*', r'\g<1>%s' % ep, s, count=1)
open(cfg, "w").write(s)
print("  wrote endpoint into config/model.yaml")
PY
fi

echo "AZURE PROVISION DONE. Next: apply infra/02_supabase_schema.sql, then run 03_verify.sh"
