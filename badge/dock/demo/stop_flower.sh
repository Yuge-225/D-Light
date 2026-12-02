#!/bin/bash
# Stops the sunflower started by start_flower.sh or start_demo.sh.
# Closing its keyboard input makes the program quit by itself: the head goes to
# its sleep pose and the servos are released (no holding, no buzzing).
flower="python (-m [s]unflower.app|.*[f]lower_demo.py)"
pkill -f "^[t]ail -f /dev/null$"
for i in 1 2 3 4 5 6 7 8 9 10; do
    pgrep -f "$flower" > /dev/null || { echo "flower stopped (clean quit)"; exit 0; }
    sleep 1
done
# It did not quit by itself. Stop it anyway; the servos may stay powered.
pkill -f "$flower"; sleep 1
pgrep -af "$flower" || echo "flower stopped (forced; servos may still be holding)"
