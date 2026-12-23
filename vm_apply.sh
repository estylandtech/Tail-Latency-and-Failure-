#!/usr/bin/env bash
# Apply one condition to a lane of either kind and log counters of the condition that ends. usage: vm_apply.sh LANE "netem arguments"
i="$1"; d="/tmp/pqclane/$i"; old=$(cat "$d/cond" 2>/dev/null)
if [ -n "$old" ]; then for s in c s; do echo "$old|$s|$(ip netns exec "pq$s$i" cat /proc/net/snmp /proc/net/netstat | python3 -c '
import sys
L=[l.split() for l in sys.stdin];d={}
for a,b in zip(L[::2],L[1::2]): d.update({a[0]+k:v for k,v in zip(a[1:],b[1:])})
print(" ".join(d.get(k,"0") for k in ("Tcp:OutSegs","Tcp:RetransSegs","TcpExt:TCPTimeouts","TcpExt:TCPLossProbes","TcpExt:TCPSynRetrans","TcpExt:TCPFastRetrans")))')" >> "$d/tcp"; done; fi
if [ "$(cat "$d/kind" 2>/dev/null)" = netem ]; then
  for e in b x; do [ -n "$old" ] && echo "$old|$e|$(tc -n "pqr$i" -s qdisc show dev "$e$i" | tr '\n' ' ')" >> "$d/stats"; tc -n "pqr$i" qdisc del dev "$e$i" root 2>/dev/null; tc -n "pqr$i" qdisc add dev "$e$i" root netem $2; done
else echo "$2" > "$d/ctl.new"; mv "$d/ctl.new" "$d/ctl"; kill -HUP "$(cat "$d/emu.pid")"; fi
echo "$2" > "$d/cond"; sleep 0.1
