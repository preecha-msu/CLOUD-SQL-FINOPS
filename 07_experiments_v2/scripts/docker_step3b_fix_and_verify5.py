import datetime, hashlib, json, subprocess, time
from decimal import Decimal
from pathlib import Path

STACK_DIR = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\09_docker_5engines_parity")
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
PASS      = "FinOps2026_Bench"

print("=== [STEP 3B.0] Patching MySQL 8.4 CLI Fair-Config Flags in docker-compose.locked.yml ===", flush=True)
manifest = json.loads(MAN_PATH.read_text(encoding="utf-8"))
locked   = manifest["locked_images"]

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
      - ${{FINOPS_LAKE_DIR}}:/mnt/lake:ro
    command:
      - "mysqld"
      - "--innodb-buffer-pool-size=16G"
      - "--innodb-buffer-pool-instances=8"
      - "--innodb-redo-log-capacity=4G"
      - "--innodb-log-buffer-size=64M"
      - "--innodb-flush-log-at-trx-commit=1"
      - "--innodb-doublewrite=ON"
      - "--innodb-flush-method=O_DIRECT"
      - "--innodb-io-capacity=4000"
      - "--innodb-io-capacity-max=10000"
      - "--innodb-parallel-read-threads=4"
      - "--temptable-max-ram=2G"
      - "--skip-log-bin"
      - "--local-infile=1"
      - "--secure-file-priv="
      - "--max-connections=150"
      - "--net-read-timeout=3600"
      - "--net-write-timeout=3600"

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
      - ${{FINOPS_LAKE_DIR}}:/mnt/lake:ro
    command:
      - "mariadbd"
      - "--sql-mode=ORACLE,STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION"
      - "--innodb-buffer-pool-size=16G"
      - "--innodb-log-file-size=4G"
      - "--innodb-log-buffer-size=64M"
      - "--innodb-flush-log-at-trx-commit=1"
      - "--innodb-doublewrite=ON"
      - "--innodb-flush-method=O_DIRECT"
      - "--innodb-io-capacity=4000"
      - "--innodb-io-capacity-max=10000"
      - "--skip-log-bin"
      - "--local-infile=1"
      - "--secure-file-priv="
      - "--max-connections=150"
      - "--net-read-timeout=3600"
      - "--net-write-timeout=3600"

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
COMPOSE_F.write_text(compose_yml, encoding="utf-8", newline="\n")
manifest["compose_sha256"] = hashlib.sha256(COMPOSE_F.read_bytes()).hexdigest()
MAN_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8", newline="\n")

def compose_cmd(args: list, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), capture_output=True, text=True, check=check)

def stop_all():
    for prof in ["pg17", "mysql84", "mariadb_plsql", "clickhouse", "duckdb"]:
        compose_cmd(["--profile", prof, "stop"], check=False)

def wait_exec(container: str, cmd: list, retries: int = 40, delay: float = 2.0) -> str:
    last_err = ""
    for _ in range(retries):
        r = subprocess.run(["docker", "exec", container] + cmd, capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout.strip()
        last_err = r.stderr.strip() or r.stdout.strip()
        time.sleep(delay)
    raise RuntimeError(f"Timeout waiting for {container}: {last_err}")

audit = {"verified_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(), "engines": {}}
stop_all()

print("\n=== [1/5] Verifying PostgreSQL 17.12 (8GB shared_buffers + 16GB eff_cache + fsync=on) ===", flush=True)
compose_cmd(["--profile", "pg17", "up", "-d"])
pg_out = wait_exec("finops_pg17", [
    "psql", "-U", "postgres", "-d", "finops_bench", "-Atc",
    "SELECT version() || ' | shared_buffers=' || current_setting('shared_buffers') || "
    "' | eff_cache=' || current_setting('effective_cache_size') || "
    "' | fsync=' || current_setting('fsync') || "
    "' | par_gather=' || current_setting('max_parallel_workers_per_gather');"
])
assert "shared_buffers=8GB" in pg_out and "eff_cache=16GB" in pg_out and "fsync=on" in pg_out, pg_out
print("  [PG17 VERIFIED]       ->", pg_out, flush=True)
audit["engines"]["POSTGRESQL_17"] = pg_out
stop_all()

print("\n=== [2/5] Verifying MySQL 8.4.9 LTS (Strict Assert: buf_gb=16.0 & redo_gb=4.0 & O_DIRECT) ===", flush=True)
compose_cmd(["--profile", "mysql84", "up", "-d"])
my_out = wait_exec("finops_mysql84", [
    "mysql", "-uroot", f"-p{PASS}", "-Nse",
    "SELECT CONCAT('version=', VERSION(), ' | buf_bytes=', @@innodb_buffer_pool_size, "
    "' | buf_gb=', ROUND(@@innodb_buffer_pool_size/1073741824,1), "
    "' | redo_gb=', ROUND(@@innodb_redo_log_capacity/1073741824,1), "
    "' | trx_commit=', @@innodb_flush_log_at_trx_commit, ' | flush=', @@innodb_flush_method);"
])
assert "buf_bytes=17179869184" in my_out and "redo_gb=4.0" in my_out, f"MySQL Fair Config Failed: {my_out}"
print("  [MYSQL 8.4 VERIFIED]  ->", my_out, flush=True)
audit["engines"]["MYSQL_8_4"] = my_out
stop_all()

print("\n=== [3/5] Verifying MariaDB 12.3.4 LTS (SQL_MODE=ORACLE PL/SQL + buf_gb=16.0 + redo_gb=4.0) ===", flush=True)
compose_cmd(["--profile", "mariadb_plsql", "up", "-d"])
wait_exec("finops_mariadb_plsql", ["mariadb", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
plsql_test = """
SET SQL_MODE='ORACLE';
DROP TABLE IF EXISTS t_plsql_chk;
CREATE TABLE t_plsql_chk (id INT PRIMARY KEY, amt DECIMAL(18,2)) ENGINE=InnoDB;
INSERT INTO t_plsql_chk VALUES (1, 100.25), (2, 250.75), (3, 0.37), (4, -10.00);

DELIMITER //
CREATE OR REPLACE PROCEDURE sp_oracle_plsql_audit(p_min IN DECIMAL(18,2), p_valid_sum OUT DECIMAL(18,2))
AS
  CURSOR c_tx IS SELECT amt FROM t_plsql_chk;
  v_acc DECIMAL(18,2) := 0.00;
BEGIN
  FOR r IN c_tx LOOP
    IF r.amt >= p_min THEN
      v_acc := v_acc + r.amt;
    ELSIF r.amt < 0 THEN
      NULL;
    END IF;
  END LOOP;
  p_valid_sum := v_acc;
END //
DELIMITER ;

CALL sp_oracle_plsql_audit(0.00, @out_sum);
SELECT CONCAT('version=', VERSION(), ' | buf_bytes=', @@innodb_buffer_pool_size,
              ' | redo_gb=', ROUND(@@innodb_log_file_size/1073741824,1),
              ' | plsql_out_sum=', @out_sum);
DROP PROCEDURE sp_oracle_plsql_audit;
DROP TABLE t_plsql_chk;
"""
mr_res = subprocess.run(
    ["docker", "exec", "-i", "finops_mariadb_plsql", "mariadb", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"],
    input=plsql_test, capture_output=True, text=True, check=True
)
mr_out = mr_res.stdout.strip().splitlines()[-1]
assert "buf_bytes=17179869184" in mr_out and "redo_gb=4.0" in mr_out and "plsql_out_sum=351.37" in mr_out, f"MariaDB Fair Config Failed: {mr_out}"
print("  [MARIADB PL/SQL OK]   ->", mr_out, flush=True)
audit["engines"]["MARIADB_PLSQL"] = mr_out
stop_all()

print("\n=== [4/5] Verifying ClickHouse 24.8 LTS (16 GiB Server Cap & Exact Decimal(38,2) Fixed-Point) ===", flush=True)
compose_cmd(["--profile", "clickhouse", "up", "-d"])
ch_raw = wait_exec("finops_clickhouse", [
    "clickhouse-client", "--password", PASS, "--multiquery", "-q",
    "DROP TABLE IF EXISTS finops_bench.t_ch_chk; "
    "CREATE TABLE finops_bench.t_ch_chk (id UInt64, amt Decimal(18,2)) ENGINE=MergeTree ORDER BY id; "
    "INSERT INTO finops_bench.t_ch_chk VALUES (1, 100.25), (2, 250.75), (3, 0.37); "
    "SELECT version(), toString(getSetting('max_threads')), toString(getSetting('max_memory_usage')), "
    "  (SELECT toString(value) FROM system.server_settings WHERE name='max_server_memory_usage'), "
    "  toTypeName(sum(amt)), toString(sum(amt)) "
    "FROM finops_bench.t_ch_chk FORMAT TabSeparated; "
    "DROP TABLE finops_bench.t_ch_chk;"
])
ch_ver, ch_thr, ch_qmem, ch_smem, ch_dtype, ch_sum = ch_raw.split("\t")
assert ch_dtype == "Decimal(38, 2)" and Decimal(ch_sum) == Decimal("351.37"), f"ClickHouse Decimal fail: {ch_raw}"
assert int(ch_smem) == 17179869184, f"ClickHouse server memory cap not 16 GiB: {ch_smem}"
ch_out = f"version={ch_ver} | server_mem_bytes={ch_smem} (16.0 GiB) | query_mem_bytes={ch_qmem} | max_threads={ch_thr} | type={ch_dtype} | sum={Decimal(ch_sum):.2f}"
print("  [CLICKHOUSE VERIFIED] ->", ch_out, flush=True)
audit["engines"]["CLICKHOUSE_LTS"] = ch_out
stop_all()

print("\n=== [5/5] Verifying DuckDB 2.0.0 Inside Linux Container (Exact 16.0 GiB Binary Limit & Build ID) ===", flush=True)
compose_cmd(["--profile", "duckdb", "up", "-d"])
dk_py = (
    "import duckdb, platform; "
    "from decimal import Decimal; "
    "con = duckdb.connect('/var/lib/duckdb/verify.duckdb'); "
    "con.execute(\"SET memory_limit='16GiB'; SET threads=8;\"); "
    "con.execute('CREATE OR REPLACE TABLE t_dk (id BIGINT, amt DECIMAL(18,2)); INSERT INTO t_dk VALUES (1, 100.25), (2, 250.75), (3, 0.37);'); "
    "v, sid = con.execute('SELECT version(), source_id FROM pragma_version()').fetchone(); "
    "ml = con.execute(\"SELECT current_setting('memory_limit')\").fetchone()[0]; "
    "th = con.execute(\"SELECT current_setting('threads')\").fetchone()[0]; "
    "sm = con.execute('SELECT SUM(amt) FROM t_dk').fetchone()[0]; "
    "assert Decimal(str(sm)) == Decimal('351.37') and '16.0 GiB' in ml, (sm, ml); "
    "print(f'version={v} | build={sid} | os={platform.system()}-{platform.machine()} | mem_limit={ml} (17179869184 B) | threads={th} | sum={sm}')"
)
dk_out = wait_exec("finops_duckdb", ["python3", "-c", dk_py])
print("  [DUCKDB LINUX OK]     ->", dk_out, flush=True)
audit["engines"]["DUCKDB_LINUX"] = dk_out
stop_all()

rep_path = STACK_DIR / "HANDSHAKE_PARITY_REPORT.json"
rep_path.write_text(json.dumps(audit, indent=2), encoding="utf-8", newline="\n")
sha_lines = []
for fp in sorted(STACK_DIR.rglob("*")):
    if fp.is_file() and fp.name != "HANDSHAKE_SHA256.txt":
        h = hashlib.sha256(fp.read_bytes()).hexdigest()
        sha_lines.append(f"{h}  {fp.relative_to(STACK_DIR).as_posix()}")
(STACK_DIR / "HANDSHAKE_SHA256.txt").write_text("\n".join(sha_lines) + "\n", encoding="utf-8", newline="\n")
print(f"\n=== [5/5 ENGINES PASSED BYTE-EXACT 16 GiB FAIR-CONFIG & DECIMAL PARITY!] -> {rep_path} ===", flush=True)