import hashlib, json, shutil, subprocess, sys, time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
CFG_DIR   = STACK_DIR / "configs"
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
LAKE_DIR  = Path(r"E:\DockerWSL\finops_data_lake\core_500k")
GT_FILE   = LAKE_DIR / "ground_truth_500k.json"
SEED_FLAG = LAKE_DIR / "seeded_5engines_500k.ok"
SCRIPT_C1 = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"
PASS      = "FinOps2026_Bench"

print("=== [1/4] Forensic Check of Previous finops_clickhouse Exit Log ===", flush=True)
ch_log = subprocess.run(["docker", "logs", "--tail", "15", "finops_clickhouse"], capture_output=True, text=True)
print(" ", (ch_log.stdout.strip() or ch_log.stderr.strip() or "(no log)"), flush=True)

print("\n=== [2/4] Moving ClickHouse user_files_path to /mnt (Eliminating Nested :ro Mount in /var/lib/clickhouse) ===", flush=True)
(CFG_DIR / "clickhouse_fair_config.xml").write_text(
    "<clickhouse>\n"
    "    <max_server_memory_usage>17179869184</max_server_memory_usage>\n"
    "    <max_concurrent_queries>64</max_concurrent_queries>\n"
    "    <user_files_path>/mnt/</user_files_path>\n"
    "</clickhouse>\n",
    encoding="utf-8", newline="\n"
)

comp_lines = [
    ln for ln in COMPOSE_F.read_text(encoding="utf-8").splitlines()
    if "/var/lib/clickhouse/user_files/lake" not in ln
]
COMPOSE_F.write_text("\n".join(comp_lines) + "\n", encoding="utf-8", newline="\n")

man = json.loads(MAN_PATH.read_text(encoding="utf-8"))
man["compose_sha256"] = hashlib.sha256(COMPOSE_F.read_bytes()).hexdigest()
MAN_PATH.write_text(json.dumps(man, indent=2), encoding="utf-8", newline="\n")
print("  [OK] Updated clickhouse_fair_config.xml (<user_files_path>/mnt/</user_files_path>) & cleaned compose file.", flush=True)

def compose_cmd(args: list, check: bool = True):
    r = subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"compose {args} failed:\n{r.stderr}\n{r.stdout}")
    return r

def stop_all():
    for p in ["pg17", "mysql84", "mariadb_plsql", "clickhouse", "duckdb"]:
        compose_cmd(["--profile", p, "stop"], check=False)

def dexec(cname: str, cmd: list, stdin_txt: str = None) -> str:
    r = subprocess.run(["docker", "exec", "-i", cname] + cmd, input=stdin_txt, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"exec {cname} failed:\n{r.stderr}\n{r.stdout}")
    return r.stdout.strip()

def wait_fast_fail(prof: str, cname: str):
    for _ in range(60):
        isp = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", cname], capture_output=True, text=True)
        if isp.returncode == 0 and isp.stdout.strip().lower() != "true":
            lg = subprocess.run(["docker", "logs", "--tail", "25", cname], capture_output=True, text=True)
            raise RuntimeError(f"Container {cname} exited:\n{lg.stdout}\n{lg.stderr}")
        try:
            if prof == "clickhouse":
                dexec(cname, ["clickhouse-client", "--password", PASS, "-q", "SELECT 1;"])
            elif prof == "duckdb":
                dexec(cname, ["python3", "-c", "print(1)"])
            return
        except Exception:
            time.sleep(1.5)
    raise RuntimeError(f"Timeout waiting for {cname}")

print("\n=== [3/4] Seeding Remaining Engines [4/5 ClickHouse] & [5/5 DuckDB] (PG17/MySQL84/MariaDB Already Verified!) ===", flush=True)
gt = json.loads(GT_FILE.read_text(encoding="utf-8"))
exp_rows = int(gt["n_fact"])
exp_sum  = Decimal(str(gt["fact_total_sum"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

stop_all()
subprocess.run(["docker", "rm", "-fv", "finops_clickhouse"], capture_output=True)
subprocess.run(["docker", "volume", "rm", "-f", "plsql_finops_5engines_clickhouse_ext4_vol"], capture_output=True)

# 4. Seed ClickHouse
compose_cmd(["--profile", "clickhouse", "up", "-d"])
wait_fast_fail("clickhouse", "finops_clickhouse")
ch_res = dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "--multiquery"], stdin_txt="""
CREATE DATABASE IF NOT EXISTS finops_bench;
DROP TABLE IF EXISTS finops_bench.master_accounts;
CREATE TABLE finops_bench.master_accounts (acct_id Int64, region_code LowCardinality(String), risk_tier LowCardinality(String), credit_limit Decimal(18,2)) ENGINE=MergeTree ORDER BY acct_id;
INSERT INTO finops_bench.master_accounts SELECT * FROM file('lake/core_500k/master_accounts.csv', 'CSVWithNames', 'acct_id Int64, region_code String, risk_tier String, credit_limit Decimal(18,2)');
DROP TABLE IF EXISTS finops_bench.fact_tx;
CREATE TABLE finops_bench.fact_tx (tx_id Int64, acct_id Int64, tx_type LowCardinality(String), amount Decimal(18,2), fee_rate Decimal(18,4), channel LowCardinality(String), anomaly_score Decimal(18,4)) ENGINE=MergeTree ORDER BY (acct_id, tx_id);
INSERT INTO finops_bench.fact_tx SELECT * FROM file('lake/core_500k/fact_tx.csv', 'CSVWithNames', 'tx_id Int64, acct_id Int64, tx_type String, amount Decimal(18,2), fee_rate Decimal(18,4), channel String, anomaly_score Decimal(18,4)');
DROP TABLE IF EXISTS finops_bench.dirty_src;
CREATE TABLE finops_bench.dirty_src (rec_id Int64, acct_id Int64, dirty_amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id;
INSERT INTO finops_bench.dirty_src SELECT * FROM file('lake/core_500k/dirty_src.csv', 'CSVWithNames', 'rec_id Int64, acct_id Int64, dirty_amount Decimal(18,2), national_id String, email String, card_pan String');
OPTIMIZE TABLE finops_bench.master_accounts FINAL; OPTIMIZE TABLE finops_bench.fact_tx FINAL; OPTIMIZE TABLE finops_bench.dirty_src FINAL;
SELECT toString(count()), toString(sum(amount)) FROM finops_bench.fact_tx FORMAT TabSeparated;
""").splitlines()[-1]
c_s, s_s = ch_res.split("\t")
assert int(c_s) == exp_rows and Decimal(s_s).quantize(Decimal("0.01")) == exp_sum, ch_res
print(f"  [4/5 CLICKHOUSE SEEDED] rows={int(c_s):,} | sum={Decimal(s_s):.2f}", flush=True)
stop_all()

# 5. Seed DuckDB
compose_cmd(["--profile", "duckdb", "up", "-d"])
wait_fast_fail("duckdb", "finops_duckdb")
dk_res = dexec("finops_duckdb", ["python3", "-"], stdin_txt="""
import duckdb
con = duckdb.connect('/var/lib/duckdb/finops_core500k.duckdb')
con.execute("SET memory_limit='16GiB'; SET threads=8;")
con.execute("CREATE OR REPLACE TABLE master_accounts (acct_id BIGINT, region_code VARCHAR, risk_tier VARCHAR, credit_limit DECIMAL(18,2)); COPY master_accounts FROM '/mnt/lake/core_500k/master_accounts.csv' (HEADER TRUE);")
con.execute("CREATE OR REPLACE TABLE fact_tx (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR, anomaly_score DECIMAL(18,4)); COPY fact_tx FROM '/mnt/lake/core_500k/fact_tx.csv' (HEADER TRUE);")
con.execute("CREATE OR REPLACE TABLE dirty_src (rec_id BIGINT, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR, email VARCHAR, card_pan VARCHAR); COPY dirty_src FROM '/mnt/lake/core_500k/dirty_src.csv' (HEADER TRUE);")
con.execute("CHECKPOINT;")
c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM fact_tx").fetchone()
print(f"{c}|{s}")
con.close()
""").splitlines()[-1]
c_s, s_s = dk_res.split("|")
assert int(c_s) == exp_rows and Decimal(s_s).quantize(Decimal("0.01")) == exp_sum, dk_res
print(f"  [5/5 DUCKDB SEEDED]     rows={int(c_s):,} | sum={s_s}", flush=True)
stop_all()

SEED_FLAG.write_text("SEEDED_ALL_5_ENGINES_ON_E_VHDX\n", encoding="utf-8")
c_free = shutil.disk_usage("C:\\").free / (1024 ** 3)
e_free = shutil.disk_usage("E:\\").free / (1024 ** 3)
print(f"  [ALL 5/5 ENGINES READY] Drive C:\\ Free = {c_free:.2f} GiB | Drive E:\\ Free = {e_free:.2f} GiB", flush=True)

print("\n=== [4/4] Smart-Resuming Randomized Block Campaign From Run #247 -> #360 (Completing Reps 1..5) ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "1", "--end-rep", "5"], check=True)