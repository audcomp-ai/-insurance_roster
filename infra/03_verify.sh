#!/usr/bin/env bash
# Phase 0 verification gate. Prints a pass/fail table. Provisions nothing.
set -uo pipefail

REGION="canadaeast"
RG="rg-insurance-roster-cae"
FOUNDRY="insroster-foundry-cae"
STORAGE="insrosterblobcae"
KV="insroster-kv-cae"
OPENAI_DEPLOYMENT="reasoner-cae"

pass=0; fail=0
check() { # desc, condition-cmd
  if eval "$2" >/dev/null 2>&1; then echo "  [PASS] $1"; pass=$((pass+1));
  else echo "  [FAIL] $1"; fail=$((fail+1)); fi
}

echo "== PHASE 0 VERIFICATION GATE =="

echo "-- region: everything in ${REGION} --"
check "resource group in ${REGION}"      "[[ \$(az group show -n $RG --query location -o tsv) == $REGION ]]"
check "Foundry account in ${REGION}"     "[[ \$(az cognitiveservices account show -n $FOUNDRY -g $RG --query location -o tsv) == $REGION ]]"
check "Storage in ${REGION}"             "[[ \$(az storage account show -n $STORAGE -g $RG --query primaryLocation -o tsv) == $REGION ]]"
check "Key Vault in ${REGION}"           "[[ \$(az keyvault show -n $KV -g $RG --query location -o tsv) == $REGION ]]"

echo "-- reasoning deployment --"
check "deployment ${OPENAI_DEPLOYMENT} live" \
  "az cognitiveservices account deployment show -n $FOUNDRY -g $RG --deployment-name $OPENAI_DEPLOYMENT"
SKU=$(az cognitiveservices account deployment show -n $FOUNDRY -g $RG --deployment-name $OPENAI_DEPLOYMENT --query sku.name -o tsv 2>/dev/null || echo "?")
echo "        deployment SKU = ${SKU}  (Standard=in-Canada, GlobalStandard=may leave Canada)"

echo "-- blob containers --"
for c in claims policies underwriting test-docs; do
  check "container ${c}" "az storage container show --name $c --account-name $STORAGE --auth-mode login"
done

echo "-- secrets hygiene (service role key must NOT be in repo) --"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if grep -rInE "service_role|SUPABASE_SERVICE" "$REPO_ROOT" --include='*.*' \
   --exclude-dir=.git 2>/dev/null | grep -vE "\.example|README|\.md|03_verify\.sh" | grep -q .; then
  echo "  [FAIL] possible service role key committed to repo"; fail=$((fail+1))
else
  echo "  [PASS] no service role key found in repo"; pass=$((pass+1))
fi

echo ""
echo "MANUAL checks (not scriptable here):"
echo "  [ ] Supabase project region is Canadian (print it in the dashboard)"
echo "  [ ] Ran the RLS self-test in 02_supabase_schema.sql; cross-client SELECT = 0 rows"
echo "  [ ] Supabase service role key stored in Key Vault ($KV), not in repo/front-end"
echo ""
echo "RESULT: ${pass} pass / ${fail} fail (auto-checked). Clear manual items before Phase 1."
[[ $fail -eq 0 ]] || exit 1
