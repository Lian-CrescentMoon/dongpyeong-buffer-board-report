#!/bin/sh
# Pi 5 system settings applied on 2026-10-06 (bench v1), collected into one script.
# These were run as individual commands during the bench build; the content is identical.
set -eu

# 1) TPM on SPI0 CE1 (LetsTrust SLB9672 on GPIO 17-26). Takes effect after reboot.
sudo cp -n /boot/firmware/config.txt /boot/firmware/config.txt.orig
grep -q '^dtoverlay=tpm-slb9670' /boot/firmware/config.txt || printf '\n[all]\ndtparam=spi=on\ndtoverlay=tpm-slb9670\n' | sudo tee -a /boot/firmware/config.txt >/dev/null
sudo apt-get install -y tpm2-tools tpm-udev
sudo usermod -aG tss asclab

# 2) Camera network on the USB LAN adapter (eth1): Pi 5 = 10.42.0.1, DHCP only on this port.
sudo nmcli con add type ethernet ifname eth1 con-name camnet ipv4.method shared \
     ipv4.addresses 10.42.0.1/24 ipv6.method disabled connection.autoconnect yes
sudo mkdir -p /etc/NetworkManager/dnsmasq-shared.d
printf 'dhcp-host=<camera MAC>,10.42.0.152,asclab-pi-4\n' | sudo tee /etc/NetworkManager/dnsmasq-shared.d/camnet.conf >/dev/null

# 3) eth0 (wired, server path) and wlan0 (management) share 192.168.50.0/24:
#    each port answers ARP only for its own address, so traffic to .4 really uses the cable.
printf 'net.ipv4.conf.all.arp_ignore=1\nnet.ipv4.conf.all.arp_announce=2\nnet.ipv4.conf.default.arp_ignore=1\nnet.ipv4.conf.default.arp_announce=2\n' \
  | sudo tee /etc/sysctl.d/90-bb-arp.conf >/dev/null
sudo /usr/sbin/sysctl --system >/dev/null

# 4) Keep the system journal across reboots (to see why a reboot happened).
sudo mkdir -p /var/log/journal && sudo systemctl restart systemd-journald

# Then: ./bb_setup.sh (buffer services, TPM signing key 0x81000002), and
#       sudo systemctl enable --now bb-recorder bb-sealer bb-live-fw bb-live
