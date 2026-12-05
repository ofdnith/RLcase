#!/usr/bin/env bash
# Prepara uma EC2 Ubuntu 24.04 nova: Docker + Compose, swap e atualizações de segurança.
# Rodar uma vez, com sudo. Pode rodar de novo sem estragar nada.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Rode com sudo: sudo bash deploy/aws/instalar.sh" >&2
  exit 1
fi

echo "==> Atualizando pacotes"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get upgrade -y -qq
apt-get install -y -qq ca-certificates curl unattended-upgrades

if ! command -v docker >/dev/null 2>&1; then
  echo "==> Instalando Docker (repositório oficial)"
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -qq
  apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker
usermod -aG docker "${SUDO_USER:-ubuntu}" || true

# A t3.micro tem 1 GB de RAM: 2 GB de swap evitam que o build ou o pipeline sejam mortos por falta de memória.
if ! swapon --show | grep -q /swapfile; then
  echo "==> Criando 2 GB de swap"
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# Logs do Docker com limite, para não encher o disco de 20 GB.
if [ ! -f /etc/docker/daemon.json ]; then
  echo '{"log-driver":"json-file","log-opts":{"max-size":"10m","max-file":"3"}}' > /etc/docker/daemon.json
  systemctl restart docker
fi

docker --version
docker compose version
echo "==> Máquina pronta"
