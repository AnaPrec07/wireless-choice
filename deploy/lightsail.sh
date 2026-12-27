#!/usr/bin/env bash
# Deploy to an Amazon Lightsail container service. THIS COSTS MONEY while the
# service exists (nano is about $7 a month; check current pricing).
# Needs: Docker running, AWS CLI, the lightsailctl plugin, and Lightsail IAM permissions.
# Usage: AWS_PROFILE=<profile> DJANGO_SECRET_KEY=<long random> ./deploy/lightsail.sh
# Remove: aws lightsail delete-container-service --service-name wireless-choice --region us-east-2
set -euo pipefail
cd "$(dirname "$0")/.."
: "${AWS_PROFILE:?set AWS_PROFILE}" "${DJANGO_SECRET_KEY:?set DJANGO_SECRET_KEY}"
SERVICE=wireless-choice
REGION="${AWS_REGION:-us-east-2}"
ls_() { aws lightsail "$@" --region "$REGION"; }

read -r -p "Create or update the billable service '$SERVICE' in $REGION? [y/N] " ok
[[ $ok == y ]] || exit 1

if ! ls_ get-container-services --service-name "$SERVICE" >/dev/null 2>&1; then
  ls_ create-container-service --service-name "$SERVICE" --power nano --scale 1 >/dev/null
  echo "Creating service..."
  until [[ $(ls_ get-container-services --service-name "$SERVICE" \
      --query 'containerServices[0].state' --output text) == READY ]]; do sleep 15; done
fi
host=$(ls_ get-container-services --service-name "$SERVICE" \
  --query 'containerServices[0].url' --output text | sed -E 's#https://##; s#/$##')

docker build --platform linux/amd64 -t wireless-choice web
ls_ push-container-image --service-name "$SERVICE" --label web --image wireless-choice
image=$(ls_ get-container-images --service-name "$SERVICE" \
  --query 'containerImages[0].image' --output text)

# SHOW_SAMPLE_DATA is pinned to false: made-up scores must never go public.
containers=$(HOST="$host" IMAGE="$image" python3 - <<'PY'
import json, os
hosts = [os.environ["HOST"], os.environ.get("DOMAIN", ""), "localhost"]
print(json.dumps({"web": {"image": os.environ["IMAGE"], "ports": {"8000": "HTTP"}, "environment": {
    "DJANGO_SECRET_KEY": os.environ["DJANGO_SECRET_KEY"],
    "DJANGO_ALLOWED_HOSTS": ",".join(h for h in hosts if h),
    "SHOW_SAMPLE_DATA": "false",
    "AMAZON_ASSOCIATE_TAG": os.environ.get("AMAZON_ASSOCIATE_TAG", "")}}}))
PY
)
ls_ create-container-service-deployment --service-name "$SERVICE" --containers "$containers" \
  --public-endpoint '{"containerName":"web","containerPort":8000,"healthCheck":{"path":"/healthz","successCodes":"200-499"}}' >/dev/null
echo "Deploying to https://$host/"
