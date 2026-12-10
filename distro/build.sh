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
# Ollama runtime used to serve the local model. Check the current release before building.
OLLAMA_URL="${OLLAMA_URL:-https://ollama.com/download/ollama-linux-amd64.tgz}"

[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
command -v lb >/dev/null || { echo "install live-build first" >&2; exit 1; }

rm -rf "$WORK" && mkdir -p "$WORK" && cd "$WORK"
lb config \
  --distribution trixie \
  --architectures amd64 \
  --archive-areas "main contrib non-free non-free-firmware" \
  --debian-installer none \
  --bootappend-live "boot=live components quiet splash locales=ar_SA.UTF-8 keyboard-layouts=us,ara" \
  --iso-application "Nour OS" \
  --iso-volume "NOUR_OS" \
  --iso-publisher "Nour OS project" \
  --memtest none

cp -a "$HERE/config/." config/

# AI core source, installed into a venv by the chroot hook.
mkdir -p config/includes.chroot/opt/nour
cp -a "$ROOT/ai-core" config/includes.chroot/opt/nour/ai-core
rm -rf config/includes.chroot/opt/nour/ai-core/tests

# Local model runtime and model weights.
INC=config/includes.chroot
mkdir -p "$INC/usr/local" "$INC/usr/share/ollama/models"
curl -fsSL "$OLLAMA_URL" | tar -xz -C "$INC/usr/local"
OLLAMA_MODELS="$INC/usr/share/ollama/models" OLLAMA_HOST=127.0.0.1:11555 \
  "$INC/usr/local/bin/ollama" serve >/tmp/nour-ollama-build.log 2>&1 &
OLLAMA_PID=$!
trap 'kill $OLLAMA_PID 2>/dev/null || true' EXIT
for _ in $(seq 30); do curl -fs http://127.0.0.1:11555/api/tags >/dev/null && break; sleep 1; done
OLLAMA_HOST=127.0.0.1:11555 "$INC/usr/local/bin/ollama" pull "$NOUR_LOCAL_MODEL"
OLLAMA_HOST=127.0.0.1:11555 "$INC/usr/local/bin/ollama" pull "$NOUR_EMBED_MODEL"
kill $OLLAMA_PID; wait $OLLAMA_PID 2>/dev/null || true
sed -i "s|^model = .*|model = \"$NOUR_LOCAL_MODEL\"|; s|^embed_model = .*|embed_model = \"$NOUR_EMBED_MODEL\"|" "$INC/etc/nour/ai.toml"

lb build
ls -lh "$WORK"/*.iso
