#!/usr/bin/env bash
# Diagnostic: launch what we think is a headless replay, let it run, screenshot, kill.
set -u
SRC="$1"
DISP=":92"
unset DISPLAY WAYLAND_DISPLAY
Xvfb "$DISP" -screen 0 1024x768x24 -nolisten tcp >/tmp/xvfb92.log 2>&1 &
XPID=$!
sleep 1
WORK="$(mktemp -d)"; cp "$SRC" "$WORK/game.bz2"
DISPLAY="$DISP" SDL_VIDEODRIVER=x11 SDL_AUDIODRIVER=dummy XDG_RUNTIME_DIR="$(mktemp -d)" \
  wesnoth --with-replay --exit-at-end --windowed --load "$WORK/game.bz2" \
  >"$WORK/wesnoth.out" 2>"$WORK/wesnoth.err" &
WPID=$!
sleep 25
echo "=== wesnoth alive? ==="; kill -0 "$WPID" 2>/dev/null && echo "yes (pid $WPID)" || echo "no"
echo "=== screenshots on $DISP ==="
DISPLAY="$DISP" xwd -root -silent 2>/dev/null | head -c 16 | xxd | head -2 || echo "xwd failed"
echo "=== wesnoth stdout ==="; head -30 "$WORK/wesnoth.out"
echo "=== wesnoth stderr (tail) ==="; tail -20 "$WORK/wesnoth.err"
echo "=== ui log? ==="; ls -la ~/.local/share/wesnoth/1.18/ 2>/dev/null | head
kill "$WPID" 2>/dev/null; sleep 1; kill -9 "$WPID" 2>/dev/null
kill "$XPID" 2>/dev/null
echo "WORK=$WORK"
