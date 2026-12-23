#!/usr/bin/env bash
# Run ON THE CLIENT (Raspberry Pi) before a campaign: fix the CPU governor and record the environment.
set -uo pipefail
for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do echo performance | sudo tee "$g" >/dev/null 2>&1 || true; done
echo "governor: $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || echo n/a)"
echo "freq kHz: $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq 2>/dev/null || echo n/a)"
echo "temp mC : $(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo n/a)"
command -v vcgencmd >/dev/null && vcgencmd get_throttled
grep -m1 -E "^(Model|model name)" /proc/cpuinfo || true; uname -a
