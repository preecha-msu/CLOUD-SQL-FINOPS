import csv, hashlib, json, os, shutil, statistics, subprocess, tempfile, time
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
OUT_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
STAGE   = V2 / "07_experiments_v2/phaseB_scratch_tmp"
STAGE.mkdir(parents=True, exist_ok=True)

PASS = "FinOpsBench2026"
IMGS = {
    "PG17":       "postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7",
    "MYSQL84":    "mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084",
    "MARIADB123": "mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba",
    "CLICKHOUSE": "clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b",
    "DUCKDB":     "finops/duckdb-locked:v2",
}

def sh(cmd, inp=None, check=True):
    r = subprocess.run(cmd, input=inp, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"CMD FAILED ({cmd[:6]}):\nSTDOUT: {r.stdout[-600:]}\nSTDERR: {r.stderr[-600:]}")
    return r

def rm_cn(cn):
    sh(["docker", "rm", "-f", cn], check=False)

def wait_pg(cn):
    for _ in range(90):
        r = sh(["docker", "exec", cn, "pg_isready", "-h", "127.0.0.1", "-p", "5432", "-U", "postgres"], check=False)
        if r.returncode == 0:
            r2 = sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-Atc", "SELECT 1"], check=False)
            if r2.returncode == 0 and "1" in r2.stdout:
                return
        time.sleep(1)
    raise RuntimeError(f"{cn} failed TCP readiness")

def wait_my(cn, cli):
    for _ in range(240):
        r = sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1"], check=False)
        if r.returncode == 0 and "1" in r.stdout:
            return
        time.sleep(1)
    raise RuntimeError(f"{cn} failed TCP readiness")

def wait_ch(cn):
    for _ in range(90):
        r = sh(["docker", "exec", cn, "clickhouse-client", "--query", "SELECT 1"], check=False)
        if r.returncode == 0 and "1" in r.stdout:
            return
        time.sleep(1)
    raise RuntimeError(f"{cn} failed readiness")

print("=== [STEP 0] Verifying all 5 exact patch versions offline ===")
ver_map = {}
ver_map["PG17"]       = sh(["docker", "run", "--rm", IMGS["PG17"], "postgres", "--version"]).stdout.strip()
ver_map["MYSQL84"]    = sh(["docker", "run", "--rm", IMGS["MYSQL84"], "mysqld", "--version"]).stdout.strip()
ver_map["MARIADB123"] = sh(["docker", "run", "--rm", IMGS["MARIADB123"], "mariadbd", "--version"]).stdout.strip()
ver_map["CLICKHOUSE"] = sh(["docker", "run", "--rm", IMGS["CLICKHOUSE"], "clickhouse-server", "--version"]).stdout.strip()
ver_map["DUCKDB"]     = sh(["docker", "run", "--rm", IMGS["DUCKDB"], "python3", "-c",
                            "import duckdb; c=duckdb.connect(); print('DuckDB', duckdb.__version__, c.execute('PRAGMA version').fetchall()[0])"]).stdout.strip()
for k, v in ver_map.items():
    print(f"  {k:<11}: {v}")
(OUT_DIR / "verified_5engine_exact_patch_versions.json").write_text(json.dumps({"images": IMGS, "versions": ver_map}, indent=2), "utf-8")

# Generate deterministic 2M dirty dataset & 50K M1 dataset via DuckDB container once
print("\n=== [STEP 1] Generating deterministic 50K M1 & 2M M4 CSV datasets ===")
gen_py = """
import duckdb
con = duckdb.connect()
con.execute("SET threads=8;")
con.execute('''
COPY (
  SELECT i AS tx_id,
         1 + (hash(i) % 50000) AS acct_id,
         CASE WHEN i % 3 = 0 THEN 'PIX' WHEN i % 3 = 1 THEN 'WIRE' ELSE 'ACH' END AS tx_type,
         ROUND(10.0 + (hash(i * 7) % 90000) / 100.0, 2) AS amount
  FROM generate_series(1, 50000) t(i)
) TO '/mnt/stage/m1_50k.csv' (HEADER, DELIMITER ',');
''')
con.execute('''
COPY (
  SELECT i AS rec_id,
         1 + (hash(i) % 100000) AS acct_id,
         ROUND(10.0 + (hash(i * 13) % 500000) / 100.0, 2) AS amount,
         (hash(i * 31) % 100) AS dirty_bucket,
         'ID-' || CAST(1000000000 + (hash(i * 17) % 8999999999) AS VARCHAR) AS national_id,
         'user' || CAST(i AS VARCHAR) || '@bank.example.org' AS email
  FROM generate_series(1, 2000000) t(i)
) TO '/mnt/stage/m4_2m.csv' (HEADER, DELIMITER ',');
''')
print('DATASETS_READY')
"""
if not (STAGE / "m4_2m.csv").exists() or not (STAGE / "m1_50k.csv").exists():
    sh(["docker", "run", "--rm", "-v", f"{STAGE}:/mnt/stage", IMGS["DUCKDB"], "python3", "-c", gen_py])
else:
    print("  [CACHED] Reusing existing m1_50k.csv and m4_2m.csv in phaseB_scratch_tmp")

# ==============================================================================
# EXPERIMENT B1 & B2b: TRUE STOCK WAL/REDO vs 4 GiB + FAIR M4 FULL-DDL EQUIVALENCE (1%, 5%, 20% DIRTY)
# ==============================================================================
print("\n=== [EXP B1 & B2b] True Stock Default WAL vs 4GiB & Fair M4 (CTAS+PK+Idx+Swap vs Chunked 50K) ===")
f_m4_chk = OUT_DIR / "telemetry_phaseB_stock_wal_and_fair_m4_full_ddl.csv"
m4_rows_out = list(csv.DictReader(f_m4_chk.read_text("utf-8").splitlines())) if f_m4_chk.exists() else []
done_m4_engs = {r["engine"] for r in m4_rows_out}

for eng in [e for e in ["PG17", "MYSQL84", "MARIADB123"] if e not in done_m4_engs]:
    for wal_mode in ["TRUE_STOCK_DEFAULT", "TUNED_4GIB"]:
        cn = f"pb_{eng.lower()}"
        rm_cn(cn)
        if eng == "PG17":
            extra = [] if wal_mode == "TRUE_STOCK_DEFAULT" else ["-c", "max_wal_size=4GB", "-c", "wal_buffers=16MB", "-c", "checkpoint_timeout=15min"]
            sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g", "--shm-size=4g",
                "-e", f"POSTGRES_PASSWORD={PASS}", "-v", f"{STAGE}:/mnt/stage", IMGS[eng],
                "postgres", "-c", "shared_buffers=10649MB", "-c", "work_mem=64MB", "-c", "maintenance_work_mem=1024MB",
                "-c", "fsync=on", "-c", "synchronous_commit=on", "-c", "autovacuum=off"] + extra)
            wait_pg(cn)
            stock_val = sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-Atc", "SHOW max_wal_size;"]).stdout.strip()
            sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-c", "CREATE DATABASE finops;"])
            sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops"], inp="""
                CREATE TABLE base_seed (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), dirty_bucket INT, national_id VARCHAR(64), email VARCHAR(64));
                COPY base_seed FROM '/mnt/stage/m4_2m.csv' WITH (FORMAT CSV, HEADER TRUE);
                CHECKPOINT;
            """)
            dirty_rates = [1, 5, 20] if wal_mode == "TUNED_4GIB" else [5]
            for dr in dirty_rates:
                for pat in ["INPLACE_CHUNKED_50K_WITH_IDX", "CTAS_PLUS_PK_IDX_ANALYZE_SWAP"]:
                    # Reset indexed source table identically before each test
                    sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops", "-q"], inp="""
                        DROP TABLE IF EXISTS active_tx CASCADE;
                        DROP TABLE IF EXISTS active_tx_new CASCADE;
                        CREATE TABLE active_tx AS SELECT * FROM base_seed;
                        ALTER TABLE active_tx ADD PRIMARY KEY (rec_id);
                        CREATE INDEX idx_active_acct ON active_tx (acct_id);
                        ANALYZE active_tx;
                        CHECKPOINT;
                    """)
                    lsn0 = int(sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops", "-Atc", "SELECT pg_current_wal_lsn() - '0/0'::pg_lsn;"]).stdout.strip())
                    t0 = time.perf_counter()
                    if pat == "INPLACE_CHUNKED_50K_WITH_IDX":
                        chunks_sql = []
                        for lo in range(1, 2000001, 50000):
                            hi = lo + 49999
                            chunks_sql.append(f"BEGIN; DELETE FROM active_tx WHERE rec_id BETWEEN {lo} AND {hi} AND dirty_bucket < {dr}; UPDATE active_tx SET national_id = encode(sha256(national_id::bytea), 'hex') WHERE rec_id BETWEEN {lo} AND {hi}; COMMIT;")
                        chunks_sql.append("ANALYZE active_tx;")
                        sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops", "-q", "-v", "ON_ERROR_STOP=1"], inp="\n".join(chunks_sql))
                    else:
                        ctas_sql = f"""
                        CREATE TABLE active_tx_new AS
                        SELECT rec_id, acct_id, amount, dirty_bucket,
                               encode(sha256(national_id::bytea), 'hex')::varchar(64) AS national_id, email
                        FROM active_tx WHERE dirty_bucket >= {dr};
                        ALTER TABLE active_tx_new ADD PRIMARY KEY (rec_id);
                        CREATE INDEX idx_active_new_acct ON active_tx_new (acct_id);
                        ANALYZE active_tx_new;
                        BEGIN; DROP TABLE active_tx; ALTER TABLE active_tx_new RENAME TO active_tx; COMMIT;
                        """
                        sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops", "-q", "-v", "ON_ERROR_STOP=1"], inp=ctas_sql)
                    elap = time.perf_counter() - t0
                    lsn1 = int(sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops", "-Atc", "SELECT pg_current_wal_lsn() - '0/0'::pg_lsn;"]).stdout.strip())
                    chk = sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops", "-Atc", "SELECT COUNT(*) || '|' || ROUND(SUM(amount),2) FROM active_tx;"]).stdout.strip()
                    wal_mib = (lsn1 - lsn0) / 1048576.0
                    print(f"  [{eng} | {wal_mode} ({stock_val}) | dirty={dr}% | {pat[:18]}] -> {elap:.2f}s | WAL={wal_mib:.1f} MiB | chk={chk}")
                    m4_rows_out.append({"engine": eng, "wal_mode": wal_mode, "kernel_wal_param": stock_val, "dirty_pct": dr, "pattern": pat, "elapsed_s": round(elap, 4), "wal_redo_mib": round(wal_mib, 2), "verify": chk})
        else:
            cli = "mysql" if eng == "MYSQL84" else "mariadb"
            if eng == "MYSQL84":
                extra = [] if wal_mode == "TRUE_STOCK_DEFAULT" else ["--innodb-redo-log-capacity=4G"]
                var_q = "SELECT @@innodb_redo_log_capacity;"
                sha_expr = "SHA2(national_id, 256)"
            else:
                extra = [] if wal_mode == "TRUE_STOCK_DEFAULT" else ["--innodb-log-file-size=4G"]
                var_q = "SELECT @@innodb_log_file_size;"
                sha_expr = "SHA2(national_id, 256)"
            sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                "-e", f"MYSQL_ROOT_PASSWORD={PASS}", "-v", f"{STAGE}:/mnt/stage", IMGS[eng],
                "--local-infile=1", "--secure-file-priv=", "--innodb-buffer-pool-size=10649M", "--innodb-flush-log-at-trx-commit=1",
                "--innodb-flush-method=O_DIRECT", "--skip-log-bin"] + extra)
            wait_my(cn, cli)
            raw_b = int(sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Nse", var_q]).stdout.strip())
            stock_val = f"{raw_b // 1048576}MB"
            sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}"], inp="""
                CREATE DATABASE finops; USE finops;
                CREATE TABLE base_seed (rec_id BIGINT, acct_id BIGINT, amount DECIMAL(18,2), dirty_bucket INT, national_id VARCHAR(64), email VARCHAR(64));
                LOAD DATA INFILE '/mnt/stage/m4_2m.csv' INTO TABLE base_seed FIELDS TERMINATED BY ',' IGNORE 1 LINES;
            """)
            dirty_rates = [1, 5, 20] if wal_mode == "TUNED_4GIB" else [5]
            for dr in dirty_rates:
                for pat in ["INPLACE_CHUNKED_50K_WITH_IDX", "CTAS_PLUS_PK_IDX_ANALYZE_SWAP"]:
                    sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops"], inp="""
                        DROP TABLE IF EXISTS active_tx;
                        DROP TABLE IF EXISTS active_tx_new;
                        CREATE TABLE active_tx (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), dirty_bucket INT, national_id VARCHAR(64), email VARCHAR(64), INDEX idx_acct (acct_id)) AS SELECT * FROM base_seed;
                        ANALYZE TABLE active_tx;
                    """)
                    redo0 = int(sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Nse", "SHOW GLOBAL STATUS LIKE 'Innodb_os_log_written';"]).stdout.split()[-1])
                    t0 = time.perf_counter()
                    if pat == "INPLACE_CHUNKED_50K_WITH_IDX":
                        chunks_sql = ["SET autocommit=0;"]
                        for lo in range(1, 2000001, 50000):
                            hi = lo + 49999
                            chunks_sql.append(f"DELETE FROM active_tx WHERE rec_id BETWEEN {lo} AND {hi} AND dirty_bucket < {dr}; UPDATE active_tx SET national_id = {sha_expr} WHERE rec_id BETWEEN {lo} AND {hi}; COMMIT;")
                        chunks_sql.append("SET autocommit=1; ANALYZE TABLE active_tx;")
                        sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops"], inp="\n".join(chunks_sql))
                    else:
                        ctas_sql = f"""
                        CREATE TABLE active_tx_new (
                            rec_id BIGINT PRIMARY KEY,
                            acct_id BIGINT,
                            amount DECIMAL(18,2),
                            dirty_bucket INT,
                            national_id VARCHAR(64),
                            email VARCHAR(64),
                            INDEX idx_acct_new (acct_id)
                        ) AS
                        SELECT rec_id, acct_id, amount, dirty_bucket, CAST({sha_expr} AS CHAR(64)) AS national_id, email
                        FROM active_tx WHERE dirty_bucket >= {dr};
                        ANALYZE TABLE active_tx_new;
                        RENAME TABLE active_tx TO active_tx_old, active_tx_new TO active_tx;
                        DROP TABLE active_tx_old;
                        """
                        sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops"], inp=ctas_sql)
                    elap = time.perf_counter() - t0
                    redo1 = int(sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Nse", "SHOW GLOBAL STATUS LIKE 'Innodb_os_log_written';"]).stdout.split()[-1])
                    chk = sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops", "-Nse", "SELECT CONCAT(COUNT(*), '|', ROUND(SUM(amount),2)) FROM active_tx;"]).stdout.strip()
                    redo_mib = (redo1 - redo0) / 1048576.0
                    print(f"  [{eng} | {wal_mode} ({stock_val}) | dirty={dr}% | {pat[:18]}] -> {elap:.2f}s | Redo={redo_mib:.1f} MiB | chk={chk}")
                    m4_rows_out.append({"engine": eng, "wal_mode": wal_mode, "kernel_wal_param": stock_val, "dirty_pct": dr, "pattern": pat, "elapsed_s": round(elap, 4), "wal_redo_mib": round(redo_mib, 2), "verify": chk})
        rm_cn(cn)

f_m4 = OUT_DIR / "telemetry_phaseB_stock_wal_and_fair_m4_full_ddl.csv"
with f_m4.open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(m4_rows_out[0].keys()))
    w.writeheader(); w.writerows(m4_rows_out)

# ==============================================================================
# EXPERIMENT B2a: FAIR M1 CLIENT-BATCH (1000 ROWS/STMT) vs SINGLE-ROW vs STORED-PROC vs BULK (10K SLICE)
# ==============================================================================
print("\n=== [EXP B2a] Fair M1 Ingestion Ablation (Single-Row vs 1,000-Row Batch vs Stored-Proc vs Native Bulk on 10K Rows) ===")
sample_rows = []
with (STAGE / "m1_50k.csv").open("r", encoding="utf-8") as f:
    rdr = csv.DictReader(f)
    for idx, r in enumerate(rdr):
        if idx >= 10000: break
        sample_rows.append((int(r["tx_id"]), int(r["acct_id"]), r["tx_type"], r["amount"]))

# Write 10k slice CSV for exact parity
with (STAGE / "m1_10k.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["tx_id", "acct_id", "tx_type", "amount"])
    w.writerows(sample_rows)

single_sql_vals = [f"INSERT INTO m1_t VALUES ({a},{b},'{c}',{d});" for (a,b,c,d) in sample_rows]
batch_1k_sql = []
for i in range(0, 10000, 1000):
    vals = ",".join(f"({a},{b},'{c}',{d})" for (a,b,c,d) in sample_rows[i:i+1000])
    batch_1k_sql.append(f"INSERT INTO m1_t VALUES {vals};")

m1_out = []
# 1. DuckDB (In-process single-row autocommit vs 1000-row batched multi-values vs native read_csv bulk)
dk_m1_py = """
import duckdb, time
db_p = '/mnt/stage/dk_m1_test.duckdb'
import os
if os.path.exists(db_p): os.remove(db_p)
con = duckdb.connect(db_p)
rows = [line.strip().split(',') for line in open('/mnt/stage/m1_10k.csv').read().splitlines()[1:]]

# Mode 1: Single-row loop (10,000 statements)
con.execute('CREATE OR REPLACE TABLE m1_t (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2));')
t0 = time.perf_counter()
for r in rows:
    con.execute(f"INSERT INTO m1_t VALUES ({r[0]},{r[1]},'{r[2]}',{r[3]})")
t_single = time.perf_counter() - t0
chk1 = con.execute('SELECT COUNT(*), SUM(amount) FROM m1_t').fetchone()

# Mode 2: Fair 1,000-row batched multi-value INSERT (10 statements)
con.execute('CREATE OR REPLACE TABLE m1_t (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2));')
t0 = time.perf_counter()
for i in range(0, len(rows), 1000):
    vals = ','.join(f"({r[0]},{r[1]},'{r[2]}',{r[3]})" for r in rows[i:i+1000])
    con.execute('INSERT INTO m1_t VALUES ' + vals)
t_batch = time.perf_counter() - t0
chk2 = con.execute('SELECT COUNT(*), SUM(amount) FROM m1_t').fetchone()

# Mode 3: Native vectorized read_csv bulk
con.execute('CREATE OR REPLACE TABLE m1_t (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2));')
t0 = time.perf_counter()
con.execute("INSERT INTO m1_t SELECT * FROM read_csv_auto('/mnt/stage/m1_10k.csv', header=True)")
t_bulk = time.perf_counter() - t0
chk3 = con.execute('SELECT COUNT(*), SUM(amount) FROM m1_t').fetchone()
print(f"RESULT|{t_single:.4f}|{t_batch:.4f}|{t_bulk:.4f}|{chk3[0]}|{chk3[1]}")
"""
r_dk = sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{STAGE}:/mnt/stage", IMGS["DUCKDB"], "python3", "-c", dk_m1_py]).stdout.strip().splitlines()[-1].split("|")
for mode_n, tv in [("SINGLE_ROW_DRIVER_10K", float(r_dk[1])), ("FAIR_CLIENT_BATCH_1000", float(r_dk[2])), ("NATIVE_BULK_SET_OPT", float(r_dk[3]))]:
    m1_out.append({"engine": "DUCKDB", "rows": 10000, "m1_mode": mode_n, "elapsed_s": tv, "checksum": f"{r_dk[4]}|{r_dk[5]}"})
    print(f"  [DUCKDB | {mode_n:<24}] -> {tv:.4f}s")

# 2. ClickHouse
cn = "pb_ch"
rm_cn(cn)
sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "-v", f"{STAGE}:/mnt/stage", IMGS["CLICKHOUSE"]])
wait_ch(cn)
# Single-row (1,000 statements scaled *10 check avoided -> run actual 2,000 statements? No: ZERO ESTIMATION! Run full 10,000 statements inside python container client via HTTP/clickhouse-client multi-query or 1,000-row batch vs native CSV!)
# Use internal python script inside clickhouse container or piped clickhouse-client --multiquery for 10,000 individual INSERT statements!
sh(["docker", "exec", cn, "clickhouse-client", "--query", "CREATE TABLE m1_t (tx_id Int64, acct_id Int64, tx_type String, amount Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id;"])
t0 = time.perf_counter()
sh(["docker", "exec", "-i", cn, "clickhouse-client", "--multiquery"], inp="\n".join(single_sql_vals))
t_ch_single = time.perf_counter() - t0

sh(["docker", "exec", cn, "clickhouse-client", "--query", "TRUNCATE TABLE m1_t;"])
t0 = time.perf_counter()
sh(["docker", "exec", "-i", cn, "clickhouse-client", "--multiquery"], inp="\n".join(batch_1k_sql))
t_ch_batch = time.perf_counter() - t0

sh(["docker", "exec", cn, "clickhouse-client", "--query", "TRUNCATE TABLE m1_t;"])
t0 = time.perf_counter()
sh(["docker", "exec", cn, "bash", "-c", "clickhouse-client --query 'INSERT INTO m1_t FORMAT CSVWithNames' < /mnt/stage/m1_10k.csv"])
t_ch_bulk = time.perf_counter() - t0
chk_ch = sh(["docker", "exec", cn, "clickhouse-client", "--query", "SELECT concat(toString(count()), '|', toString(sum(amount))) FROM m1_t"]).stdout.strip()
rm_cn(cn)
for mode_n, tv in [("SINGLE_ROW_DRIVER_10K", round(t_ch_single, 4)), ("FAIR_CLIENT_BATCH_1000", round(t_ch_batch, 4)), ("NATIVE_BULK_SET_OPT", round(t_ch_bulk, 4))]:
    m1_out.append({"engine": "CLICKHOUSE", "rows": 10000, "m1_mode": mode_n, "elapsed_s": tv, "checksum": chk_ch})
    print(f"  [CLICKHOUSE | {mode_n:<24}] -> {tv:.4f}s")

# 3. PG17 (Single-row autocommit vs Stored-Proc Cursor Loop vs Fair 1,000-row Client Batch vs Native COPY)
cn = "pb_pg_m1"
rm_cn(cn)
sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "-e", f"POSTGRES_PASSWORD={PASS}", "-v", f"{STAGE}:/mnt/stage", IMGS["PG17"],
    "postgres", "-c", "shared_buffers=4GB", "-c", "max_wal_size=4GB", "-c", "fsync=on", "-c", "synchronous_commit=on"])
wait_pg(cn)
sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q"], inp="""
    CREATE TABLE src_10k (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), amount NUMERIC(18,2));
    COPY src_10k FROM '/mnt/stage/m1_10k.csv' WITH (FORMAT CSV, HEADER TRUE);
    CREATE TABLE m1_t (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), amount NUMERIC(18,2));
""")
t0 = time.perf_counter()
sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q"], inp="\n".join(single_sql_vals))
t_pg_single = time.perf_counter() - t0

sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-qc", "TRUNCATE m1_t;"])
t0 = time.perf_counter()
sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q"], inp="""
DO $$ DECLARE r RECORD; BEGIN
  FOR r IN SELECT * FROM src_10k LOOP
    INSERT INTO m1_t VALUES (r.tx_id, r.acct_id, r.tx_type, r.amount);
  END LOOP;
END $$;
""")
t_pg_proc = time.perf_counter() - t0

sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-qc", "TRUNCATE m1_t;"])
t0 = time.perf_counter()
sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q"], inp="\n".join(batch_1k_sql))
t_pg_batch = time.perf_counter() - t0

sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-qc", "TRUNCATE m1_t;"])
t0 = time.perf_counter()
sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-qc", "COPY m1_t FROM '/mnt/stage/m1_10k.csv' WITH (FORMAT CSV, HEADER TRUE);"])
t_pg_bulk = time.perf_counter() - t0
chk_pg = sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-Atc", "SELECT COUNT(*) || '|' || SUM(amount) FROM m1_t;"]).stdout.strip()
rm_cn(cn)
for mode_n, tv in [("SINGLE_ROW_DRIVER_10K", round(t_pg_single, 4)), ("SERVER_STORED_PROC_CURSOR", round(t_pg_proc, 4)), ("FAIR_CLIENT_BATCH_1000", round(t_pg_batch, 4)), ("NATIVE_BULK_SET_OPT", round(t_pg_bulk, 4))]:
    m1_out.append({"engine": "PG17", "rows": 10000, "m1_mode": mode_n, "elapsed_s": tv, "checksum": chk_pg})
    print(f"  [PG17 | {mode_n:<24}] -> {tv:.4f}s")

f_m1 = OUT_DIR / "telemetry_phaseB_fair_m1_batch_ablation.csv"
with f_m1.open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(m1_out[0].keys()))
    w.writeheader(); w.writerows(m1_out)

# ==============================================================================
# EXPERIMENT B3a & B3b: DUCKDB IN-PROCESS THREAD-POOL vs SUBPROCESS CONCURRENCY & COLD-START SEPARATION
# ==============================================================================
print("\n=== [EXP B3] DuckDB In-Process ThreadPool vs Process-Spawn Concurrency (C=1,4,8) & Cold-vs-Warm Separation ===")
dk_conc_py = """
import concurrent.futures, duckdb, os, subprocess, time

db_p = '/mnt/stage/dk_conc_5m.duckdb'
if os.path.exists(db_p): os.remove(db_p)
con = duckdb.connect(db_p)
con.execute('SET threads=8;')
con.execute('''
CREATE TABLE fact_5m AS
SELECT i AS tx_id, 1 + (hash(i) % 50000) AS acct_id,
       CASE WHEN i % 4 = 0 THEN 'NORTH' WHEN i % 4 = 1 THEN 'SOUTH' WHEN i % 4 = 2 THEN 'EAST' ELSE 'WEST' END AS region,
       ROUND(10.0 + (hash(i * 11) % 100000) / 100.0, 2) AS amount
FROM generate_series(1, 5000000) t(i);
CHECKPOINT;
''')
con.close()

Q_SQL = "SELECT region, COUNT(*), SUM(amount), AVG(amount) FROM fact_5m WHERE acct_id BETWEEN 1000 AND 25000 GROUP BY region"

# 1. Measure Cold Python+DuckDB Subprocess Spawn vs Warm In-Process Steady-State (N=5)
t0 = time.perf_counter()
subprocess.run(['python3', '-c', f"import duckdb; c=duckdb.connect('{db_p}', read_only=True); c.execute(\\\"{Q_SQL}\\\").fetchall()"], check=True)
cold_proc_s = time.perf_counter() - t0

w_con = duckdb.connect(db_p, read_only=True)
w_con.execute('SET threads=8;')
warm_times = []
for _ in range(5):
    t0 = time.perf_counter()
    w_con.execute(Q_SQL).fetchall()
    warm_times.append(time.perf_counter() - t0)
w_con.close()
print(f"COLD_WARM|{cold_proc_s:.4f}|{sorted(warm_times)[2]:.4f}|{min(warm_times):.4f}|{max(warm_times):.4f}")

# 2. Concurrency C in {1, 4, 8}: Proper In-Process Shared Connection (cursor per thread) vs Misconfigured Process-per-Query
for c_lvl in (1, 4, 8):
    n_ops = c_lvl * 12
    # Mode A: Proper In-Process ThreadPool sharing single DuckDB instance
    shared_con = duckdb.connect(db_p, read_only=True)
    shared_con.execute(f'SET threads={max(1, 8 // c_lvl)};')
    def worker_inproc(_):
        cur = shared_con.cursor()
        t_s = time.perf_counter()
        cur.execute(Q_SQL).fetchall()
        return (time.perf_counter() - t_s) * 1000.0
    # Warmup
    worker_inproc(0)
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=c_lvl) as ex:
        lats_a = sorted(list(ex.map(worker_inproc, range(n_ops))))
    wall_a = time.perf_counter() - t0
    shared_con.close()
    qps_a = n_ops / wall_a
    p95_a = lats_a[int(0.95 * (len(lats_a) - 1))]

    # Mode B: Anti-pattern Process-per-Query (spawning separate python+duckdb process per client request)
    n_ops_b = c_lvl * 4
    def worker_subproc(_):
        t_s = time.perf_counter()
        subprocess.run(['python3', '-c', f"import duckdb; c=duckdb.connect('{db_p}', read_only=True); c.execute(\\\"{Q_SQL}\\\").fetchall()"], check=True)
        return (time.perf_counter() - t_s) * 1000.0
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=c_lvl) as ex:
        lats_b = sorted(list(ex.map(worker_subproc, range(n_ops_b))))
    wall_b = time.perf_counter() - t0
    qps_b = n_ops_b / wall_b
    p95_b = lats_b[int(0.95 * (len(lats_b) - 1))]
    print(f"CONC|{c_lvl}|IN_PROCESS_CURSOR_POOL|{qps_a:.2f}|{p95_a:.1f}")
    print(f"CONC|{c_lvl}|PROCESS_PER_QUERY_ANTIPATTERN|{qps_b:.2f}|{p95_b:.1f}")
"""
r_dkc = sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{STAGE}:/mnt/stage", IMGS["DUCKDB"], "python3", "-c", dk_conc_py]).stdout.strip().splitlines()
conc_rows = []
for ln in r_dkc:
    print(" ", ln)
    parts = ln.split("|")
    if parts[0] == "COLD_WARM":
        conc_rows.append({"record_type": "COLD_VS_WARM_5M", "c_clients": 1, "architecture_mode": "SUBPROC_START_VS_INPROC_WARM",
                          "metric_1": float(parts[1]), "metric_2": float(parts[2])})
    elif parts[0] == "CONC":
        conc_rows.append({"record_type": "DUCKDB_CONCURRENCY_5M", "c_clients": int(parts[1]), "architecture_mode": parts[2],
                          "metric_1": float(parts[3]), "metric_2": float(parts[4])})

f_dkc = OUT_DIR / "telemetry_phaseB_duckdb_inprocess_concurrency_and_coldstart.csv"
with f_dkc.open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["record_type", "c_clients", "architecture_mode", "metric_1", "metric_2"])
    w.writeheader(); w.writerows(conc_rows)

# ==============================================================================
# EXPERIMENT B4: EXPLAIN / EXECUTION-PLAN CLIFF FORENSICS (MariaDB M6 vs MySQL M6 & M2)
# ==============================================================================
print("\n=== [EXP B4] Capturing EXPLAIN Execution Plans for MariaDB 12.3 vs MySQL 8.4 Join & Scan Cliffs ===")
explain_report = {}
for eng, cli in [("MYSQL84", "mysql"), ("MARIADB123", "mariadb")]:
    cn = f"pb_exp_{eng.lower()}"
    rm_cn(cn)
    sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "-e", f"MYSQL_ROOT_PASSWORD={PASS}",
        "-v", f"{STAGE}:/mnt/stage", IMGS[eng], "--local-infile=1", "--secure-file-priv=", "--innodb-buffer-pool-size=4G"])
    wait_my(cn, cli)
    setup_sql = """
    CREATE DATABASE finops; USE finops;
    CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, risk_tier VARCHAR(16));
    CREATE TABLE fact_tx (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2));
    LOAD DATA INFILE '/mnt/stage/m1_50k.csv' INTO TABLE fact_tx FIELDS TERMINATED BY ',' IGNORE 1 LINES;
    INSERT INTO master_accounts SELECT DISTINCT acct_id, CASE WHEN acct_id % 5 = 0 THEN 'HIGH' ELSE 'STD' END FROM fact_tx;
    ANALYZE TABLE master_accounts, fact_tx;
    """
    sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}"], inp=setup_sql)
    q_m6 = "EXPLAIN SELECT f.tx_type, m.risk_tier, COUNT(*), SUM(f.amount) FROM fact_tx f JOIN master_accounts m ON f.acct_id = m.acct_id GROUP BY f.tx_type, m.risk_tier;"
    q_m2 = "EXPLAIN SELECT tx_type, COUNT(*), SUM(amount) FROM fact_tx WHERE amount > 50.0 GROUP BY tx_type;"
    exp_m6 = sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops", "-t", "-e", q_m6]).stdout.strip()
    exp_m2 = sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops", "-t", "-e", q_m2]).stdout.strip()
    explain_report[eng] = {"M6_JOIN_PLAN": exp_m6, "M2_SCAN_PLAN": exp_m2}
    print(f"--- {eng} M6 EXPLAIN ---\n{exp_m6}")
    rm_cn(cn)

f_exp = OUT_DIR / "forensics_phaseB_mysql_vs_mariadb_explain_plans.json"
f_exp.write_text(json.dumps(explain_report, indent=2), encoding="utf-8")

# Cleanup temporary CSV stage files
shutil.rmtree(STAGE, ignore_errors=True)

print("\n=== [PHASE B COMPLETE — SHA-256 VERIFICATION] ===")
for out_p in [OUT_DIR / "verified_5engine_exact_patch_versions.json", f_m4, f_m1, f_dkc, f_exp]:
    h = hashlib.sha256(out_p.read_bytes()).hexdigest()[:16]
    print(f"  [SHA-256] {out_p.name:<60} | {out_p.stat().st_size:>8,} B | {h}")