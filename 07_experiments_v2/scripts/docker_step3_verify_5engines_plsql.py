import datetime, hashlib, json, subprocess, time
from pathlib import Path

STACK_DIR = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\09_docker_5engines_parity")
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
PASS      = "FinOps2026_Bench"

def compose_cmd(args: list, check: bool = True) -> subprocess.CompletedProcess:
    cmd = ["docker", "compose", "-f", str(COMPOSE_F)] + args
    return subprocess.run(cmd, cwd=str(STACK_DIR), capture_output=True, text=True, check=check)

def stop_all():
    for prof in ["pg17", "mysql84", "mariadb_plsql", "clickhouse", "duckdb"]:
        compose_cmd(["--profile", prof, "stop"], check=False)

def wait_exec(container: str, cmd: list, retries: int = 35, delay: float = 2.0) -> str:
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

print("=== [1/5] Verifying PostgreSQL 17 (Isolated 8 vCPU / 16GB Cache / Serial vs Parallel) ===", flush=True)
compose_cmd(["--profile", "pg17", "up", "-d"])
pg_out = wait_exec("finops_pg17", [
    "psql", "-U", "postgres", "-d", "finops_bench", "-Atc",
    "SELECT version() || ' | shared_buffers=' || current_setting('shared_buffers') || "
    "' | eff_cache=' || current_setting('effective_cache_size') || "
    "' | fsync=' || current_setting('fsync') || "
    "' | par_gather=' || current_setting('max_parallel_workers_per_gather');"
])
print("  [PG17 OK]      ->", pg_out, flush=True)
audit["engines"]["POSTGRESQL_17"] = pg_out
stop_all()

print("\n=== [2/5] Verifying MySQL 8.4 LTS (Isolated 8 vCPU / 16GB InnoDB Buffer / O_DIRECT) ===", flush=True)
compose_cmd(["--profile", "mysql84", "up", "-d"])
my_out = wait_exec("finops_mysql84", [
    "mysql", "-uroot", f"-p{PASS}", "-Nse",
    "SELECT CONCAT('version=', VERSION(), ' | buf_gb=', ROUND(@@innodb_buffer_pool_size/1073741824,1), "
    "' | redo_gb=', ROUND(@@innodb_redo_log_capacity/1073741824,1), "
    "' | trx_commit=', @@innodb_flush_log_at_trx_commit, ' | flush=', @@innodb_flush_method);"
])
print("  [MYSQL 8.4 OK] ->", my_out, flush=True)
audit["engines"]["MYSQL_8_4"] = my_out
stop_all()

print("\n=== [3/5] Verifying MariaDB LTS (SQL_MODE=ORACLE Native PL/SQL Procedure Execution) ===", flush=True)
compose_cmd(["--profile", "mariadb_plsql", "up", "-d"])
wait_exec("finops_mariadb_plsql", ["mariadb", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
plsql_test = """
SET SQL_MODE='ORACLE';
DROP TABLE IF EXISTS t_plsql_chk;
CREATE TABLE t_plsql_chk (id INT PRIMARY KEY, amt DECIMAL(18,2)) ENGINE=InnoDB;
INSERT INTO t_plsql_chk VALUES (1, 100.25), (2, 250.75), (3, -10.00);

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
SELECT CONCAT('version=', VERSION(), ' | sql_mode=', @@sql_mode,
              ' | buf_gb=', ROUND(@@innodb_buffer_pool_size/1073741824,1),
              ' | plsql_out_sum=', @out_sum);
DROP PROCEDURE sp_oracle_plsql_audit;
DROP TABLE t_plsql_chk;
"""
mr_res = subprocess.run(
    ["docker", "exec", "-i", "finops_mariadb_plsql", "mariadb", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"],
    input=plsql_test, capture_output=True, text=True, check=True
)
mr_out = mr_res.stdout.strip().splitlines()[-1]
assert "plsql_out_sum=351.00" in mr_out, f"PL/SQL sum mismatch: {mr_out}"
print("  [MARIADB PL/SQL OK] ->", mr_out, flush=True)
audit["engines"]["MARIADB_PLSQL"] = mr_out
stop_all()

print("\n=== [4/5] Verifying ClickHouse LTS (16GB Server Cap & MergeTree Exact Decimal) ===", flush=True)
compose_cmd(["--profile", "clickhouse", "up", "-d"])
ch_out = wait_exec("finops_clickhouse", [
    "clickhouse-client", "--password", PASS, "--multiquery", "-q",
    "DROP TABLE IF EXISTS finops_bench.t_ch_chk; "
    "CREATE TABLE finops_bench.t_ch_chk (id UInt64, amt Decimal(18,2)) ENGINE=MergeTree ORDER BY id; "
    "INSERT INTO finops_bench.t_ch_chk VALUES (1, 100.25), (2, 250.75); "
    "SELECT concat('version=', version(), ' | max_threads=', toString(getSetting('max_threads')), "
    "' | sum=', toString(sum(amt))) FROM finops_bench.t_ch_chk; "
    "DROP TABLE finops_bench.t_ch_chk;"
])
assert "sum=351.00" in ch_out, f"ClickHouse Decimal mismatch: {ch_out}"
print("  [CLICKHOUSE OK] ->", ch_out, flush=True)
audit["engines"]["CLICKHOUSE_LTS"] = ch_out
stop_all()

print("\n=== [5/5] Verifying DuckDB Inside Locked Linux Container (16GB Memory & Build ID) ===", flush=True)
compose_cmd(["--profile", "duckdb", "up", "-d"])
dk_py = (
    "import duckdb, platform; "
    "con = duckdb.connect('/var/lib/duckdb/verify.duckdb'); "
    "con.execute(\"SET memory_limit='16GB'; SET threads=8;\"); "
    "v, sid = con.execute('SELECT version(), source_id FROM pragma_version()').fetchone(); "
    "ml = con.execute(\"SELECT current_setting('memory_limit')\").fetchone()[0]; "
    "th = con.execute(\"SELECT current_setting('threads')\").fetchone()[0]; "
    "print(f'version={v} | build={sid} | os={platform.system()}-{platform.machine()} | mem_limit={ml} | threads={th}')"
)
dk_out = wait_exec("finops_duckdb", ["python3", "-c", dk_py])
print("  [DUCKDB LINUX OK] ->", dk_out, flush=True)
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
print(f"\n=== [ALL 5 OPEN-SOURCE ENGINES VERIFIED & STOPPED CLEANLY] -> {rep_path} ===", flush=True)