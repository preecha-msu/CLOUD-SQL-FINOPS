import json, subprocess, sys, time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
LAKE_DIR  = Path(r"E:\DockerWSL\finops_data_lake\core_500k")
GT_FILE   = LAKE_DIR / "ground_truth_500k.json"
SCRIPT_C1 = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"
PASS      = "FinOps2026_Bench"

gt = json.loads(GT_FILE.read_text(encoding="utf-8"))
exp_rows = int(gt["n_fact"])
exp_sum  = Decimal(str(gt["fact_total_sum"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

print("=== [1/4] Forensic Inspection of finops_mysql84 State & Logs ===", flush=True)
st = subprocess.run(
    ["docker", "inspect", "-f", "Running={{.State.Running}} | Status={{.State.Status}} | ExitCode={{.State.ExitCode}} | OOMKilled={{.State.OOMKilled}}", "finops_mysql84"],
    capture_output=True, text=True
)
print("  Container State:", st.stdout.strip() or st.stderr.strip(), flush=True)

logs = subprocess.run(["docker", "logs", "--tail", "35", "finops_mysql84"], capture_output=True, text=True)
log_tail = (logs.stdout + "\n" + logs.stderr).strip()
print("  --- Last 35 Lines of finops_mysql84 Logs ---", flush=True)
for ln in log_tail.splitlines()[-20:]:
    print("   ", ln, flush=True)

def wait_mysql_tcp(max_sec: int = 180) -> bool:
    for elapsed in range(0, max_sec, 3):
        isp = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", "finops_mysql84"], capture_output=True, text=True)
        if isp.returncode != 0 or isp.stdout.strip().lower() != "true":
            return False
        ping = subprocess.run(
            ["docker", "exec", "finops_mysql84", "mysql", "-h", "127.0.0.1", "-P", "3306", "--protocol=TCP", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"],
            capture_output=True, text=True
        )
        if ping.returncode == 0 and ping.stdout.strip() == "1":
            return True
        print(f"  ... waiting for mysqld 16GiB buffer pool / crash recovery ({elapsed+3}s / {max_sec}s) ...", flush=True)
        time.sleep(3)
    return False

print("\n=== [2/4] Checking MySQL 8.4 Readiness & Base Table Integrity ===", flush=True)
needs_reseed = False
if wait_mysql_tcp(120):
    chk = subprocess.run(
        ["docker", "exec", "finops_mysql84", "mysql", "-h", "127.0.0.1", "-P", "3306", "--protocol=TCP", "-uroot", f"-p{PASS}", "-Nse",
         "SELECT CONCAT(COUNT(*), '|', COALESCE(SUM(amount), 0)) FROM finops_bench.fact_tx;"],
        capture_output=True, text=True
    )
    if chk.returncode == 0 and "|" in chk.stdout:
        c_str, s_str = chk.stdout.strip().splitlines()[-1].split("|")
        c_val = int(c_str)
        s_val = Decimal(s_str).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if c_val == exp_rows and s_val == exp_sum:
            print(f"  [HEALTHY] InnoDB crash recovery succeeded! fact_tx intact: rows={c_val:,}, sum={s_val:,.2f}", flush=True)
        else:
            print(f"  [MISMATCH] fact_tx has ({c_val}, {s_val}) vs ({exp_rows}, {exp_sum}) -> triggering clean volume re-seed.", flush=True)
            needs_reseed = True
    else:
        needs_reseed = True
else:
    print("  [CRASHED VOLUME DETECTED] Recreating clean mysql84_ext4_vol & reloading canonical 500K CSVs...", flush=True)
    needs_reseed = True

if needs_reseed:
    subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "rm", "-sfv", "mysql84"], cwd=str(STACK_DIR), check=False)
    subprocess.run(["docker", "volume", "rm", "-f", "plsql_finops_5engines_mysql84_ext4_vol"], check=False)
    subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "up", "-d"], cwd=str(STACK_DIR), check=True)
    if not wait_mysql_tcp(210):
        logs2 = subprocess.run(["docker", "logs", "--tail", "40", "finops_mysql84"], capture_output=True, text=True)
        raise RuntimeError(f"Fresh finops_mysql84 failed to start:\n{logs2.stdout}\n{logs2.stderr}")

    my_seed = """
    DROP TABLE IF EXISTS master_accounts, fact_tx, dirty_src;
    CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit DECIMAL(18,2)) ENGINE=InnoDB;
    LOAD DATA INFILE '/mnt/lake/core_500k/master_accounts.csv' INTO TABLE master_accounts FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
    CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR(16), anomaly_score DECIMAL(18,4), INDEX idx_fact_acct(acct_id)) ENGINE=InnoDB;
    LOAD DATA INFILE '/mnt/lake/core_500k/fact_tx.csv' INTO TABLE fact_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
    CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB;
    LOAD DATA INFILE '/mnt/lake/core_500k/dirty_src.csv' INTO TABLE dirty_src FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
    ANALYZE TABLE master_accounts, fact_tx, dirty_src;
    SELECT CONCAT(COUNT(*), '|', SUM(amount), '|', ROUND(@@innodb_buffer_pool_size/1073741824, 1)) FROM fact_tx;
    """
    r_seed = subprocess.run(
        ["docker", "exec", "-i", "finops_mysql84", "mysql", "-h", "127.0.0.1", "-P", "3306", "--protocol=TCP", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"],
        input=my_seed, capture_output=True, text=True, check=True
    )
    c_str, s_str, bgb = r_seed.stdout.strip().splitlines()[-1].split("|")
    assert int(c_str) == exp_rows and Decimal(s_str).quantize(Decimal("0.01")) == exp_sum and bgb == "16.0", f"Reseed parity error: {r_seed.stdout}"
    print(f"  [RESEED VERIFIED] MySQL 8.4 restored: rows={int(c_str):,}, sum={s_str}, buffer_pool={bgb} GiB", flush=True)

subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "stop"], cwd=str(STACK_DIR), check=False)

print("\n=== [3/4] Upgrading wait_ready() in step_c1_1 to 180s TCP Check for 16GiB Buffer Pools ===", flush=True)
s_txt = SCRIPT_C1.read_text(encoding="utf-8")
old_wait = """def wait_ready(prof: str, cname: str):
    for _ in range(45):
        try:
            if prof == "pg17":
                dexec(cname, ["psql", "-U", "postgres", "-d", "finops_bench", "-Atc", "SELECT 1;"])
            elif prof == "mysql84":
                dexec(cname, ["mysql", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
            elif prof == "mariadb_plsql":
                dexec(cname, ["mariadb", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
            elif prof == "clickhouse":
                dexec(cname, ["clickhouse-client", "--password", PASS, "-q", "SELECT 1;"])
            elif prof == "duckdb":
                dexec(cname, ["python3", "-c", "print(1)"])
            return
        except Exception:
            time.sleep(1.5)
    raise RuntimeError(f"Container {cname} not ready")"""

new_wait = """def wait_ready(prof: str, cname: str):
    for _ in range(90):
        isp = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", cname], capture_output=True, text=True)
        if isp.returncode == 0 and isp.stdout.strip().lower() != "true":
            logs = subprocess.run(["docker", "logs", "--tail", "25", cname], capture_output=True, text=True)
            raise RuntimeError(f"Container {cname} exited unexpectedly:\\n{logs.stdout}\\n{logs.stderr}")
        try:
            if prof == "pg17":
                dexec(cname, ["psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atc", "SELECT 1;"])
            elif prof == "mysql84":
                dexec(cname, ["mysql", "-h", "127.0.0.1", "-P", "3306", "--protocol=TCP", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
            elif prof == "mariadb_plsql":
                dexec(cname, ["mariadb", "-h", "127.0.0.1", "-P", "3306", "--protocol=TCP", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
            elif prof == "clickhouse":
                dexec(cname, ["clickhouse-client", "--password", PASS, "-q", "SELECT 1;"])
            elif prof == "duckdb":
                dexec(cname, ["python3", "-c", "print(1)"])
            return
        except Exception:
            time.sleep(2.0)
    raise RuntimeError(f"Container {cname} not ready within 180s")"""

if old_wait in s_txt:
    s_txt = s_txt.replace(old_wait, new_wait)
    SCRIPT_C1.write_text(s_txt, encoding="utf-8", newline="\n")
    print("  [OK] Upgraded wait_ready() to 180s TCP readiness check with fail-fast exit log inspection.", flush=True)

print("\n=== [4/4] Resuming Randomized Block Campaign From Run #247 -> #360 (Reps 1..5) ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "1", "--end-rep", "5"], check=True)