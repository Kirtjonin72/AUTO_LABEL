#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STAGING="${1:-$ROOT/release/staging-macos}"

if [[ ! -d "$STAGING" ]]; then
  echo "Staging path not found: $STAGING" >&2
  exit 1
fi

issues=0

add_issue() {
  echo "  - $1" >&2
  issues=$((issues + 1))
}

echo "Auditing release staging: $STAGING"

for name in .env instructions.md README.md .git user_data checkpoints; do
  if [[ -e "$STAGING/$name" ]]; then
    add_issue "Forbidden path present: $name"
  fi
done

while IFS= read -r -d '' file; do
  case "$file" in
    */autolabel_backend/_internal/*|*/autolabel_backend/*/_internal/*) continue ;;
    *.pt|*.pth|*.onnx|*.safetensors)
      add_issue "Model weight bundled in release: $file"
      ;;
  esac
done < <(find "$STAGING" -type f \( -name '*.pt' -o -name '*.pth' -o -name '*.onnx' -o -name '*.safetensors' \) -print0)

while IFS= read -r -d '' file; do
  case "$file" in
    */autolabel_backend/_internal/*) continue ;;
  esac
  if grep -qE '@gmail\.com|@hotmail\.com|HF_TOKEN=|OPENVERSE_CLIENT_SECRET=|C:\\Users\\Miguel|exampleuser@example\.com' "$file" 2>/dev/null; then
    add_issue "Secret pattern found in $file"
  fi
done < <(find "$STAGING" -type f \( -name '*.txt' -o -name '*.md' -o -name '*.json' -o -name '*.xml' -o -name '*.html' \) -print0)

if [[ "$issues" -gt 0 ]]; then
  echo ""
  echo "AUDIT FAILED ($issues issue(s))"
  exit 1
fi

echo "Audit passed."
