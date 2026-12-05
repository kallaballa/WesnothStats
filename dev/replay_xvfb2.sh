#!/usr/bin/env bash
# Headless replay with a PRIVATE userdata/config dir; replay placed in saves/.
# H1-safe: Xvfb private display, never the user's :0 / Wayland session.
set -u
SRC="$1"
LOG="${2:-/tmp/replay2.log}"
DISP=":93"

unset DISPLAY WAYLAND_DISPLAY
Xvfb "$DISP" -screen 0 1024x768x24 -nolisten tcp >>"$LOG" 2>&1 &
XPID=$!
sleep 1

TMP="$(mktemp -d)"
mkdir -p "$TMP/userdata/saves" "$TMP/config"
NAME="replay_under_test.gz"
cp "$SRC" "$TMP/userdata/saves/$NAME"

DISPLAY="$DISP" SDL_VIDEODRIVER=x11 SDL_AUDIODRIVER=dummy \
  XDG_RUNTIME_DIR="$(mktemp -d)" \
  timeout 200 wesnoth \
    --userdata-dir "$TMP/userdata" --userconfig-dir "$TMP/config" \
    --with-replay --exit-at-end --windowed \
    --load "$NAME" \
    --log-info=engine --log-info=replay \
  >>"$LOG" 2>&1
rc=$?
kill "$XPID" 2>/dev/null
echo "### exit=$rc  tmp=$TMP" >>"$LOG"
echo "exit=$rc tmp=$TMP"
