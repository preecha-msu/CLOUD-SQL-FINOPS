#!/usr/bin/env bash
set -euo pipefail
# Usage on GCE VM: sudo bash gcp_bootstrap_and_run.sh GCE_N2_INTEL_PDSSD
ENV_TAG="${1:-GCE_N2_INTEL_PDSSD}"

echo "=== [1/4] Formatting & Mounting 500GB pd-ssd at /mnt/pd_ssd (ext4, noatime) ==="
SSD_DEV="/dev/disk/by-id/google-finops-ssd"
if [ -b "$SSD_DEV" ]; then
  blkid "$SSD_DEV" >/dev/null 2>&1 || mkfs.ext4 -F -m 0 "$SSD_DEV"
  mkdir -p /mnt/pd_ssd
  mountpoint -q /mnt/pd_ssd || mount -o noatime,nodiratime,discard "$SSD_DEV" /mnt/pd_ssd
fi
mkdir -p /mnt/pd_ssd/finops_data_lake /mnt/pd_ssd/finops_workspace

echo "=== [2/4] Installing Docker Engine + Python Dependencies & Moving Docker Root to /mnt/pd_ssd ==="
if ! command -v docker >/dev/null 2>&1; then
  apt-get update -y
  apt-get install -y ca-certificates curl gnupg python3-pip python3-venv
  curl -fsSL https://get.docker.com | sh
fi
systemctl stop docker || true
mkdir -p /mnt/pd_ssd/docker_root /etc/docker
cat <<'EOF' > /etc/docker/daemon.json
{
  "data-root": "/mnt/pd_ssd/docker_root"
}
EOF
systemctl start docker

python3 -m venv /mnt/pd_ssd/venv
source /mnt/pd_ssd/venv/bin/activate
pip install --upgrade pip
pip install numpy pandas pyarrow psycopg[binary] pymysql

echo "=== [3/4] Pulling Exact @sha256 Digest-Locked Images & Building DuckDB ==="
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cp -r "$SCRIPT_DIR" /mnt/pd_ssd/finops_workspace/portable_runner
cd /mnt/pd_ssd/finops_workspace/portable_runner

python3 - <<'PY'
import json, subprocess
man = json.load(open("VERSION_PARITY_MANIFEST.json"))
for k in ["pg17", "mysql84", "mariadb", "clickhouse", "py_base"]:
    subprocess.run(["docker", "pull", "--platform", "linux/amd64", man["locked_images"][k]["locked_digest_ref"]], check=True)
subprocess.run(["docker", "build", "--platform", "linux/amd64", "-t", "finops/duckdb-locked:v2", "-f", "duckdb_image/Dockerfile.rebuild", "duckdb_image"], check=True)
PY

echo "=== [4/4] Executing Full Cloud Verification Suite ($ENV_TAG) ==="
export FINOPS_ROOT="/mnt/pd_ssd/finops_workspace"
export FINOPS_STACK_DIR="/mnt/pd_ssd/finops_workspace/portable_runner"
export FINOPS_LAKE_DIR="/mnt/pd_ssd/finops_data_lake"
export FINOPS_ENV_TAG="$ENV_TAG"

python3 step_c1_1_core500k_randomized_10reps.py --start-rep 1 --end-rep 10
python3 step_c1_3_tpch_sf1_out_of_sample.py
python3 step_c1_4_concurrency_5engines.py
python3 step_c1_2_multiscale_5engines.py --scales 1000000 10000000 --reps 3

echo "=== [CLOUD SUITE COMPLETE: ALL LOGS IN /mnt/pd_ssd/finops_workspace/07_experiments_v2/raw_logs_5engines_oss] ==="
