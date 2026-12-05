#!/usr/bin/env bash
# H1-safe headless replay: private Xvfb display, never the user's session.
set -u
SRC="$1"
EXTRA="${2:-}"

# A private X server on an unused display; DISPLAY is ours, not :0.
DISP=":91"
Xvfb "$DISP" -screen 0 1280x720x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
XPID=$!
trap 'kill "$XPID" 2>/dev/null' EXIT
sleep 1

WORK="$(mktemp -d)"
cp "$SRC" "$WORK/game.bz2"
cd "$WORK"

echo "### replay: $(basename "$SRC")"
DISPLAY="$DISP" SDL_VIDEODRIVER=x11 SDL_AUDIODRIVER=dummy \
  XDG_RUNTIME_DIR="$(mktemp -d)" \
  timeout 300 wesnoth --with-replay --exit-at-end --windowed \
  --load "$WORK/game.bz2" $EXTRA 2>&1 | tail -50
echo "### exit: ${PIPESTATUS[0]}"
