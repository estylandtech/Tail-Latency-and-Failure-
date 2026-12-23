#!/usr/bin/env bash
# usage: lane_down.sh ID
i="$1"; d="/tmp/pqclane/$i"; kill "$(cat "$d/emu.pid")" "$(cat "$d/srv.pid")" 2>/dev/null; sleep 0.2
ip netns del "pqc$i" 2>/dev/null; ip netns del "pqs$i" 2>/dev/null; true
