#!/usr/bin/env bash
# Debian package and AppImage from the PyInstaller folder build.
#
# PyInstaller gives us a self-contained folder: the interpreter, Qt, OpenCV, ffmpeg and the
# app, needing nothing from the distribution but a handful of X and GL libraries that every
# desktop already has. So neither package compiles anything - they are two ways of wrapping
# the same folder, one for people who want it installed and one for people who want a single
# file they can run from wherever they downloaded it.
set -euo pipefail

VERSION="${1:-$(python3 -c 'import re,sys; sys.stdout.write(re.search(chr(34)+"([^"+chr(34)+"]+)"+chr(34), open("ipsc/__init__.py").read()).group(1))')}"
ARCH="${ARCH:-amd64}"
APP="IPSC Shot Analyzer"
SLUG="ipsc-shot-analyzer"
DIST="dist/$APP"
OUT="dist"

[ -d "$DIST" ] || { echo "no $DIST - run PyInstaller first" >&2; exit 1; }

# ---------------------------------------------------------------- shared tree
stage() {                       # stage <root> <prefix-for-the-app-folder>
    local root="$1" where="$2"
    rm -rf "$root"
    mkdir -p "$root/$where" "$root/usr/bin" "$root/usr/share/applications" \
             "$root/usr/share/icons/hicolor/256x256/apps"
    cp -a "$DIST/." "$root/$where/"
    mv "$root/$where/$APP" "$root/$where/$SLUG"
    cp packaging/linux.desktop "$root/usr/share/applications/$SLUG.desktop"
    cp assets/icon.png "$root/usr/share/icons/hicolor/256x256/apps/$SLUG.png"
}

# ---------------------------------------------------------------- .deb
DEB="$OUT/${SLUG}_${VERSION}_${ARCH}.deb"
stage build/deb "opt/$SLUG"
mkdir -p build/deb/DEBIAN
ln -sf "/opt/$SLUG/$SLUG" "build/deb/usr/bin/$SLUG"
SIZE=$(du -sk build/deb | cut -f1)
cat > build/deb/DEBIAN/control <<EOF
Package: $SLUG
Version: $VERSION
Section: video
Priority: optional
Architecture: $ARCH
Installed-Size: $SIZE
Depends: libc6, libgl1, libegl1, libfontconfig1, libfreetype6, libdbus-1-3, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render-util0, libxcb-shape0, libxcb-xinerama0, libxcb-xkb1
Recommends: libportaudio2
Maintainer: AleksTudz <noreply@users.noreply.github.com>
Homepage: https://github.com/AleksTudz/IPSC-Shot-Analyzer
Description: Shot timing and video overlay for practical shooting
 Reads the start signal and every shot from a stage video's own sound, works out
 split times and hit factor, follows the shooter through the stage and renders it
 all back over the footage as an overlay.
 .
 Everything the app needs is bundled; sound output needs libportaudio2, without
 which the app runs silently.
EOF
# Qt and the bundled libraries are already stripped where it matters, and dpkg's own
# compression on 800 MB of shared objects is where the time goes: xz at its lowest useful
# setting is a fraction of the time for a few per cent of the size.
dpkg-deb --build --root-owner-group -Zxz -z1 build/deb "$DEB" >/dev/null
echo "deb: $DEB ($(du -h "$DEB" | cut -f1))"

# ---------------------------------------------------------------- AppImage
if ! command -v appimagetool >/dev/null 2>&1 && [ ! -x build/appimagetool ]; then
    echo "appimagetool not found - skipping the AppImage" >&2
    exit 0
fi
TOOL="$(command -v appimagetool || echo build/appimagetool)"
stage build/AppDir "usr/lib/$SLUG"
ln -sf "../lib/$SLUG/$SLUG" "build/AppDir/usr/bin/$SLUG"
cp packaging/linux.desktop "build/AppDir/$SLUG.desktop"
cp assets/icon.png "build/AppDir/$SLUG.png"
cat > build/AppDir/AppRun <<EOF
#!/bin/sh
HERE="\$(dirname "\$(readlink -f "\$0")")"
export PATH="\$HERE/usr/bin:\$PATH"
exec "\$HERE/usr/lib/$SLUG/$SLUG" "\$@"
EOF
chmod +x build/AppDir/AppRun
IMG="$OUT/${APP// /-}-${VERSION}-x86_64.AppImage"
ARCH=x86_64 "$TOOL" --no-appstream build/AppDir "$IMG" >/dev/null 2>&1
echo "appimage: $IMG ($(du -h "$IMG" | cut -f1))"
