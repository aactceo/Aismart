#!/usr/bin/env bash
# Builds the Nour OS installable ISO. Run as root on Debian 13 (trixie) with live-build installed:
#   apt-get install -y live-build curl zstd && sudo ./build.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
WORK="${WORK:-$HERE/work}"
# The local model shipped inside the ISO so the assistant works with no internet at all.
NOUR_LOCAL_MODEL="${NOUR_LOCAL_MODEL:-qwen2.5:3b}"
# Multilingual embedding model (Arabic + English) for searching the archive by meaning.
NOUR_EMBED_MODEL="${NOUR_EMBED_MODEL:-bge-m3}"
# Ollama runtime used to serve the local model. Set OLLAMA_URL to pin a specific release;
# by default the current release is tried in both archive formats Ollama has published.
OLLAMA_URL="${OLLAMA_URL:-}"

[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
command -v lb >/dev/null || { echo "install live-build first" >&2; exit 1; }

rm -rf "$WORK" && mkdir -p "$WORK" && cd "$WORK"
lb config \
  --distribution trixie \
  --architectures amd64 \
  --archive-areas "main contrib non-free non-free-firmware" \
  --debian-installer none \
  --bootappend-live "boot=live components quiet splash locales=ar_SA.UTF-8 keyboard-layouts=us,ara keyboard-options=grp:alt_shift_toggle" \
  --iso-application "Nour OS" \
  --iso-volume "NOUR_OS" \
  --iso-publisher "Nour OS project" \
  --memtest none

cp -a "$HERE/config/." config/

# Check every listed package against the Debian archive now, not an hour into the build.
# Missing ones are dropped with a warning; many missing means something is wrong: stop.
if [ -f /etc/apt/sources.list.d/debian.sources ]; then
  sed -i 's/^Components: main$/Components: main contrib non-free non-free-firmware/' /etc/apt/sources.list.d/debian.sources
  apt-get update -qq
  missing=()
  for list in config/package-lists/*.list.chroot; do
    for pkg in $(grep -vE '^\s*(#|$)' "$list"); do
      [ -n "$(apt-cache policy "$pkg" 2>/dev/null | awk '/Candidate:/ && $2 != "(none)"')" ] || missing+=("$pkg")
    done
    for pkg in "${missing[@]}"; do sed -i "/^${pkg}\$/d" "$list"; done
  done
  if [ ${#missing[@]} -gt 0 ]; then
    echo "WARNING: not in Debian trixie, left out of the ISO: ${missing[*]}" >&2
    [ ${#missing[@]} -le 3 ] || { echo "ERROR: too many missing packages" >&2; exit 1; }
  fi
fi

# Public keys trusted to sign Nour updates (the private keys never enter this repository).
mkdir -p config/includes.chroot/etc/nour/keys
cp "$HERE"/keys/*.pub config/includes.chroot/etc/nour/keys/ 2>/dev/null || echo "WARNING: no update signing key in distro/keys: Nour updates will be refused"

# AI core source, installed into a venv by the chroot hook.
mkdir -p config/includes.chroot/opt/nour
cp -a "$ROOT/ai-core" config/includes.chroot/opt/nour/ai-core
rm -rf config/includes.chroot/opt/nour/ai-core/tests

# Local model runtime and model weights.
INC=config/includes.chroot
mkdir -p "$INC/usr/local" "$INC/usr/share/ollama/models"
OLLAMA_ARCHIVE="$WORK/ollama-archive"
if [ -n "$OLLAMA_URL" ]; then
  curl -fL --retry 3 -o "$OLLAMA_ARCHIVE" "$OLLAMA_URL"
else
  curl -fL --retry 3 -o "$OLLAMA_ARCHIVE" https://ollama.com/download/ollama-linux-amd64.tar.zst \
    || curl -fL --retry 3 -o "$OLLAMA_ARCHIVE" https://ollama.com/download/ollama-linux-amd64.tgz
fi
tar -xf "$OLLAMA_ARCHIVE" -C "$INC/usr/local"   # GNU tar detects gzip or zstd
rm -f "$OLLAMA_ARCHIVE"
# Office machines run the model on the CPU: drop the GPU runtimes (CUDA/ROCm), over 1 GB.
find "$INC/usr/local/lib/ollama" -mindepth 1 -maxdepth 1 -type d \( -name 'cuda*' -o -name 'rocm*' \) -exec rm -rf {} + 2>/dev/null || true
du -sh "$INC/usr/local/lib/ollama" 2>/dev/null || true
OLLAMA_MODELS="$WORK/$INC/usr/share/ollama/models" OLLAMA_HOST=127.0.0.1:11555 \
  "$INC/usr/local/bin/ollama" serve >/tmp/nour-ollama-build.log 2>&1 &
OLLAMA_PID=$!
trap 'kill $OLLAMA_PID 2>/dev/null || true' EXIT
for _ in $(seq 30); do curl -fs http://127.0.0.1:11555/api/tags >/dev/null && break; sleep 1; done
OLLAMA_HOST=127.0.0.1:11555 "$INC/usr/local/bin/ollama" pull "$NOUR_LOCAL_MODEL"
OLLAMA_HOST=127.0.0.1:11555 "$INC/usr/local/bin/ollama" pull "$NOUR_EMBED_MODEL"
kill $OLLAMA_PID; wait $OLLAMA_PID 2>/dev/null || true
# Only the [local] section's model: the [[cloud]] entries have model lines too.
sed -i "/^\[local\]/,/^\[/ s|^model = .*|model = \"$NOUR_LOCAL_MODEL\"|; s|^embed_model = .*|embed_model = \"$NOUR_EMBED_MODEL\"|" "$INC/etc/nour/ai.toml"

lb build
ISO="$(ls "$WORK"/*.iso | head -1)"
ls -lh "$ISO"

# The models make the live filesystem larger than 4 GiB. Make sure it went into the ISO whole
# (needs ISO level 3); a truncated copy would only fail later, at boot.
if command -v xorriso >/dev/null; then
  want=$(stat -c %s "$WORK/binary/live/filesystem.squashfs")
  got=$(xorriso -indev "$ISO" -find /live/filesystem.squashfs -exec lsdl 2>/dev/null | awk '/filesystem.squashfs/ {print $5; exit}')
  echo "filesystem.squashfs: built $want bytes, in ISO ${got:-missing} bytes"
  [ "$want" = "$got" ] || { echo "ERROR: the live filesystem in the ISO is incomplete; use smaller models (NOUR_LOCAL_MODEL)" >&2; exit 1; }
fi
du -sh "$INC/usr/share/ollama/models"
