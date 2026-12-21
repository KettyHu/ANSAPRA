#!/bin/sh
# ANSAPRA Cloudflare Tunnel helper (run on the ECS as root, via Baota terminal).
# 1) installs cloudflared (GitHub release, fetched through gh-proxy)
# 2) reads the tunnel token from the Cloudflare dashboard and installs it as a systemd service
# Safe to re-run: it re-installs the service with the token you paste.
set -u

VER=2026.12.2
BIN=/usr/local/bin/cloudflared
URL="https://gh-proxy.com/https://github.com/cloudflare/cloudflared/releases/download/$VER/cloudflared-linux-amd64"

if [ ! -x "$BIN" ]; then
  echo "downloading cloudflared $VER (about 40 MB, may take a minute)..."
  curl -fsSL -m 420 "$URL" -o "$BIN" || { echo "FAIL: download failed"; exit 1; }
  chmod +x "$BIN"
fi
"$BIN" --version || { echo "FAIL: binary does not run on this host"; exit 1; }

echo
echo "From the Cloudflare dashboard (Networks > Tunnels > your tunnel >"
echo "Configure / Install connector) copy the token: the long eyJ... string."
printf 'Paste token then press Enter: '
IFS= read -r TOKEN
TOKEN=$(printf '%s' "$TOKEN" | tr -d ' \r\n')
case "$TOKEN" in
  eyJ*) ;;
  *) echo "ABORT: token must start with eyJ (got ${#TOKEN} chars)"; exit 1 ;;
esac
echo "token length: ${#TOKEN}"

if [ -f /etc/systemd/system/cloudflared.service ] || [ -f /usr/lib/systemd/system/cloudflared.service ] || [ -f /lib/systemd/system/cloudflared.service ]; then
  echo "removing existing cloudflared service first..."
  "$BIN" service uninstall >/dev/null 2>&1 || true
fi

"$BIN" service install "$TOKEN" || { echo "FAIL: service install failed"; exit 1; }
systemctl enable cloudflared >/dev/null 2>&1 || true
systemctl restart cloudflared
sleep 4

echo "--- service state"
systemctl is-active cloudflared
echo "--- recent log"
journalctl -u cloudflared -n 8 --no-pager | tail -n 6
echo
echo "DONE cloudflared installed. It should read 'Registered tunnel connection' above."
echo "Now open the tunnel in the Cloudflare dashboard and add a Public Hostname:"
echo "  ansapra.com  ->  HTTP  ->  127.0.0.1:80"