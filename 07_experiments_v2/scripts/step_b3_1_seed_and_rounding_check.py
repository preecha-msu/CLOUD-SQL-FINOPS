import csv, datetime, hashlib, json, math, subprocess, time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
LAKE_HOST = Path(r"E:\DockerWSL\finops_data_lake")
SMOKE_DIR = LAKE_HOST / "smoke_100k"
SMOKE_DIR.mkdir(parents=True, exist_ok=True)
PASS      = "FinOps2026_Bench"

def dec2(val_str: str) -> Decimal:
    return Decimal(val_str).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

print("=== [B3.1A] Ensuring ClickHouse user_files/lake Mount & Verifying Kernel drop_caches ===", flush=True)
comp_txt = COMPOSE_F.read_text(encoding="utf-8")
ch_mount = "- ${FINOPS_LAKE_DIR}:/var/lib/clickhouse/user_files/lake:ro"
if ch_mount not in comp_txt:
    comp_txt = comp_txt.replace(
        "      - ${FINOPS_LAKE_DIR}:/mnt/lake:ro\n\n  duckdb:",
        f"      - ${{FINOPS_LAKE_DIR}}:/mnt/lake:ro\n      {ch_mount}\n\n  duckdb:"
    )
    COMPOSE_F.write_text(comp_txt, encoding="utf-8", newline="\n")
    man = json.loads(MAN_PATH.read_text(encoding="utf-8"))
    man["compose_sha256"] = hashlib.sha256(COMPOSE_F.read_bytes()).hexdigest()
    MAN_PATH.write_text(json.dumps(man, indent=2), encoding="utf-8", newline="\n")
    print("  [OK] Added ClickHouse /var/lib/clickhouse/user_files/lake mount.", flush=True)

man = json.loads(MAN_PATH.read_text(encoding="utf-8"))
py_base_img = man["locked_images"]["py_base"]["locked_digest_ref"]
dc_res = subprocess.run(
    ["docker", "run", "--rm", "--privileged", py_base_img, "sh", "-c", "sync && echo 3 > /proc/sys/vm/drop_caches"],
    capture_output=True, text=True
)
assert dc_res.returncode == 0, f"Kernel drop_caches check failed: {dc_res.stderr}"
print("  [OK] Linux kernel page-cache flush (echo 3 > /proc/sys/vm/drop_caches) verified in WSL2.", flush=True)

print("\n=== [B3.1B] Generating Deterministic Smoke Dataset & Ground-Truth Exact Decimal Checksums ===", flush=True)
N_FACT  = 100_000
N_ACCT  = 5_000
N_JSON  = 50_000
N_M1    = 20_000
N_M6    = 25_000
GAMMA   = math.log(0.20) / math.log(0.80)

master_csv = SMOKE_DIR / "master_accounts.csv"
fact_csv   = SMOKE_DIR / "fact_tx.csv"
dirty_csv  = SMOKE_DIR / "dirty_src.csv"
jsonl_f    = SMOKE_DIR / "events_50k.jsonl"
parquet_f  = SMOKE_DIR / "events_50k.parquet"

REGIONS = ["TH-BKK", "TH-KKN", "SG-SIN", "US-CENTRAL1", "ASIA-SE1"]
TIERS   = ["INSTITUTIONAL", "PLATINUM", "GOLD", "STANDARD"]
TIER_FEE_MAP = {
    "INSTITUTIONAL": Decimal("0.0050"),
    "PLATINUM":      Decimal("0.0075"),
    "GOLD":          Decimal("0.0100"),
    "STANDARD":      Decimal("0.0150"),
}

acct_tier = {}
with open(master_csv, "w", encoding="utf-8", newline="\n") as mf:
    w = csv.writer(mf, lineterminator="\n")
    w.writerow(["acct_id", "region_code", "risk_tier", "credit_limit"])
    for aid in range(1, N_ACCT + 1):
        reg = REGIONS[aid % 5]
        tr  = TIERS[aid % 4]
        clim = f"{20000 + ((aid * 7919) % 980000):.2f}"
        acct_tier[aid] = tr
        w.writerow([aid, reg, tr, clim])

rng = np.random.default_rng(20261211)
tx_ids = np.arange(1, N_FACT + 1, dtype=np.int64)
accts  = np.clip((np.power(rng.random(N_FACT), GAMMA) * N_ACCT).astype(np.int64) + 1, 1, N_ACCT)
cents  = rng.integers(2500, 500001, size=N_FACT, dtype=np.int64)

CHANNELS = ["MOBILE", "API_GW", "BRANCH", "POS_QR"]
TX_TYPES = ["TRANSFER", "PAYMENT", "SETTLEMENT", "FX_SWAP"]
FEE_DEC  = Decimal("0.0125")
MULT_M1  = Decimal("1.0125")

sum_fact_all = Decimal("0.00")
sum_m1_20k   = Decimal("0.00")
sum_m2_anom  = Decimal("0.00")
cnt_m2_anom  = 0
sum_m4_clean = Decimal("0.00")
cnt_m4_clean = 0
sum_m4_quar  = Decimal("0.00")
cnt_m4_quar  = 0
sum_m6_25k   = Decimal("0.00")

with open(fact_csv, "w", encoding="utf-8", newline="\n") as ff, \
     open(dirty_csv, "w", encoding="utf-8", newline="\n") as df:
    wf = csv.writer(ff, lineterminator="\n")
    wd = csv.writer(df, lineterminator="\n")
    wf.writerow(["tx_id", "acct_id", "tx_type", "amount", "fee_rate", "channel", "anomaly_score"])
    wd.writerow(["rec_id", "acct_id", "dirty_amount", "national_id", "email", "card_pan"])

    for i in range(N_FACT):
        tid = int(tx_ids[i])
        aid = int(accts[i])
        amt_d = Decimal(int(cents[i])) / Decimal(100)
        amt_s = f"{amt_d:.2f}"
        tt = TX_TYPES[tid % 4]
        ch = CHANNELS[(tid // 2) % 4]
        if tid % 20 == 0:
            anom_s = f"{0.9200 + ((tid % 70) / 1000.0):.4f}"
            is_anom = True
        else:
            anom_s = f"{0.0100 + ((tid % 800) / 1000.0):.4f}"
            is_anom = False

        wf.writerow([tid, aid, tt, amt_s, "0.0125", ch, anom_s])
        sum_fact_all += amt_d

        if tid <= N_M1:
            sum_m1_20k += (amt_d * MULT_M1).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if is_anom:
            sum_m2_anom += amt_d
            cnt_m2_anom += 1
        if tid <= N_M6:
            rfee = TIER_FEE_MAP[acct_tier[aid]]
            sum_m6_25k += (amt_d * rfee).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        nid = f"14401{tid % 100000000:08d}"
        eml = f"cust_{aid}@enterprise.co.th"
        pan = f"4532-7700-1234-{aid % 10000:04d}"
        if tid % 20 == 0:
            damt_d = -amt_d
            sum_m4_quar += damt_d
            cnt_m4_quar += 1
        else:
            damt_d = amt_d
            sum_m4_clean += damt_d
            cnt_m4_clean += 1
        wd.writerow([tid, aid, f"{damt_d:.2f}", nid, eml, pan])

eid = np.arange(1, N_JSON + 1, dtype=np.int64)
eos = np.where(eid % 2 == 0, "Android", "iOS")
eqt = (eid % 4) + 1
UNIT_P = Decimal("125.50")
sum_m3_json = Decimal(int(eqt.sum())) * UNIT_P

with open(jsonl_f, "w", encoding="utf-8", newline="\n") as jf:
    jf.writelines([
        f'{{"event_id":{int(i)},"device_os":"{o}","qty":{int(q)},"unit_price":125.50}}\n'
        for i, o, q in zip(eid, eos, eqt)
    ])
pq.write_table(
    pa.Table.from_pandas(pd.DataFrame({
        "event_id": eid,
        "device_os": eos,
        "qty": eqt.astype(np.int64),
        "unit_price": np.full(N_JSON, 125.50, dtype=np.float64),
    })),
    parquet_f, compression="snappy"
)

sample_email_sha256 = hashlib.sha256(b"cust_1@enterprise.co.th").hexdigest()
ground_truth = {
    "n_fact": N_FACT,
    "n_acct": N_ACCT,
    "n_json": N_JSON,
    "n_m1": N_M1,
    "n_m6": N_M6,
    "fact_total_sum": f"{sum_fact_all:.2f}",
    "M1": {"rows_out": N_M1, "checksum": f"{sum_m1_20k:.2f}"},
    "M2": {"rows_out": 20, "matched_events": cnt_m2_anom, "checksum": f"{sum_m2_anom:.2f}"},
    "M3": {"rows_out": 2, "matched_events": N_JSON, "checksum": f"{sum_m3_json:.2f}"},
    "M4": {
        "rows_out": cnt_m4_clean,
        "checksum": f"{sum_m4_clean:.2f}",
        "quar_rows": cnt_m4_quar,
        "quar_sum": f"{sum_m4_quar:.2f}",
        "cust_1_sha256": sample_email_sha256,
    },
    "M5": {"rows_out": N_ACCT, "checksum": f"{sum_fact_all:.2f}"},
    "M6": {"rows_out": N_M6, "checksum": f"{sum_m6_25k:.2f}"},
    "M7": {"rows_out": N_FACT, "checksum": f"{sum_fact_all:.2f}"},
}
gt_path = SMOKE_DIR / "ground_truth_checksums.json"
gt_path.write_text(json.dumps(ground_truth, indent=2), encoding="utf-8", newline="\n")
print("  [OK] Ground-truth checksums:", json.dumps(ground_truth, indent=2), flush=True)

def compose_cmd(args: list, check: bool = True):
    return subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), capture_output=True, text=True, check=check)

def stop_all():
    for p in ["pg17", "mysql84", "mariadb_plsql", "clickhouse", "duckdb"]:
        compose_cmd(["--profile", p, "stop"], check=False)

def wait_exec(cname: str, cmd: list, stdin_txt: str = None, retries: int = 40):
    err = ""
    for _ in range(retries):
        r = subprocess.run(["docker", "exec", "-i", cname] + cmd, input=stdin_txt, capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout.strip()
        err = r.stderr.strip() or r.stdout.strip()
        time.sleep(2.0)
    raise RuntimeError(f"Exec failed on {cname}: {err}")

stop_all()

print("\n=== [B3.1C] Seeding & Auditing Exact Half-Way Rounding + Base Table Parity Across All 5 Engines ===", flush=True)

# 1. PostgreSQL 17.12
compose_cmd(["--profile", "pg17", "up", "-d"])
wait_exec("finops_pg17", ["psql", "-U", "postgres", "-d", "finops_bench", "-Atc", "SELECT 1;"])
pg_seed_sql = """
CREATE EXTENSION IF NOT EXISTS file_fdw;
DROP SERVER IF EXISTS lake_srv CASCADE;
CREATE SERVER lake_srv FOREIGN DATA WRAPPER file_fdw;

DROP TABLE IF EXISTS master_accounts CASCADE;
CREATE TABLE master_accounts (
    acct_id BIGINT PRIMARY KEY,
    region_code VARCHAR(16) NOT NULL,
    risk_tier VARCHAR(16) NOT NULL,
    credit_limit NUMERIC(18,2) NOT NULL
);
COPY master_accounts FROM '/mnt/lake/smoke_100k/master_accounts.csv' WITH (FORMAT CSV, HEADER TRUE);

DROP TABLE IF EXISTS fact_tx CASCADE;
CREATE TABLE fact_tx (
    tx_id BIGINT PRIMARY KEY,
    acct_id BIGINT NOT NULL,
    tx_type VARCHAR(16) NOT NULL,
    amount NUMERIC(18,2) NOT NULL,
    fee_rate NUMERIC(18,4) NOT NULL,
    channel VARCHAR(16) NOT NULL,
    anomaly_score NUMERIC(18,4) NOT NULL
);
COPY fact_tx FROM '/mnt/lake/smoke_100k/fact_tx.csv' WITH (FORMAT CSV, HEADER TRUE);
CREATE INDEX idx_pg_fact_acct ON fact_tx(acct_id);

DROP TABLE IF EXISTS dirty_src CASCADE;
CREATE TABLE dirty_src (
    rec_id BIGINT PRIMARY KEY,
    acct_id BIGINT NOT NULL,
    dirty_amount NUMERIC(18,2) NOT NULL,
    national_id VARCHAR(24) NOT NULL,
    email VARCHAR(64) NOT NULL,
    card_pan VARCHAR(24) NOT NULL
);
COPY dirty_src FROM '/mnt/lake/smoke_100k/dirty_src.csv' WITH (FORMAT CSV, HEADER TRUE);
ANALYZE master_accounts;
ANALYZE fact_tx;
ANALYZE dirty_src;
CHECKPOINT;

SELECT ROUND(25.5150::numeric(18,4), 2) || '|' || ROUND(25.5250::numeric(18,4), 2) || '|' ||
       COUNT(*) || '|' || SUM(amount) FROM fact_tx;
"""
pg_chk = wait_exec("finops_pg17", ["psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "finops_bench", "-At"], stdin_txt=pg_seed_sql).splitlines()[-1]
r1, r2, cnt_s, sum_s = pg_chk.split("|")
assert r1 == "25.52" and r2 == "25.53" and int(cnt_s) == N_FACT and dec2(sum_s) == dec2(ground_truth["fact_total_sum"]), f"PG17 parity fail: {pg_chk}"
print(f"  [1/5 PG17 SEEDED]       rows={cnt_s} | sum={sum_s} | tie_rounding=({r1}, {r2})", flush=True)
stop_all()

# 2. MySQL 8.4.9
compose_cmd(["--profile", "mysql84", "up", "-d"])
wait_exec("finops_mysql84", ["mysql", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
my_seed_sql = """
DROP TABLE IF EXISTS master_accounts;
CREATE TABLE master_accounts (
    acct_id BIGINT PRIMARY KEY,
    region_code VARCHAR(16) NOT NULL,
    risk_tier VARCHAR(16) NOT NULL,
    credit_limit DECIMAL(18,2) NOT NULL
) ENGINE=InnoDB;
LOAD DATA INFILE '/mnt/lake/smoke_100k/master_accounts.csv' INTO TABLE master_accounts
  FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;

DROP TABLE IF EXISTS fact_tx;
CREATE TABLE fact_tx (
    tx_id BIGINT PRIMARY KEY,
    acct_id BIGINT NOT NULL,
    tx_type VARCHAR(16) NOT NULL,
    amount DECIMAL(18,2) NOT NULL,
    fee_rate DECIMAL(18,4) NOT NULL,
    channel VARCHAR(16) NOT NULL,
    anomaly_score DECIMAL(18,4) NOT NULL,
    INDEX idx_my_fact_acct (acct_id)
) ENGINE=InnoDB;
LOAD DATA INFILE '/mnt/lake/smoke_100k/fact_tx.csv' INTO TABLE fact_tx
  FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;

DROP TABLE IF EXISTS dirty_src;
CREATE TABLE dirty_src (
    rec_id BIGINT PRIMARY KEY,
    acct_id BIGINT NOT NULL,
    dirty_amount DECIMAL(18,2) NOT NULL,
    national_id VARCHAR(24) NOT NULL,
    email VARCHAR(64) NOT NULL,
    card_pan VARCHAR(24) NOT NULL
) ENGINE=InnoDB;
LOAD DATA INFILE '/mnt/lake/smoke_100k/dirty_src.csv' INTO TABLE dirty_src
  FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;

ANALYZE TABLE master_accounts, fact_tx, dirty_src;
SELECT CONCAT(ROUND(CAST('25.5150' AS DECIMAL(18,4)), 2), '|',
              ROUND(CAST('25.5250' AS DECIMAL(18,4)), 2), '|',
              COUNT(*), '|', SUM(amount)) FROM fact_tx;
"""
my_chk = wait_exec("finops_mysql84", ["mysql", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"], stdin_txt=my_seed_sql).splitlines()[-1]
r1, r2, cnt_s, sum_s = my_chk.split("|")
assert r1 == "25.52" and r2 == "25.53" and int(cnt_s) == N_FACT and dec2(sum_s) == dec2(ground_truth["fact_total_sum"]), f"MySQL parity fail: {my_chk}"
print(f"  [2/5 MYSQL 8.4 SEEDED]  rows={cnt_s} | sum={sum_s} | tie_rounding=({r1}, {r2})", flush=True)
stop_all()

# 3. MariaDB 12.3.4 (SQL_MODE=ORACLE)
compose_cmd(["--profile", "mariadb_plsql", "up", "-d"])
wait_exec("finops_mariadb_plsql", ["mariadb", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
mr_seed_sql = my_seed_sql.replace(
    "SELECT CONCAT(",
    "SELECT CONCAT("
)
mr_chk = wait_exec("finops_mariadb_plsql", ["mariadb", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"], stdin_txt=mr_seed_sql).splitlines()[-1]
r1, r2, cnt_s, sum_s = mr_chk.split("|")
assert r1 == "25.52" and r2 == "25.53" and int(cnt_s) == N_FACT and dec2(sum_s) == dec2(ground_truth["fact_total_sum"]), f"MariaDB parity fail: {mr_chk}"
print(f"  [3/5 MARIADB SEEDED]    rows={cnt_s} | sum={sum_s} | tie_rounding=({r1}, {r2})", flush=True)
stop_all()

# 4. ClickHouse 24.8.14.39
compose_cmd(["--profile", "clickhouse", "up", "-d"])
wait_exec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "-q", "SELECT 1;"])
ch_seed_sql = """
CREATE DATABASE IF NOT EXISTS finops_bench;
DROP TABLE IF EXISTS finops_bench.master_accounts;
CREATE TABLE finops_bench.master_accounts (
    acct_id Int64,
    region_code LowCardinality(String),
    risk_tier LowCardinality(String),
    credit_limit Decimal(18,2)
) ENGINE = MergeTree ORDER BY acct_id;

INSERT INTO finops_bench.master_accounts
SELECT acct_id, region_code, risk_tier, credit_limit
FROM file('lake/smoke_100k/master_accounts.csv', 'CSVWithNames',
          'acct_id Int64, region_code String, risk_tier String, credit_limit Decimal(18,2)');

DROP TABLE IF EXISTS finops_bench.fact_tx;
CREATE TABLE finops_bench.fact_tx (
    tx_id Int64,
    acct_id Int64,
    tx_type LowCardinality(String),
    amount Decimal(18,2),
    fee_rate Decimal(18,4),
    channel LowCardinality(String),
    anomaly_score Decimal(18,4)
) ENGINE = MergeTree ORDER BY (acct_id, tx_id);

INSERT INTO finops_bench.fact_tx
SELECT tx_id, acct_id, tx_type, amount, fee_rate, channel, anomaly_score
FROM file('lake/smoke_100k/fact_tx.csv', 'CSVWithNames',
          'tx_id Int64, acct_id Int64, tx_type String, amount Decimal(18,2), fee_rate Decimal(18,4), channel String, anomaly_score Decimal(18,4)');

DROP TABLE IF EXISTS finops_bench.dirty_src;
CREATE TABLE finops_bench.dirty_src (
    rec_id Int64,
    acct_id Int64,
    dirty_amount Decimal(18,2),
    national_id String,
    email String,
    card_pan String
) ENGINE = MergeTree ORDER BY rec_id;

INSERT INTO finops_bench.dirty_src
SELECT rec_id, acct_id, dirty_amount, national_id, email, card_pan
FROM file('lake/smoke_100k/dirty_src.csv', 'CSVWithNames',
          'rec_id Int64, acct_id Int64, dirty_amount Decimal(18,2), national_id String, email String, card_pan String');

OPTIMIZE TABLE finops_bench.master_accounts FINAL;
OPTIMIZE TABLE finops_bench.fact_tx FINAL;
OPTIMIZE TABLE finops_bench.dirty_src FINAL;

SELECT toString(round(toDecimal64('25.5150', 4), 2)),
       toString(round(toDecimal64('25.5250', 4), 2)),
       toString(count()),
       toString(sum(amount))
FROM finops_bench.fact_tx FORMAT TabSeparated;
"""
ch_chk = wait_exec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "--multiquery"], stdin_txt=ch_seed_sql).splitlines()[-1]
r1, r2, cnt_s, sum_s = ch_chk.split("\t")
assert dec2(r1) == Decimal("25.52") and dec2(r2) == Decimal("25.53") and int(cnt_s) == N_FACT and dec2(sum_s) == dec2(ground_truth["fact_total_sum"]), f"ClickHouse parity fail: {ch_chk}"
print(f"  [4/5 CLICKHOUSE SEEDED] rows={cnt_s} | sum={dec2(sum_s):.2f} | tie_rounding=({dec2(r1):.2f}, {dec2(r2):.2f})", flush=True)
stop_all()

# 5. DuckDB 2.0.0 (Linux Container)
compose_cmd(["--profile", "duckdb", "up", "-d"])
dk_seed_py = """
import duckdb
con = duckdb.connect('/var/lib/duckdb/finops_smoke.duckdb')
con.execute("SET memory_limit='16GiB'; SET threads=8;")
con.execute("CREATE OR REPLACE TABLE master_accounts (acct_id BIGINT, region_code VARCHAR, risk_tier VARCHAR, credit_limit DECIMAL(18,2));")
con.execute("COPY master_accounts FROM '/mnt/lake/smoke_100k/master_accounts.csv' (HEADER TRUE);")
con.execute("CREATE OR REPLACE TABLE fact_tx (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR, anomaly_score DECIMAL(18,4));")
con.execute("COPY fact_tx FROM '/mnt/lake/smoke_100k/fact_tx.csv' (HEADER TRUE);")
con.execute("CREATE OR REPLACE TABLE dirty_src (rec_id BIGINT, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR, email VARCHAR, card_pan VARCHAR);")
con.execute("COPY dirty_src FROM '/mnt/lake/smoke_100k/dirty_src.csv' (HEADER TRUE);")
con.execute("CHECKPOINT;")
r1, r2, c, s = con.execute("SELECT ROUND(25.5150::DECIMAL(18,4), 2), ROUND(25.5250::DECIMAL(18,4), 2), COUNT(*), SUM(amount) FROM fact_tx").fetchone()
print(f"{r1}|{r2}|{c}|{s}")
con.close()
"""
dk_chk = wait_exec("finops_duckdb", ["python3", "-"], stdin_txt=dk_seed_py).splitlines()[-1]
r1, r2, cnt_s, sum_s = dk_chk.split("|")
assert dec2(r1) == Decimal("25.52") and dec2(r2) == Decimal("25.53") and int(cnt_s) == N_FACT and dec2(sum_s) == dec2(ground_truth["fact_total_sum"]), f"DuckDB parity fail: {dk_chk}"
print(f"  [5/5 DUCKDB SEEDED]     rows={cnt_s} | sum={sum_s} | tie_rounding=({r1}, {r2})", flush=True)
stop_all()

print("\n=== [STEP B3.1 COMPLETE: ALL 5 ENGINES SEEDED WITH PENNY-EXACT DECIMAL & ROUNDING PARITY!] ===", flush=True)