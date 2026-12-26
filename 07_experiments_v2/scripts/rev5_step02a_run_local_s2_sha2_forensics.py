import csv, datetime, hashlib, json, os, platform, shutil, subprocess, sys, time
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
OUT_DIR = EXP / "raw_logs/gcp_rev5_empirical_closure"
OUT_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(PAYLOAD))
import finops_unified_warm_benchmark_worker as W
import psycopg
import pymysql

OUT_CSV = OUT_DIR / "telemetry_rev5_local_s2_substage_sha2_forensics.csv"
if OUT_CSV.exists():
    OUT_CSV.unlink()

WORK_ROOT = EXP / "_tmp_rev5_s2_local"
if WORK_ROOT.exists():
    shutil.rmtree(WORK_ROOT, ignore_errors=True)
WORK_ROOT.mkdir(parents=True, exist_ok=True)

def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def write_sha256(p: Path) -> str:
    dg = hashlib.sha256(p.read_bytes()).hexdigest()
    Path(str(p) + ".sha256").write_text(f"{dg}  {p.name}\n", encoding="utf-8", newline="\n")
    return dg

FIELDS = [
    "env", "cpu_model", "scale_rows", "engine", "rep", "substage",
    "elapsed_s", "wal_redo_mib", "rows_out", "checksum", "utc"
]

def log_row(row: dict):
    write_hdr = not OUT_CSV.exists()
    with open(OUT_CSV, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if write_hdr:
            w.writeheader()
        w.writerow(row)

cpu_model = platform.processor() or "Intel_Core_i5_13420H_WSL2"

# Scales: 2,000,000 (exact Table 5A scale, N=3) + 10,000,000 (N=2)
PLAN = [
    (2_000_000, 3),
    (10_000_000, 2),
]

print("=== [REV-5 STEP 2A] 3-RDBMS S2 Substage & SHA-256 Expression Isolation (100% Real Docker) ===")
print("  Pinned digests:", {k: W.IMGS[k] for k in ("PG17", "MYSQL84", "MARIADB123")})

for scale_rows, n_reps in PLAN:
    sdir = WORK_ROOT / f"s2_scale_{scale_rows}"
    sdir.mkdir(parents=True, exist_ok=True)
    csv_fp = sdir / "dirty_src.csv"
    print(f"\n>>> Generating deterministic {scale_rows:,}-row S2 dataset via pinned DuckDB container...", flush=True)
    gen_py = (
        "import duckdb\n"
        "con = duckdb.connect()\n"
        "con.execute('PRAGMA threads=8;')\n"
        "con.execute(\"SELECT setseed(0.42);\")\n"
        f"con.execute(\"COPY (SELECT i AS tx_id, 1 + CAST(pow(random(), 2.2) * 999999 AS BIGINT) AS acct_id, "
        f"CASE WHEN i % 20 = 0 THEN -5.00 ELSE ROUND(10.0 + (i % 9000) * 0.13, 2) END AS amount, "
        f"'NID-' || CAST(1000000000 + i AS VARCHAR) AS national_id, "
        f"CASE WHEN i % 20 = 0 THEN 'CORRUPT' ELSE 'VALID' END AS status_flag "
        f"FROM generate_series(1, {scale_rows}) t(i)) TO '/mnt/w/dirty_src.csv' (HEADER FALSE, DELIMITER ',');\")\n"
    )
    subprocess.run(
        ["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{sdir}:/mnt/w", W.IMGS["DUCKDB"], "python3", "-c", gen_py],
        check=True
    )

    for eng in ("PG17", "MYSQL84", "MARIADB123"):
        print(f"\n  --- Booting {eng} (UNIFORM_65PCT, 8 vCPU / 16 GiB) at scale={scale_rows:,} ---", flush=True)
        W.start_engine(eng, WORK_ROOT, profile="UNIFORM_65PCT")
        try:
            if eng == "PG17":
                conn = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={W.PASS} dbname=finops_bench", autocommit=True)
                conn.execute("DROP TABLE IF EXISTS raw_tx;")
                conn.execute("CREATE TABLE raw_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, amount NUMERIC(18,2), national_id VARCHAR(32), status_flag VARCHAR(16));")
                conn.execute(f"COPY raw_tx FROM '/mnt/lake/s2_scale_{scale_rows}/dirty_src.csv' WITH (FORMAT csv);")
                conn.execute("ANALYZE raw_tx; CHECKPOINT;")

                def pg_wal():
                    return int(conn.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn").fetchone()[0])

                # Warm buffer pool scan once
                conn.execute("SELECT COUNT(*) FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';").fetchone()

                for rep in range(1, n_reps + 1):
                    # 1) SUB1_SCAN_FILTER_ONLY
                    w0, t0 = pg_wal(), time.perf_counter()
                    rc1, ck1 = conn.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';").fetchone()
                    el1, dw1 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB1_SCAN_FILTER_ONLY", "elapsed_s": round(el1, 4), "wal_redo_mib": round(dw1, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                    # 2) SUB2_SCAN_PLUS_SHA2_EXPR (no table write)
                    w0, t0 = pg_wal(), time.perf_counter()
                    rc2, _ = conn.execute("SELECT COUNT(*), SUM(length(encode(sha256(national_id::bytea), 'hex'))) FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';").fetchone()
                    el2, dw2 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB2_SCAN_PLUS_SHA2_EXPR", "elapsed_s": round(el2, 4), "wal_redo_mib": round(dw2, 2), "rows_out": int(rc2), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                    # 3) SUB3_CTAS_NO_PK_NO_SHA2 (64-char fixed dummy literal to match row width!)
                    conn.execute("DROP TABLE IF EXISTS clean_sub3;")
                    w0, t0 = pg_wal(), time.perf_counter()
                    conn.execute("CREATE TABLE clean_sub3 AS SELECT tx_id, acct_id, amount, repeat('a', 64) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';")
                    el3, dw3 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    conn.execute("DROP TABLE IF EXISTS clean_sub3;")
                    log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB3_CTAS_NO_PK_NO_SHA2", "elapsed_s": round(el3, 4), "wal_redo_mib": round(dw3, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                    # 4) SUB5_CTAS_NO_PK_WITH_SHA2 -> SUB6_ADD_PK_POST -> SUB7_CREATE_SEC_IDX_ANALYZE
                    conn.execute("DROP TABLE IF EXISTS clean_tx;")
                    w0, t0 = pg_wal(), time.perf_counter()
                    conn.execute("CREATE TABLE clean_tx AS SELECT tx_id, acct_id, amount, encode(sha256(national_id::bytea), 'hex') AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';")
                    el5, dw5 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB5_CTAS_NO_PK_WITH_SHA2", "elapsed_s": round(el5, 4), "wal_redo_mib": round(dw5, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                    w0, t0 = pg_wal(), time.perf_counter()
                    conn.execute("ALTER TABLE clean_tx ADD PRIMARY KEY (tx_id);")
                    el6, dw6 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB6_ADD_PK_POST_LOAD", "elapsed_s": round(el6, 4), "wal_redo_mib": round(dw6, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                    w0, t0 = pg_wal(), time.perf_counter()
                    conn.execute("CREATE INDEX idx_clean_acct ON clean_tx(acct_id);")
                    conn.execute("ANALYZE clean_tx; CHECKPOINT;")
                    el7, dw7 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    rc_f, ck_f = conn.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM clean_tx;").fetchone()
                    log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB7_SEC_IDX_ANALYZE", "elapsed_s": round(el7, 4), "wal_redo_mib": round(dw7, 2), "rows_out": int(rc_f), "checksum": f"{float(ck_f):.2f}", "utc": utc_now()})

                    print(f"    [PG17 {scale_rows:,} r={rep}] scan={el1:.2f}s | scan+sha2={el2:.2f}s | ctas_nosh={el3:.2f}s | ctas_sha2={el5:.2f}s | add_pk={el6:.2f}s | sec_idx={el7:.2f}s", flush=True)
                conn.close()
            else:
                my_c = W.connect_mysql_host(eng)
                with my_c.cursor() as c:
                    c.execute("SET GLOBAL local_infile=1")
                    if eng == "MYSQL84":
                        for st in (
                            "SET GLOBAL innodb_redo_log_capacity = 4294967296",
                            "SET GLOBAL innodb_ddl_threads = 4",
                            "SET GLOBAL innodb_parallel_read_threads = 4",
                            "SET GLOBAL innodb_ddl_buffer_size = 1073741824",
                        ):
                            c.execute(st)
                    c.execute("DROP TABLE IF EXISTS raw_tx")
                    c.execute("CREATE TABLE raw_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(32), status_flag VARCHAR(16)) ENGINE=InnoDB")
                    c.execute(f"LOAD DATA INFILE '/mnt/lake/s2_scale_{scale_rows}/dirty_src.csv' INTO TABLE raw_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n'")
                    c.execute("ANALYZE TABLE raw_tx")
                    c.fetchall()

                    def inno_wal():
                        c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_os_log_written'")
                        return int(c.fetchone()[1])

                    c.execute("SELECT COUNT(*) FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                    c.fetchall()

                    for rep in range(1, n_reps + 1):
                        # 1) SUB1_SCAN_FILTER_ONLY
                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        rc1, ck1 = c.fetchone()
                        el1, dw1 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB1_SCAN_FILTER_ONLY", "elapsed_s": round(el1, 4), "wal_redo_mib": round(dw1, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        # 2) SUB2_SCAN_PLUS_SHA2_EXPR
                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("SELECT COUNT(*), SUM(CHAR_LENGTH(SHA2(national_id, 256))) FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        rc2, _ = c.fetchone()
                        el2, dw2 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB2_SCAN_PLUS_SHA2_EXPR", "elapsed_s": round(el2, 4), "wal_redo_mib": round(dw2, 2), "rows_out": int(rc2), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        # 3) SUB3_CTAS_NO_PK_NO_SHA2 (64-char literal, unindexed InnoDB table)
                        c.execute("DROP TABLE IF EXISTS clean_sub3")
                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("CREATE TABLE clean_sub3 ENGINE=InnoDB AS SELECT tx_id, acct_id, amount, REPEAT('a', 64) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        el3, dw3 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        c.execute("DROP TABLE IF EXISTS clean_sub3")
                        log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB3_CTAS_NO_PK_NO_SHA2", "elapsed_s": round(el3, 4), "wal_redo_mib": round(dw3, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        # 4) SUB4_CTAS_WITH_PK_NO_SHA2 (isolates inline Clustered PK build without SHA2!)
                        c.execute("DROP TABLE IF EXISTS clean_sub4")
                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("CREATE TABLE clean_sub4 (PRIMARY KEY (tx_id)) ENGINE=InnoDB AS SELECT tx_id, acct_id, amount, REPEAT('a', 64) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        el4, dw4 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        c.execute("DROP TABLE IF EXISTS clean_sub4")
                        log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB4_CTAS_WITH_PK_NO_SHA2", "elapsed_s": round(el4, 4), "wal_redo_mib": round(dw4, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        # 5) SUB5_CTAS_NO_PK_WITH_SHA2 -> SUB6_ADD_PK_POST_LOAD
                        c.execute("DROP TABLE IF EXISTS clean_sub5")
                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("CREATE TABLE clean_sub5 ENGINE=InnoDB AS SELECT tx_id, acct_id, amount, SHA2(national_id, 256) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        el5, dw5 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB5_CTAS_NO_PK_WITH_SHA2", "elapsed_s": round(el5, 4), "wal_redo_mib": round(dw5, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("ALTER TABLE clean_sub5 ADD PRIMARY KEY (tx_id)")
                        el6, dw6 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        c.execute("DROP TABLE IF EXISTS clean_sub5")
                        log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB6_ADD_PK_POST_LOAD", "elapsed_s": round(el6, 4), "wal_redo_mib": round(dw6, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        # 6) SUB8_PIPELINE_CTAS_PK_SHA2 -> SUB7_SEC_IDX_ANALYZE (exact pipeline sequence!)
                        c.execute("DROP TABLE IF EXISTS clean_tx")
                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("CREATE TABLE clean_tx (PRIMARY KEY (tx_id)) ENGINE=InnoDB AS SELECT tx_id, acct_id, amount, SHA2(national_id, 256) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        el8, dw8 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB8_PIPELINE_CTAS_PK_SHA2", "elapsed_s": round(el8, 4), "wal_redo_mib": round(dw8, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("CREATE INDEX idx_clean_acct ON clean_tx(acct_id)")
                        c.execute("ANALYZE TABLE clean_tx")
                        c.fetchall()
                        el7, dw7 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        c.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM clean_tx")
                        rc_f, ck_f = c.fetchone()
                        log_row({"env": "LOCAL_WSL2_DOCKER", "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB7_SEC_IDX_ANALYZE", "elapsed_s": round(el7, 4), "wal_redo_mib": round(dw7, 2), "rows_out": int(rc_f), "checksum": f"{float(ck_f):.2f}", "utc": utc_now()})

                        print(f"    [{eng:<10} {scale_rows:,} r={rep}] scan={el1:.2f}s | scan+sha2={el2:.2f}s | ctas_nopk={el3:.2f}s | ctas_pk_nosh={el4:.2f}s | ctas_nopk_sh={el5:.2f}s | add_pk={el6:.2f}s | pipe_ctas={el8:.2f}s | sec_idx={el7:.2f}s", flush=True)
                my_c.close()
        finally:
            W.teardown_active_engine()
    shutil.rmtree(sdir, ignore_errors=True)

shutil.rmtree(WORK_ROOT, ignore_errors=True)
dg = write_sha256(OUT_CSV)

import pandas as pd
df = pd.read_csv(OUT_CSV)
print(f"\n=== [STEP 2A COMPLETE] Rows={len(df)} | SHA-256={dg} ===")
piv = df.pivot_table(index=["scale_rows", "substage"], columns="engine", values="elapsed_s", aggfunc="median")
print(piv.to_string())