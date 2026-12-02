#!/bin/bash
# Builds "DroidOnMac.app" (native window) and installs it to /Applications.
# Re-run after editing droidonmac.py / index.html / app/*.swift.
set -e
cd "$(dirname "$0")"
APP="DroidOnMac.app"
BUILD="$(mktemp -d)"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp droidonmac.py index.html "$APP/Contents/Resources/"

echo "Compiling…"
# Universal binary: runs on Apple Silicon and Intel Macs
for arch in arm64 x86_64; do
  swiftc -O -target $arch-apple-macos12 -o "$BUILD/DroidOnMac-$arch" app/main.swift -framework Cocoa -framework WebKit
done
lipo -create "$BUILD/DroidOnMac-arm64" "$BUILD/DroidOnMac-x86_64" -output "$APP/Contents/MacOS/DroidOnMac"

echo "Making icon…"
swiftc -o "$BUILD/icon" app/icon.swift -framework Cocoa
"$BUILD/icon" "$BUILD/icon.png"
mkdir -p "$BUILD/AppIcon.iconset"
for s in 16 32 128 256 512; do
  sips -z $s $s "$BUILD/icon.png" --out "$BUILD/AppIcon.iconset/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) "$BUILD/icon.png" --out "$BUILD/AppIcon.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$BUILD/AppIcon.iconset" -o "$APP/Contents/Resources/AppIcon.icns"

cat > "$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>DroidOnMac</string>
  <key>CFBundleDisplayName</key><string>DroidOnMac</string>
  <key>CFBundleIdentifier</key><string>local.droidonmac</string>
  <key>CFBundleExecutable</key><string>DroidOnMac</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0.0</string>
  <key>CFBundleVersion</key><string>2</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
EOF

codesign --force --deep -s - "$APP" 2>/dev/null || true
rm -rf "$BUILD"

if [ "$1" = "--dmg" ]; then
  # Disk image for GitHub releases: the app plus a shortcut to Applications to drag it onto.
  VER=$(/usr/libexec/PlistBuddy -c "Print CFBundleShortVersionString" "$APP/Contents/Info.plist")
  STAGE="$(mktemp -d)"
  cp -R "$APP" "$STAGE/"
  ln -s /Applications "$STAGE/Applications"
  mkdir -p dist
  rm -f "dist/DroidOnMac-$VER.dmg"
  hdiutil create -volname "DroidOnMac" -srcfolder "$STAGE" -ov -format UDZO "dist/DroidOnMac-$VER.dmg" >/dev/null
  rm -rf "$STAGE"
  echo "Built dist/DroidOnMac-$VER.dmg"
  exit 0
fi

rm -rf "/Applications/$APP"
cp -R "$APP" /Applications/
touch "/Applications/$APP"
echo "Installed /Applications/$APP"
