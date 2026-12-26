import hashlib, json, math, os, socket, subprocess, time
from decimal import Decimal
from pathlib import Path
import duckdb, numpy as np, oracledb, pandas as pd, pyarrow as pa, pyarrow.parquet as pq, psycopg, pymysql

V2       = Path(__file__).resolve().parents[2]
LAKE_DIR = V2 / "07_experiments_v2/data_lake"
CFG_FILE = V2 / "07_experiments_v2/scripts/v2_engines_config.json"
LAKE_DIR.mkdir(parents=True, exist_ok=True)
cfg = json.loads(CFG_FILE.read_text(encoding="utf-8"))

print("=== [1/6] Generating Deterministic Canonical Datasets (Seed=20261206) ===")
rng = np.random.default_rng(20261206)
N_ACCT = 50_000
N_FACT = 1_000_000
N_JSON = 250_000
GAMMA  = math.log(0.20) / math.log(0.80)  # Exact 80/20 Pareto exponent = 7.2125674

acct_ids = np.arange(1, N_ACCT + 1, dtype=np.int64)
regions  = np.array(["TH-BKK", "TH-KKN", "SG-SIN", "US-CENTRAL1", "ASIA-SE1"])[acct_ids % 5]
tiers    = np.array(["INSTITUTIONAL", "PLATINUM", "GOLD", "STANDARD"])[acct_ids % 4]
limits   = np.round(20000.0 + ((acct_ids * 7919) % 980000), 2)
df_acct  = pd.DataFrame({
    "acct_id": acct_ids, "region_code": regions,
    "risk_tier": tiers, "credit_limit": limits, "active_flag": "Y"
})
acct_csv = LAKE_DIR / "canonical_master_accounts.csv"
df_acct.to_csv(acct_csv, index=False, lineterminator="\n")

tx_ids    = np.arange(1, N_FACT + 1, dtype=np.int64)
u_skew    = rng.random(N_FACT)
skew_acct = np.clip((np.power(u_skew, GAMMA) * N_ACCT).astype(np.int64) + 1, 1, N_ACCT)
p20_ratio = float(np.mean(skew_acct <= (0.20 * N_ACCT)))
assert abs(p20_ratio - 0.80) < 0.005, f"Skew check failed: {p20_ratio}"

unif_acct = rng.integers(1, N_ACCT + 1, size=N_FACT, dtype=np.int64)
tx_types  = np.array(["TRANSFER", "PAYMENT", "SETTLEMENT", "FX_SWAP"])[tx_ids % 4]
channels  = np.array(["MOBILE", "API_GW", "BRANCH", "POS_QR"])[(tx_ids // 2) % 4]
amounts   = np.round(25.0 + rng.random(N_FACT) * 4975.0, 2)
anom      = np.where(tx_ids % 100 == 0, np.round(0.92 + (tx_ids % 80) / 1000.0, 4),
                     np.round(0.01 + (tx_ids % 800) / 1000.0, 4))
dirty_amt = np.where(tx_ids % 20 == 0, -np.abs(amounts), amounts)  # Exact 5.00% dirty

df_fact = pd.DataFrame({
    "tx_id": tx_ids, "acct_id": skew_acct, "unif_acct_id": unif_acct,
    "tx_type": tx_types, "amount": amounts, "dirty_amount": dirty_amt,
    "fee_rate": 0.0125, "channel": channels, "anomaly_score": anom,
    "national_id": "14401" + pd.Series(tx_ids % 100_000_000).astype(str).str.zfill(8),
    "card_pan": "4532-7700-1234-" + pd.Series(skew_acct % 10000).astype(str).str.zfill(4),
})
fact_1m_csv   = LAKE_DIR / "canonical_fact_1m.csv"
fact_200k_csv = LAKE_DIR / "canonical_fact_200k.csv"
df_fact.to_csv(fact_1m_csv, index=False, lineterminator="\n")
df_fact.iloc[:200_000].to_csv(fact_200k_csv, index=False, lineterminator="\n")

# Canonical Nested JSONL + Parquet for M3 (50k pilot + 250k core)
e_ids  = np.arange(1, N_JSON + 1, dtype=np.int64)
e_acct = ((e_ids * 37) % N_ACCT) + 1
e_os   = np.where(e_ids % 2 == 0, "Android", "iOS")
e_lat  = 15 + ((e_ids * 13) % 600)
e_qty  = (e_ids % 4) + 1
e_sku  = [f"SKU-{i % 200:04d}" for i in e_ids]

jsonl_250k = LAKE_DIR / "nested_events_250k.jsonl"
jsonl_50k  = LAKE_DIR / "nested_events_50k.jsonl"
with open(jsonl_250k, "w", encoding="utf-8", newline="\n") as f250, \
     open(jsonl_50k, "w", encoding="utf-8", newline="\n") as f50:
    for i in range(N_JSON):
        line = (f'{{"event_id":{int(e_ids[i])},"acct_id":{int(e_acct[i])},'
                f'"device_os":"{e_os[i]}","latency_ms":{int(e_lat[i])},'
                f'"sku":"{e_sku[i]}","qty":{int(e_qty[i])},"unit_price":125.50}}\n')
        f250.write(line)
        if i < 50_000:
            f50.write(line)

df_json = pd.DataFrame({
    "event_id": e_ids, "acct_id": e_acct, "device_os": e_os,
    "latency_ms": e_lat, "sku": e_sku, "qty": e_qty, "unit_price": 125.50
})
pq.write_table(pa.Table.from_pandas(df_json), LAKE_DIR / "nested_events_250k.parquet", compression="snappy")
pq.write_table(pa.Table.from_pandas(df_json.iloc[:50_000]), LAKE_DIR / "nested_events_50k.parquet", compression="snappy")

exp_sum_1m   = float(np.round(df_fact["amount"].sum(), 2))
exp_sum_200k = float(np.round(df_fact.iloc[:200_000]["amount"].sum(), 2))
print(f"  [OK] Verified 80/20 Skew Ratio = {p20_ratio:.4f} (Target=0.8000, gamma={GAMMA:.4f})")
print(f"  [OK] Canonical 1M Sum = {exp_sum_1m:,.2f} | 200K Sum = {exp_sum_200k:,.2f}")

print("\n=== [2/6] Provisioning Isolated Oracle 18c EE Schema (finops_bench_v2) ===")
subprocess.run(["icacls", str(LAKE_DIR), "/grant", "*S-1-5-32-545:(OI)(CI)M", "/T", "/Q"], check=False)
ora_env = os.environ.copy()
ora_env["ORACLE_SID"] = "ITMSU"
sys_sql = f"""
WHENEVER SQLERROR EXIT SQL.SQLCODE
ALTER SESSION SET "_ORACLE_SCRIPT" = TRUE;
DECLARE
  v_cnt NUMBER;
BEGIN
  SELECT COUNT(*) INTO v_cnt FROM dba_users WHERE username = 'FINOPS_BENCH_V2';
  IF v_cnt = 0 THEN
    EXECUTE IMMEDIATE 'CREATE USER finops_bench_v2 IDENTIFIED BY FinOps2026_V2';
  ELSE
    EXECUTE IMMEDIATE 'ALTER USER finops_bench_v2 IDENTIFIED BY FinOps2026_V2 ACCOUNT UNLOCK';
  END IF;
END;
/
GRANT CONNECT, RESOURCE, UNLIMITED TABLESPACE, CREATE VIEW, CREATE JOB, ALTER SYSTEM TO finops_bench_v2;
GRANT SELECT ON sys.v_$mystat TO finops_bench_v2;
GRANT SELECT ON sys.v_$statname TO finops_bench_v2;
GRANT EXECUTE ON sys.dbms_parallel_execute TO finops_bench_v2;
GRANT EXECUTE ON sys.dbms_errlog TO finops_bench_v2;
GRANT EXECUTE ON sys.dbms_result_cache TO finops_bench_v2;
GRANT EXECUTE ON sys.utl_file TO finops_bench_v2;
CREATE OR REPLACE DIRECTORY finops_ext_dir_v2 AS '{str(LAKE_DIR)}';
GRANT READ, WRITE ON DIRECTORY finops_ext_dir_v2 TO finops_bench_v2;
EXIT;
"""
res_ora = subprocess.run(["sqlplus", "-S", "-L", "/ as sysdba"], input=sys_sql, text=True, env=ora_env, capture_output=True)
if res_ora.returncode != 0:
    raise RuntimeError(f"Oracle SYS setup failed:\n{res_ora.stdout}\n{res_ora.stderr}")

ora_dsn = "localhost:1521/itmsu"
with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=ora_dsn) as oconn:
    with oconn.cursor() as cur:
        for tbl in ["v2_master_accounts", "v2_fact_src"]:
            cur.execute(f"BEGIN EXECUTE IMMEDIATE 'DROP TABLE {tbl} PURGE'; EXCEPTION WHEN OTHERS THEN NULL; END;")
        cur.execute("""
            CREATE TABLE v2_master_accounts (
                acct_id NUMBER(12) PRIMARY KEY, region_code VARCHAR2(20),
                risk_tier VARCHAR2(20), credit_limit NUMBER(14,2), active_flag CHAR(1)
            )""")
        cur.execute("""
            CREATE TABLE v2_fact_src (
                tx_id NUMBER(12) PRIMARY KEY, acct_id NUMBER(12), unif_acct_id NUMBER(12),
                tx_type VARCHAR2(16), amount NUMBER(14,2), dirty_amount NUMBER(14,2),
                fee_rate NUMBER(8,4), channel VARCHAR2(16), anomaly_score NUMBER(8,4),
                national_id VARCHAR2(20), card_pan VARCHAR2(24)
            )""")
        cur.executemany("INSERT INTO v2_master_accounts VALUES (:1,:2,:3,:4,:5)",
                        list(df_acct.itertuples(index=False, name=None)))
        batch_sz = 50_000
        for s in range(0, N_FACT, batch_sz):
            rows = list(df_fact.iloc[s:s+batch_sz].itertuples(index=False, name=None))
            cur.executemany("INSERT /*+ APPEND_VALUES */ INTO v2_fact_src VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9,:10,:11)", rows)
            oconn.commit()
        cur.execute("CREATE INDEX idx_v2_fact_acct ON v2_fact_src(acct_id)")
        cur.execute("BEGIN DBMS_STATS.GATHER_SCHEMA_STATS(USER); END;")
        cur.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM v2_fact_src")
        ora_cnt, ora_sum = cur.fetchone()
print(f"  [ORACLE 18c] finops_bench_v2 loaded -> rows={ora_cnt:,}, sum={float(ora_sum):,.2f}")

print("\n=== [3/6] Provisioning Isolated PostgreSQL 17.12 Database (finops_bench_v2) ===")
pg_admin = "host=127.0.0.1 port=5432 user=postgres password=FinOps2026_Bench dbname=postgres"
with psycopg.connect(pg_admin, autocommit=True) as pga:
    exists = pga.execute("SELECT 1 FROM pg_database WHERE datname='finops_bench_v2'").fetchone()
    if not exists:
        pga.execute("CREATE DATABASE finops_bench_v2")
    pga.execute("ALTER SYSTEM SET track_io_timing = on")
    pga.execute("SELECT pg_reload_conf()")

pg_v2 = "host=127.0.0.1 port=5432 user=postgres password=FinOps2026_Bench dbname=finops_bench_v2"
with psycopg.connect(pg_v2) as pgc:
    pgc.execute("DROP TABLE IF EXISTS v2_fact_src, v2_master_accounts CASCADE")
    pgc.execute("""
        CREATE TABLE v2_master_accounts (
            acct_id BIGINT PRIMARY KEY, region_code VARCHAR(20),
            risk_tier VARCHAR(20), credit_limit NUMERIC(14,2), active_flag CHAR(1)
        )""")
    pgc.execute("""
        CREATE TABLE v2_fact_src (
            tx_id BIGINT PRIMARY KEY, acct_id BIGINT, unif_acct_id BIGINT,
            tx_type VARCHAR(16), amount NUMERIC(14,2), dirty_amount NUMERIC(14,2),
            fee_rate NUMERIC(8,4), channel VARCHAR(16), anomaly_score NUMERIC(8,4),
            national_id VARCHAR(20), card_pan VARCHAR(24)
        )""")
    with pgc.cursor().copy("COPY v2_master_accounts FROM STDIN WITH (FORMAT CSV, HEADER TRUE)") as cp:
        cp.write(acct_csv.read_bytes())
    with pgc.cursor().copy("COPY v2_fact_src FROM STDIN WITH (FORMAT CSV, HEADER TRUE)") as cp:
        cp.write(fact_1m_csv.read_bytes())
    pgc.execute("CREATE INDEX idx_v2_pg_fact_acct ON v2_fact_src(acct_id)")
    pgc.commit()
    pgc.autocommit = True
    pgc.execute("VACUUM ANALYZE v2_master_accounts")
    pgc.execute("VACUUM ANALYZE v2_fact_src")
    pg_cnt, pg_sum = pgc.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM v2_fact_src").fetchone()
print(f"  [POSTGRES 17] finops_bench_v2 loaded -> rows={pg_cnt:,}, sum={float(pg_sum):,.2f}")

print("\n=== [4/6] Provisioning Isolated MySQL 8.4.9 Database (finops_bench_v2) ===")
my_port = cfg["mysql_port"]
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    if s.connect_ex(("127.0.0.1", my_port)) != 0:
        my_ini = V2 / "_local_engines/my_v2.ini"
        subprocess.Popen([cfg["mysqld_bin"], f"--defaults-file={my_ini}"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        time.sleep(4)

with pymysql.connect(host="127.0.0.1", port=my_port, user="root", password="", local_infile=True, autocommit=True) as myc:
    with myc.cursor() as cur:
        cur.execute("SET GLOBAL local_infile = 1")
        cur.execute("CREATE DATABASE IF NOT EXISTS finops_bench_v2")
        cur.execute("USE finops_bench_v2")
        cur.execute("DROP TABLE IF EXISTS v2_fact_src, v2_master_accounts")
        cur.execute("""
            CREATE TABLE v2_master_accounts (
                acct_id BIGINT PRIMARY KEY, region_code VARCHAR(20),
                risk_tier VARCHAR(20), credit_limit DECIMAL(14,2), active_flag CHAR(1)
            ) ENGINE=InnoDB""")
        cur.execute("""
            CREATE TABLE v2_fact_src (
                tx_id BIGINT PRIMARY KEY, acct_id BIGINT, unif_acct_id BIGINT,
                tx_type VARCHAR(16), amount DECIMAL(14,2), dirty_amount DECIMAL(14,2),
                fee_rate DECIMAL(8,4), channel VARCHAR(16), anomaly_score DECIMAL(8,4),
                national_id VARCHAR(20), card_pan VARCHAR(24),
                INDEX idx_v2_my_fact_acct (acct_id)
            ) ENGINE=InnoDB""")
        cur.execute(f"LOAD DATA LOCAL INFILE '{acct_csv.as_posix()}' INTO TABLE v2_master_accounts "
                    "FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES")
        cur.execute(f"LOAD DATA LOCAL INFILE '{fact_1m_csv.as_posix()}' INTO TABLE v2_fact_src "
                    "FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES")
        cur.execute("ANALYZE TABLE v2_master_accounts, v2_fact_src")
        cur.fetchall()
        cur.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM v2_fact_src")
        my_cnt, my_sum = cur.fetchone()
print(f"  [MYSQL 8.4.9] finops_bench_v2 loaded -> rows={my_cnt:,}, sum={float(my_sum):,.2f}")

print("\n=== [5/6] Provisioning Isolated DuckDB 2.0.0 Database (finops_bench_v2.duckdb) ===")
duck_path = LAKE_DIR / "finops_bench_v2.duckdb"
if duck_path.exists():
    duck_path.unlink()
with duckdb.connect(str(duck_path)) as dcon:
    dcon.execute(f"CREATE TABLE v2_master_accounts AS SELECT * FROM read_csv_auto('{acct_csv.as_posix()}')")
    dcon.execute(f"CREATE TABLE v2_fact_src AS SELECT * FROM read_csv_auto('{fact_1m_csv.as_posix()}')")
    dk_cnt, dk_sum = dcon.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM v2_fact_src").fetchone()
print(f"  [DUCKDB 2.0]  finops_bench_v2 loaded -> rows={dk_cnt:,}, sum={float(dk_sum):,.2f}")

print("\n=== [6/6] Cross-Engine Checksum Equivalence & SHA-256 Manifest ===")
for eng_name, rc, rs in [
    ("Oracle 18c", ora_cnt, float(ora_sum)),
    ("PostgreSQL 17", pg_cnt, float(pg_sum)),
    ("MySQL 8.4.9", my_cnt, float(my_sum)),
    ("DuckDB 2.0", dk_cnt, float(dk_sum)),
]:
    assert rc == N_FACT and abs(rs - exp_sum_1m) < 0.01, f"Parity mismatch on {eng_name}: {rc}, {rs}"

sha_lines = []
for f in sorted(LAKE_DIR.glob("*")):
    if f.is_file():
        h = hashlib.sha256(f.read_bytes()).hexdigest()
        sha_lines.append(f"{h}  {f.name}  ({f.stat().st_size:,} bytes)")
        print(f"  [SHA-256] {h[:16]}...  {f.name:<32} ({f.stat().st_size/1048576:6.2f} MB)")

manifest = V2 / "07_experiments_v2/raw_logs/dataset_v2_sha256.txt"
manifest.write_text("\n".join(sha_lines) + "\n", encoding="utf-8")
cfg["oracle_dsn"] = ora_dsn
cfg["oracle_v2_user"] = "finops_bench_v2"
cfg["duckdb_path"] = str(duck_path)
CFG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
print(f"\n[100% PARITY VERIFIED] All 4 engines match exact rows={N_FACT:,} & sum={exp_sum_1m:,.2f}!")