#!/bin/sh
# Secret scan. Findings are redacted. Secret values are never printed.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
GITLEAKS_BIN=${GITLEAKS_BIN:-gitleaks}
CONFIG="$ROOT/.gitleaks.toml"

if ! command -v "$GITLEAKS_BIN" >/dev/null 2>&1 && [ ! -x "$GITLEAKS_BIN" ]; then
  echo "gitleaks is required" >&2
  exit 2
fi

cd "$ROOT"

echo "Checking that private local files are not tracked."
tracked_private=$(git ls-files -- \
  .env \
  docker/staging.env \
  docker/staging.worker.env \
  experiments \
  backups)
if [ -n "$tracked_private" ]; then
  echo "Private or generated paths are tracked:" >&2
  echo "$tracked_private" >&2
  exit 1
fi

# data/manifests/ is sanitized split and checksum metadata. Other data paths stay local.
tracked_data=$(git ls-files -- data)
if [ -n "$tracked_data" ]; then
  unexpected_data=$(printf '%s\n' "$tracked_data" | grep -v '^data/manifests/' || true)
  if [ -n "$unexpected_data" ]; then
    echo "Private or generated data paths are tracked:" >&2
    echo "$unexpected_data" >&2
    exit 1
  fi
fi

tracked_artifacts=$(git ls-files -- '*.sqlite' '*.sqlite3' '*.sqlite-wal' '*.sqlite-shm')
if [ -n "$tracked_artifacts" ]; then
  echo "Database artifacts are tracked:" >&2
  echo "$tracked_artifacts" >&2
  exit 1
fi

# The fictional showcase sample is the only PDF that belongs in Git.
tracked_pdfs=$(git ls-files -- '*.pdf')
if [ -n "$tracked_pdfs" ]; then
  unexpected_pdfs=$(printf '%s\n' "$tracked_pdfs" | grep -v '^demo/fixtures/lumen_harbor_services_agreement.pdf$' || true)
  if [ -n "$unexpected_pdfs" ]; then
    echo "Unexpected PDF artifacts are tracked:" >&2
    echo "$unexpected_pdfs" >&2
    exit 1
  fi
fi

echo "Scanning Git history with redaction."
"$GITLEAKS_BIN" git --redact --no-banner --config "$CONFIG" --exit-code 1

echo "Scanning tracked and unignored working-tree files with redaction."
scan_root=$(mktemp -d)
cleanup() {
  rm -rf "$scan_root"
}
trap cleanup EXIT

git ls-files -co --exclude-standard -z | while IFS= read -r -d '' path; do
  if [ -f "$path" ] && [ ! -L "$path" ]; then
    mkdir -p "$scan_root/$(dirname "$path")"
    cp "$path" "$scan_root/$path"
  fi
done

"$GITLEAKS_BIN" dir --redact --no-banner --config "$CONFIG" --exit-code 1 \
  --gitleaks-ignore-path "$ROOT/.gitleaksignore" \
  "$scan_root"

echo "Secret scan passed."
