#!/usr/bin/env bash
# =============================================================================
#  US-RESIDENT BACKEND — DO NOT ENABLE WITHOUT COMPLIANCE SIGN-OFF
# =============================================================================
#  Claude in Microsoft Foundry deploys ONLY in East US 2 / Sweden Central
#  (Global Standard; best case Data Zone Standard = US). Enabling this backend
#  means inference is processed in the US, NOT Canada. Before you run this:
#    1. Get written compliance sign-off for US-resident inference.
#    2. Revise slide 7 / docs/RESIDENCY.md so the residency claim matches reality.
#    3. Flip config/model.yaml: active_backend=claude_useast2, residency=us-east2.
#
#  This script is intentionally guarded. It will refuse unless you export
#  I_UNDERSTAND_US_RESIDENCY=yes.
# =============================================================================
set -euo pipefail

if [[ "${I_UNDERSTAND_US_RESIDENCY:-no}" != "yes" ]]; then
  echo "Refusing: this deploys a US-resident (East US 2) Claude backend."
  echo "Re-run with:  I_UNDERSTAND_US_RESIDENCY=yes bash $0"
  exit 1
fi

REGION="eastus2"
RG="rg-insurance-roster-useast2"          # separate RG — different residency zone
FOUNDRY="insroster-foundry-useast2"
CLAUDE_MODEL="claude-opus-4-8"            # or claude-sonnet-4-6
CLAUDE_DEPLOYMENT="reasoner-claude"
TAGS="project=insurance-roster client=audcomp env=dev residency=us-east2"

az group create -n "$RG" -l "$REGION" --tags $TAGS -o none

if ! az cognitiveservices account show -n "$FOUNDRY" -g "$RG" >/dev/null 2>&1; then
  az cognitiveservices account create -n "$FOUNDRY" -g "$RG" -l "$REGION" \
    --kind AIServices --sku S0 --custom-domain "$FOUNDRY" --assign-identity \
    --tags $TAGS -o none
fi

# NOTE: Claude models require accepting Azure Marketplace terms and selecting an
# industry, and are "Hosted on Azure" (v2) vs "Hosted on Anthropic infra" (v1).
# Portal deploy is the reliable path today (Discover > Models > Claude > Deploy >
# Custom settings). If deploying via CLI, use the marketplace/deployment commands
# for the Anthropic offer; confirm the current model name against the Foundry
# catalog first (claude-opus-4-8 / claude-sonnet-4-6 were current as of 2026-07).
echo "Foundry (US) ready in $REGION. Complete the Claude deployment named"
echo "'$CLAUDE_DEPLOYMENT' (portal: Discover > Models > $CLAUDE_MODEL > Deploy)."
echo "Then set config/model.yaml claude_useast2.deployment/endpoint and enabled=true."
