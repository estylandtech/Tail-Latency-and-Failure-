#!/usr/bin/env bash
# Same call as netem_apply.sh, for the user-space emulator. usage: uemu_apply.sh LANE "netem arguments"
d="/tmp/pqclane/$1"; echo "$2" > "$d/ctl.new"; mv "$d/ctl.new" "$d/ctl"; kill -HUP "$(cat "$d/emu.pid")"; sleep 0.05
