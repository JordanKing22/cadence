#!/usr/bin/env bash
# Cadence Pi setup. Run from the repo root:  sudo deploy/install.sh
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUN_USER="${SUDO_USER:-$(whoami)}"
echo "==> Cadence install — repo: $REPO  user: $RUN_USER"

echo "==> apt packages"
apt-get update -qq
apt-get install -y -qq python3-venv python3-pip mosquitto alsa-utils i2c-tools git

if command -v raspi-config >/dev/null 2>&1; then
  echo "==> enabling I2C + SPI"
  raspi-config nonint do_i2c 0 || true
  raspi-config nonint do_spi 0 || true
fi

echo "==> python venv"
sudo -u "$RUN_USER" bash -c "
  cd '$REPO/anchor'
  python3 -m venv .venv
  . .venv/bin/activate
  pip install -q -e '.[console,mqtt,ble,hw,gcal]'
"
# Voice (faster-whisper + piper) is heavy; install when ready:
#   $REPO/anchor/.venv/bin/pip install -e '.[voice]'

if [ ! -f "$REPO/anchor/config.yaml" ]; then
  sudo -u "$RUN_USER" cp "$REPO/anchor/config.example.yaml" "$REPO/anchor/config.yaml"
  echo "==> wrote anchor/config.yaml — EDIT IT (wrist MAC, phone IP, ramps)"
fi

echo "==> earcons"
sudo -u "$RUN_USER" "$REPO/anchor/.venv/bin/python" \
  "$REPO/scripts/make_earcons.py" "$REPO/anchor/assets/earcons" || true

echo "==> systemd unit"
sed -e "s|{{REPO}}|$REPO|g" -e "s|{{USER}}|$RUN_USER|g" \
  "$REPO/deploy/cadence.service" > /etc/systemd/system/cadence.service
systemctl daemon-reload

cat <<NEXT

Done. Next:
  1. edit anchor/config.yaml
  2. (calendar)  put client_secret.json in anchor/, then:
       $REPO/anchor/.venv/bin/python -m cadence gcal-auth
  3. (optional)  install Ollama and:  ollama pull qwen2.5:7b
  4. smoke test: $REPO/anchor/.venv/bin/python -m cadence demo --sim
  5. go live:    sudo systemctl enable --now cadence
NEXT
