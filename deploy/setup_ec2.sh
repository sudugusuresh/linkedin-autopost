#!/usr/bin/env bash
# Provision an Ubuntu 24.04 EC2 instance for linkedin-autopost.
#
#   sudo REPO_URL=git@github.com:<you>/linkedin-autopost.git bash setup_ec2.sh
#
# Idempotent: safe to re-run (it pulls and reinstalls). Needs outbound internet only.
set -euo pipefail

REPO_URL="${REPO_URL:?set REPO_URL to your private repo (deploy key or https token)}"
BRANCH="${BRANCH:-main}"
APP_DIR=/opt/autopost
APP_USER=autopost
REGION="${AWS_REGION:-ap-south-1}"

if [[ $EUID -ne 0 ]]; then echo "run with sudo" >&2; exit 1; fi

echo "==> packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip python-is-python3 git curl unzip fontconfig \
  fonts-noto-color-emoji fonts-jetbrains-mono unattended-upgrades
apt-get install -y fonts-inter || true   # universe package on 24.04

if ! fc-list | grep -qi "Inter"; then
  echo "==> installing Inter from rsms/inter release"
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/inter.zip" https://github.com/rsms/inter/releases/download/v4.0/Inter-4.0.zip
  unzip -q "$tmp/inter.zip" -d "$tmp/inter"
  mkdir -p /usr/local/share/fonts/inter
  find "$tmp/inter" -name "*.ttf" -exec cp {} /usr/local/share/fonts/inter/ \;
  rm -rf "$tmp"
fi
fc-cache -f >/dev/null

python3 - <<'EOF'
import sys
assert sys.version_info >= (3, 11), f"Python 3.11+ required, found {sys.version}"
EOF

echo "==> timezone + unattended upgrades"
timedatectl set-timezone Asia/Kolkata
dpkg-reconfigure -f noninteractive unattended-upgrades

echo "==> swap (Chromium needs headroom on 2 GB instances)"
if ! swapon --show | grep -q /swapfile && [[ $(free -m | awk '/Mem:/ {print $2}') -lt 3500 ]]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> user + code"
id "$APP_USER" &>/dev/null || useradd --system --create-home --shell /usr/sbin/nologin "$APP_USER"
if [[ -d "$APP_DIR/.git" ]]; then
  sudo -u "$APP_USER" git -C "$APP_DIR" fetch --quiet origin
  sudo -u "$APP_USER" git -C "$APP_DIR" checkout --quiet "$BRANCH"
  sudo -u "$APP_USER" git -C "$APP_DIR" pull --quiet --ff-only
else
  mkdir -p "$APP_DIR" && chown "$APP_USER:$APP_USER" "$APP_DIR"
  sudo -u "$APP_USER" git clone --quiet --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
mkdir -p "$APP_DIR/data" && chown -R "$APP_USER:$APP_USER" "$APP_DIR"

echo "==> venv + deps + bundled chromium"
sudo -u "$APP_USER" python3 -m venv "$APP_DIR/.venv"
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install --quiet -e "$APP_DIR"
"$APP_DIR/.venv/bin/python" -m playwright install-deps chromium     # system libs (root)
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/python" -m playwright install chromium

echo "==> systemd units (one draft timer per track, generated from config.yaml)"
systemctl disable --now autopost-draft.timer 2>/dev/null || true      # old single timer
rm -f /etc/systemd/system/autopost-draft.service /etc/systemd/system/autopost-draft.timer
units=$(mktemp -d)
sudo -u "$APP_USER" bash -c "cd $APP_DIR && .venv/bin/python -m autopost.schedule systemd --out $units"
install -m 0644 "$APP_DIR/deploy/autopost-bot.service" /etc/systemd/system/
install -m 0644 "$units"/* /etc/systemd/system/
rm -rf "$units"
sed -i "s/^Environment=AWS_DEFAULT_REGION=.*/Environment=AWS_DEFAULT_REGION=$REGION/" \
  /etc/systemd/system/autopost-bot.service /etc/systemd/system/autopost-draft@.service
systemctl daemon-reload
TIMERS=$(cd /etc/systemd/system && ls autopost-draft-*.timer | tr '\n' ' ')

echo "==> private content files (not in git)"
for f in "POST_INSTRUCTIONS.md" "AI & Tech Link Library.md"; do
  if [[ ! -f "$APP_DIR/$f" ]]; then
    echo "WARNING: $APP_DIR/$f is missing. Copy it from your laptop before the first run" \
         "(see DEPLOY.md step 5b); drafts fail without it."
  fi
done

echo "==> smoke checks"
sudo -u "$APP_USER" env AUTOPOST_ENV=aws AWS_DEFAULT_REGION="$REGION" \
  "$APP_DIR/.venv/bin/python" -c "from autopost.config import load; c=load(); \
print('config ok; secrets present:', [k for k,v in c.secrets.model_dump().items() if v])"

cat <<EOF

Done. Next:
  sudo systemctl enable --now autopost-bot.service $TIMERS
  systemctl list-timers | grep autopost
  journalctl -u autopost-bot -f
EOF
