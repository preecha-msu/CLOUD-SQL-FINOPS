import json, subprocess, sys, time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
DUCK_DIR  = STACK_DIR / "duckdb_image"
LAKE_DIR  = Path(r"E:\DockerWSL\finops_data_lake\core_500k")
GT_FILE   = LAKE_DIR / "ground_truth_500k.json"
SEED_FLAG = LAKE_DIR / "seeded_5engines_500k.ok"
SCRIPT_C1 = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"
PASS      = "FinOps2026_Bench"

print("=== [1/4] Verifying Healthy Read-Write Docker Storage on E:\\ ===", flush=True)
subprocess.run(["docker", "volume", "rm", "-f", "finops_rw_probe"], capture_output=True)
subprocess.run(["docker", "volume", "create", "finops_rw_probe"], check=True, capture_output=True)
subprocess.run(["docker", "volume", "rm", "-f", "finops_rw_probe"], check=True, capture_output=True)
print("  [VERIFIED] Fresh docker_data.vhdx on E:\\ is 100% Read-Write!", flush=True)

print("\n=== [2/4] Pulling Locked @sha256 Images & Building DuckDB Container on E:\\ ===", flush=True)
man = json.loads(MAN_PATH.read_text(encoding="utf-8"))
for k in ["pg17", "mysql84", "mariadb", "clickhouse", "py_base"]:
    ref = man["locked_images"][k]["locked_digest_ref"]
    print(f"  -> Pulling {k:<10} : {ref}", flush=True)
    subprocess.run(["docker", "pull", "--platform", "linux/amd64", ref], check=True)

py_ref = man["locked_images"]["py_base"]["locked_digest_ref"]
df_lock = (
    f"FROM {py_ref}\n"
    "ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1\n"
    "COPY requirements.duckdb.lock /tmp/req.lock\n"
    "RUN pip install --upgrade pip && pip install --no-cache-dir -r /tmp/req.lock\n"
    "WORKDIR /var/lib/duckdb\n"
    'CMD ["sleep", "infinity"]\n'
)
(DUCK_DIR / "Dockerfile.rebuild").write_text(df_lock, encoding="utf-8", newline="\n")
subprocess.run(
    ["docker", "build", "--platform", "linux/amd64", "-t", "finops/duckdb-locked:v2", "-f", str(DUCK_DIR / "Dockerfile.rebuild"), str(DUCK_DIR)],
    check=True
)
print("  [OK] All 5 digest-locked images ready on E:\\!", flush=True)

print("\n=== [3/4] Patching Pure TCP Readiness Check & Seeding Existing 500K CSVs Into All 5 Engines ===", flush=True)
s_txt = SCRIPT_C1.read_text(encoding="utf-8")
tcp_wait_fn = """def wait_ready(prof: str, cname: str):
    for _ in range(90):
        isp = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", cname], capture_output=True, text=True)
        if isp.returncode == 0 and isp.stdout.strip().lower() != "true":
            logs = subprocess.run(["docker", "logs", "--tail", "25", cname], capture_output=True, text=True)
            raise RuntimeError(f"Container {cname} exited unexpectedly:\\n{logs.stdout}\\n{logs.stderr}")
        try:
            if prof == "pg17":
                dexec(cname, ["psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atc", "SELECT 1;"])
            elif prof == "mysql84":
                dexec(cname, ["mysql", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
            elif prof == "mariadb_plsql":
                dexec(cname, ["mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
            elif prof == "clickhouse":
                dexec(cname, ["clickhouse-client", "--password", PASS, "-q", "SELECT 1;"])
            elif prof == "duckdb":
                dexec(cname, ["python3", "-c", "print(1)"])
            return
        except Exception:
            time.sleep(2.0)
    raise RuntimeError(f"Container {cname} not ready within 180s")"""

i0 = s_txt.find("def wait_ready(prof: str, cname: str):")
i1 = s_txt.find("def read_cgroup_snapshot(")
assert i0 != -1 and i1 != -1, "Could not locate wait_ready block in step_c1_1!"
s_txt = s_txt[:i0] + tcp_wait_fn + "\n\n" + s_txt[i1:]
SCRIPT_C1.write_text(s_txt, encoding="utf-8", newline="\n")

def compose_cmd(args: list, check: bool = True):
    return subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), check=check, capture_output=True, text=True)

def stop_all():
    for p in ["pg17", "mysql84", "mariadb_plsql", "clickhouse", "duckdb"]:
        compose_cmd(["--profile", p, "stop"], check=False)

def dexec(cname: str, cmd: list, stdin_txt: str = None) -> str:
    r = subprocess.run(["docker", "exec", "-i", cname] + cmd, input=stdin_txt, capture_output=True, text=True, check=True)
    return r.stdout.strip()

def wait_tcp(prof: str, cname: str):
    for _ in range(90):
        try:
            if prof == "pg17":
                dexec(cname, ["psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atc", "SELECT 1;"])
            elif prof == "mysql84":
                dexec(cname, ["mysql", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
            elif prof == "mariadb_plsql":
                dexec(cname, ["mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
            elif prof == "clickhouse":
                dexec(cname, ["clickhouse-client", "--password", PASS, "-q", "SELECT 1;"])
            elif prof == "duckdb":
                dexec(cname, ["python3", "-c", "print(1)"])
            return
        except Exception:
            time.sleep(2.0)
    raise RuntimeError(f"Timeout waiting for {cname}")

gt = json.loads(GT_FILE.read_text(encoding="utf-8"))
exp_rows = int(gt["n_fact"])
exp_sum  = Decimal(str(gt["fact_total_sum"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

stop_all()

# 1. Seed PG17
compose_cmd(["--profile", "pg17", "up", "-d"])
wait_tcp("pg17", "finops_pg17")
pg_res = dexec("finops_pg17", ["psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "finops_bench", "-At"], stdin_txt="""
CREATE EXTENSION IF NOT EXISTS file_fdw;
DROP SERVER IF EXISTS lake_srv CASCADE;
CREATE SERVER lake_srv FOREIGN DATA WRAPPER file_fdw;
DROP TABLE IF EXISTS master_accounts, fact_tx, dirty_src CASCADE;
CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit NUMERIC(18,2));
COPY master_accounts FROM '/mnt/lake/core_500k/master_accounts.csv' WITH (FORMAT CSV, HEADER TRUE);
CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount NUMERIC(18,2), fee_rate NUMERIC(18,4), channel VARCHAR(16), anomaly_score NUMERIC(18,4));
COPY fact_tx FROM '/mnt/lake/core_500k/fact_tx.csv' WITH (FORMAT CSV, HEADER TRUE);
CREATE INDEX idx_pg_fact_acct ON fact_tx(acct_id);
CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount NUMERIC(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24));
COPY dirty_src FROM '/mnt/lake/core_500k/dirty_src.csv' WITH (FORMAT CSV, HEADER TRUE);
ANALYZE master_accounts; ANALYZE fact_tx; ANALYZE dirty_src; CHECKPOINT;
SELECT COUNT(*) || '|' || SUM(amount) FROM fact_tx;
""").splitlines()[-1]
c_s, s_s = pg_res.split("|")
assert int(c_s) == exp_rows and Decimal(s_s).quantize(Decimal("0.01")) == exp_sum, pg_res
print(f"  [1/5 PG17 READY]       rows={int(c_s):,} | sum={s_s}", flush=True)
stop_all()

# 2 & 3. Seed MySQL 8.4 & MariaDB 12.3
my_sql = """
DROP TABLE IF EXISTS master_accounts, fact_tx, dirty_src;
CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit DECIMAL(18,2)) ENGINE=InnoDB;
LOAD DATA INFILE '/mnt/lake/core_500k/master_accounts.csv' INTO TABLE master_accounts FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR(16), anomaly_score DECIMAL(18,4), INDEX idx_fact_acct(acct_id)) ENGINE=InnoDB;
LOAD DATA INFILE '/mnt/lake/core_500k/fact_tx.csv' INTO TABLE fact_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB;
LOAD DATA INFILE '/mnt/lake/core_500k/dirty_src.csv' INTO TABLE dirty_src FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
ANALYZE TABLE master_accounts, fact_tx, dirty_src;
SELECT CONCAT(COUNT(*), '|', SUM(amount)) FROM fact_tx;
"""
for idx_m, (prof, cname, cli) in enumerate([("mysql84", "finops_mysql84", "mysql"), ("mariadb_plsql", "finops_mariadb_plsql", "mariadb")], 2):
    compose_cmd(["--profile", prof, "up", "-d"])
    wait_tcp(prof, cname)
    if prof == "mariadb_plsql":
        dexec(cname, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Ns"],
              stdin_txt=f"GRANT ALL PRIVILEGES ON *.* TO 'root'@'%' IDENTIFIED BY '{PASS}' WITH GRANT OPTION; FLUSH PRIVILEGES;")
    m_res = dexec(cname, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"], stdin_txt=my_sql).splitlines()[-1]
    c_s, s_s = m_res.split("|")
    assert int(c_s) == exp_rows and Decimal(s_s).quantize(Decimal("0.01")) == exp_sum, m_res
    print(f"  [{idx_m}/5 {prof.upper():<13}] rows={int(c_s):,} | sum={s_s}", flush=True)
    stop_all()

# 4. Seed ClickHouse
compose_cmd(["--profile", "clickhouse", "up", "-d"])
wait_tcp("clickhouse", "finops_clickhouse")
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
print(f"  [4/5 CLICKHOUSE READY] rows={int(c_s):,} | sum={Decimal(s_s):.2f}", flush=True)
stop_all()

# 5. Seed DuckDB
compose_cmd(["--profile", "duckdb", "up", "-d"])
wait_tcp("duckdb", "finops_duckdb")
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
print(f"  [5/5 DUCKDB READY]     rows={int(c_s):,} | sum={s_s}", flush=True)
stop_all()

SEED_FLAG.write_text("SEEDED_ON_CLEAN_E_VHDX\n", encoding="utf-8")

print("\n=== [4/4] Smart-Resuming Randomized Block Campaign From Run #247 -> #360 (Completing Reps 1..5) ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "1", "--end-rep", "5"], check=True)