#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV_PYTHON="$ROOT/backend/.venv/bin/python"
SPEC="$ROOT/backend/autolabel_backend.spec"
DIST_DIR="$ROOT/dist"
WORK_DIR="$ROOT/build/pyinstaller"

if [[ ! -x "$VENV_PYTHON" ]]; then
  echo "Backend venv not found. Create it with: python3 -m venv backend/.venv && python -m pip install -r backend/requirements.txt" >&2
  exit 1
fi

echo "Installing PyInstaller in backend venv..."
"$VENV_PYTHON" -m pip install --constraint "$ROOT/backend/constraints.txt" "pyinstaller==6.22.1" >/dev/null

echo "Building bundled backend (this may take several minutes)..."
"$VENV_PYTHON" -m PyInstaller "$SPEC" --noconfirm --distpath "$DIST_DIR" --workpath "$WORK_DIR"

BACKEND_BIN="$DIST_DIR/autolabel_backend/autolabel_backend"
if [[ ! -f "$BACKEND_BIN" ]]; then
  echo "Expected backend bundle at $BACKEND_BIN" >&2
  exit 1
fi

chmod +x "$BACKEND_BIN"
echo ""
echo "Backend bundle ready:"
echo "  $BACKEND_BIN"
