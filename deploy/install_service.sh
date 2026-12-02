#!/bin/bash
# Run on the Pi from the project folder: installs and starts both boot services
# (the sunflower with the demo wrapper, and the badge dock bridge).
set -e
cd "$(dirname "$0")"
mkdir -p ~/.config/systemd/user ~/dlight_badge/demo_data
cp sunflower.service badge-dock.service ~/.config/systemd/user/
sudo loginctl enable-linger "$USER"      # user services (and the audio server) start at boot without login
systemctl --user daemon-reload
systemctl --user enable sunflower badge-dock
systemctl --user restart sunflower badge-dock
systemctl --user --no-pager status sunflower badge-dock | grep -E "^\S|Active:"
