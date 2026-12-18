#!/usr/bin/env bash
set -euo pipefail

NIGHT_SHIFT_USER="${NIGHT_SHIFT_USER:-$(id -un)}"
NIGHT_SHIFT_HOME="${NIGHT_SHIFT_HOME:-/home/${NIGHT_SHIFT_USER}}"
REPO_DIR="${NIGHT_SHIFT_REPO_DIR:-${NIGHT_SHIFT_HOME}/night-shift}"
UV_BIN="${UV_BIN:-${NIGHT_SHIFT_HOME}/.local/bin/uv}"
SERVICE_NAME="${NIGHT_SHIFT_SERVICE:-night-shift.service}"

echo "[night-shift] Idempotent VM setup for user=${NIGHT_SHIFT_USER}, repo=${REPO_DIR}"

if ! command -v "${UV_BIN}" >/dev/null 2>&1; then
  if command -v uv >/dev/null 2>&1; then
    UV_BIN="$(command -v uv)"
  else
    echo "[night-shift] Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | env HOME="${NIGHT_SHIFT_HOME}" sh
  fi
fi

if ! "${UV_BIN}" python list --only-installed | grep -q "3.12"; then
  echo "[night-shift] Installing Python 3.12 via uv..."
  "${UV_BIN}" python install 3.12
fi

cd "${REPO_DIR}"

if [ ! -d "${REPO_DIR}/.venv" ]; then
  echo "[night-shift] Creating .venv (Python 3.12)..."
  "${UV_BIN}" venv --python 3.12 "${REPO_DIR}/.venv"
fi

echo "[night-shift] Installing cortensor-night-shift + dependencies into .venv..."
"${UV_BIN}" pip install --python "${REPO_DIR}/.venv/bin/python" -e ".[dev]"

if [ -f "${REPO_DIR}/.env" ]; then
  chmod 600 "${REPO_DIR}/.env"
else
  echo "[night-shift] WARNING: ${REPO_DIR}/.env not found yet (copy secrets with chmod 600 before starting service)."
fi

UNIT_TMP="$(mktemp)"
sed \
  -e "s|User=nightshift|User=${NIGHT_SHIFT_USER}|g" \
  -e "s|/home/nightshift/night-shift|${REPO_DIR}|g" \
  "${REPO_DIR}/deploy/night-shift.service" > "${UNIT_TMP}"

sudo install -m 0644 "${UNIT_TMP}" "/etc/systemd/system/${SERVICE_NAME}"
rm -f "${UNIT_TMP}"

# Hourly publisher for the public status page (needs the "github-status" ssh alias), the daily
# Cortensor Portal health probe (needs CORTENSOR_API_KEY in .env; without it the probe does nothing),
# and the daily morning chart card posted to the public Telegram channel after the morning report.
for unit in night-shift-status.service night-shift-status.timer night-shift-portal-probe.service night-shift-portal-probe.timer night-shift-morning-card.service night-shift-morning-card.timer; do
  sed     -e "s|User=nightshift|User=${NIGHT_SHIFT_USER}|g"     -e "s|/home/nightshift/night-shift|${REPO_DIR}|g"     "${REPO_DIR}/deploy/${unit}" | sudo tee "/etc/systemd/system/${unit}" >/dev/null
done

sudo systemctl daemon-reload
sudo systemctl enable "${SERVICE_NAME}"
sudo systemctl enable --now night-shift-status.timer
sudo systemctl enable --now night-shift-portal-probe.timer
sudo systemctl enable --now night-shift-morning-card.timer

if [ -f "${REPO_DIR}/.env" ]; then
  sudo systemctl restart "${SERVICE_NAME}"
  sudo systemctl status "${SERVICE_NAME}" --no-pager || true
else
  echo "[night-shift] Service enabled; copy ${REPO_DIR}/.env (chmod 600) and run: sudo systemctl start ${SERVICE_NAME}"
fi
