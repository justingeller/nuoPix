#!/bin/bash
# Builds JGPix for this Mac into desktop/dist/: JGPix.app, the JGPix Player icon, and a disk image with both.
#   pip install pyinstaller, and Node.js, then:  desktop/build-mac.sh
# The same steps as .github/workflows/release.yml, which builds for every computer. Signed ad hoc only: macOS warns
# the first time on another Mac.
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' noupix.py)
"${PYTHON:-python3}" -m PyInstaller --noconfirm noupix.spec

cd desktop
npm ci
CSC_IDENTITY_AUTO_DISCOVERY=false npx electron-builder --mac --publish never
app=$(ls -d dist/mac*/JGPix.app)
find "$app/Contents/Resources/bridge" -type f | while read -r f; do
  if file -b "$f" | grep -q Mach-O; then codesign --force --sign - "$f"; fi
done
codesign --force --deep --sign - "$app"
codesign --verify --deep "$app"

out=dist/JGPix; rm -rf "$out"; mkdir -p "$out"
ditto "$app" "$out/JGPix.app"
player="$out/JGPix Player.app"
osacompile -o "$player" player.applescript
cp ../icons/noupix.icns "$player/Contents/Resources/applet.icns"
rm -f "$player/Contents/Resources/Assets.car"   # it would show AppleScript's own icon
plutil -remove CFBundleIconName "$player/Contents/Info.plist" 2>/dev/null || true
plutil -replace CFBundleIdentifier -string io.github.justingeller.jgpix.player "$player/Contents/Info.plist"
codesign --force --deep --sign - "$player"
ln -s /Applications "$out/Applications"
dmg="dist/JGPix-$version-mac-$(uname -m).dmg"
hdiutil create -quiet -volname JGPix -srcfolder "$out" -ov -format UDZO "$dmg"
echo "Built desktop/$dmg"
