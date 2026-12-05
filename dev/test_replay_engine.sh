#!/usr/bin/env bash
# H1-safe headless replay feasibility test (no DISPLAY, dummy SDL, private runtime dir).
set -u
unset DISPLAY WAYLAND_DISPLAY
export SDL_VIDEODRIVER=dummy
export SDL_AUDIODRIVER=dummy
export XDG_RUNTIME_DIR="$(mktemp -d)"

SRC="$1"
WORK="$(mktemp -d)"
cp "$SRC" "$WORK/game.bz2"
cd "$WORK"

echo "### running headless replay of $(basename "$SRC")"
timeout 120 wesnoth --nogui --with-replay --exit-at-end \
  --load "$WORK/game.bz2" \
  --log-info=engine --log-info=replay \
  2>&1 | tail -60
echo "### exit code: $?"
