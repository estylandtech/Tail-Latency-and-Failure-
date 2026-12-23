#!/usr/bin/env bash
exec "$(dirname "$0")/uemu_apply.sh" "$1" "limit 1000"
