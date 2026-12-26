import ast
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
SCRIPTS = EXP / "scripts"

# Check exact schema & specs of existing local warm resource vectors so 20M anchor matches 100%
rv_p = EXP / "raw_logs_5engines_oss/telemetry_rev2_local_warm_resource_vectors.csv"
drv = pd.read_csv(rv_p)
print("=== [CHECK 1] Existing Local Resource-Vector Schema & Tiers ===")
print("  Columns   :", list(drv.columns))
print("  Tiers     :", sorted(drv["tier_rows"].unique().tolist()))
print("  Engines   :", sorted(drv["engine"].unique().tolist()))
print("  MYSQL specs at 10M:", sorted(drv[(drv["tier_rows"]==10_000_000) & (drv["engine"]=="MYSQL84")]["spec"].unique().tolist()))

# Find existing local RV collector script to reuse exact cgroup v2 stat formula
for sc in sorted(SCRIPTS.glob("*.py")):
    txt = sc.read_text("utf-8", errors="replace")
    if "telemetry_rev2_local_warm_resource_vectors.csv" in txt and "eff_w_mib" in txt and "rev5" not in sc.name:
        print(f"  Collector script found: {sc.name} ({sc.stat().st_size:,} B)")
        for idx, ln in enumerate(txt.splitlines(), 1):
            if any(k in ln for k in ("def ", "eff_w_mib", "cpu_user_s", "tier_rows", "20_000_000", "10_000_000")):
                if idx < 260:
                    print(f"    [{sc.name} L{idx:03d}] {ln[:125]}")
        break

# ==============================================================================
# 1. BUILD REMOTE CLOUD WORKER: rev5_cloud_worker.py
# ==============================================================================
worker_path = PAYLOAD / "rev5_cloud_worker.py"
worker_code = r'''#!/usr/bin/env python3
"""
REV-5 Empirical Closure Live GCE Worker (Zero Estimation / 100% Real Execution + SHA-256):
  Suite C1: Cloud 20M S2 7-Substage & SHA2 Expression Isolation (PG17, MYSQL84, MARIADB123, N=2)
  Suite C2: Cloud-Anchor Profiling at 20M Rows on 360 GiB pd-ssd (MYSQL84, MARIADB123 across M1..M7, N=2)
  Suite C3: Matched-Index TPC-H SF=10 (~60M lineitem) Across All 6 Queries (Q1,Q3,Q5,Q6,Q12,RF1) on PG17, MYSQL84, MARIADB123 (Cold + N=3 Warm)
  Suite C4: Matched-Disk (360 GiB pd-ssd) 100M 4-Stage E2E Completion (CLICKHOUSE S4a/S4b OPTIMIZE FINAL split, DUCKDB UNIFORM, MYSQL84 UNIFORM & TUNED)
"""
import argparse, csv, datetime, hashlib, json, os, shutil, subprocess, time
from pathlib import Path
import psycopg
import finops_unified_warm_benchmark_worker as W

def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# ------------------------------------------------------------------------------
# SUITE C1: CLOUD 20M S2 SUBSTAGE & SHA-256 ISOLATION (NATIVE LINUX GCE N2D)
# ------------------------------------------------------------------------------
def run_c1_cloud_20m_s2_substage(env_tag: str, ssd_gib: int, work_root: Path, out_dir: Path, n_reps: int = 2):
    out_csv = out_dir / f"telemetry_rev5_cloud_20m_s2_substage_sha2_{env_tag}.csv"
    cpu_model = W.host_cpu_model()
    scale_rows = 20_000_000
    sdir = work_root / "s2_scale_20000000"
    sdir.mkdir(parents=True, exist_ok=True)
    csv_fp = sdir / "dirty_src.csv"

    if not csv_fp.exists():
        print(f"\n=== [C1-GEN] Generating deterministic {scale_rows:,}-row S2 dataset on {ssd_gib}G pd-ssd ===", flush=True)
        gen_py = (
            "import duckdb\n"
            "con = duckdb.connect()\n"
            "con.execute('PRAGMA threads=8;')\n"
            "con.execute('SELECT setseed(0.42);')\n"
            f"con.execute(\"COPY (SELECT i AS tx_id, 1 + CAST(pow(random(), 2.2) * 999999 AS BIGINT) AS acct_id, "
            f"CASE WHEN i % 20 = 0 THEN -5.00 ELSE ROUND(10.0 + (i % 9000) * 0.13, 2) END AS amount, "
            f"'NID-' || CAST(1000000000 + i AS VARCHAR) AS national_id, "
            f"CASE WHEN i % 20 = 0 THEN 'CORRUPT' ELSE 'VALID' END AS status_flag "
            f"FROM generate_series(1, {scale_rows}) t(i)) TO '/mnt/w/dirty_src.csv' (HEADER FALSE, DELIMITER ',');\")\n"
        )
        W.sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{sdir}:/mnt/w", W.IMGS["DUCKDB"], "python3", "-c", gen_py])

    for eng in ("PG17", "MYSQL84", "MARIADB123"):
        print(f"\n=== [C1] Cloud 20M S2 Substage & SHA2 Isolation on {eng} (N={n_reps}) ===", flush=True)
        W.start_engine(eng, work_root, profile="UNIFORM_65PCT")
        try:
            if eng == "PG17":
                conn = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={W.PASS} dbname=finops_bench", autocommit=True)
                conn.execute("CREATE TABLE raw_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, amount NUMERIC(18,2), national_id VARCHAR(32), status_flag VARCHAR(16));")
                conn.execute(f"COPY raw_tx FROM '/mnt/lake/s2_scale_{scale_rows}/dirty_src.csv' WITH (FORMAT csv);")
                conn.execute("ANALYZE raw_tx; CHECKPOINT;")
                def pg_wal():
                    return int(conn.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn").fetchone()[0])

                for rep in range(1, n_reps + 1):
                    W.flush_os_page_cache()
                    w0, t0 = pg_wal(), time.perf_counter()
                    rc1, ck1 = conn.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';").fetchone()
                    el1, dw1 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB1_SCAN_FILTER_ONLY", "elapsed_s": round(el1, 4), "wal_redo_mib": round(dw1, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                    w0, t0 = pg_wal(), time.perf_counter()
                    rc2, _ = conn.execute("SELECT COUNT(*), SUM(length(encode(sha256(national_id::bytea), 'hex'))) FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';").fetchone()
                    el2, dw2 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB2_SCAN_PLUS_SHA2_EXPR", "elapsed_s": round(el2, 4), "wal_redo_mib": round(dw2, 2), "rows_out": int(rc2), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                    conn.execute("DROP TABLE IF EXISTS clean_sub3;")
                    w0, t0 = pg_wal(), time.perf_counter()
                    conn.execute("CREATE TABLE clean_sub3 AS SELECT tx_id, acct_id, amount, repeat('a', 64) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';")
                    el3, dw3 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    conn.execute("DROP TABLE IF EXISTS clean_sub3;")
                    W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB3_CTAS_NO_PK_NO_SHA2", "elapsed_s": round(el3, 4), "wal_redo_mib": round(dw3, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                    conn.execute("DROP TABLE IF EXISTS clean_tx;")
                    w0, t0 = pg_wal(), time.perf_counter()
                    conn.execute("CREATE TABLE clean_tx AS SELECT tx_id, acct_id, amount, encode(sha256(national_id::bytea), 'hex') AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';")
                    el5, dw5 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB5_CTAS_NO_PK_WITH_SHA2", "elapsed_s": round(el5, 4), "wal_redo_mib": round(dw5, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                    w0, t0 = pg_wal(), time.perf_counter()
                    conn.execute("ALTER TABLE clean_tx ADD PRIMARY KEY (tx_id);")
                    el6, dw6 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB6_ADD_PK_POST_LOAD", "elapsed_s": round(el6, 4), "wal_redo_mib": round(dw6, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                    w0, t0 = pg_wal(), time.perf_counter()
                    conn.execute("CREATE INDEX idx_clean_acct ON clean_tx(acct_id);")
                    conn.execute("ANALYZE clean_tx; CHECKPOINT;")
                    el7, dw7 = time.perf_counter() - t0, (pg_wal() - w0) / 1048576.0
                    W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB7_SEC_IDX_ANALYZE", "elapsed_s": round(el7, 4), "wal_redo_mib": round(dw7, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})
                    print(f"  [C1 PG17 20M r={rep}] scan={el1:.2f}s | scan+sha2={el2:.2f}s | ctas_nosh={el3:.2f}s | ctas_sha2={el5:.2f}s | pk={el6:.2f}s | idx={el7:.2f}s", flush=True)
                conn.close()
            else:
                my_c = W.connect_mysql_host(eng)
                with my_c.cursor() as c:
                    c.execute("SET GLOBAL local_infile=1")
                    if eng == "MYSQL84":
                        for st in ("SET GLOBAL innodb_redo_log_capacity = 4294967296", "SET GLOBAL innodb_ddl_threads = 4", "SET GLOBAL innodb_parallel_read_threads = 4", "SET GLOBAL innodb_ddl_buffer_size = 1073741824"):
                            c.execute(st)
                    c.execute("CREATE TABLE raw_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(32), status_flag VARCHAR(16)) ENGINE=InnoDB")
                    c.execute(f"LOAD DATA INFILE '/mnt/lake/s2_scale_{scale_rows}/dirty_src.csv' INTO TABLE raw_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n'")
                    c.execute("ANALYZE TABLE raw_tx")
                    c.fetchall()

                    def inno_wal():
                        c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_os_log_written'")
                        return int(c.fetchone()[1])

                    for rep in range(1, n_reps + 1):
                        W.flush_os_page_cache()
                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        rc1, ck1 = c.fetchone()
                        el1, dw1 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB1_SCAN_FILTER_ONLY", "elapsed_s": round(el1, 4), "wal_redo_mib": round(dw1, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("SELECT COUNT(*), SUM(CHAR_LENGTH(SHA2(national_id, 256))) FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        rc2, _ = c.fetchone()
                        el2, dw2 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB2_SCAN_PLUS_SHA2_EXPR", "elapsed_s": round(el2, 4), "wal_redo_mib": round(dw2, 2), "rows_out": int(rc2), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        c.execute("DROP TABLE IF EXISTS clean_sub3")
                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("CREATE TABLE clean_sub3 ENGINE=InnoDB AS SELECT tx_id, acct_id, amount, REPEAT('a', 64) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        el3, dw3 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        c.execute("DROP TABLE IF EXISTS clean_sub3")
                        W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB3_CTAS_NO_PK_NO_SHA2", "elapsed_s": round(el3, 4), "wal_redo_mib": round(dw3, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        c.execute("DROP TABLE IF EXISTS clean_sub4")
                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("CREATE TABLE clean_sub4 (PRIMARY KEY (tx_id)) ENGINE=InnoDB AS SELECT tx_id, acct_id, amount, REPEAT('a', 64) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        el4, dw4 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        c.execute("DROP TABLE IF EXISTS clean_sub4")
                        W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB4_CTAS_WITH_PK_NO_SHA2", "elapsed_s": round(el4, 4), "wal_redo_mib": round(dw4, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        c.execute("DROP TABLE IF EXISTS clean_tx")
                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("CREATE TABLE clean_tx (PRIMARY KEY (tx_id)) ENGINE=InnoDB AS SELECT tx_id, acct_id, amount, SHA2(national_id, 256) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        el8, dw8 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB8_PIPELINE_CTAS_PK_SHA2", "elapsed_s": round(el8, 4), "wal_redo_mib": round(dw8, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})

                        w0, t0 = inno_wal(), time.perf_counter()
                        c.execute("CREATE INDEX idx_clean_acct ON clean_tx(acct_id)")
                        c.execute("ANALYZE TABLE clean_tx")
                        c.fetchall()
                        el7, dw7 = time.perf_counter() - t0, (inno_wal() - w0) / 1048576.0
                        W.append_csv(out_csv, {"env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_rows": scale_rows, "engine": eng, "rep": rep, "substage": "SUB7_SEC_IDX_ANALYZE", "elapsed_s": round(el7, 4), "wal_redo_mib": round(dw7, 2), "rows_out": int(rc1), "checksum": f"{float(ck1):.2f}", "utc": utc_now()})
                        print(f"  [C1 {eng:<10} 20M r={rep}] scan={el1:.2f}s | scan+sha2={el2:.2f}s | ctas_nopk={el3:.2f}s | ctas_pk_nosh={el4:.2f}s | pipe_ctas={el8:.2f}s | idx={el7:.2f}s", flush=True)
                my_c.close()
        finally:
            W.teardown_active_engine()
    shutil.rmtree(sdir, ignore_errors=True)
    W.write_sha256_sidecar(out_csv)

# ------------------------------------------------------------------------------
# SUITE C2: LIVE CLOUD-ANCHOR PROFILING AT 20M ROWS (WARM_INPROC, UNIFORM_65PCT)
# ------------------------------------------------------------------------------
def run_c2_cloud_anchor_20m(env_tag: str, ssd_gib: int, lake_root: Path, out_dir: Path):
    out_csv = out_dir / f"telemetry_rev5_cloud_anchor_20m_warm_{env_tag}.csv"
    cpu_model = W.host_cpu_model()
    anchor_specs = ["M1_OPT", "M2_BASE", "M2_OPT", "M3_OPT", "M4_BASE", "M4_OPT", "M5_OPT", "M6_BASE", "M6_OPT", "M7_BASE", "M7_OPT"]
    t0_anchor = time.perf_counter()
    print(f"\n=== [C2] Running Cloud-Anchor Profiling Suite at 20,000,000 rows (UNIFORM_65PCT, N=2) ===", flush=True)
    W.run_warm_tier_suite(
        env_tag, cpu_model, lake_root, out_csv,
        20_000_000, anchor_specs, n_warm_reps=2,
        profile="UNIFORM_65PCT", maria_order_null=False
    )
    anchor_wall_s = time.perf_counter() - t0_anchor
    meta_p = out_dir / f"telemetry_rev5_cloud_anchor_20m_cost_meta_{env_tag}.json"
    meta_p.write_text(json.dumps({
        "env": env_tag, "ssd_gib": ssd_gib, "tier_rows": 20_000_000,
        "specs": anchor_specs, "n_warm_reps": 2,
        "total_suite_wall_s": round(anchor_wall_s, 2),
        "utc": utc_now()
    }, indent=2), encoding="utf-8")
    W.write_sha256_sidecar(out_csv)
    W.write_sha256_sidecar(meta_p)
    # Clean 20M tier staging files before SF=10 to keep disk headroom high
    for d_clean in lake_root.glob("*20000000*"):
        shutil.rmtree(d_clean, ignore_errors=True)

# ------------------------------------------------------------------------------
# SUITE C3: MATCHED-INDEX TPC-H SF=10 ACROSS ALL 6 QUERIES ON ALL 3 RDBMSs
# ------------------------------------------------------------------------------
def run_c3_matched_index_tpch_sf10(env_tag: str, ssd_gib: int, lake_root: Path, out_dir: Path, n_warm_reps: int = 3):
    out_csv = out_dir / f"telemetry_rev5_cloud_tpch_sf10_matched_index_3rdbms_{env_tag}.csv"
    cpu_model = W.host_cpu_model()
    sf10_dir = lake_root / "tpch_sf10"
    sf10_dir.mkdir(parents=True, exist_ok=True)
    truth_p = sf10_dir / "sf10_truth.json"
    tables = ("region", "nation", "supplier", "customer", "orders", "lineitem")

    ansi_qs = {
        "TPCH_Q1": "SELECT COUNT(*), ROUND(SUM(sum_charge), 2) FROM (SELECT l_returnflag, l_linestatus, SUM(l_extendedprice * (1.00 - l_discount) * (1.00 + l_tax)) AS sum_charge FROM lineitem WHERE l_shipdate <= DATE '1998-09-02' GROUP BY l_returnflag, l_linestatus) t",
        "TPCH_Q3": "SELECT COUNT(*), ROUND(COALESCE(SUM(revenue), 0), 2) FROM (SELECT l_orderkey, SUM(l_extendedprice * (1.00 - l_discount)) AS revenue, o_orderdate, o_shippriority FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey WHERE c_mktsegment = 'BUILDING' AND o_orderdate < DATE '1995-03-15' AND l_shipdate > DATE '1995-03-15' GROUP BY l_orderkey, o_orderdate, o_shippriority ORDER BY revenue DESC, o_orderdate ASC, l_orderkey ASC LIMIT 10) t",
        "TPCH_Q5": "SELECT COUNT(*), ROUND(COALESCE(SUM(revenue), 0), 2) FROM (SELECT n_name, SUM(l_extendedprice * (1.00 - l_discount)) AS revenue FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey JOIN supplier ON l_suppkey = s_suppkey AND c_nationkey = s_nationkey JOIN nation ON s_nationkey = n_nationkey JOIN region ON n_regionkey = r_regionkey WHERE r_name = 'ASIA' AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01' GROUP BY n_name) t",
        "TPCH_Q6": "SELECT COUNT(*), ROUND(COALESCE(SUM(l_extendedprice * l_discount), 0), 2) FROM lineitem WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24",
        "TPCH_Q12": "SELECT COUNT(*), COALESCE(SUM(high_line_count), 0) FROM (SELECT l_shipmode, SUM(CASE WHEN o_orderpriority IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS high_line_count FROM orders JOIN lineitem ON o_orderkey = l_orderkey WHERE l_shipmode IN ('MAIL', 'SHIP') AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate AND l_receiptdate >= DATE '1994-01-01' AND l_receiptdate < DATE '1995-01-01' GROUP BY l_shipmode) t",
        "TPCH_RF1": "SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM lineitem WHERE l_orderkey <= 60000",
    }

    if not (sf10_dir / "lineitem.csv").exists() or not truth_p.exists():
        print("\n=== [C3-GEN] Generating TPC-H-derived SF=10 (~59.99M lineitem) via DuckDB ===", flush=True)
        gen_py = f"""
import duckdb, json
con = duckdb.connect('/lake/tpch_sf10/sf10.duckdb')
con.execute("PRAGMA threads=8; PRAGMA memory_limit='13GB'; SET preserve_insertion_order=false; INSTALL tpch; LOAD tpch; CALL dbgen(sf=10);")
for tb in {tables!r}:
    desc = con.execute(f"DESCRIBE {{tb}}").fetchall()
    proj = ", ".join(f"TRIM({{r[0]}})" if ("CHAR" in r[1] or "VARCHAR" in r[1]) else r[0] for r in desc)
    con.execute(f"COPY (SELECT {{proj}} FROM {{tb}}) TO '/lake/tpch_sf10/{{tb}}.csv' (FORMAT CSV, HEADER FALSE, DELIMITER '|', QUOTE '\\\"', ESCAPE '\\\"');")
gt = {{}}
qs = {ansi_qs!r}
for qk, sql in qs.items():
    rc, ck = con.execute(sql).fetchone()
    gt[qk] = {{"rows_out": int(rc), "checksum": round(float(ck), 2)}}
con.close()
open('/lake/tpch_sf10/sf10_truth.json', 'w').write(json.dumps(gt, indent=2))
"""
        W.sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{lake_root}:/lake", W.IMGS["DUCKDB"], "python3", "-c", gen_py])
        (sf10_dir / "sf10.duckdb").unlink(missing_ok=True)
    gt = json.loads(truth_p.read_text("utf-8"))

    # STRICT 100% MATCHED-INDEX SCHEMA ACROSS PG17, MYSQL84, AND MARIADB123!
    ddl_cols = [
        ("region",   "r_regionkey INT PRIMARY KEY, r_name VARCHAR(32), r_comment VARCHAR(160)"),
        ("nation",   "n_nationkey INT PRIMARY KEY, n_name VARCHAR(32), n_regionkey INT, n_comment VARCHAR(160)"),
        ("supplier", "s_suppkey INT PRIMARY KEY, s_name VARCHAR(32), s_address VARCHAR(64), s_nationkey INT, s_phone VARCHAR(24), s_acctbal DECIMAL(15,2), s_comment VARCHAR(128)"),
        ("customer", "c_custkey INT PRIMARY KEY, c_name VARCHAR(32), c_address VARCHAR(64), c_nationkey INT, c_phone VARCHAR(24), c_acctbal DECIMAL(15,2), c_mktsegment VARCHAR(24), c_comment VARCHAR(128)"),
        ("orders",   "o_orderkey BIGINT PRIMARY KEY, o_custkey INT, o_orderstatus VARCHAR(4), o_totalprice DECIMAL(15,2), o_orderdate DATE, o_orderpriority VARCHAR(24), o_clerk VARCHAR(24), o_shippriority INT, o_comment VARCHAR(96)"),
        ("lineitem", "l_orderkey BIGINT, l_partkey INT, l_suppkey INT, l_linenumber INT, l_quantity DECIMAL(15,2), l_extendedprice DECIMAL(15,2), l_discount DECIMAL(15,2), l_tax DECIMAL(15,2), l_returnflag VARCHAR(4), l_linestatus VARCHAR(4), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(32), l_shipmode VARCHAR(16), l_comment VARCHAR(64), PRIMARY KEY (l_orderkey, l_linenumber)"),
    ]
    matched_indexes = [
        "CREATE INDEX idx_s_nk ON supplier(s_nationkey, s_suppkey)",
        "CREATE INDEX idx_c_mkt ON customer(c_mktsegment, c_custkey)",
        "CREATE INDEX idx_c_nk ON customer(c_nationkey, c_custkey)",
        "CREATE INDEX idx_o_dt ON orders(o_orderdate, o_custkey)",
        "CREATE INDEX idx_l_ok ON lineitem(l_orderkey, l_shipdate)",
        "CREATE INDEX idx_l_sd_cov ON lineitem(l_shipdate, l_discount, l_quantity, l_extendedprice)",
        "CREATE INDEX idx_l_rcpt ON lineitem(l_receiptdate, l_shipmode, l_orderkey)",
    ]

    for cfg in ("PG17", "MYSQL84", "MARIADB123"):
        print(f"\n=== [C3] Matched-Index TPC-H SF=10 on {cfg} (ENGINE_TUNED, 6 Queries, Cold + {n_warm_reps} Warm) ===", flush=True)
        W.start_engine(cfg, lake_root, profile="ENGINE_TUNED")
        try:
            t_load0 = time.perf_counter()
            if cfg == "PG17":
                pg_c = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={W.PASS} dbname=finops_bench", autocommit=True)
                for _pgs in ("SET work_mem = '128MB'", "SET maintenance_work_mem = '2048MB'", "SET max_parallel_maintenance_workers = 4", "SET max_parallel_workers_per_gather = 4"):
                    pg_c.execute(_pgs)
                for tb, cols in ddl_cols:
                    pg_c.execute(f"CREATE TABLE {tb} ({cols});")
                    pg_c.execute(f"COPY {tb} FROM '/mnt/lake/tpch_sf10/{tb}.csv' WITH (FORMAT csv, DELIMITER '|', QUOTE '\"');")
                t_data_s = time.perf_counter() - t_load0
                for idx_sql in matched_indexes:
                    pg_c.execute(idx_sql)
                pg_c.execute("ANALYZE; CHECKPOINT;")
            else:
                my_c = W.connect_mysql_host(cfg)
                with my_c.cursor() as c:
                    c.execute("SET GLOBAL local_infile=1")
                    if cfg == "MYSQL84":
                        for _st in ("SET GLOBAL innodb_redo_log_capacity = 4294967296", "SET GLOBAL innodb_ddl_threads = 4", "SET GLOBAL innodb_parallel_read_threads = 4", "SET GLOBAL innodb_ddl_buffer_size = 1073741824"):
                            c.execute(_st)
                    for tb, cols in ddl_cols:
                        c.execute(f"CREATE TABLE {tb} ({cols}) ENGINE=InnoDB")
                        c.execute(f"LOAD DATA INFILE '/mnt/lake/tpch_sf10/{tb}.csv' INTO TABLE {tb} FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '\"' LINES TERMINATED BY '\\n'")
                    t_data_s = time.perf_counter() - t_load0
                    for idx_sql in matched_indexes:
                        c.execute(idx_sql)
                    for tb in tables:
                        c.execute(f"ANALYZE TABLE {tb}")
                        c.fetchall()
            load_s = time.perf_counter() - t_load0
            idx_only_s = load_s - t_data_s
            print(f"  [C3-LOAD {cfg:<10}] Matched-Index SF=10 Load={t_data_s:.1f}s + Index={idx_only_s:.1f}s => Total={load_s:.1f}s", flush=True)

            def exec_q(qid):
                t0 = time.perf_counter()
                if cfg == "PG17":
                    r = pg_c.execute(ansi_qs[qid]).fetchone()
                else:
                    with my_c.cursor() as c:
                        c.execute(ansi_qs[qid])
                        r = c.fetchone()
                return time.perf_counter() - t0, int(r[0]), float(r[1])

            for qid in ("TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"):
                exp_r, exp_ck = gt[qid]["rows_out"], gt[qid]["checksum"]
                W.flush_os_page_cache()
                el_c, rc_c, ck_c = exec_q(qid)
                assert rc_c == exp_r and abs(ck_c - exp_ck) <= max(0.5, abs(exp_ck) * 1e-5), f"SF10 mismatch {cfg} {qid}: ({rc_c},{ck_c}) vs ({exp_r},{exp_ck})"
                W.append_csv(out_csv, {
                    "env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_factor": 10,
                    "engine_config": cfg, "schema_mode": "MATCHED_CLUSTERED_PK_7IDX",
                    "load_data_s": round(t_data_s, 2), "index_build_s": round(idx_only_s, 2), "load_index_s": round(load_s, 2),
                    "query_id": qid, "cache_mode": "COLD_CACHE", "rep": 0,
                    "elapsed_s": round(el_c, 5), "rows_out": rc_c, "checksum": f"{ck_c:.2f}", "utc": utc_now(),
                })
                w_times = []
                for rep in range(1, n_warm_reps + 1):
                    el_w, rc_w, ck_w = exec_q(qid)
                    w_times.append(el_w)
                    W.append_csv(out_csv, {
                        "env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "scale_factor": 10,
                        "engine_config": cfg, "schema_mode": "MATCHED_CLUSTERED_PK_7IDX",
                        "load_data_s": round(t_data_s, 2), "index_build_s": round(idx_only_s, 2), "load_index_s": round(load_s, 2),
                        "query_id": qid, "cache_mode": "WARM", "rep": rep,
                        "elapsed_s": round(el_w, 5), "rows_out": rc_w, "checksum": f"{ck_w:.2f}", "utc": utc_now(),
                    })
                print(f"    [C3 {cfg:<10} | {qid:<8}] cold={el_c:7.3f}s | warm_med={sorted(w_times)[len(w_times)//2]:7.3f}s", flush=True)
            if cfg == "PG17":
                pg_c.close()
            else:
                my_c.close()
        finally:
            W.teardown_active_engine()
    shutil.rmtree(sf10_dir, ignore_errors=True)
    W.write_sha256_sidecar(out_csv)

# ------------------------------------------------------------------------------
# SUITE C4: MATCHED-DISK (360 GiB pd-ssd) 100M E2E COMPLETION + CH S4a/S4b SPLIT
# ------------------------------------------------------------------------------
def run_c4_matched_360g_100m_e2e_completion(env_tag: str, ssd_gib: int, work_root: Path, out_dir: Path):
    out_csv = out_dir / f"telemetry_rev5_cloud_100m_e2e_matched360g_completion_{env_tag}.csv"
    cpu_model = W.host_cpu_model()
    edir = work_root / "e2e_100m_stage"
    edir.mkdir(parents=True, exist_ok=True)
    tx_csv = edir / "raw_100m.csv"
    dim_csv = edir / "dim_acct.csv"

    if not tx_csv.exists() or not dim_csv.exists():
        print(f"\n=== [C4-GEN] Generating 100,000,000-row E2E pipeline seed on {ssd_gib} GiB pd-ssd ===", flush=True)
        gen_py = (
            "import duckdb\n"
            "con = duckdb.connect()\n"
            "con.execute('PRAGMA threads=8;')\n"
            "con.execute(\"COPY (SELECT i AS acct_id, 'R' || CAST(i % 10 AS VARCHAR) AS region_code, ROUND(0.005 + (i % 25) * 0.001, 4) AS fee_rate FROM generate_series(1, 1000000) t(i)) TO '/mnt/e/dim_acct.csv' (HEADER FALSE, DELIMITER ',');\")\n"
            "con.execute(\"COPY (SELECT i AS tx_id, 1 + CAST(pow(random(), 2.2) * 999999 AS BIGINT) AS acct_id, "
            "CASE WHEN i % 20 = 0 THEN -5.00 ELSE ROUND(10.0 + (i % 5000) * 0.01, 2) END AS amount, "
            "'NID-' || CAST(1000000000 + i AS VARCHAR) AS national_id, "
            "CASE WHEN i % 20 = 0 THEN 'CORRUPT' ELSE 'VALID' END AS status_flag "
            "FROM generate_series(1, 100000000) t(i)) TO '/mnt/e/raw_100m.csv' (HEADER FALSE, DELIMITER ',');\")\n"
        )
        W.sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{edir}:/mnt/e", W.IMGS["DUCKDB"], "python3", "-c", gen_py])

    suites = [
        ("DUCKDB",     "UNIFORM_65PCT", 3),
        ("CLICKHOUSE", "UNIFORM_65PCT", 3),
        ("CLICKHOUSE", "ENGINE_TUNED",  3),
        ("MYSQL84",    "UNIFORM_65PCT", 2),
        ("MYSQL84",    "ENGINE_TUNED",  2),
    ]

    for eng, prof, n_reps in suites:
        for rep in range(1, n_reps + 1):
            print(f"\n=== [C4] 100M 4-Stage E2E on {ssd_gib}G pd-ssd | {eng} | {prof} | rep={rep}/{n_reps} ===", flush=True)
            W.start_engine(eng, work_root, profile=prof)
            try:
                W.flush_os_page_cache()
                s4a_s, s4b_opt_final_s = 0.0, 0.0
                if eng == "DUCKDB":
                    t0 = time.perf_counter()
                    W.duck_rpc({"op": "sql_exec", "stmts": [
                        "CREATE TABLE dim_acct AS SELECT column0::BIGINT AS acct_id, column1::VARCHAR AS region_code, column2::DECIMAL(10,4) AS fee_rate FROM read_csv('/mnt/lake/e2e_100m_stage/dim_acct.csv', header=False, delim=',')",
                        "CREATE TABLE raw_tx AS SELECT column0::BIGINT AS tx_id, column1::BIGINT AS acct_id, column2::DECIMAL(18,2) AS amount, column3::VARCHAR AS national_id, column4::VARCHAR AS status_flag FROM read_csv('/mnt/lake/e2e_100m_stage/raw_100m.csv', header=False, delim=',')"
                    ], "fetch_sql": ""})
                    t1 = time.perf_counter()
                    W.duck_rpc({"op": "sql_exec", "stmts": [
                        "CREATE TABLE clean_tx AS SELECT tx_id, acct_id, amount, sha256(national_id) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'"
                    ], "fetch_sql": ""})
                    t2 = time.perf_counter()
                    rj = W.duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": "SELECT COUNT(*), ROUND(SUM(c.amount * d.fee_rate), 2) FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id"})
                    rc, ck = int(rj["c"]), float(rj["s"])
                    t3 = time.perf_counter()
                    W.duck_rpc({"op": "sql_exec", "stmts": ["COPY clean_tx TO '/var/lib/duckdb/clean_out.parquet' (FORMAT PARQUET, CODEC 'ZSTD', COMPRESSION_LEVEL 3)"], "fetch_sql": ""})
                    t4 = time.perf_counter()
                    s4a_s = t4 - t3
                    W.sh(["docker", "exec", W.CN_NAME, "rm", "-f", "/var/lib/duckdb/clean_out.parquet"])

                elif eng == "CLICKHOUSE":
                    def _ch(sql):
                        r = subprocess.run(["docker", "exec", W.CN_NAME, "clickhouse-client", "--multiquery", "--query", sql], capture_output=True, text=True)
                        if r.returncode != 0:
                            raise RuntimeError(f"CH error: {r.stderr}")
                        return r.stdout.strip()
                    ord_key = "(acct_id, tx_id)" if prof == "ENGINE_TUNED" else "tx_id"
                    t0 = time.perf_counter()
                    _ch("CREATE DATABASE IF NOT EXISTS finops_bench; CREATE TABLE finops_bench.dim_acct (acct_id Int64, region_code LowCardinality(String), fee_rate Decimal(10,4)) ENGINE=MergeTree ORDER BY acct_id; CREATE TABLE finops_bench.raw_tx (tx_id Int64, acct_id Int64, amount Decimal(18,2), national_id String, status_flag LowCardinality(String)) ENGINE=MergeTree ORDER BY tuple();")
                    subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", "clickhouse-client --query='INSERT INTO finops_bench.dim_acct FORMAT CSV' < /mnt/lake/e2e_100m_stage/dim_acct.csv"], check=True)
                    subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", "clickhouse-client --query='INSERT INTO finops_bench.raw_tx FORMAT CSV' < /mnt/lake/e2e_100m_stage/raw_100m.csv"], check=True)
                    t1 = time.perf_counter()
                    _ch(f"CREATE TABLE finops_bench.clean_tx (tx_id Int64, acct_id Int64, amount Decimal(18,2), pii_hash FixedString(64)) ENGINE=MergeTree ORDER BY {ord_key} AS SELECT tx_id, acct_id, amount, lower(hex(SHA256(national_id))) AS pii_hash FROM finops_bench.raw_tx WHERE amount >= 0 AND status_flag = 'VALID';")
                    t2 = time.perf_counter()
                    j_alg = "SET max_threads=8, join_algorithm='direct,hash';" if prof == "ENGINE_TUNED" else "SET max_threads=8, join_algorithm='hash';"
                    out_j = _ch(f"{j_alg} SELECT count(), round(sum(toFloat64(c.amount) * toFloat64(d.fee_rate)), 2) FROM finops_bench.clean_tx AS c INNER JOIN finops_bench.dim_acct AS d ON c.acct_id = d.acct_id FORMAT TabSeparated")
                    rc_s, ck_s = out_j.splitlines()[-1].split("\t")
                    rc, ck = int(rc_s), float(ck_s)
                    t3 = time.perf_counter()
                    # SEPARATE S4a (ZSTD table materialization) from S4b (forced synchronous OPTIMIZE FINAL)!
                    _ch("CREATE TABLE finops_bench.clean_zstd (tx_id Int64 CODEC(Delta, ZSTD(3)), acct_id Int64 CODEC(ZSTD(3)), amount Decimal(18,2) CODEC(ZSTD(3)), pii_hash FixedString(64) CODEC(ZSTD(3))) ENGINE=MergeTree ORDER BY tx_id AS SELECT tx_id, acct_id, amount, pii_hash FROM finops_bench.clean_tx;")
                    t4a = time.perf_counter()
                    _ch("OPTIMIZE TABLE finops_bench.clean_zstd FINAL;")
                    t4 = time.perf_counter()
                    s4a_s, s4b_opt_final_s = t4a - t3, t4 - t4a

                elif eng == "MYSQL84":
                    my_c = W.connect_mysql_host(eng)
                    with my_c.cursor() as c:
                        c.execute("SET GLOBAL local_infile=1")
                        if prof == "ENGINE_TUNED":
                            for st in ("SET GLOBAL innodb_redo_log_capacity = 4294967296", "SET GLOBAL innodb_ddl_threads = 4", "SET GLOBAL innodb_parallel_read_threads = 4", "SET GLOBAL innodb_ddl_buffer_size = 1073741824"):
                                c.execute(st)
                        else:
                            for st in ("SET GLOBAL innodb_redo_log_capacity = 1073741824", "SET GLOBAL innodb_ddl_threads = 2", "SET GLOBAL innodb_parallel_read_threads = 2"):
                                c.execute(st)
                        t0 = time.perf_counter()
                        c.execute("CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(8), fee_rate DECIMAL(10,4)) ENGINE=InnoDB")
                        c.execute("LOAD DATA INFILE '/mnt/lake/e2e_100m_stage/dim_acct.csv' INTO TABLE dim_acct FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n'")
                        c.execute("CREATE TABLE raw_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(32), status_flag VARCHAR(16)) ENGINE=InnoDB")
                        c.execute("LOAD DATA INFILE '/mnt/lake/e2e_100m_stage/raw_100m.csv' INTO TABLE raw_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n'")
                        t1 = time.perf_counter()
                        c.execute("CREATE TABLE clean_tx (PRIMARY KEY (tx_id)) ENGINE=InnoDB AS SELECT tx_id, acct_id, amount, SHA2(national_id, 256) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID'")
                        c.execute("CREATE INDEX idx_clean_acct ON clean_tx(acct_id)")
                        c.execute("ANALYZE TABLE dim_acct")
                        c.fetchall()
                        c.execute("ANALYZE TABLE clean_tx")
                        c.fetchall()
                        t2 = time.perf_counter()
                        c.execute("SELECT COUNT(*), ROUND(SUM(c.amount * d.fee_rate), 2) FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id")
                        rc_r, ck_r = c.fetchone()
                        rc, ck = int(rc_r), float(ck_r)
                        t3 = time.perf_counter()
                        c.execute("FLUSH LOGS")
                        t4 = time.perf_counter()
                        s4a_s = t4 - t3
                    my_c.close()

                e2e_no_opt_s = (t3 - t0) + s4a_s
                W.append_csv(out_csv, {
                    "env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model,
                    "scale_rows": 100_000_000, "engine": eng, "tuning_profile": prof, "rep": rep,
                    "s1_load_s": round(t1 - t0, 3), "s2_cleanse_idx_s": round(t2 - t1, 3),
                    "s3_join_agg_s": round(t3 - t2, 3),
                    "s4a_persist_no_optfinal_s": round(s4a_s, 3),
                    "s4b_optimize_final_only_s": round(s4b_opt_final_s, 3),
                    "s4_persist_ckpt_s": round(t4 - t3, 3),
                    "e2e_no_optfinal_s": round(e2e_no_opt_s, 3),
                    "e2e_total_s": round(t4 - t0, 3),
                    "rows_clean": int(rc), "checksum": f"{float(ck):.2f}", "utc": utc_now(),
                })
                print(f"  [C4-100M {eng:<10} | {prof:<13} r={rep}] S1={t1-t0:.1f}s S2={t2-t1:.1f}s S3={t3-t2:.2f}s S4a={s4a_s:.1f}s S4b_opt={s4b_opt_final_s:.1f}s => E2E_no_opt={e2e_no_opt_s:.1f}s | E2E_full={t4-t0:.1f}s", flush=True)
            finally:
                W.teardown_active_engine()
    shutil.rmtree(edir, ignore_errors=True)
    W.write_sha256_sidecar(out_csv)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", required=True, choices=["c1_s2_20m", "c2_anchor_20m", "c3_tpch_matched", "c4_e2e_360g", "all"])
    ap.add_argument("--env-tag", default="N2D_R5_360G")
    ap.add_argument("--ssd-gib", type=int, default=360)
    ap.add_argument("--pd-mount", default="/mnt/pd_ssd")
    ap.add_argument("--out-dir", default="/mnt/pd_ssd/rev5_results")
    args = ap.parse_args()

    pd_root = Path(args.pd_mount)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.suite in ("c1_s2_20m", "all"):
        run_c1_cloud_20m_s2_substage(args.env_tag, args.ssd_gib, pd_root / "work_c1", out_dir, n_reps=2)
    if args.suite in ("c2_anchor_20m", "all"):
        run_c2_cloud_anchor_20m(args.env_tag, args.ssd_gib, pd_root / "lake_c2", out_dir)
    if args.suite in ("c3_tpch_matched", "all"):
        run_c3_matched_index_tpch_sf10(args.env_tag, args.ssd_gib, pd_root / "lake_c3", out_dir, n_warm_reps=3)
    if args.suite in ("c4_e2e_360g", "all"):
        run_c4_matched_360g_100m_e2e_completion(args.env_tag, args.ssd_gib, pd_root / "work_c4", out_dir)

    print(f"\n[REV5 WORKER COMPLETE] suite={args.suite} | env={args.env_tag} finished 100% cleanly!", flush=True)

if __name__ == "__main__":
    main()
'''
ast.parse(worker_code, filename=str(worker_path))
worker_path.write_text(worker_code, encoding="utf-8", newline="\n")
print(f"\n[AST OK] Wrote {worker_path.relative_to(V2)} ({worker_path.stat().st_size:,} B)")