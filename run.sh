#!/bin/bash
# run.sh JOB OUTDIR : boot the VM on a fresh image, run JOB, copy runs/ back
cd /home/claude/pqc/vm; V=6.8.0-163-generic
rm -rf root/home/claude; mkdir -p root/home/claude/pqc/ossl/inst; cp -r ../ossl/inst/lib root/home/claude/pqc/ossl/inst/; mkdir root/home/claude/pqc/v3; (cd ../v3; cp -r bin certs config python scripts /home/claude/pqc/vm/root/home/claude/pqc/v3/)
cp init root/init; chmod +x root/init; cp "$1" root/job.sh; rm -f disk.img; mkfs.ext4 -q -d root disk.img 3G
qemu-system-x86_64 -M q35 -cpu max -accel tcg,thread=multi -smp 2 -m 3500 -nographic -no-reboot -kernel k/boot/vmlinuz-$V -append "root=/dev/vda rw console=ttyS0 init=/init quiet mitigations=off" -drive file=disk.img,format=raw,if=virtio -net none < /dev/null
mkdir -p "$2"; debugfs -R "rdump /home/claude/pqc/v3/runs $2" disk.img 2>/dev/null
