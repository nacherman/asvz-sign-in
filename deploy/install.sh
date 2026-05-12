#!/usr/bin/env bash
# ============================================================
# File:        install.sh
# Version:     0.1.0
# Description: Ubuntu/Debian one-shot installer for asvz_server.
# Author:      Nacherman
# ============================================================
set -euo pipefail

# Step state for trap rollback
DID_USERADD=0
DID_VENV=0
DID_REPO=0
DID_ENV=0
DID_CADDY=0
DID_UNIT=0
DID_DATA=0
DID_KEY=0
DID_UFW=0

DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1 && shift || true

# `run` deliberately does NOT use eval. Each call passes a single command
# with its arguments; bash splits on whitespace. For commands that need
# shell metacharacters (heredocs, pipelines, redirects), inline them
# without `run` and gate manually with `(( DRY_RUN ))`.
run() {
  if (( DRY_RUN )); then
    echo "DRY: $*"
  else
    "$@"
  fi
}

rollback() {
  local rc=$?
  # Only roll back on non-zero exit. Trap fires on every EXIT.
  if (( rc == 0 )); then return 0; fi
  echo
  echo "install failed (rc=$rc), rolling back…"
  if (( DID_UFW )); then
    ufw allow 22/tcp 2>/dev/null || true   # belt: keep SSH allowed
    ufw allow 2223/tcp 2>/dev/null || true
    ufw delete allow 443/tcp 2>/dev/null || true
    ufw delete deny 5180/tcp 2>/dev/null || true
    # Don't disable UFW outright — admin may have wanted it on.
  fi
  if (( DID_UNIT )); then
    systemctl disable --now asvz_server 2>/dev/null || true
    rm -f /etc/systemd/system/asvz_server.service
    systemctl daemon-reload || true
  fi
  if (( DID_CADDY )); then
    rm -f /etc/caddy/conf.d/asvz_server.caddy
    systemctl reload caddy || true
  fi
  (( DID_ENV ))  && rm -rf /etc/asvz_server
  (( DID_DATA )) && rm -rf /var/lib/asvz_server /var/log/asvz_server
  (( DID_REPO )) && rm -rf /opt/asvz_server
  (( DID_USERADD )) && userdel asvz 2>/dev/null || true
  exit "$rc"
}
# Trap on EXIT so manual `exit 1` (e.g. health-check failure) also rolls back.
trap rollback EXIT

(( EUID == 0 )) || { echo "must run as root"; exit 1; }
[[ -f /etc/os-release ]] && . /etc/os-release
[[ "${ID:-}" == "debian" || "${ID:-}" == "ubuntu" ]] || { echo "Debian/Ubuntu only."; exit 1; }

# Pick the right Python: prefer `python3` if its version is ≥ 3.11; else
# install python3.11 explicitly (works on Debian 12 / Ubuntu 22.04). On
# Ubuntu 24.04 the system python3 is 3.12 and the explicit package
# python3.11 is not in default repos.
PY=$(command -v python3 || true)
if [[ -z "$PY" ]] || ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)'; then
  echo "system python3 is < 3.11; will install python3.11"
  NEED_PY311=1
else
  NEED_PY311=0
fi

read -rp "ASVZ_SERVER_DOMAIN (e.g. your-name.duckdns.org): " DOMAIN
[[ -n "$DOMAIN" ]] || { echo "domain required"; exit 1; }
read -rp "ASVZ_SERVER_LE_EMAIL: " EMAIL
[[ -n "$EMAIL" ]] || { echo "email required for Let's Encrypt"; exit 1; }

# DNS / public-IP cross-check
PUB_IP=$(curl -fsS ifconfig.me || true)
RES_IP=$(getent hosts "$DOMAIN" | awk '{print $1}' | head -n1 || true)
if [[ -n "$PUB_IP" && -n "$RES_IP" && "$PUB_IP" != "$RES_IP" ]]; then
  echo "WARNING: $DOMAIN → $RES_IP, public IP appears to be $PUB_IP."
  read -rp "continue anyway? [y/N] " yn
  [[ "$yn" =~ ^[yY]$ ]] || exit 1
fi

run apt-get update
if (( NEED_PY311 )); then
  # Ubuntu 22.04 / Debian 12 ship python3.11 in their default repos.
  # Ubuntu 24.04 does NOT — the operator must use deadsnakes or stick with
  # python3 (3.12). The 3.11-only path is documented; 3.12 also works.
  run apt-get install -y caddy ufw python3.11 python3.11-venv python3.11-dev chromium chromium-driver curl gettext-base
  PY311=python3.11
else
  run apt-get install -y caddy ufw python3-venv python3-dev chromium chromium-driver curl gettext-base
  PY311=python3
fi

if ! id -u asvz >/dev/null 2>&1; then
  run useradd --system --home /var/lib/asvz_server --shell /usr/sbin/nologin asvz
  DID_USERADD=1
fi

run mkdir -p /var/lib/asvz_server /var/log/asvz_server
run chown -R asvz:asvz /var/lib/asvz_server /var/log/asvz_server
run chmod 700 /var/lib/asvz_server
DID_DATA=1

# Repo
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
run rm -rf /opt/asvz_server
run cp -a "$SRC_DIR" /opt/asvz_server
DID_REPO=1
run "$PY311" -m venv /opt/asvz_server/venv
run /opt/asvz_server/venv/bin/pip install --upgrade pip wheel
run /opt/asvz_server/venv/bin/pip install -e /opt/asvz_server
DID_VENV=1

# Mint admin_password + join_code + Fernet key.
#
# The install verb prints these credentials to stdout exactly once. We
# capture them with `mktemp` under a tight umask (0077 = owner read/write
# only) instead of piping to `tee /tmp/<known-path>`, because:
#   1. /tmp is world-readable; a `tee` of secrets at default umask
#      creates a 0644 file that any local user can read until shred.
#   2. mktemp picks a non-guessable name, scoped to root for the duration
#      of this script, and we shred + delete it on exit.
if (( DRY_RUN )); then
  echo "DRY: python -m asvz_server install"
  ADMIN_PASSWORD="<dry-run>"; JOIN_CODE="<dry-run>"
else
  _prev_umask=$(umask); umask 077
  INSTALL_LOG=$(mktemp -t asvz_install.XXXXXXXX)
  trap 'shred -u "$INSTALL_LOG" 2>/dev/null || rm -f "$INSTALL_LOG"' EXIT
  umask "$_prev_umask"
  ASVZ_SERVER_DATA_DIR=/var/lib/asvz_server \
  ASVZ_SERVER_KEY_PATH=/var/lib/asvz_server/server.key \
  ASVZ_SERVER_DB_PATH=/var/lib/asvz_server/state.db \
    /opt/asvz_server/venv/bin/python -m asvz_server install | tee "$INSTALL_LOG"
  ADMIN_PASSWORD=$(grep '^  admin_password' "$INSTALL_LOG" | awk -F': ' '{print $2}')
  JOIN_CODE=$(grep '^  join_code' "$INSTALL_LOG" | awk -F': ' '{print $2}')
  # The install verb ran as root and created files there as root; fix
  # ownership so the daemon (running as asvz) can read its own state.
  # state.db gets 640 (asvz:asvz only); it contains salted hashes of the
  # admin_password + join_code and Fernet-encrypted user passwords, so
  # 644 would expose them to any local non-root user with read access.
  run chown -R asvz:asvz /var/lib/asvz_server
  run chmod 600 /var/lib/asvz_server/server.key
  run chmod 640 /var/lib/asvz_server/state.db
fi
DID_KEY=1

# /etc/asvz_server/server.env (heredoc; do NOT route through `run`)
run mkdir -p /etc/asvz_server
DID_ENV=1
if (( DRY_RUN )); then
  echo "DRY: write /etc/asvz_server/server.env"
else
  install -m 640 -o asvz -g asvz /dev/stdin /etc/asvz_server/server.env <<EOF
ASVZ_SERVER_BIND=127.0.0.1
ASVZ_SERVER_PORT=5180
ASVZ_SERVER_DATA_DIR=/var/lib/asvz_server
ASVZ_SERVER_LOG_DIR=/var/log/asvz_server
ASVZ_SERVER_KEY_PATH=/var/lib/asvz_server/server.key
ASVZ_SERVER_DB_PATH=/var/lib/asvz_server/state.db
ASVZ_SERVER_DOMAIN=$DOMAIN
ASVZ_SERVER_LE_EMAIL=$EMAIL
ASVZ_SERVER_RATE_LIMIT_PER_MIN=20
ASVZ_SERVER_MAX_BEARERS_PER_USER=5
ASVZ_SERVER_TRUSTED_PROXY_HOPS=1
EOF
fi

# Caddy — substitute literals into the Caddyfile so the runtime daemon
# does not need any environment variable. envsubst is from gettext-base.
run mkdir -p /etc/caddy/conf.d
if (( DRY_RUN )); then
  echo "DRY: envsubst < deploy/templates/Caddyfile.template > /etc/caddy/conf.d/asvz_server.caddy"
else
  ASVZ_SERVER_DOMAIN="$DOMAIN" ASVZ_SERVER_PORT=5180 \
    envsubst '${ASVZ_SERVER_DOMAIN} ${ASVZ_SERVER_PORT}' \
    < /opt/asvz_server/deploy/templates/Caddyfile.template \
    > /etc/caddy/conf.d/asvz_server.caddy
fi
DID_CADDY=1
# Append the import directive idempotently
if (( ! DRY_RUN )); then
  grep -q 'import conf.d/\*.caddy' /etc/caddy/Caddyfile \
    || echo 'import conf.d/*.caddy' >> /etc/caddy/Caddyfile
fi
run caddy validate --config /etc/caddy/Caddyfile
run systemctl reload caddy

# systemd unit
run cp /opt/asvz_server/deploy/templates/asvz_server.service.template /etc/systemd/system/asvz_server.service
DID_UNIT=1
run systemctl daemon-reload
run systemctl enable --now asvz_server

# fail2ban
run cp /opt/asvz_server/deploy/templates/asvz_server.fail2ban-filter.conf /etc/fail2ban/filter.d/asvz_server.conf
run cp /opt/asvz_server/deploy/templates/asvz_server.fail2ban-jail.conf  /etc/fail2ban/jail.d/asvz_server.local
run systemctl reload fail2ban || true

# UFW (opt-in)
read -rp "Enable UFW with allow 443/tcp + deny 5180/tcp? [Y/n] " ufw_yn
if [[ ! "$ufw_yn" =~ ^[nN]$ ]]; then
  run ufw allow 22/tcp        # local SSH — never lock ourselves out
  run ufw allow 2223/tcp      # WAN SSH (router 2223 → LAN :22)
  run ufw allow 443/tcp
  run ufw deny 5180/tcp
  DID_UFW=1
  run ufw --force enable || true
fi

# Stage 1 — local service health (failure here triggers rollback via EXIT trap)
echo "Waiting for local service…"
local_ok=0
for i in $(seq 1 30); do
  if (( DRY_RUN )); then local_ok=1; break; fi
  if curl -fsS "http://127.0.0.1:5180/api/health" >/dev/null; then local_ok=1; break; fi
  sleep 1
done
if (( local_ok != 1 )); then
  echo "local service not healthy after 30s"; exit 1
fi

# Stage 2 — public TLS health (180s budget). Cert issuance lag is NOT a
# fatal install error, so we DISARM the rollback trap before checking.
trap - EXIT
echo "Waiting for public TLS health (up to 180s)…"
public_ok=0
for i in $(seq 1 60); do
  if (( DRY_RUN )); then public_ok=1; break; fi
  if curl -fsS "https://$DOMAIN/api/health" >/dev/null; then public_ok=1; break; fi
  sleep 3
done

# Final printout
echo
echo "============================================================"
echo "ASVZ_SIGN_IN server install — save these now:"
echo "  URL            : https://$DOMAIN"
if [[ -n "$ADMIN_PASSWORD" ]]; then
  echo "  admin_password : $ADMIN_PASSWORD"
else
  echo "  admin_password : (unchanged from previous install — use python -m asvz_server set-admin-password to rotate)"
fi
if [[ -n "$JOIN_CODE" ]]; then
  echo "  join_code      : $JOIN_CODE"
else
  echo "  join_code      : (unchanged from previous install — use python -m asvz_server set-join-code to rotate)"
fi
echo "  fernet key     : /var/lib/asvz_server/server.key"
echo "============================================================"
if (( public_ok != 1 )); then
  echo "WARNING: HTTPS health check did not succeed within 180s."
  echo "Cert may still be issuing — retry: curl https://$DOMAIN/api/health"
  echo "Inspect: journalctl -u caddy -n 50"
fi
exit 0
