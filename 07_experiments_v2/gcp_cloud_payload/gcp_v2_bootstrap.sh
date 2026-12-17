#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
export FINOPS_BUCKET="cascade-sql-v4-msu-2026-finops-v2-lake"
exec > >(tee -a /var/log/finops_v2_bootstrap.log) 2>&1

echo "=== [BOOT 1/6] Setting 6h Billing Failsafe & Installing Core Packages ==="
shutdown -c || true
shutdown -h +360 "FINOPS-V2 6h maximum billing cap" &

apt-get update -y
apt-get install -y curl ca-certificates gnupg lsb-release fuse3 python3 python3-pip python3-venv jq docker.io postgresql-common

echo "=== [BOOT 2/6] Installing gcsfuse & Mounting GCS Lake (/mnt/gcs_lake) ==="
curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg | gpg --dearmor --yes -o /usr/share/keyrings/gcsfuse.gpg
CODENAME=$(lsb_release -cs)
echo "deb [signed-by=/usr/share/keyrings/gcsfuse.gpg] https://packages.cloud.google.com/apt gcsfuse-${CODENAME} main" > /etc/apt/sources.list.d/gcsfuse.list
if ! apt-get update -y; then
  echo "deb [signed-by=/usr/share/keyrings/gcsfuse.gpg] https://packages.cloud.google.com/apt gcsfuse-jammy main" > /etc/apt/sources.list.d/gcsfuse.list
  apt-get update -y
fi
apt-get install -y gcsfuse
grep -q '^user_allow_other' /etc/fuse.conf || echo 'user_allow_other' >> /etc/fuse.conf
mkdir -p /mnt/gcs_lake /mnt/bench
mountpoint -q /mnt/gcs_lake || gcsfuse --implicit-dirs -o allow_other "${FINOPS_BUCKET}" /mnt/gcs_lake
chmod 755 /mnt/bench

echo "=== [BOOT 3/6] Installing & Tuning PostgreSQL 17 (8GB shared_buffers, 4 parallel workers) ==="
/usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y
apt-get install -y postgresql-17
cat <<'PGCONF' > /etc/postgresql/17/main/conf.d/99-finops-v2.conf
listen_addresses = '127.0.0.1'
port = 5432
shared_buffers = 8GB
effective_cache_size = 20GB
work_mem = 256MB
maintenance_work_mem = 2GB
max_wal_size = 4GB
min_wal_size = 1GB
checkpoint_completion_target = 0.9
max_worker_processes = 8
max_parallel_workers = 8
max_parallel_workers_per_gather = 4
PGCONF
sed -i 's/scram-sha-256/trust/g; s/md5/trust/g; s/peer/trust/g' /etc/postgresql/17/main/pg_hba.conf
systemctl restart postgresql
su - postgres -c "psql -tc \"SELECT 1 FROM pg_database WHERE datname='finops_gcp_v2'\" | grep -q 1 || psql -c 'CREATE DATABASE finops_gcp_v2;'"

echo "=== [BOOT 4/6] Preparing Isolated MySQL 8.4 LTS Container Launcher (12GB Buffer Pool, 4GB Redo) ==="
systemctl enable --now docker
docker pull mysql:8.4
cat <<'MYSH' > /usr/local/bin/start_mysql84.sh
#!/usr/bin/env bash
set -e
mkdir -p /mnt/bench/mysql_data /mnt/bench/mysql_tmp
chmod 777 /mnt/bench/mysql_data /mnt/bench/mysql_tmp
if docker ps -a --format '{{.Names}}' | grep -q '^finops_mysql84$'; then
  docker start finops_mysql84
else
  docker run -d --name finops_mysql84 --network=host \
    -v /mnt/bench/mysql_data:/var/lib/mysql \
    -v /mnt/bench/mysql_tmp:/mnt/mysql_tmp \
    -v /mnt/bench:/mnt/bench \
    -v /mnt/gcs_lake:/mnt/gcs_lake \
    -e MYSQL_ALLOW_EMPTY_PASSWORD=yes \
    mysql:8.4 \
    --port=3307 --tmpdir=/mnt/mysql_tmp --local-infile=1 --secure-file-priv="" \
    --innodb-buffer-pool-size=12G --innodb-redo-log-capacity=4G \
    --innodb-flush-log-at-trx-commit=1 --temptable-max-ram=1073741824 \
    --tmp-table-size=536870912 --max-heap-table-size=536870912 \
    --net-read-timeout=14400 --net-write-timeout=14400 --wait-timeout=28800 \
    --log-bin-trust-function-creators=1 --max-connections=200
fi
for i in $(seq 1 60); do
  if docker exec finops_mysql84 mysqladmin --protocol=tcp -h 127.0.0.1 -P 3307 -u root ping >/dev/null 2>&1; then
    docker exec finops_mysql84 mysql --protocol=tcp -h 127.0.0.1 -P 3307 -u root -e "CREATE DATABASE IF NOT EXISTS finops_gcp_v2;"
    exit 0
  fi
  sleep 2
done
exit 1
MYSH
chmod +x /usr/local/bin/start_mysql84.sh
/usr/local/bin/start_mysql84.sh
docker stop finops_mysql84

echo "=== [BOOT 5/6] Creating Python Virtualenv & Installing DuckDB / Drivers ==="
python3 -m venv /opt/finops_venv
/opt/finops_venv/bin/pip install --upgrade pip
/opt/finops_venv/bin/pip install duckdb "psycopg[binary]" pymysql pyarrow pandas numpy psutil

echo "=== [BOOT 6/6] Launching 636-Run 3-Engine Cloud Benchmark Campaign ==="
sed -i 's/\r$//' /root/gcp_v2_runner.py
nohup /opt/finops_venv/bin/python /root/gcp_v2_runner.py > /var/log/finops_v2_runner.out 2>&1 &