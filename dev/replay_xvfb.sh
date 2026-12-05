#!/usr/bin/env bash
# H1-safe headless replay via Xvfb (private X server on :91, never the user's :0).
set -u
SRC="$1"
LOG="$2"
DISP=":91"

unset DISPLAY WAYLAND_DISPLAY
Xvfb "$DISP" -screen 0 1280x720x24 -nolisten tcp >>"$LOG" 2>&1 &
XPID=$!
trap 'kill "$XPID" 2>/dev/null' EXIT
sleep 1

WORK="$(mktemp -d)"
cp "$SRC" "$WORK/game.bz2"
cd "$WORK"
echo "### DISPLAY=$DISP work=$WORK src=$(basename "$SRC")" >>"$LOG"
DISPLAY="$DISP" SDL_VIDEODRIVER=x11 SDL_AUDIODRIVER=dummy \
  XDG_RUNTIME_DIR="$(mktemp -d)" \
  timeout 200 wesnoth --with-replay --exit-at-end --windowed \
  --load "$WORK/game.bz2" >>"$LOG" 2>&1
echo "### wesnoth exit=$?" >>"$LOG"
