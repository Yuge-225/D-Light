#!/bin/bash
# Start the rhythm game at every boot on jarvis, instead of the course's text screen.
#
#   bash ~/dlight_rhythm/deploy/install_service.sh http://<sunflower Pi>:8000
#
# Asks for the sudo password twice at most: once to let user services start at boot
# without a login, once to turn off piscreen.service (it owns the Mini PiTFT).
# Undo: systemctl --user disable --now dlight-rhythm && sudo systemctl enable --now piscreen
set -e
URL="${1:?usage: install_service.sh http://<sunflower Pi>:8000}"
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p ~/.config/systemd/user
printf 'DLIGHT_WEB_URL=%s\n' "$URL" > ~/.config/dlight_rhythm.env
cp "$HERE/dlight-rhythm.service" ~/.config/systemd/user/
sudo loginctl enable-linger "$USER"
sudo systemctl disable --now piscreen.service || true
systemctl --user daemon-reload
systemctl --user enable dlight-rhythm.service
systemctl --user restart dlight-rhythm.service
sleep 4
systemctl --user --no-pager status dlight-rhythm.service | head -12
echo "Logs: journalctl --user-unit dlight-rhythm -f"
