mkdir -p runs/cfg runs/probe
for i in 0 1 2 3 4; do bash scripts/lane_up_netem.sh $i; bash scripts/lane_up.sh $((i+5)) $((2000+i)); echo uemu > /tmp/pqclane/$((i+5))/kind; done
k=0; for m in "loss random 2%" "loss gemodel 0.8125% 20% 50% 0.05%" "loss random 6%" "loss gemodel 2.704545% 20% 50% 0.05%"; do k=$((k+1)); P=()
 for i in 0 1 5 6; do scripts/vm_apply.sh $i "limit 1000 delay 5ms $m"; h=10.9.0.2; [ $i -lt 5 ] && h=10.9.1.2; ip netns exec pqs$i python3 python/probe_loss.py recv 9000 runs/probe/$k.$i.txt & P+=($!); ip netns exec pqc$i python3 python/probe_loss.py send $h 9000 50000 3 & P+=($!); done; for q in ${P[@]}; do wait $q; done; echo "probe $k done $(date)"; done
P=(); for i in $(seq 0 9); do h=10.9.0.2; kind=uemu; [ $i -lt 5 ] && h=10.9.1.2 && kind=netem; mkdir -p runs/$kind; c=runs/cfg/$i.toml
 sed -e "s/{lane}/$i/g" -e "s/{seed}/$((777+i%5))/" -e "s/{host}/$h/" -e "s/{kind}/$kind/" config/compare.toml.in > $c
 ip netns exec pqc$i python3 python/run_campaign.py $c > runs/cfg/$i.log 2>&1 & P+=($!); done; for q in ${P[@]}; do wait $q || echo lane failed; done
date; for i in $(seq 0 9); do mkdir -p runs/ctr/$i; cp /tmp/pqclane/$i/{stats,tcp,kind} runs/ctr/$i/; tail -1 runs/cfg/$i.log; done
