#!/usr/bin/env bash
set -euo pipefail
USE_NVME="${1:-0}"

export DEBIAN_FRONTEND=noninteractive
sudo apt-get -o DPkg::Lock::Timeout=180 update -qq
sudo apt-get -o DPkg::Lock::Timeout=180 install -y -qq docker.io python3-pip python3-psycopg nvme-cli >/dev/null
sudo pip3 install --break-system-packages -q pymysql "psycopg[binary]" requests >/dev/null || true

sudo mkdir -p /mnt/pd_ssd /mnt/local_nvme
PD_DEV=$(readlink -f /dev/disk/by-id/google-pdssd)
if ! mountpoint -q /mnt/pd_ssd; then
  sudo mkfs.ext4 -F -m 0 "$PD_DEV" >/dev/null
  sudo mount -o discard,noatime "$PD_DEV" /mnt/pd_ssd
fi
sudo chmod 777 /mnt/pd_ssd

if [ "$USE_NVME" = "1" ]; then
  NV_DEV=$(ls /dev/nvme0n1 2>/dev/null || readlink -f /dev/disk/by-id/google-local-nvme-ssd-0)
  if ! mountpoint -q /mnt/local_nvme; then
    sudo mkfs.ext4 -F -m 0 "$NV_DEV" >/dev/null
    sudo mount -o discard,noatime "$NV_DEV" /mnt/local_nvme
  fi
  sudo chmod 777 /mnt/local_nvme
fi

sudo systemctl stop docker.socket docker.service || true
sudo mkdir -p /mnt/pd_ssd/docker_root /mnt/pd_ssd/rev3_results
printf '{\n  "data-root": "/mnt/pd_ssd/docker_root"\n}\n' | sudo tee /etc/docker/daemon.json >/dev/null
sudo systemctl start docker

echo "[BOOT] Pulling locked @sha256 engine images onto /mnt/pd_ssd/docker_root..."
sudo docker pull -q postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7
sudo docker pull -q mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084
sudo docker pull -q mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba
sudo docker pull -q clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b

echo "[BOOT] Building locked finops/duckdb-locked:v2 image..."
mkdir -p /tmp/dk_build
cat << 'EOF' > /tmp/dk_build/Dockerfile
FROM python@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
RUN pip install --upgrade pip &&     (pip install duckdb==2.0.0 pyarrow==18.1.0 psutil==6.1.1 numpy==2.2.1 || pip install duckdb pyarrow psutil numpy) &&     pip freeze > /etc/duckdb_pip_freeze.lock
WORKDIR /var/lib/duckdb
CMD ["sleep", "infinity"]
EOF
sudo docker build -q -t finops/duckdb-locked:v2 /tmp/dk_build

mkdir -p "$HOME/payload"
echo "BOOTSTRAP_OK"
