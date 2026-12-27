#!/usr/bin/env bash
# One-time: governed tags and Unity Catalog domains. Safe to re-run.
# Usage: ./setup_governance.sh <databricks-profile>
set -euo pipefail
export DATABRICKS_CONFIG_PROFILE="${1:?profile name required}"

policy() {  # key, description, comma-separated allowed values
  values=$(python3 -c 'import json,sys;print(json.dumps([{"name":v} for v in sys.argv[1].split(",")]))' "$3")
  if databricks tag-policies get-tag-policy "$1" >/dev/null 2>&1; then
    databricks tag-policies update-tag-policy "$1" values --json "{\"tag_key\":\"$1\",\"values\":$values}" >/dev/null
    echo "tag $1 updated"; return
  fi
  databricks tag-policies create-tag-policy --json "{\"tag_key\":\"$1\",\"description\":\"$2\",\"values\":$values}" >/dev/null
  echo "tag $1 created"
}
policy wc_domain "Wireless Choice business domain" "reference,market,reviews,commerce,serving"
policy wc_layer "Medallion layer" "bronze,silver,gold"
policy wc_data_status "Whether data can be trusted" "sample,unverified,verified"

# Domains are keyed by a governed tag, one tag key per domain.
for d in reference market reviews commerce serving; do
  key="wc_${d}_domain"
  policy "$key" "Membership of the $d domain" "true"
  databricks domains list-domains -o json | grep -q "\"$key\"" && { echo "domain $d exists"; continue; }
  databricks domains create-domain "$key" --subtitle "Wireless Choice $d" >/dev/null && echo "domain $d created"
done
