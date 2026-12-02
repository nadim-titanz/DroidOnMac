#!/bin/bash
# Builds "Phone Files.app" (native window) and installs it to /Applications.
# Re-run after editing phonefiles.py / index.html / app/*.swift.
set -e
cd "$(dirname "$0")"
APP="Phone Files.app"
BUILD="$(mktemp -d)"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp phonefiles.py index.html "$APP/Contents/Resources/"

echo "Compiling…"
swiftc -O -o "$APP/Contents/MacOS/PhoneFiles" app/main.swift -framework Cocoa -framework WebKit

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
  <key>CFBundleName</key><string>Phone Files</string>
  <key>CFBundleDisplayName</key><string>Phone Files</string>
  <key>CFBundleIdentifier</key><string>local.phonefiles</string>
  <key>CFBundleExecutable</key><string>PhoneFiles</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.1</string>
  <key>CFBundleVersion</key><string>2</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
EOF

codesign --force --deep -s - "$APP" 2>/dev/null || true
rm -rf "$BUILD"

rm -rf "/Applications/$APP"
cp -R "$APP" /Applications/
touch "/Applications/$APP"
echo "Installed /Applications/$APP"
