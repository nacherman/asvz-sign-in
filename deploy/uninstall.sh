#!/usr/bin/env bash
# ============================================================
# File:        uninstall.sh
# Version:     0.1.0
# Description: Inverse of install.sh.
# Author:      Nacherman
# ============================================================
set -euo pipefail

PURGE=0
[[ "${1:-}" == "--purge" ]] && PURGE=1

(( EUID == 0 )) || { echo "must run as root"; exit 1; }

systemctl disable --now asvz_server || true
rm -f /etc/systemd/system/asvz_server.service
systemctl daemon-reload || true

rm -f /etc/caddy/conf.d/asvz_server.caddy
sed -i '/^import conf\.d\/\*\.caddy$/d' /etc/caddy/Caddyfile || true
systemctl reload caddy || true

rm -f /etc/fail2ban/filter.d/asvz_server.conf
rm -f /etc/fail2ban/jail.d/asvz_server.local
systemctl reload fail2ban || true

if (( PURGE )); then
  rm -rf /etc/asvz_server /var/lib/asvz_server /var/log/asvz_server /opt/asvz_server
  userdel asvz || true
fi

echo "uninstalled."
