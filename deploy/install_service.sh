#!/bin/bash
# Run on the Pi from the project folder: installs and starts the three boot services
# (the sunflower with the demo wrapper, the badge dock bridge, the web flower on :8000).
set -e
cd "$(dirname "$0")"
mkdir -p ~/.config/systemd/user ~/dlight_badge/demo_data
cp sunflower.service badge-dock.service dlight-web.service ~/.config/systemd/user/
sudo loginctl enable-linger "$USER"      # user services (and the audio server) start at boot without login
systemctl --user daemon-reload
systemctl --user enable sunflower badge-dock dlight-web
systemctl --user restart sunflower badge-dock dlight-web
systemctl --user --no-pager status sunflower badge-dock dlight-web | grep -E "^\S|Active:"
