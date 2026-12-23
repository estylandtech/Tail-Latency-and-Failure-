#!/usr/bin/env bash
exec "$(dirname "$0")/vm_apply.sh" "$1" "limit 1000"
