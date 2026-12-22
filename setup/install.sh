#!/usr/bin/env bash
# Set up the Daily Squirrel emails on the server. Run as root; safe to run again.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run this with sudo." >&2; exit 1; }
cd "$(dirname "$(readlink -f "$0")")"
ENV_FILE=/etc/dailysquirrel.env CADDY=/etc/caddy/Caddyfile
export PYTHONDONTWRITEBYTECODE=1

if [[ -f $ENV_FILE ]]; then
  echo "Keeping the settings in $ENV_FILE (delete it first to enter new keys)."
else
  read -rsp "Resend API key (hidden): " RESEND_API_KEY; echo
  read -rsp "Unsplash access key (hidden, Enter to use the site's own photos): " UNSPLASH_ACCESS_KEY; echo
  for v in "$RESEND_API_KEY" "$UNSPLASH_ACCESS_KEY"; do
    [[ $v =~ ^[A-Za-z0-9_-]*$ ]] || { echo "That key has unexpected characters. Nothing was changed." >&2; exit 1; }
  done
  [[ -n $RESEND_API_KEY ]] || { echo "A Resend key is needed. Nothing was changed." >&2; exit 1; }
  export RESEND_API_KEY
  SEGMENT="$(python3 find_segment.py)"
  (umask 077; cat > "$ENV_FILE" <<ENV
RESEND_API_KEY=$RESEND_API_KEY
RESEND_SEGMENT_ID=$SEGMENT
UNSPLASH_ACCESS_KEY=$UNSPLASH_ACCESS_KEY
SIGNUP_SECRET=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
MAIL_FROM="Chester Acornson <chester@chesteracornson.com>"
SITE_URL=https://chesteracornson.com
ENV
  )
fi

install -m 644 squirrel-signup.service squirrel-daily.service squirrel-daily.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --quiet squirrel-signup squirrel-daily.timer
systemctl restart squirrel-signup squirrel-daily.timer
curl -fsS -o /dev/null --retry 10 --retry-delay 1 --retry-all-errors --max-time 5 http://127.0.0.1:4100/api/health

# Send /api/* on the site to the sign-up service.
if ! grep -q '127.0.0.1:4100' "$CADDY"; then
  NEW="$(mktemp)"
  sed 's|^chesteracornson\.com {$|&\n    reverse_proxy /api/* 127.0.0.1:4100|' "$CADDY" > "$NEW"
  grep -q '127.0.0.1:4100' "$NEW" || { echo "Could not find the chesteracornson.com block in $CADDY" >&2; exit 1; }
  caddy validate --adapter caddyfile --config "$NEW" >/dev/null 2>&1 || { echo "The new Caddyfile is not valid; left it alone." >&2; exit 1; }
  cp -p "$CADDY" "$CADDY.bak"
  cat "$NEW" > "$CADDY"; rm "$NEW"
  systemctl reload caddy
fi

# Let the deploy script restart the sign-up service after an update.
SUDOERS="$(mktemp)"
echo 'deploy ALL=(root) NOPASSWD: /usr/bin/systemctl restart squirrel-signup' > "$SUDOERS"
visudo -cqf "$SUDOERS"
install -m 440 "$SUDOERS" /etc/sudoers.d/vps-deploy-squirrel; rm "$SUDOERS"
cat > /etc/vps-deploy/dailysquirrel.conf <<'CONF'
# Serves chesteracornson.com
DIR=/var/www/chesteracornson
SERVICE=squirrel-signup
HEALTH_URL=http://127.0.0.1:4100/api/health
CONF

if [[ -t 0 ]]; then
  read -rp "Send a sample email to (Enter to skip): " TO
  if [[ -n $TO ]]; then
    systemd-run --quiet --pipe --wait -p EnvironmentFile="$ENV_FILE" -p DynamicUser=yes -p WorkingDirectory=/var/www/chesteracornson \
      -E TZ=America/New_York -E PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 sender.py --test "$TO"
  fi
fi
systemctl list-timers squirrel-daily.timer --no-pager | head -2
echo
echo "To make your admin account, open this private link within 24 hours (it does nothing once that account exists):"
(set -a; . "$ENV_FILE"; set +a; cd .. && python3 -c 'import signup_server as s; print(s.resend.SITE_URL + "/account.html#owner=" + s.make_token("owner", "owner"))')
echo
echo "INSTALLED"
