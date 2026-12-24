#!/usr/bin/env bash
# One-time hardening and Docker install for a fresh Ubuntu 24.04 VM (OCI Always Free A1,
# arm64). Run once:  sudo bash deploy/setup-server.sh
# Opens only 22 (SSH, keys only), 80 and 443. Installs nothing paid.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "run with sudo" >&2; exit 1; }
. /etc/os-release
[[ "$ID" == "ubuntu" ]] || { echo "this script supports Ubuntu only" >&2; exit 1; }
admin_user="${SUDO_USER:-ubuntu}"

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl git python3 unattended-upgrades iptables-persistent

# Docker Engine + Compose plugin from Docker's official repository.
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update -q
apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker
# Note: the docker group is root-equivalent. Only the VM's admin account is added.
usermod -aG docker "$admin_user"

# Automatic security updates.
dpkg-reconfigure -fnoninteractive unattended-upgrades

# SSH: keys only, no root login.
cat > /etc/ssh/sshd_config.d/90-ultron.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
CONF
sshd -t && systemctl reload ssh

# Host firewall. OCI Ubuntu images ship iptables rules that reject everything except SSH;
# allow 80/443 ahead of the final REJECT and persist. (The OCI Security List must also allow
# 80 and 443; see docs/OPERATIONS.md.)
for port in 80 443; do
  iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null \
    || iptables -I INPUT 5 -p tcp --dport "$port" -m state --state NEW -j ACCEPT
done
netfilter-persistent save

# 2 GB swap so a build cannot run the VM out of memory.
if ! swapon --show | grep -q .; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

echo "Done. Log out and back in (docker group), then continue with docs/OPERATIONS.md."
