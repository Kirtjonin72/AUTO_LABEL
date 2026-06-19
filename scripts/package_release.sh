#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP_NAME="AUTOLABEL"
STAGING="$ROOT/release/staging-macos"
FLUTTER_APP="$ROOT/frontend/build/macos/Build/Products/Release/autolabel.app"
BACKEND_BUNDLE="$ROOT/dist/autolabel_backend"
RESOURCES="$FLUTTER_APP/Contents/Resources"
DMG_OUT="$ROOT/release/${APP_NAME}-macOS.dmg"

SkipBackend=false
SkipFlutter=false
SkipAudit=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-backend) SkipBackend=true ;;
    --skip-flutter) SkipFlutter=true ;;
    --skip-audit) SkipAudit=true ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
  shift
done

echo "=== AUTOLABEL release staging (macOS) ==="
rm -rf "$STAGING"
mkdir -p "$STAGING"

if [[ "$SkipBackend" != true ]]; then
  bash "$ROOT/scripts/build_backend.sh"
fi

if [[ "$SkipFlutter" != true ]]; then
  echo "Building Flutter macOS release..."
  (cd "$ROOT/frontend" && flutter build macos --release)
fi

if [[ ! -d "$FLUTTER_APP" ]]; then
  echo "Flutter app not found at $FLUTTER_APP" >&2
  exit 1
fi

echo "Copying Flutter .app bundle..."
cp -R "$FLUTTER_APP" "$STAGING/"

APP_RESOURCES="$STAGING/autolabel.app/Contents/Resources"
MACOS_BIN="$STAGING/autolabel.app/Contents/MacOS"

if [[ ! -d "$BACKEND_BUNDLE" ]]; then
  echo "Backend bundle not found at $BACKEND_BUNDLE" >&2
  exit 1
fi

echo "Copying bundled backend into .app Resources..."
cp -R "$BACKEND_BUNDLE" "$APP_RESOURCES/autolabel_backend"

echo "Copying licenses..."
mkdir -p "$APP_RESOURCES/licenses"
cp -R "$ROOT/licenses/"* "$APP_RESOURCES/licenses/"

cp "$ROOT/installer/CLIENT_README.txt" "$APP_RESOURCES/CLIENT_README.txt"

if [[ "$SkipAudit" != true ]]; then
  bash "$ROOT/scripts/audit_release.sh" "$STAGING"
fi

echo "Creating DMG..."
rm -f "$DMG_OUT"
mkdir -p "$ROOT/release"
hdiutil create -volname "$APP_NAME" -srcfolder "$STAGING/autolabel.app" -ov -format UDZO "$DMG_OUT"

echo ""
echo "DMG ready: $DMG_OUT"
echo ""
echo "Optional code signing (requires Apple Developer ID):"
echo "  codesign --deep --force --sign \"Developer ID Application: ...\" \"$STAGING/autolabel.app\""
