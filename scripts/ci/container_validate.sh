#!/bin/sh
# Build the shared API/worker image and inspect runtime separation.
# Does not start a provider-backed worker and does not publish the image.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
IMAGE=${CONTRACTIQ_CI_IMAGE:-contractiq:ci}

docker build -t "$IMAGE" -f Dockerfile .

user=$(docker image inspect "$IMAGE" --format '{{.Config.User}}')
if [ "$user" != "10001:10001" ]; then
  echo "Image user is $user, expected 10001:10001" >&2
  exit 1
fi

# The image metadata must not contain a provider key assignment.
if docker image inspect "$IMAGE" --format '{{json .Config.Env}}' | grep -q 'OPENROUTER_API_KEY='; then
  echo "Image environment contains a provider key assignment" >&2
  exit 1
fi

api_id=$(docker run -d --rm \
  --user 10001:10001 \
  --read-only \
  --tmpfs /tmp:mode=1777,size=67108864 \
  -e CONTRACTIQ_DATA_DIR=/tmp/contractiq \
  -e CONTRACTIQ_SERVING_BUDGET_USD=1 \
  -e HOME=/tmp \
  "$IMAGE" \
  python -m uvicorn contractiq.api.main:create_app --factory --host 127.0.0.1 --port 8000)

cleanup() {
  docker stop "$api_id" >/dev/null 2>&1 || true
}
trap cleanup EXIT

ok=0
i=0
while [ "$i" -lt 20 ]; do
  if docker exec "$api_id" /opt/venv/bin/python -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=2)' >/dev/null 2>&1; then
    ok=1
    break
  fi
  i=$((i + 1))
  sleep 1
done
if [ "$ok" -ne 1 ]; then
  echo "API health check failed" >&2
  docker logs "$api_id" >&2 || true
  exit 1
fi

if docker exec "$api_id" /opt/venv/bin/python -c 'import os,sys; sys.exit(0 if not os.environ.get("OPENROUTER_API_KEY") else 1)'; then
  echo "API container has no provider key."
else
  echo "API container received a provider key" >&2
  exit 1
fi

set +e
docker run --rm \
  --user 10001:10001 \
  --read-only \
  --tmpfs /tmp:mode=1777,size=67108864 \
  -e CONTRACTIQ_DATA_DIR=/tmp/contractiq \
  -e CONTRACTIQ_SERVING_BUDGET_USD=1 \
  -e HOME=/tmp \
  "$IMAGE" \
  python -m contractiq.api.worker --once
worker_status=$?
set -e
if [ "$worker_status" -eq 0 ]; then
  echo "Worker started without a provider key" >&2
  exit 1
fi
echo "Worker refused to start without a provider key."
echo "Container validation passed."
