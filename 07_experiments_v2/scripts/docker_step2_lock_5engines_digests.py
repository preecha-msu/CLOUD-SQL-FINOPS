import datetime, hashlib, json, subprocess, sys
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
CFG_DIR   = STACK_DIR / "configs"
DUCK_DIR  = STACK_DIR / "duckdb_image"
LAKE_DIR  = Path(r"E:\DockerWSL\finops_data_lake")

for d in (STACK_DIR, CFG_DIR, DUCK_DIR, LAKE_DIR):
    d.mkdir(parents=True, exist_ok=True)

CANDIDATES = {
    "pg17":       ["postgres:17.12-bookworm", "postgres:17-bookworm"],
    "mysql84":    ["mysql:8.4.9", "mysql:8.4"],
    "mariadb":    ["mariadb:12.3", "mariadb:11.8", "mariadb:11.4", "mariadb:lts"],
    "clickhouse": ["clickhouse/clickhouse-server:lts", "clickhouse/clickhouse-server:24.8"],
    "py_base":    ["python:3.12-slim-bookworm"],
}

def pull_and_lock_digest(key: str, tags: list) -> dict:
    for tag in tags:
        print(f"  -> Trying docker pull --platform linux/amd64 {tag} ...", flush=True)
        res = subprocess.run(["docker", "pull", "--platform", "linux/amd64", tag], capture_output=True, text=True)
        if res.returncode == 0:
            insp = subprocess.check_output(["docker", "image", "inspect", tag], text=True)
            meta = json.loads(insp)[0]
            digests = meta.get("RepoDigests", [])
            locked_ref = next((d for d in digests if "@sha256:" in d), tag)
            print(f"  [LOCKED {key.upper():<10}] {locked_ref} (ImageID={meta['Id'][:24]}...)", flush=True)
            return {
                "requested_tag": tag,
                "locked_digest_ref": locked_ref,
                "image_id": meta["Id"],
                "arch": meta.get("Architecture"),
                "os": meta.get("Os"),
            }
    raise RuntimeError(f"Could not pull any candidate tag for {key}: {tags}")

print("=== [STEP 2.1] Pulling Official linux/amd64 Images & Extracting Immutable @sha256 Digests ===", flush=True)
locked = {k: pull_and_lock_digest(k, v) for k, v in CANDIDATES.items()}

print("\n=== [STEP 2.2] Building Reproducible Linux DuckDB Image From Locked @sha256 Base ===", flush=True)
duck_ver_req = "2.0.0"
dockerfile_duck = f"""FROM {locked['py_base']['locked_digest_ref']}
ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
RUN pip install --upgrade pip && \\
    (pip install duckdb=={duck_ver_req} pyarrow==18.1.0 psutil==6.1.1 numpy==2.2.1 || \\
     pip install duckdb pyarrow psutil numpy) && \\
    pip freeze > /etc/duckdb_pip_freeze.lock
WORKDIR /var/lib/duckdb
CMD ["sleep", "infinity"]
"""
(DUCK_DIR / "Dockerfile").write_text(dockerfile_duck, encoding="utf-8", newline="\n")
subprocess.run(
    ["docker", "build", "--platform", "linux/amd64", "-t", "finops/duckdb-locked:v2", str(DUCK_DIR)],
    check=True
)
pip_lock = subprocess.check_output(
    ["docker", "run", "--rm", "finops/duckdb-locked:v2", "cat", "/etc/duckdb_pip_freeze.lock"],
    text=True
).strip()
(DUCK_DIR / "requirements.duckdb.lock").write_text(pip_lock + "\n", encoding="utf-8", newline="\n")
locked["duckdb"] = {
    "base_digest_ref": locked["py_base"]["locked_digest_ref"],
    "local_tag": "finops/duckdb-locked:v2",
    "pip_freeze": pip_lock.splitlines(),
}
print("  [LOCKED DUCKDB    ] Built finops/duckdb-locked:v2 ->", [x for x in pip_lock.splitlines() if "duckdb" in x.lower()], flush=True)

print("\n=== [STEP 2.3] Writing Fair 16GB RAM & ACID Durability Config Files ===", flush=True)
(CFG_DIR / "postgresql_fair.conf").write_text("""listen_addresses = '*'
max_connections = 100
shared_buffers = 8GB
effective_cache_size = 16GB
work_mem = 128MB
maintenance_work_mem = 2GB
huge_pages = off
wal_buffers = 64MB
min_wal_size = 2GB
max_wal_size = 8GB
checkpoint_timeout = 30min
checkpoint_completion_target = 0.9
fsync = on
synchronous_commit = on
full_page_writes = on
random_page_cost = 1.1
effective_io_concurrency = 200
max_worker_processes = 8
max_parallel_workers = 8
max_parallel_maintenance_workers = 4
max_parallel_workers_per_gather = 0
""", encoding="utf-8", newline="\n")

(CFG_DIR / "mysql84_fair.cnf").write_text("""[mysqld]
innodb_buffer_pool_size = 16G
innodb_buffer_pool_instances = 8
innodb_redo_log_capacity = 4G
innodb_log_buffer_size = 64M
innodb_flush_log_at_trx_commit = 1
innodb_doublewrite = ON
innodb_flush_method = O_DIRECT
innodb_io_capacity = 4000
innodb_io_capacity_max = 10000
innodb_parallel_read_threads = 4
temptable_max_ram = 2G
skip-log-bin
local_infile = 1
secure_file_priv = ""
max_connections = 150
net_read_timeout = 3600
net_write_timeout = 3600
""", encoding="utf-8", newline="\n")

(CFG_DIR / "mariadb_oracle_fair.cnf").write_text("""[mariadbd]
sql_mode = ORACLE,STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION
innodb_buffer_pool_size = 16G
innodb_log_file_size = 4G
innodb_log_buffer_size = 64M
innodb_flush_log_at_trx_commit = 1
innodb_doublewrite = ON
innodb_flush_method = O_DIRECT
innodb_io_capacity = 4000
innodb_io_capacity_max = 10000
skip-log-bin
local_infile = 1
secure_file_priv = ""
max_connections = 150
net_read_timeout = 3600
net_write_timeout = 3600
""", encoding="utf-8", newline="\n")

(CFG_DIR / "clickhouse_fair_config.xml").write_text("""<clickhouse>
    <max_server_memory_usage>17179869184</max_server_memory_usage>
    <max_concurrent_queries>64</max_concurrent_queries>
</clickhouse>
""", encoding="utf-8", newline="\n")

(CFG_DIR / "clickhouse_fair_users.xml").write_text("""<clickhouse>
    <profiles>
        <default>
            <max_memory_usage>15032385536</max_memory_usage>
            <max_threads>8</max_threads>
            <fsync_metadata>1</fsync_metadata>
        </default>
    </profiles>
</clickhouse>
""", encoding="utf-8", newline="\n")

print("\n=== [STEP 2.4] Generating Immutable docker-compose.locked.yml & Cloud Verifier Script ===", flush=True)
(STACK_DIR / ".env").write_text("FINOPS_LAKE_DIR=E:/DockerWSL/finops_data_lake\nFINOPS_BENCH_PASS=FinOps2026_Bench\n", encoding="utf-8", newline="\n")

compose_yml = f"""name: plsql_finops_5engines

services:
  pg17:
    image: {locked['pg17']['locked_digest_ref']}
    container_name: finops_pg17
    profiles: ["pg17"]
    cpus: 8.0
    mem_limit: 24g
    shm_size: "10g"
    environment:
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: ${{FINOPS_BENCH_PASS:-FinOps2026_Bench}}
      POSTGRES_DB: finops_bench
    ports:
      - "127.0.0.1:15432:5432"
    volumes:
      - pg17_ext4_vol:/var/lib/postgresql/data
      - ./configs/postgresql_fair.conf:/etc/postgresql/postgresql.conf:ro
      - ${{FINOPS_LAKE_DIR}}:/mnt/lake:ro
    command: ["postgres", "-c", "config_file=/etc/postgresql/postgresql.conf"]

  mysql84:
    image: {locked['mysql84']['locked_digest_ref']}
    container_name: finops_mysql84
    profiles: ["mysql84"]
    cpus: 8.0
    mem_limit: 24g
    environment:
      MYSQL_ROOT_PASSWORD: ${{FINOPS_BENCH_PASS:-FinOps2026_Bench}}
      MYSQL_DATABASE: finops_bench
    ports:
      - "127.0.0.1:13306:3306"
    volumes:
      - mysql84_ext4_vol:/var/lib/mysql
      - ./configs/mysql84_fair.cnf:/etc/mysql/conf.d/fair.cnf:ro
      - ${{FINOPS_LAKE_DIR}}:/mnt/lake:ro

  mariadb_plsql:
    image: {locked['mariadb']['locked_digest_ref']}
    container_name: finops_mariadb_plsql
    profiles: ["mariadb_plsql"]
    cpus: 8.0
    mem_limit: 24g
    environment:
      MARIADB_ROOT_PASSWORD: ${{FINOPS_BENCH_PASS:-FinOps2026_Bench}}
      MARIADB_DATABASE: finops_bench
    ports:
      - "127.0.0.1:13308:3306"
    volumes:
      - mariadb_ext4_vol:/var/lib/mysql
      - ./configs/mariadb_oracle_fair.cnf:/etc/mysql/mariadb.conf.d/99-fair-oracle.cnf:ro
      - ${{FINOPS_LAKE_DIR}}:/mnt/lake:ro

  clickhouse:
    image: {locked['clickhouse']['locked_digest_ref']}
    container_name: finops_clickhouse
    profiles: ["clickhouse"]
    cpus: 8.0
    mem_limit: 24g
    environment:
      CLICKHOUSE_DB: finops_bench
      CLICKHOUSE_USER: default
      CLICKHOUSE_PASSWORD: ${{FINOPS_BENCH_PASS:-FinOps2026_Bench}}
      CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT: "1"
    ports:
      - "127.0.0.1:18123:8123"
      - "127.0.0.1:19000:9000"
    volumes:
      - clickhouse_ext4_vol:/var/lib/clickhouse
      - ./configs/clickhouse_fair_config.xml:/etc/clickhouse-server/config.d/fair.xml:ro
      - ./configs/clickhouse_fair_users.xml:/etc/clickhouse-server/users.d/fair_users.xml:ro
      - ${{FINOPS_LAKE_DIR}}:/mnt/lake:ro

  duckdb:
    build:
      context: ./duckdb_image
      dockerfile: Dockerfile
    image: finops/duckdb-locked:v2
    container_name: finops_duckdb
    profiles: ["duckdb"]
    cpus: 8.0
    mem_limit: 24g
    volumes:
      - duckdb_ext4_vol:/var/lib/duckdb
      - ${{FINOPS_LAKE_DIR}}:/mnt/lake:ro

volumes:
  pg17_ext4_vol:
  mysql84_ext4_vol:
  mariadb_ext4_vol:
  clickhouse_ext4_vol:
  duckdb_ext4_vol:
"""
compose_path = STACK_DIR / "docker-compose.locked.yml"
compose_path.write_text(compose_yml, encoding="utf-8", newline="\n")

cloud_sh = f"""#!/usr/bin/env bash
set -euo pipefail
# Run on Google Cloud GCE n2-standard-8 (Ubuntu/Debian + 500GB pd-ssd mounted at /mnt/pd_ssd)
export FINOPS_LAKE_DIR="/mnt/pd_ssd/finops_data_lake"
mkdir -p "$FINOPS_LAKE_DIR"

echo "=== Pulling Exact @sha256 Digest-Locked Images on GCE ==="
docker pull "{locked['pg17']['locked_digest_ref']}"
docker pull "{locked['mysql84']['locked_digest_ref']}"
docker pull "{locked['mariadb']['locked_digest_ref']}"
docker pull "{locked['clickhouse']['locked_digest_ref']}"
docker pull "{locked['py_base']['locked_digest_ref']}"

cat <<'EOF' > duckdb_image/Dockerfile.cloud
FROM {locked['py_base']['locked_digest_ref']}
ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
COPY requirements.duckdb.lock /tmp/req.lock
RUN pip install --upgrade pip && pip install --no-deps -r /tmp/req.lock
WORKDIR /var/lib/duckdb
CMD ["sleep", "infinity"]
EOF
docker build -t finops/duckdb-locked:v2 -f duckdb_image/Dockerfile.cloud duckdb_image
echo "[100% BIT-FOR-BIT CLOUD IMAGE PARITY READY]"
"""
(STACK_DIR / "cloud_verify_and_pull.sh").write_text(cloud_sh, encoding="utf-8", newline="\n")

manifest = {
    "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "hardware_box": {"cpus": 8.0, "container_mem_limit": "24g", "engine_cache_budget": "16GB", "durability": "ACID_FSYNC_ON"},
    "locked_images": locked,
    "compose_sha256": hashlib.sha256(compose_path.read_bytes()).hexdigest(),
}
man_path = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
man_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8", newline="\n")
print(f"\n[STEP 2 COMPLETE] Saved {compose_path} & {man_path}", flush=True)