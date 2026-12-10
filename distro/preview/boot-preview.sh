#!/usr/bin/env bash
# Boots a Nour OS ISO in QEMU without any interaction and saves screenshots of the live
# session as it comes up, plus the boot log. Usage: boot-preview.sh ISO OUTDIR [SECONDS...]
# Needs: qemu-system-x86_64, xorriso, python3. Uses KVM when /dev/kvm is usable.
# PREVIEW_LANG=ar (default) or en boots the live session in that language.
set -euo pipefail
ISO="$(realpath "$1")"; OUT="$(realpath -m "$2")"; shift 2  # absolute: qemu -daemonize runs from /
SHOTS=("${@:-60 120 180 270 360 480}")
read -r -a SHOTS <<< "${SHOTS[*]}"
mkdir -p "$OUT"
case "${PREVIEW_LANG:-ar}" in
  en) LOCALE=en_US.UTF-8 ;;
  *)  LOCALE=ar_SA.UTF-8 ;;
esac
TMP="$(mktemp -d)"

# Boot the live kernel directly so no boot menu waits for a key press.
find_in_iso() { xorriso -indev "$ISO" -find /live -type f -name "$1" 2>/dev/null | tr -d "'" | sort | tail -1; }
KERNEL="$(find_in_iso 'vmlinuz*')"; INITRD="$(find_in_iso 'initrd*')"
[ -n "$KERNEL" ] && [ -n "$INITRD" ] || { echo "kernel/initrd not found in ISO" >&2; exit 1; }
xorriso -osirrox on -indev "$ISO" -extract "$KERNEL" "$TMP/vmlinuz" -extract "$INITRD" "$TMP/initrd" >/dev/null 2>&1

ACCEL=(-accel tcg)
if [ -w /dev/kvm ]; then ACCEL=(-enable-kvm -cpu host); echo "using KVM"; else echo "no KVM: software emulation (slow)"; fi

qemu-system-x86_64 "${ACCEL[@]}" -m 6144 -smp 4 \
  -cdrom "$ISO" -kernel "$TMP/vmlinuz" -initrd "$TMP/initrd" \
  -append "boot=live components splash plymouth.ignore-serial-consoles locales=$LOCALE keyboard-layouts=us,ara console=tty0 console=ttyS0,115200 systemd.journald.forward_to_console=1" \
  -vga virtio -display none -nic user \
  -monitor "unix:$TMP/mon,server,nowait" -serial "file:$OUT/boot-serial.log" \
  -daemonize -pidfile "$TMP/qemu.pid"

monitor() {
  python3 - "$TMP/mon" "$1" <<'PY'
import socket, sys, time
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); time.sleep(0.3); s.recv(65536)
s.sendall((sys.argv[2] + "\n").encode()); time.sleep(1.5); s.close()
PY
}

start=$(date +%s)
for t in "${SHOTS[@]}"; do
  now=$(( $(date +%s) - start )); [ "$t" -gt "$now" ] && sleep $(( t - now ))
  name=$(printf "%s/screen-%03ds" "$OUT" "$t")
  monitor "screendump $name.png -f png" || true
  [ -s "$name.png" ] || monitor "screendump $name.ppm" || true
  echo "captured $name"
done
monitor "quit" || kill "$(cat "$TMP/qemu.pid")" 2>/dev/null || true
grep -aE "nour|ollama|Failed|failed" "$OUT/boot-serial.log" | tail -60 > "$OUT/boot-highlights.log" || true
ls -la "$OUT"
