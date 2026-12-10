#!/usr/bin/env bash
# Builds nour-ai_<version>_all.deb from ai-core/. The same package goes into the ISO and is
# published as the Nour update, so installing and updating take one path.
# Usage: packaging/build-deb.sh OUTDIR
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mkdir -p "$1" && cd "$1" && pwd)"
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$ROOT/ai-core/pyproject.toml")"
STAGE="$(mktemp -d)"; chmod 0755 "$STAGE"
trap 'chmod -R u+w "$STAGE"; find "$STAGE" -mindepth 1 -delete; rmdir "$STAGE"' EXIT

install -d "$STAGE/opt/nour/wheels" "$STAGE/DEBIAN" "$STAGE/usr/share/doc/nour-ai"
# License, in the place Debian keeps every package's license
{ printf 'Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\nUpstream-Name: Nour OS\nSource: https://github.com/aactceo/Aismart\n\nFiles: *\nCopyright: 2026 Ashraf Al Tarawneh (a.altarawneh)\nLicense: Apache-2.0\n On Debian systems the full text is in /usr/share/common-licenses/Apache-2.0.\n\n'; cat "$ROOT/NOTICE"; } > "$STAGE/usr/share/doc/nour-ai/copyright"
# Build the wheel here, once: installing it later needs no build tools and no network.
SRC="$STAGE/src"; cp -a "$ROOT/ai-core" "$SRC"
find "$SRC" \( -name tests -o -name __pycache__ -o -name '*.egg-info' -o -name build \) -prune -exec rm -r {} +
# A throwaway venv: Debian's system Python refuses pip operations (PEP 668).
python3 -m venv "$SRC/.venv"
"$SRC/.venv/bin/pip" wheel --quiet --no-deps --wheel-dir "$STAGE/opt/nour/wheels" "$SRC"
find "$SRC" -mindepth 1 -delete; rmdir "$SRC"
WHEEL="$(cd "$STAGE/opt/nour/wheels" && ls nour_ai-*.whl)"
sed "s/@VERSION@/$VERSION/" "$ROOT/packaging/nour-ai/control" > "$STAGE/DEBIAN/control"
sed "s/@WHEEL@/$WHEEL/" "$ROOT/packaging/nour-ai/postinst" > "$STAGE/DEBIAN/postinst"
install -m 0755 "$ROOT/packaging/nour-ai/postrm" "$STAGE/DEBIAN/"
chmod 0755 "$STAGE/DEBIAN/postinst"
echo "Installed-Size: $(du -sk "$STAGE/opt" "$STAGE/usr" | awk '{s+=$1} END {print s}')" >> "$STAGE/DEBIAN/control"

DEB="$OUT/nour-ai_${VERSION}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$STAGE" "$DEB" >/dev/null
echo "$DEB"
