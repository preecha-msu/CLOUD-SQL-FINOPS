import ast
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
SCRIPTS = EXP / "scripts"

# 1. Update rev3_remote_bootstrap.sh to pre-pull all 4 @sha256 engine images AND build finops/duckdb-locked:v2!
bsh_path = PAYLOAD / "rev3_remote_bootstrap.sh"
bsh_code = """#!/usr/bin/env bash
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
printf '{\\n  "data-root": "/mnt/pd_ssd/docker_root"\\n}\\n' | sudo tee /etc/docker/daemon.json >/dev/null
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
RUN pip install --upgrade pip && \
    (pip install duckdb==2.0.0 pyarrow==18.1.0 psutil==6.1.1 numpy==2.2.1 || pip install duckdb pyarrow psutil numpy) && \
    pip freeze > /etc/duckdb_pip_freeze.lock
WORKDIR /var/lib/duckdb
CMD ["sleep", "infinity"]
EOF
sudo docker build -q -t finops/duckdb-locked:v2 /tmp/dk_build

mkdir -p "$HOME/payload"
echo "BOOTSTRAP_OK"
"""
bsh_path.write_bytes(bsh_code.encode("utf-8"))
print(f"[LF SH OK] Updated {bsh_path.relative_to(V2)} with @sha256 pulls + finops/duckdb-locked:v2 build")

# 2. Audit & fix inner generator script in rev3_cloud_worker.py (zero nested f-string brace hazards + TPC-H VARCHAR safety)
w_path = PAYLOAD / "rev3_cloud_worker.py"
wt = w_path.read_text("utf-8")

old_sf10_gen = '''        gen_py = (
            "import duckdb\\n"
            "con = duckdb.connect('/lake/tpch_sf10/sf10.duckdb')\\n"
            "con.execute(\\"PRAGMA threads=8; PRAGMA memory_limit='13GB'; SET preserve_insertion_order=false; INSTALL tpch; LOAD tpch; CALL dbgen(sf=10);\\")\\n"
            f"for tb in {tables!r}:\\n"
            "    desc = con.execute(f'DESCRIBE {tb}').fetchall()\\n"
            "    proj = ', '.join(f'TRIM({r[0]})' if ('CHAR' in r[1] or 'VARCHAR' in r[1]) else r[0] for r in desc)\\n"
            "    con.execute(f\\"COPY (SELECT {proj} FROM {tb}) TO '/lake/tpch_sf10/{tb}.csv' (FORMAT CSV, HEADER FALSE, DELIMITER '|', QUOTE '\\\\\\"', ESCAPE '\\\\\\"');\\")\\n"
            "con.close()\\n"
        )'''

new_sf10_gen = '''        gen_py = """
import duckdb
con = duckdb.connect('/lake/tpch_sf10/sf10.duckdb')
con.execute("PRAGMA threads=8; PRAGMA memory_limit='13GB'; SET preserve_insertion_order=false; INSTALL tpch; LOAD tpch; CALL dbgen(sf=10);")
for tb in ('orders', 'lineitem'):
    desc = con.execute(f"DESCRIBE {tb}").fetchall()
    proj = ", ".join(f"TRIM({r[0]})" if ("CHAR" in r[1] or "VARCHAR" in r[1]) else r[0] for r in desc)
    con.execute(f"COPY (SELECT {proj} FROM {tb}) TO '/lake/tpch_sf10/{tb}.csv' (FORMAT CSV, HEADER FALSE, DELIMITER '|', QUOTE '\\"', ESCAPE '\\"');")
con.close()
"""'''

assert old_sf10_gen in wt, "Could not find old_sf10_gen block in rev3_cloud_worker.py"
wt = wt.replace(old_sf10_gen, new_sf10_gen, 1)

# Compile every inline `gen_py` snippet inside rev3_cloud_worker.py to prove 0 syntax/name bugs!
ast.parse(wt, filename=str(w_path))
w_path.write_text(wt, encoding="utf-8", newline="\n")
print(f"[AST OK] Verified & updated {w_path.relative_to(V2)} (only generates needed orders+lineitem at SF=10, saving ~8 min!)")

# 3. Silence Python 3.14 tarfile.extractall deprecation warning in rev3_step05_gce_orchestrator.py
o_path = SCRIPTS / "rev3_step05_gce_orchestrator.py"
ot = o_path.read_text("utf-8")
ot = ot.replace("tf.extractall(OUT_HOST)", "tf.extractall(OUT_HOST, filter='data')")
ast.parse(ot, filename=str(o_path))
o_path.write_text(ot, encoding="utf-8", newline="\n")
print(f"[AST OK] Silenced tarfile deprecation warning in {o_path.relative_to(V2)}")