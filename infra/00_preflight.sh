#!/usr/bin/env bash
# Phase 0 preflight — confirm context, don't assume it. Provisions nothing.
set -euo pipefail

EXPECTED_TENANT="8a0a49e8-1489-4cd3-99f3-b862c55c57f6"
REGION="canadaeast"

echo "== Azure login state =="
if ! az account show >/dev/null 2>&1; then
  echo "FAIL: not logged in. Run:  az login --tenant ${EXPECTED_TENANT}"
  exit 1
fi

SUB_ID=$(az account show --query id -o tsv)
TENANT_ID=$(az account show --query tenantId -o tsv)
echo "Subscription: ${SUB_ID}"
echo "Tenant:       ${TENANT_ID}"

if [[ "${TENANT_ID}" != "${EXPECTED_TENANT}" ]]; then
  echo "STOP: logged into tenant ${TENANT_ID}, expected ${EXPECTED_TENANT}."
  echo "      Re-run:  az login --tenant ${EXPECTED_TENANT}"
  exit 1
fi

echo "== Region check: ${REGION} enabled for this subscription? =="
if az account list-locations --query "[?name=='${REGION}'].name" -o tsv | grep -q "${REGION}"; then
  echo "OK: ${REGION} available."
else
  echo "STOP: ${REGION} not available on this subscription. Ask before proceeding."
  exit 1
fi

echo "== Resource providers (register if needed) =="
for ns in Microsoft.CognitiveServices Microsoft.Storage Microsoft.KeyVault; do
  state=$(az provider show -n "$ns" --query registrationState -o tsv 2>/dev/null || echo "NotRegistered")
  echo "  ${ns}: ${state}"
  if [[ "$state" != "Registered" ]]; then
    echo "    registering ${ns}..."
    az provider register -n "$ns" >/dev/null
  fi
done

echo "PREFLIGHT PASS. Safe to run 01_provision_azure.sh"
