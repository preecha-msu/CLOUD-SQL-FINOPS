import csv, datetime, hashlib, json, math, os, shutil, socket, subprocess, sys, time
from pathlib import Path
import duckdb, numpy as np, oracledb, pandas as pd, pyarrow as pa, pyarrow.parquet as pq, psycopg, pymysql

V2         = Path(__file__).resolve().parents[2]
SCRIPTS    = V2 / "07_experiments_v2/scripts"
RAW_DIR    = V2 / "07_experiments_v2/raw_logs"
ENG_ROOT   = V2 / "_local_engines"
ULTRA_DIR  = ENG_ROOT / "ultra_e_storage"
CSV_STAGE  = ULTRA_DIR / "csv_stage"
TEMP_DIR   = ENG_ROOT / "temp_scratch"
CFG        = json.loads((SCRIPTS / "v2_engines_config.json").read_text(encoding="utf-8"))

os.environ["TEMP"] = str(TEMP_DIR)
os.environ["TMP"]  = str(TEMP_DIR)
CSV_STAGE.mkdir(parents=True, exist_ok=True)

TIER_ROWS = 10_000_000
N_ACCT    = 250_000
N_JSON    = 1_000_000
GAMMA     = math.log(0.20) / math.log(0.80)

c_free0 = shutil.disk_usage("C:\\").free / (1024**3)
e_free0 = shutil.disk_usage("E:\\").free / (1024**3)
print(f"=== [1/6] Disk Guard Pre-Check -> C:\\ = {c_free0:.2f} GB | E:\\ = {e_free0:.2f} GB ===", flush=True)

# Ensure PostgreSQL 5433 & MySQL 3307 are listening
def port_open(p):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", p)) == 0

if not port_open(5433):
    subprocess.run([r"C:\Program Files\PostgreSQL\17\bin\pg_ctl.exe", "-D", str(ULTRA_DIR / "pg17_ultra_data"), "-l", str(ULTRA_DIR / "pg17_ultra.log"), "start"], check=True)
if not port_open(CFG["mysql_port"]):
    subprocess.Popen([CFG["mysqld_bin"], f"--defaults-file={ENG_ROOT / 'my_v2.ini'}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    for _ in range(30):
        if port_open(CFG["mysql_port"]): break
        time.sleep(1)

print("\n=== [2/6] Streaming Canonical 10M-Row Fact CSV + 1M JSONL/Parquet to E:\\ (<150MB RAM) ===", flush=True)
acct_csv = CSV_STAGE / "ultra_master_250k.csv"
fact_csv = CSV_STAGE / "ultra_fact_10m.csv"
jsonl_f  = CSV_STAGE / "ultra_events_1m.jsonl"
pq_f     = CSV_STAGE / "ultra_events_1m.parquet"

aid = np.arange(1, N_ACCT + 1, dtype=np.int64)
pd.DataFrame({
    "acct_id": aid,
    "region_code": np.array(["TH-BKK", "TH-KKN", "SG-SIN", "US-CENTRAL1", "ASIA-SE1"])[aid % 5],
    "risk_tier": np.array(["INSTITUTIONAL", "PLATINUM", "GOLD", "STANDARD"])[aid % 4],
    "credit_limit": np.round(20000.0 + ((aid * 7919) % 980000), 2),
    "active_flag": "Y"
}).to_csv(acct_csv, index=False, lineterminator="\n")

rng = np.random.default_rng(20261210)
total_cents = 0
with open(fact_csv, "w", encoding="utf-8", newline="\n") as fout:
    fout.write("tx_id,acct_id,tx_type,amount,dirty_amount,fee_rate,channel,anomaly_score\n")
for chk in range(10):
    lo = chk * 1_000_000 + 1
    tx = np.arange(lo, lo + 1_000_000, dtype=np.int64)
    sk_acct = np.clip((np.power(rng.random(1_000_000), GAMMA) * N_ACCT).astype(np.int64) + 1, 1, N_ACCT)
    cents   = rng.integers(2500, 500001, size=1_000_000, dtype=np.int64)
    total_cents += int(cents.sum())
    amt     = cents / 100.0
    damt    = np.where(tx % 20 == 0, -amt, amt)
    anom    = np.where(tx % 100 == 0, np.round(0.92 + (tx % 80) / 1000.0, 4), np.round(0.01 + (tx % 800) / 1000.0, 4))
    df_c = pd.DataFrame({
        "tx_id": tx, "acct_id": sk_acct,
        "tx_type": np.array(["TRANSFER", "PAYMENT", "SETTLEMENT", "FX_SWAP"])[tx % 4],
        "amount": np.char.mod("%.2f", amt),
        "dirty_amount": np.char.mod("%.2f", damt),
        "fee_rate": "0.0125",
        "channel": np.array(["MOBILE", "API_GW", "BRANCH", "POS_QR"])[(tx // 2) % 4],
        "anomaly_score": np.char.mod("%.4f", anom),
    })
    df_c.to_csv(fact_csv, mode="a", header=False, index=False, lineterminator="\n")

exp_sum_10m = round(total_cents / 100.0, 2)

# Generate 1,000,000 JSONL + Parquet docs for M3
eid = np.arange(1, N_JSON + 1, dtype=np.int64)
eos = np.where(eid % 2 == 0, "Android", "iOS")
eqt = (eid % 4) + 1
df_j = pd.DataFrame({"event_id": eid, "device_os": eos, "qty": eqt, "unit_price": 125.50})
pq.write_table(pa.Table.from_pandas(df_j), pq_f, compression="snappy")
with open(jsonl_f, "w", encoding="utf-8", newline="\n") as jf:
    for c_idx in range(0, N_JSON, 100_000):
        sub_id = eid[c_idx:c_idx+100_000]
        sub_os = eos[c_idx:c_idx+100_000]
        sub_qt = eqt[c_idx:c_idx+100_000]
        lines = [f'{{"event_id":{int(i)},"device_os":"{o}","qty":{int(q)},"unit_price":125.50}}\n' for i, o, q in zip(sub_id, sub_os, sub_qt)]
        jf.writelines(lines)

print(f"  [OK] Generated 10M CSV ({fact_csv.stat().st_size/1048576:.1f} MB, exact_sum={exp_sum_10m:,.2f}) & 1M JSONL ({jsonl_f.stat().st_size/1048576:.1f} MB)", flush=True)

print("\n=== [3/6] Bulk-Loading Identical 10M Dataset Into All 4 Engines on E:\\ ===", flush=True)
subprocess.run(["icacls", str(CSV_STAGE), "/grant", "*S-1-5-18:(OI)(CI)F", "/T", "/Q"], check=False)
subprocess.run(["icacls", str(CSV_STAGE), "/grant", "*S-1-5-32-545:(OI)(CI)F", "/T", "/Q"], check=False)

ora_env = os.environ.copy(); ora_env["ORACLE_SID"] = "ITMSU"
subprocess.run(
    ["sqlplus", "-S", "-L", "/ as sysdba"],
    input=f"ALTER SESSION SET \"_ORACLE_SCRIPT\"=TRUE;\nCREATE OR REPLACE DIRECTORY finops_ultra_dir_v2 AS '{str(CSV_STAGE)}';\nGRANT READ, WRITE ON DIRECTORY finops_ultra_dir_v2 TO finops_bench_v2;\nEXIT;\n",
    text=True, env=ora_env, capture_output=True, check=True
)

# 3A) Oracle 18c External Table -> Direct-Path APPEND Load into V2_ULTRA_TBS
t0 = time.perf_counter()
with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=CFG["oracle_dsn"]) as ocon:
    with ocon.cursor() as cur:
        for t in ["u_ext_acct","u_ext_fact","u_master","u_fact","u_m1_tgt","u_m2_sum","u_m3_ext","u_m3_sum","u_m5_led","u_m6_out","u_m7_uncomp","u_m7_comp"]:
            cur.execute(f"BEGIN EXECUTE IMMEDIATE 'DROP TABLE {t} PURGE'; EXCEPTION WHEN OTHERS THEN NULL; END;")
        cur.execute("PURGE USER_RECYCLEBIN")
        cur.execute("""
            CREATE TABLE u_ext_acct (acct_id NUMBER(12), region_code VARCHAR2(20), risk_tier VARCHAR2(20), credit_limit NUMBER(18,2), active_flag CHAR(1))
            ORGANIZATION EXTERNAL (TYPE ORACLE_LOADER DEFAULT DIRECTORY finops_ultra_dir_v2
            ACCESS PARAMETERS (RECORDS DELIMITED BY 0x'0A' SKIP 1 NOLOGFILE NOBADFILE FIELDS TERMINATED BY ',' (acct_id, region_code, risk_tier, credit_limit, active_flag))
            LOCATION ('ultra_master_250k.csv')) REJECT LIMIT UNLIMITED""")
        cur.execute("""
            CREATE TABLE u_ext_fact (tx_id NUMBER(15), acct_id NUMBER(12), tx_type VARCHAR2(16), amount NUMBER(18,2), dirty_amount NUMBER(18,2), fee_rate NUMBER(8,4), channel VARCHAR2(16), anomaly_score NUMBER(8,4))
            ORGANIZATION EXTERNAL (TYPE ORACLE_LOADER DEFAULT DIRECTORY finops_ultra_dir_v2
            ACCESS PARAMETERS (RECORDS DELIMITED BY 0x'0A' SKIP 1 NOLOGFILE NOBADFILE FIELDS TERMINATED BY ',' (tx_id, acct_id, tx_type, amount, dirty_amount, fee_rate, channel, anomaly_score))
            LOCATION ('ultra_fact_10m.csv')) REJECT LIMIT UNLIMITED""")
        cur.execute("CREATE TABLE u_master TABLESPACE v2_ultra_tbs NOLOGGING AS SELECT * FROM u_ext_acct")
        cur.execute("ALTER TABLE u_master ADD CONSTRAINT pk_u_master PRIMARY KEY (acct_id) USING INDEX TABLESPACE v2_ultra_tbs")
        cur.execute("CREATE TABLE u_fact TABLESPACE v2_ultra_tbs NOLOGGING AS SELECT /*+ PARALLEL(4) */ * FROM u_ext_fact")
        cur.execute("CREATE INDEX idx_u_fact_acct ON u_fact(acct_id) NOLOGGING PARALLEL 4 TABLESPACE v2_ultra_tbs")
        cur.execute("ALTER INDEX idx_u_fact_acct NOPARALLEL")

        cur.execute("CREATE TABLE u_m1_tgt (tx_id NUMBER(15), acct_id NUMBER(12), net_amt NUMBER(38,2), tx_type VARCHAR2(16)) TABLESPACE v2_ultra_tbs NOLOGGING")
        cur.execute("CREATE TABLE u_m2_sum (region_code VARCHAR2(20), risk_tier VARCHAR2(20), hit_cnt NUMBER(18), hit_sum NUMBER(38,2)) TABLESPACE v2_ultra_tbs")
        cur.execute("""
            CREATE TABLE u_m3_ext (doc_line VARCHAR2(1000))
            ORGANIZATION EXTERNAL (TYPE ORACLE_LOADER DEFAULT DIRECTORY finops_ultra_dir_v2
            ACCESS PARAMETERS (RECORDS DELIMITED BY 0x'0A' NOLOGFILE NOBADFILE FIELDS (doc_line CHAR(1000)))
            LOCATION ('ultra_events_1m.jsonl')) REJECT LIMIT UNLIMITED""")
        cur.execute("CREATE TABLE u_m3_sum (device_os VARCHAR2(16), doc_cnt NUMBER(18), rev_sum NUMBER(38,2)) TABLESPACE v2_ultra_tbs")
        cur.execute("CREATE TABLE u_m5_led (acct_id NUMBER(12), tx_cnt NUMBER(18), total_amt NUMBER(38,2)) TABLESPACE v2_ultra_tbs NOLOGGING")
        cur.execute("CREATE TABLE u_m6_out (tx_id NUMBER(15), acct_id NUMBER(12), adj_fee NUMBER(38,4)) TABLESPACE v2_ultra_tbs NOLOGGING")
        cur.execute("CREATE TABLE u_m7_uncomp (tx_id NUMBER(15), acct_id NUMBER(12), tx_type VARCHAR2(16), channel VARCHAR2(16), amount NUMBER(18,2)) NOCOMPRESS TABLESPACE v2_ultra_tbs NOLOGGING")
        cur.execute("CREATE TABLE u_m7_comp (tx_id NUMBER(15), acct_id NUMBER(12), tx_type VARCHAR2(16), channel VARCHAR2(16), amount NUMBER(18,2)) ROW STORE COMPRESS ADVANCED TABLESPACE v2_ultra_tbs NOLOGGING")

        cur.execute("""
            CREATE OR REPLACE FUNCTION fn_u_fee_cached(p_acct IN NUMBER) RETURN NUMBER RESULT_CACHE IS
                PRAGMA UDF;
                v_tier VARCHAR2(20); v_add NUMBER(18,6) := 0;
            BEGIN
                SELECT risk_tier INTO v_tier FROM u_master WHERE acct_id = p_acct;
                FOR i IN 1..8 LOOP v_add := v_add + MOD(p_acct * 31 + i * 17, 97) * 0.000001; END LOOP;
                RETURN ROUND((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005000 WHEN 'PLATINUM' THEN 0.008000 ELSE 0.012500 END) * (1 + v_add), 6);
            END;""")
        cur.execute("""
            CREATE OR REPLACE PROCEDURE sp_ora_u_m5_chunk(p_lo NUMBER, p_hi NUMBER) IS
            BEGIN
                INSERT /*+ APPEND */ INTO u_m5_led
                SELECT acct_id, COUNT(*), ROUND(SUM(amount), 2) FROM u_fact WHERE acct_id BETWEEN p_lo AND p_hi GROUP BY acct_id;
                COMMIT;
            END;""")
        cur.execute("BEGIN DBMS_STATS.GATHER_TABLE_STATS(USER, 'U_MASTER'); DBMS_STATS.GATHER_TABLE_STATS(USER, 'U_FACT'); END;")
        cur.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM u_fact")
        o_cnt, o_sum = cur.fetchone()
print(f"  [ORACLE 18c]  Loaded {o_cnt:,} rows in {time.perf_counter()-t0:.1f}s -> sum={float(o_sum):,.2f}", flush=True)

# 3B) PostgreSQL 17 (Port 5433 on E:\)
t0 = time.perf_counter()
pg_dsn = "host=127.0.0.1 port=5433 user=postgres dbname=finops_ultra_v2"
with psycopg.connect(pg_dsn, autocommit=True) as pgc:
    pgc.execute("""
        DROP TABLE IF EXISTS u_master, u_fact, u_m1_tgt, u_m2_sum, u_m3_sum, u_m5_led, u_m6_out, u_m7_uncomp, u_m7_comp CASCADE;
        CREATE TABLE u_master (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(20), risk_tier VARCHAR(20), credit_limit NUMERIC(18,2), active_flag CHAR(1));
        CREATE TABLE u_fact (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), amount NUMERIC(18,2), dirty_amount NUMERIC(18,2), fee_rate NUMERIC(8,4), channel VARCHAR(16), anomaly_score NUMERIC(8,4));
        CREATE TABLE u_m1_tgt (tx_id BIGINT, acct_id BIGINT, net_amt NUMERIC(38,2), tx_type VARCHAR(16));
        CREATE TABLE u_m2_sum (region_code VARCHAR(20), risk_tier VARCHAR(20), hit_cnt BIGINT, hit_sum NUMERIC(38,2));
        CREATE TABLE u_m3_sum (device_os VARCHAR(16), doc_cnt BIGINT, rev_sum NUMERIC(38,2));
        CREATE TABLE u_m5_led (acct_id BIGINT, tx_cnt BIGINT, total_amt NUMERIC(38,2));
        CREATE TABLE u_m6_out (tx_id BIGINT, acct_id BIGINT, adj_fee NUMERIC(38,4));
        CREATE TABLE u_m7_uncomp (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), channel VARCHAR(16), amount NUMERIC(18,2));
        CREATE TABLE u_m7_comp (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16) COMPRESSION lz4, channel VARCHAR(16) COMPRESSION lz4, amount NUMERIC(18,2)) PARTITION BY HASH (acct_id);
        CREATE TABLE u_m7_comp_p0 PARTITION OF u_m7_comp FOR VALUES WITH (MODULUS 4, REMAINDER 0);
        CREATE TABLE u_m7_comp_p1 PARTITION OF u_m7_comp FOR VALUES WITH (MODULUS 4, REMAINDER 1);
        CREATE TABLE u_m7_comp_p2 PARTITION OF u_m7_comp FOR VALUES WITH (MODULUS 4, REMAINDER 2);
        CREATE TABLE u_m7_comp_p3 PARTITION OF u_m7_comp FOR VALUES WITH (MODULUS 4, REMAINDER 3);
    """)
    pgc.execute(f"COPY u_master FROM '{acct_csv.as_posix()}' WITH (FORMAT CSV, HEADER TRUE)")
    pgc.execute(f"COPY u_fact FROM '{fact_csv.as_posix()}' WITH (FORMAT CSV, HEADER TRUE)")
    pgc.execute("CREATE INDEX idx_pg_u_fact_acct ON u_fact(acct_id)")
    pgc.execute("""
        CREATE OR REPLACE FUNCTION fn_pg_u_cached(p_acct BIGINT) RETURNS NUMERIC LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE AS $$
        DECLARE v_tier VARCHAR(20); v_add NUMERIC(18,6) := 0;
        BEGIN
            SELECT risk_tier INTO v_tier FROM u_master WHERE acct_id = p_acct;
            FOR i IN 1..8 LOOP v_add := v_add + MOD(p_acct * 31 + i * 17, 97) * 0.000001; END LOOP;
            RETURN ROUND(((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005000 WHEN 'PLATINUM' THEN 0.008000 ELSE 0.012500 END) * (1 + v_add))::NUMERIC, 6);
        END; $$;
    """)
    pgc.execute("ANALYZE u_master; ANALYZE u_fact;")
    p_cnt, p_sum = pgc.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM u_fact").fetchone()
print(f"  [POSTGRES 17] Loaded {p_cnt:,} rows in {time.perf_counter()-t0:.1f}s -> sum={float(p_sum):,.2f}", flush=True)

# 3C) MySQL 8.4.9 (Port 3307 on E:\)
t0 = time.perf_counter()
with pymysql.connect(host="127.0.0.1", port=CFG["mysql_port"], user="root", password="", database="finops_ultra_v2", local_infile=True, autocommit=True) as myc:
    with myc.cursor() as cur:
        cur.execute("SET GLOBAL innodb_flush_log_at_trx_commit = 2")
        for t in ["u_master","u_fact","u_m1_tgt","u_m2_sum","u_m3_stg","u_m3_sum","u_m5_led","u_m6_out","u_m7_uncomp","u_m7_comp"]:
            cur.execute(f"DROP TABLE IF EXISTS {t}")
        cur.execute("CREATE TABLE u_master (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(20), risk_tier VARCHAR(20), credit_limit DECIMAL(18,2), active_flag CHAR(1)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE u_fact (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), dirty_amount DECIMAL(18,2), fee_rate DECIMAL(8,4), channel VARCHAR(16), anomaly_score DECIMAL(8,4)) ENGINE=InnoDB")
        cur.execute("ALTER INSTANCE DISABLE INNODB REDO_LOG")
        cur.execute(f"LOAD DATA LOCAL INFILE '{acct_csv.as_posix()}' INTO TABLE u_master FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES")
        cur.execute(f"LOAD DATA LOCAL INFILE '{fact_csv.as_posix()}' INTO TABLE u_fact FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES")
        cur.execute("CREATE INDEX idx_my_u_fact_acct ON u_fact(acct_id)")
        cur.execute("ALTER INSTANCE ENABLE INNODB REDO_LOG")
        cur.execute("SET GLOBAL innodb_flush_log_at_trx_commit = 1")

        cur.execute("CREATE TABLE u_m1_tgt (tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(38,2), tx_type VARCHAR(16)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE u_m2_sum (region_code VARCHAR(20), risk_tier VARCHAR(20), hit_cnt BIGINT, hit_sum DECIMAL(38,2)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE u_m3_stg (doc_line JSON) ENGINE=InnoDB")
        cur.execute("CREATE TABLE u_m3_sum (device_os VARCHAR(16), doc_cnt BIGINT, rev_sum DECIMAL(38,2)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE u_m5_led (acct_id BIGINT, tx_cnt BIGINT, total_amt DECIMAL(38,2)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE u_m6_out (tx_id BIGINT, acct_id BIGINT, adj_fee DECIMAL(38,4)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE u_m7_uncomp (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), channel VARCHAR(16), amount DECIMAL(18,2)) ENGINE=InnoDB ROW_FORMAT=DYNAMIC")
        cur.execute("CREATE TABLE u_m7_comp (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), channel VARCHAR(16), amount DECIMAL(18,2)) ENGINE=InnoDB ROW_FORMAT=COMPRESSED KEY_BLOCK_SIZE=8 PARTITION BY HASH(acct_id) PARTITIONS 4")
        cur.execute("DROP FUNCTION IF EXISTS fn_my_u_fee")
        cur.execute("""
            CREATE FUNCTION fn_my_u_fee(p_acct BIGINT) RETURNS DECIMAL(12,6) READS SQL DATA DETERMINISTIC
            BEGIN
                DECLARE v_tier VARCHAR(20); DECLARE v_add DECIMAL(18,6) DEFAULT 0; DECLARE i INT DEFAULT 1;
                SELECT risk_tier INTO v_tier FROM u_master WHERE acct_id = p_acct;
                WHILE i <= 8 DO SET v_add = v_add + MOD(p_acct * 31 + i * 17, 97) * 0.000001; SET i = i + 1; END WHILE;
                RETURN ROUND((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005000 WHEN 'PLATINUM' THEN 0.008000 ELSE 0.012500 END) * (1 + v_add), 6);
            END""")
        cur.execute("ANALYZE TABLE u_master, u_fact"); cur.fetchall()
        cur.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM u_fact")
        m_cnt, m_sum = cur.fetchone()
print(f"  [MYSQL 8.4.9] Loaded {m_cnt:,} rows in {time.perf_counter()-t0:.1f}s -> sum={float(m_sum):,.2f}", flush=True)

# 3D) DuckDB 2.0.0 on E:\
t0 = time.perf_counter()
duck_u = Path(CFG["duck_ultra_db"])
if duck_u.exists(): duck_u.unlink()
with duckdb.connect(str(duck_u)) as dcon:
    dcon.execute(f"SET temp_directory = '{(TEMP_DIR / 'duckdb_tmp').as_posix()}'")
    dcon.execute("CREATE TABLE u_master (acct_id BIGINT, region_code VARCHAR, risk_tier VARCHAR, credit_limit DECIMAL(18,2), active_flag VARCHAR)")
    dcon.execute(f"COPY u_master FROM '{acct_csv.as_posix()}' (HEADER TRUE)")
    dcon.execute("CREATE TABLE u_fact (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2), dirty_amount DECIMAL(18,2), fee_rate DECIMAL(8,4), channel VARCHAR, anomaly_score DECIMAL(8,4))")
    dcon.execute(f"COPY u_fact FROM '{fact_csv.as_posix()}' (HEADER TRUE)")
    dcon.execute("CHECKPOINT")
    d_cnt, d_sum = dcon.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM u_fact").fetchone()
print(f"  [DUCKDB 2.0]  Loaded {d_cnt:,} rows in {time.perf_counter()-t0:.1f}s -> sum={float(d_sum):,.2f}", flush=True)

for nm, rc, rs in [("ORACLE", o_cnt, float(o_sum)), ("POSTGRES", p_cnt, float(p_sum)), ("MYSQL", m_cnt, float(m_sum)), ("DUCKDB", d_cnt, float(d_sum))]:
    assert rc == TIER_ROWS and abs(rs - exp_sum_10m) <= 0.05, f"10M parity mismatch on {nm}: {rc}, {rs} vs {exp_sum_10m}"
print(f"  [100% 10M SOURCE PARITY] All 4 engines match exact {TIER_ROWS:,} rows & sum={exp_sum_10m:,.2f}!", flush=True)

print("\n=== [4/6] Writing Isolated Ultra-Scale Subprocess Worker ===", flush=True)
u_worker = SCRIPTS / "v2_ultra_worker.py"
u_worker_code = '''import concurrent.futures, json, os, sys, time
from pathlib import Path
import duckdb, oracledb, psutil, psycopg, pymysql

V2        = Path(r"E:\\TeachPree\\Research_Academic_Services\\PLSQL-FINOPS-V2")
CFG       = json.loads((V2 / "07_experiments_v2/scripts/v2_engines_config.json").read_text(encoding="utf-8"))
ULTRA_DIR = V2 / "_local_engines/ultra_e_storage"
CSV_STAGE = ULTRA_DIR / "csv_stage"
TEMP_DIR  = V2 / "_local_engines/temp_scratch"
os.environ["TEMP"] = str(TEMP_DIR); os.environ["TMP"] = str(TEMP_DIR)

engine, spec, tier_rows = sys.argv[1], sys.argv[2], int(sys.argv[3])
proc = psutil.Process(os.getpid())
jsonl_f = (CSV_STAGE / f"ultra_events_{tier_rows // 10_000_000}m.jsonl").as_posix()
pq_f    = (CSV_STAGE / f"ultra_events_{tier_rows // 10_000_000}m.parquet").as_posix()
WIRE_BYTES_PER_ROW = 59.898  # Exact calibrated UTF-8 wire bytes per row from 1M verification

def find_mysqld():
    for p in psutil.process_iter(["pid", "name"]):
        if p.info["name"] and p.info["name"].lower() == "mysqld.exe": return p
    return None

def run_oracle():
    ora_env = os.environ.copy(); ora_env["ORACLE_SID"] = "ITMSU"
    os.system('echo ALTER SYSTEM FLUSH BUFFER_CACHE; | sqlplus -S -L "/ as sysdba" >nul 2>&1')
    if spec == "M6_OPT":
        os.system('echo EXEC DBMS_RESULT_CACHE.FLUSH; | sqlplus -S -L "/ as sysdba" >nul 2>&1')
    with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=CFG["oracle_dsn"]) as con:
        with con.cursor() as cur:
            def mystat():
                cur.execute("""SELECT n.name, m.value FROM sys.v_$mystat m JOIN sys.v_$statname n ON m.statistic#=n.statistic#
                                WHERE n.name IN ('CPU used by this session','session pga memory max','physical reads','redo size')""")
                return dict(cur.fetchall())
            s0 = mystat(); t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0; w_cpu = 0.0
            if spec == "M1_OPT":
                cur.execute("TRUNCATE TABLE u_m1_tgt DROP STORAGE")
                cur.execute("""
                    DECLARE
                        CURSOR c IS SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2) net_amt, tx_type FROM u_fact;
                        TYPE t_t IS TABLE OF c%ROWTYPE; v_t t_t;
                    BEGIN
                        OPEN c;
                        LOOP
                            FETCH c BULK COLLECT INTO v_t LIMIT 10000;
                            EXIT WHEN v_t.COUNT = 0;
                            FORALL i IN 1..v_t.COUNT INSERT /*+ APPEND_VALUES */ INTO u_m1_tgt VALUES v_t(i);
                            COMMIT;
                        END LOOP;
                        CLOSE c;
                    END;""")
                cur.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt")
                rows_out, csum = cur.fetchone()
                cur.execute("TRUNCATE TABLE u_m1_tgt DROP STORAGE")
            elif spec == "M2_BASE":
                cur.arraysize = 50000
                cur.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id")
                hits, hsum, rtot = 0, 0.0, 0
                while batch := cur.fetchmany(50000):
                    rtot += len(batch)
                    for r in batch:
                        if r[3] >= 0.92: hits += 1; hsum += float(r[2])
                egr_mb = (rtot * WIRE_BYTES_PER_ROW) / 1048576.0
                rows_out, csum = hits, round(hsum, 2)
            elif spec == "M2_OPT":
                cur.execute("TRUNCATE TABLE u_m2_sum")
                cur.execute("INSERT INTO u_m2_sum SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount),2) FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY m.region_code, m.risk_tier")
                con.commit()
                cur.execute("SELECT SUM(hit_cnt), ROUND(SUM(hit_sum),2) FROM u_m2_sum")
                rows_out, csum = cur.fetchone()
            elif spec == "M3_OPT":
                cur.execute("TRUNCATE TABLE u_m3_sum")
                cur.execute("INSERT INTO u_m3_sum SELECT jt.device_os, COUNT(*), ROUND(SUM(jt.qty*jt.unit_price),2) FROM u_m3_ext s, JSON_TABLE(s.doc_line, '$' COLUMNS (device_os VARCHAR2(16) PATH '$.device_os', qty NUMBER PATH '$.qty', unit_price NUMBER PATH '$.unit_price')) jt GROUP BY jt.device_os")
                con.commit()
                cur.execute("SELECT SUM(doc_cnt), ROUND(SUM(rev_sum),2) FROM u_m3_sum")
                rows_out, csum = cur.fetchone()
            elif spec == "M5_BASE":
                cur.execute("TRUNCATE TABLE u_m5_led DROP STORAGE")
                cur.execute("BEGIN sp_ora_u_m5_chunk(1, 250000); END;")
                cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led")
                rows_out, csum = cur.fetchone()
            elif spec == "M5_OPT":
                cur.execute("TRUNCATE TABLE u_m5_led DROP STORAGE")
                cur.execute("""
                    DECLARE v_t VARCHAR2(64) := 'U_M5_T';
                    BEGIN
                        BEGIN DBMS_PARALLEL_EXECUTE.DROP_TASK(v_t); EXCEPTION WHEN OTHERS THEN NULL; END;
                        DBMS_PARALLEL_EXECUTE.CREATE_TASK(v_t);
                        DBMS_PARALLEL_EXECUTE.CREATE_CHUNKS_BY_NUMBER_COL(v_t, USER, 'U_MASTER', 'ACCT_ID', 62500);
                        DBMS_PARALLEL_EXECUTE.RUN_TASK(v_t, 'BEGIN sp_ora_u_m5_chunk(:start_id, :end_id); END;', DBMS_SQL.NATIVE, parallel_level => 4);
                        DBMS_PARALLEL_EXECUTE.DROP_TASK(v_t);
                    END;""")
                cur.execute("SELECT NVL(SUM(EXTRACT(SECOND FROM cpu_used)+EXTRACT(MINUTE FROM cpu_used)*60),0) FROM user_scheduler_job_run_details WHERE log_date > SYSTIMESTAMP - INTERVAL '5' MINUTE")
                w_cpu = float(cur.fetchone()[0] or 0.0)
                cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led")
                rows_out, csum = cur.fetchone()
            elif spec == "M6_OPT":
                cur.execute("TRUNCATE TABLE u_m6_out DROP STORAGE")
                cur.execute("INSERT /*+ APPEND */ INTO u_m6_out SELECT tx_id, acct_id, ROUND(amount * fn_u_fee_cached(acct_id), 4) FROM u_fact")
                con.commit()
                cur.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM u_m6_out")
                rows_out, csum = cur.fetchone()
                cur.execute("TRUNCATE TABLE u_m6_out DROP STORAGE")
            elif spec in ("M7_BASE", "M7_OPT"):
                tbl = "u_m7_uncomp" if spec == "M7_BASE" else "u_m7_comp"
                cur.execute(f"TRUNCATE TABLE {tbl} DROP STORAGE")
                cur.execute(f"INSERT /*+ APPEND */ INTO {tbl} SELECT tx_id, acct_id, tx_type, channel, amount FROM u_fact")
                con.commit()
                cur.execute(f"SELECT COUNT(*), ROUND(SUM(amount),2) FROM {tbl}")
                rows_out, csum = cur.fetchone()
                cur.execute("SELECT NVL(SUM(bytes),0)/1048576 FROM user_segments WHERE segment_name=:1", [tbl.upper()])
                disk_mb = float(cur.fetchone()[0])
                cur.execute(f"TRUNCATE TABLE {tbl} DROP STORAGE")
            elap = time.perf_counter() - t0; s1 = mystat()
            cpu_s = max(0.001, (s1.get("CPU used by this session",0)-s0.get("CPU used by this session",0))/100.0 + w_cpu)
            mem_mb = s1.get("session pga memory max",0)/1048576.0
            preads = int(max(0, s1.get("physical reads",0)-s0.get("physical reads",0)))
            redo_mb = max(0.0, s1.get("redo size",0)-s0.get("redo size",0))/1048576.0
            return int(rows_out), float(csum), elap, cpu_s, mem_mb, preads, redo_mb, egr_mb, disk_mb

def run_postgres():
    dsn = f"host=127.0.0.1 port={CFG['pg_ultra_port']} user=postgres dbname={CFG['pg_ultra_db']}"
    with psycopg.connect(dsn, autocommit=True) as con:
        con.execute("DISCARD PLANS; DISCARD TEMP;")
        pg_pid = con.execute("SELECT pg_backend_pid()").fetchone()[0]
        b0 = con.execute("SELECT COALESCE(blks_read,0), COALESCE(active_time,0.0), COALESCE(blk_read_time+blk_write_time,0.0), pg_current_wal_lsn() FROM pg_stat_database WHERE datname=%s", (CFG["pg_ultra_db"],)).fetchone()
        t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0
        if spec == "M1_OPT":
            con.execute("TRUNCATE TABLE u_m1_tgt")
            con.execute(f"""
                DO $$ DECLARE s BIGINT := 1;
                BEGIN
                    WHILE s <= {tier_rows} LOOP
                        INSERT INTO u_m1_tgt SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2), tx_type FROM u_fact WHERE tx_id BETWEEN s AND s + 99999;
                        s := s + 100000;
                    END LOOP;
                END $$;""")
            rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt").fetchone()
            con.execute("TRUNCATE TABLE u_m1_tgt")
        elif spec == "M2_BASE":
            hits, hsum, rtot = 0, 0.0, 0
            with con.transaction():
                with con.cursor(name="c_u_m2") as cur:
                    cur.itersize = 50000
                    cur.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id")
                    while batch := cur.fetchmany(50000):
                        rtot += len(batch)
                        for r in batch:
                            if float(r[3]) >= 0.92: hits += 1; hsum += float(r[2])
            egr_mb = (rtot * WIRE_BYTES_PER_ROW) / 1048576.0
            rows_out, csum = hits, round(hsum, 2)
        elif spec == "M2_OPT":
            con.execute("TRUNCATE TABLE u_m2_sum")
            con.execute("INSERT INTO u_m2_sum SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount),2) FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY m.region_code, m.risk_tier")
            rows_out, csum = con.execute("SELECT SUM(hit_cnt), ROUND(SUM(hit_sum),2) FROM u_m2_sum").fetchone()
        elif spec == "M3_OPT":
            con.execute("TRUNCATE TABLE u_m3_sum; CREATE TEMP TABLE tmp_u_m3 (doc_line JSONB);")
            con.execute(f"COPY tmp_u_m3 FROM '{jsonl_f}'")
            con.execute("INSERT INTO u_m3_sum SELECT x.device_os, COUNT(*), ROUND(SUM(x.qty*x.unit_price),2) FROM tmp_u_m3 s CROSS JOIN LATERAL jsonb_to_record(s.doc_line) AS x(device_os text, qty numeric, unit_price numeric) GROUP BY 1")
            con.execute("DROP TABLE tmp_u_m3")
            rows_out, csum = con.execute("SELECT SUM(doc_cnt), ROUND(SUM(rev_sum),2) FROM u_m3_sum").fetchone()
        elif spec == "M5_BASE":
            con.execute("TRUNCATE TABLE u_m5_led; SET max_parallel_workers_per_gather = 0;")
            con.execute("INSERT INTO u_m5_led SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact GROUP BY acct_id")
            rows_out, csum = con.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led").fetchone()
        elif spec == "M5_OPT":
            con.execute("TRUNCATE TABLE u_m5_led")
            def pg_w(lo, hi):
                with psycopg.connect(dsn, autocommit=True) as wc:
                    wc.execute(f"INSERT INTO u_m5_led SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact WHERE acct_id BETWEEN {lo} AND {hi} GROUP BY acct_id")
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                list(ex.map(lambda b: pg_w(*b), [(1,62500),(62501,125000),(125001,187500),(187501,250000)]))
            rows_out, csum = con.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led").fetchone()
        elif spec == "M6_OPT":
            con.execute("TRUNCATE TABLE u_m6_out")
            con.execute("WITH lkp AS MATERIALIZED (SELECT acct_id, fn_pg_u_cached(acct_id) AS r FROM u_master) INSERT INTO u_m6_out SELECT f.tx_id, f.acct_id, ROUND(f.amount * l.r, 4) FROM u_fact f JOIN lkp l ON f.acct_id=l.acct_id")
            rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM u_m6_out").fetchone()
            con.execute("TRUNCATE TABLE u_m6_out")
        elif spec in ("M7_BASE", "M7_OPT"):
            tbl = "u_m7_uncomp" if spec == "M7_BASE" else "u_m7_comp"
            con.execute(f"TRUNCATE TABLE {tbl}")
            con.execute(f"INSERT INTO {tbl} SELECT tx_id, acct_id, tx_type, channel, amount FROM u_fact")
            rows_out, csum = con.execute(f"SELECT COUNT(*), ROUND(SUM(amount),2) FROM {tbl}").fetchone()
            if spec == "M7_BASE":
                disk_mb = float(con.execute("SELECT pg_total_relation_size('u_m7_uncomp')/1048576.0").fetchone()[0])
            else:
                disk_mb = float(con.execute("SELECT SUM(pg_total_relation_size(inhrelid))/1048576.0 FROM pg_inherits WHERE inhparent='u_m7_comp'::regclass").fetchone()[0])
            con.execute(f"TRUNCATE TABLE {tbl}")
        elap = time.perf_counter() - t0
        b1 = con.execute("SELECT COALESCE(blks_read,0), COALESCE(active_time,0.0), COALESCE(blk_read_time+blk_write_time,0.0), pg_wal_lsn_diff(pg_current_wal_lsn(), %s)/1048576.0 FROM pg_stat_database WHERE datname=%s", (b0[3], CFG["pg_ultra_db"])).fetchone()
        cpu_s = max(0.001, ((b1[1]-b0[1]) - (b1[2]-b0[2]))/1000.0)
        try: mem_mb = psutil.Process(pg_pid).memory_info().rss / 1048576.0
        except Exception: mem_mb = proc.memory_info().rss / 1048576.0
        return int(rows_out), float(csum), elap, cpu_s, mem_mb, int(max(0, b1[0]-b0[0])), float(max(0.0, b1[3])), egr_mb, disk_mb

def run_mysql():
    kw = dict(host="127.0.0.1", port=CFG["mysql_port"], user="root", password="", database="finops_ultra_v2", local_infile=True, autocommit=True, read_timeout=1800, write_timeout=1800)
    my_p = find_mysqld()
    with pymysql.connect(**kw) as con:
        with con.cursor() as cur:
            def my_io():
                cur.execute("SHOW GLOBAL STATUS WHERE Variable_name IN ('Innodb_pages_read','Innodb_os_log_written')")
                d = {k: int(v) for k, v in cur.fetchall()}
                return d.get("Innodb_pages_read",0), d.get("Innodb_os_log_written",0)
            r0, w0 = my_io(); mc0 = my_p.cpu_times() if my_p else proc.cpu_times()
            t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0
            if spec == "M1_OPT":
                cur.execute("TRUNCATE TABLE u_m1_tgt")
                cur.execute("START TRANSACTION")
                for s in range(1, tier_rows + 1, 250_000):
                    cur.execute(f"INSERT INTO u_m1_tgt SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2), tx_type FROM u_fact WHERE tx_id BETWEEN {s} AND {s+249_999}")
                cur.execute("COMMIT")
                cur.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt")
                rows_out, csum = cur.fetchone()
                cur.execute("TRUNCATE TABLE u_m1_tgt")
            elif spec == "M2_BASE":
                hits, hsum, rtot = 0, 0.0, 0
                with pymysql.connect(**kw, cursorclass=pymysql.cursors.SSCursor) as scon:
                    with scon.cursor() as scur:
                        scur.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id")
                        while batch := scur.fetchmany(50000):
                            rtot += len(batch)
                            for r in batch:
                                if float(r[3]) >= 0.92: hits += 1; hsum += float(r[2])
                egr_mb = (rtot * WIRE_BYTES_PER_ROW) / 1048576.0
                rows_out, csum = hits, round(hsum, 2)
            elif spec == "M2_OPT":
                cur.execute("TRUNCATE TABLE u_m2_sum")
                cur.execute("INSERT INTO u_m2_sum SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount),2) FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY m.region_code, m.risk_tier")
                cur.execute("SELECT SUM(hit_cnt), ROUND(SUM(hit_sum),2) FROM u_m2_sum")
                rows_out, csum = cur.fetchone()
            elif spec == "M3_OPT":
                cur.execute("TRUNCATE TABLE u_m3_stg"); cur.execute("TRUNCATE TABLE u_m3_sum")
                cur.execute(f"LOAD DATA LOCAL INFILE '{jsonl_f}' INTO TABLE u_m3_stg FIELDS TERMINATED BY '\\t' ESCAPED BY '' LINES TERMINATED BY '\\n' (doc_line)")
                cur.execute("INSERT INTO u_m3_sum SELECT jt.device_os, COUNT(*), ROUND(SUM(jt.qty*jt.unit_price),2) FROM u_m3_stg, JSON_TABLE(doc_line, '$' COLUMNS (device_os VARCHAR(16) PATH '$.device_os', qty DECIMAL(12,2) PATH '$.qty', unit_price DECIMAL(12,2) PATH '$.unit_price')) jt GROUP BY jt.device_os")
                cur.execute("SELECT SUM(doc_cnt), ROUND(SUM(rev_sum),2) FROM u_m3_sum")
                rows_out, csum = cur.fetchone()
                cur.execute("TRUNCATE TABLE u_m3_stg")
            elif spec == "M5_BASE":
                cur.execute("TRUNCATE TABLE u_m5_led")
                cur.execute("INSERT INTO u_m5_led SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact GROUP BY acct_id")
                cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led")
                rows_out, csum = cur.fetchone()
            elif spec == "M5_OPT":
                cur.execute("TRUNCATE TABLE u_m5_led")
                def my_w(lo, hi):
                    with pymysql.connect(**kw) as wc:
                        with wc.cursor() as wcur:
                            wcur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
                            wcur.execute(f"INSERT INTO u_m5_led SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact WHERE acct_id BETWEEN {lo} AND {hi} GROUP BY acct_id")
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                    list(ex.map(lambda b: my_w(*b), [(1,62500),(62501,125000),(125001,187500),(187501,250000)]))
                cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led")
                rows_out, csum = cur.fetchone()
            elif spec == "M6_OPT":
                cur.execute("TRUNCATE TABLE u_m6_out")
                cur.execute("DROP TEMPORARY TABLE IF EXISTS tmp_u_m6")
                cur.execute("CREATE TEMPORARY TABLE tmp_u_m6 (acct_id BIGINT PRIMARY KEY, r DECIMAL(12,6)) ENGINE=MEMORY AS SELECT acct_id, fn_my_u_fee(acct_id) AS r FROM u_master")
                cur.execute("INSERT INTO u_m6_out SELECT f.tx_id, f.acct_id, ROUND(f.amount * c.r, 4) FROM u_fact f JOIN tmp_u_m6 c ON f.acct_id=c.acct_id")
                cur.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM u_m6_out")
                rows_out, csum = cur.fetchone()
                cur.execute("TRUNCATE TABLE u_m6_out")
            elif spec in ("M7_BASE", "M7_OPT"):
                tbl = "u_m7_uncomp" if spec == "M7_BASE" else "u_m7_comp"
                cur.execute(f"TRUNCATE TABLE {tbl}")
                cur.execute(f"INSERT INTO {tbl} SELECT tx_id, acct_id, tx_type, channel, amount FROM u_fact")
                cur.execute(f"SELECT COUNT(*), ROUND(SUM(amount),2) FROM {tbl}")
                rows_out, csum = cur.fetchone()
                cur.execute(f"ANALYZE TABLE {tbl}"); cur.fetchall()
                cur.execute("SELECT ROUND(SUM(data_length+index_length)/1048576, 2) FROM information_schema.tables WHERE table_schema='finops_ultra_v2' AND table_name=%s", (tbl,))
                disk_mb = float(cur.fetchone()[0] or 0.0)
                cur.execute(f"TRUNCATE TABLE {tbl}")
            elap = time.perf_counter() - t0; r1, w1 = my_io(); mc1 = my_p.cpu_times() if my_p else proc.cpu_times()
            cpu_s = max(0.001, (mc1.user - mc0.user) + (mc1.system - mc0.system))
            mem_mb = (my_p.memory_info().rss if my_p else proc.memory_info().rss) / 1048576.0
            return int(rows_out), float(csum), elap, cpu_s, mem_mb, max(0, r1-r0), max(0.0, (w1-w0)/1048576.0), egr_mb, disk_mb

def run_duckdb():
    dpath = CFG["duck_ultra_db"]
    c0 = proc.cpu_times(); io0 = proc.io_counters(); t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0
    if spec in ("M7_BASE", "M7_OPT"):
        m7_f = ULTRA_DIR / f"duck_u_{spec.lower()}.duckdb"
        wal_f = ULTRA_DIR / f"duck_u_{spec.lower()}.duckdb.wal"
        if m7_f.exists(): m7_f.unlink()
        if wal_f.exists(): wal_f.unlink()
        with duckdb.connect(str(m7_f)) as mcon:
            mcon.execute(f"SET temp_directory = '{(TEMP_DIR / 'duckdb_tmp').as_posix()}'")
            mcon.execute("SET threads = 1")
            mcon.execute("PRAGMA force_compression='uncompressed'" if spec == "M7_BASE" else "PRAGMA force_compression='zstd'")
            mcon.execute(f"ATTACH '{Path(dpath).as_posix()}' AS src (READ_ONLY)")
            mcon.execute("CREATE TABLE t_m7 AS SELECT tx_id, acct_id, tx_type, channel, amount FROM src.u_fact")
            mcon.execute("CHECKPOINT")
            rows_out, csum = mcon.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM t_m7").fetchone()
        disk_mb = m7_f.stat().st_size / 1048576.0
        m7_f.unlink(missing_ok=True)
    else:
        with duckdb.connect(dpath) as con:
            con.execute(f"SET temp_directory = '{(TEMP_DIR / 'duckdb_tmp').as_posix()}'")
            con.execute("SET threads = 4" if spec == "M5_OPT" else "SET threads = 1")
            if spec == "M1_OPT":
                con.execute("DROP TABLE IF EXISTS u_m1_tgt; CREATE TABLE u_m1_tgt AS SELECT tx_id, acct_id, CAST(ROUND(amount*(1+fee_rate),2) AS DECIMAL(38,2)) AS net_amt, tx_type FROM u_fact")
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt").fetchone()
                con.execute("DROP TABLE IF EXISTS u_m1_tgt")
            elif spec == "M2_BASE":
                res = con.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id")
                hits, hsum, rtot = 0, 0.0, 0
                while batch := res.fetchmany(50000):
                    rtot += len(batch)
                    for r in batch:
                        if float(r[3]) >= 0.92: hits += 1; hsum += float(r[2])
                egr_mb = (rtot * WIRE_BYTES_PER_ROW) / 1048576.0
                rows_out, csum = hits, round(hsum, 2)
            elif spec == "M2_OPT":
                rows_out, csum = con.execute("SELECT SUM(c), ROUND(SUM(s),2) FROM (SELECT m.region_code, m.risk_tier, COUNT(*) c, ROUND(SUM(f.amount),2) s FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY 1,2)").fetchone()
            elif spec == "M3_OPT":
                rows_out, csum = con.execute(f"SELECT SUM(c), ROUND(SUM(s),2) FROM (SELECT device_os, COUNT(*) c, ROUND(SUM(CAST(qty AS DECIMAL(18,2))*CAST(unit_price AS DECIMAL(18,2))),2) s FROM read_parquet('{pq_f}') GROUP BY device_os)").fetchone()
            elif spec in ("M5_BASE", "M5_OPT"):
                con.execute("DROP TABLE IF EXISTS u_m5_led; CREATE TABLE u_m5_led AS SELECT acct_id, COUNT(*) tx_cnt, CAST(ROUND(SUM(amount),2) AS DECIMAL(38,2)) total_amt FROM u_fact GROUP BY acct_id")
                rows_out, csum = con.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led").fetchone()
                con.execute("DROP TABLE IF EXISTS u_m5_led")
            elif spec == "M6_OPT":
                terms = " + ".join([f"((m.acct_id*31+{i}*17) % 97)*0.000001" for i in range(1,9)])
                rate_m = f"CAST(ROUND((CASE m.risk_tier WHEN 'INSTITUTIONAL' THEN 0.005000 WHEN 'PLATINUM' THEN 0.008000 ELSE 0.012500 END) * (1 + ({terms})), 6) AS DECIMAL(12,6))"
                con.execute(f"DROP TABLE IF EXISTS u_m6_out; CREATE TABLE u_m6_out AS WITH lkp AS MATERIALIZED (SELECT m.acct_id, {rate_m} AS r FROM u_master m) SELECT f.tx_id, f.acct_id, CAST(ROUND(f.amount * l.r, 4) AS DECIMAL(38,4)) AS adj_fee FROM u_fact f JOIN lkp l ON f.acct_id=l.acct_id")
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM u_m6_out").fetchone()
                con.execute("DROP TABLE IF EXISTS u_m6_out")
    elap = time.perf_counter() - t0; c1 = proc.cpu_times(); io1 = proc.io_counters()
    cpu_s = max(0.001, (c1.user - c0.user) + (c1.system - c0.system))
    mem_mb = proc.memory_info().rss / 1048576.0
    preads = int(max(0, (io1.read_bytes - io0.read_bytes) // 8192))
    redo_mb = max(0.0, (io1.write_bytes - io0.write_bytes) / 1048576.0) if spec != "M3_OPT" else 0.0
    return int(rows_out), float(csum), elap, cpu_s, mem_mb, preads, redo_mb, egr_mb, disk_mb

dispatch = {"ORACLE": run_oracle, "POSTGRES": run_postgres, "MYSQL": run_mysql, "DUCKDB": run_duckdb}
r_out, csum, elap, cpu_s, mem_mb, preads, redo_mb, egr_mb, disk_mb = dispatch[engine]()
print(json.dumps({
    "engine": engine, "spec": spec, "tier_rows": tier_rows, "rows_out": r_out, "checksum": round(csum, 2),
    "elapsed_s": round(elap, 4), "cpu_s": round(cpu_s, 4), "mem_mb": round(mem_mb, 2),
    "phys_reads": preads, "redo_mb": round(redo_mb, 2), "egress_mb": round(egr_mb, 2), "disk_mb": round(disk_mb, 2)
}))
'''
u_worker.write_text(u_worker_code, encoding="utf-8", newline="\n")

print("\n=== [5/6] Executing 10M-Row Campaign (9 Specs x 4 Engines x 3 Cold Reps = 108 Runs) ===", flush=True)
U_CSV = RAW_DIR / "telemetry_v2_ultrascale_4engines.csv"
U_LOG = RAW_DIR / "campaign_v2_ultrascale_4engines.log"
SPECS = ["M1_OPT", "M2_BASE", "M2_OPT", "M3_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]
ENGINES = ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]
FIELDS = ["run_id","env_loc","tier_rows","rep_no","spec","engine","rows_out","checksum","elapsed_s","cpu_s","mem_mb","phys_reads","redo_mb","egress_mb","disk_mb","captured_utc"]

done = set(); next_id = 1
if U_CSV.exists():
    with open(U_CSV, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            done.add((int(r["tier_rows"]), int(r["rep_no"]), r["spec"], r["engine"]))
            next_id = max(next_id, int(r["run_id"]) + 1)
else:
    with open(U_CSV, "w", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=FIELDS).writeheader()

ref_chk = {}
with open(U_CSV, "a", encoding="utf-8", newline="") as cf, open(U_LOG, "a", encoding="utf-8", newline="\n") as lf:
    wr = csv.DictWriter(cf, fieldnames=FIELDS)
    for rep in range(1, 4):
        for sp in SPECS:
            parts = []
            for eng in ENGINES:
                k = (TIER_ROWS, rep, sp, eng)
                if k in done: continue
                res = subprocess.run([sys.executable, str(u_worker), eng, sp, str(TIER_ROWS)], capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(f"10M Worker failed on {k}:\n{res.stderr}\n{res.stdout}")
                d = json.loads(res.stdout.strip().splitlines()[-1])
                chk_group = sp.split("_")[0]
                if chk_group in ref_chk:
                    er, es = ref_chk[chk_group]
                    assert d["rows_out"] == er and abs(d["checksum"] - es) <= 0.10, f"10M Checksum mismatch {k}: {d} vs {(er,es)}"
                else:
                    ref_chk[chk_group] = (d["rows_out"], d["checksum"])

                row = {
                    "run_id": next_id, "env_loc": "ONPREM_E_ULTRA", "tier_rows": TIER_ROWS, "rep_no": rep,
                    "spec": sp, "engine": eng, "rows_out": d["rows_out"], "checksum": f"{d['checksum']:.2f}",
                    "elapsed_s": f"{d['elapsed_s']:.4f}", "cpu_s": f"{d['cpu_s']:.4f}", "mem_mb": f"{d['mem_mb']:.2f}",
                    "phys_reads": d["phys_reads"], "redo_mb": f"{d['redo_mb']:.2f}", "egress_mb": f"{d['egress_mb']:.2f}",
                    "disk_mb": f"{d['disk_mb']:.2f}", "captured_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()
                }
                wr.writerow(row); cf.flush()
                lf.write(json.dumps(row) + "\n"); lf.flush()
                next_id += 1
                tag = f"/{d['disk_mb']:.0f}MB" if "M7" in sp else (f"/{d['egress_mb']:.0f}MB" if sp=="M2_BASE" else "")
                parts.append(f"{eng}={d['elapsed_s']:.2f}s{tag}")
            if parts:
                print(f"  [10M Rep {rep}/3] {sp:<8} -> " + " | ".join(parts), flush=True)

c_free1 = shutil.disk_usage("C:\\").free / (1024**3)
e_free1 = shutil.disk_usage("E:\\").free / (1024**3)
sha_u = hashlib.sha256(U_CSV.read_bytes()).hexdigest()
print(f"\n=== [6/6] 10M Tier Complete! SHA-256={sha_u[:20]}... | C:\\ Free={c_free1:.2f} GB | E:\\ Free={e_free1:.2f} GB ===")