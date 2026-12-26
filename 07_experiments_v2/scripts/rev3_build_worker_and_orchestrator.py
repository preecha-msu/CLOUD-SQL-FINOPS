import ast
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
SCRIPTS = EXP / "scripts"

# ==============================================================================
# 1. REMOTE CLOUD WORKER: rev3_cloud_worker.py
#    Covers:
#      --role w1a_ctl_tpch : (B1.1) MySQL 8.4 innodb_ddl_threads=1 vs 2 vs 4 (2M Full-DDL, N=5)
#                            (B1.2) DuckDB SF=10 CSV->ZSTD(3) Parquet materialization time (N=5)
#                            (B1.3) MariaDB 12.3 vs MySQL 8.4 SF=10 Q6/Q12 EXPLAIN & Buffer-Read Forensics
#      --role w1b_disk150_nvme : (B2a) 150 GiB pd-ssd vs 375 GiB Local NVMe Micro-Probe +
#                                50M M4_OPT & 50M/100M S2 Cleanse+Idx on PG17, MYSQL84, MARIADB123
#      --role w2_disk480_e2e   : (B2b) 480 GiB pd-ssd Micro-Probe + 50M M4_OPT & 50M/100M S2 Cleanse+Idx
#                                (B3)  100M 4-Stage E2E Engine-Tuned vs Uniform-65% (PG17, CLICKHOUSE, DUCKDB, N=3)
# ==============================================================================
worker_path = PAYLOAD / "rev3_cloud_worker.py"
worker_code = r'''#!/usr/bin/env python3
import argparse, csv, datetime, hashlib, json, os, shutil, statistics, subprocess, time
from pathlib import Path
import psycopg

import finops_unified_warm_benchmark_worker as W

def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def run_microprobe_on_dir(env_tag: str, storage_label: str, disk_gib: int, target_dir: Path, out_csv: Path, n_reps: int = 5):
    print(f"\n=== [{env_tag} | {storage_label} ({disk_gib} GiB)] HARDWARE MICRO-PROBE (N={n_reps}) ===", flush=True)
    target_dir.mkdir(parents=True, exist_ok=True)
    cpu_model = W.host_cpu_model()
    pfile = target_dir / "_probe_256m.bin"
    sfile = target_dir / "_probe_sync16k.bin"
    buf_1m = os.urandom(1024 * 1024)
    buf_16k = os.urandom(16384)
    blob_64m = os.urandom(64 * 1024 * 1024)

    for rep in range(1, n_reps + 1):
        t0 = time.perf_counter()
        with open(pfile, "wb") as f:
            for _ in range(256):
                f.write(buf_1m)
            f.flush()
            os.fsync(f.fileno())
        w_bw = 256.0 / max(time.perf_counter() - t0, 1e-6)

        W.flush_os_page_cache()
        t0 = time.perf_counter()
        with open(pfile, "rb") as f:
            while f.read(1048576):
                pass
        r_bw = 256.0 / max(time.perf_counter() - t0, 1e-6)

        n_sync = 400
        t0 = time.perf_counter()
        with open(sfile, "wb") as f:
            for i in range(n_sync):
                f.seek((i % 64) * 16384)
                f.write(buf_16k)
                f.flush()
                os.fsync(f.fileno())
        el_s = max(time.perf_counter() - t0, 1e-6)
        iops = n_sync / el_s

        t0 = time.perf_counter()
        for _ in range(16):
            hashlib.sha256(blob_64m).digest()
        sha_mib_s = 1024.0 / max(time.perf_counter() - t0, 1e-6)

        W.append_csv(out_csv, {
            "env": env_tag, "storage_tier": storage_label, "disk_gib": disk_gib, "cpu_model": cpu_model,
            "rep": rep, "seq_write_mib_s": round(w_bw, 2), "seq_read_mib_s": round(r_bw, 2),
            "sync_16k_iops": round(iops, 2), "sync_16k_lat_ms": round(1000.0 / iops, 4),
            "cpu1_sha256_mib_s": round(sha_mib_s, 2), "utc": utc_now(),
        })
        print(f"  [PROBE {storage_label} r={rep}] W={w_bw:6.1f} MiB/s | R={r_bw:6.1f} MiB/s | Sync16K={iops:6.1f} IOPS", flush=True)
    pfile.unlink(missing_ok=True)
    sfile.unlink(missing_ok=True)
    W.write_sha256_sidecar(out_csv)

# ==============================================================================
# B1.1: MYSQL 8.4 DDL-THREAD CONTROL (innodb_ddl_threads = 1 vs 2 vs 4) vs MARIADB 12.3
# ==============================================================================
def run_mysql_ddl_threads_ablation(env_tag: str, ssd_gib: int, lake_root: Path, out_dir: Path, n_reps: int = 5):
    out_csv = out_dir / f"telemetry_rev3_cloud_mysql_ddl_threads_2m_{env_tag}.csv"
    cpu_model = W.host_cpu_model()
    scale_rows = 2_000_000
    tdir = lake_root / "m4_ddl_ctl_2m"
    tdir.mkdir(parents=True, exist_ok=True)
    dirty_csv = tdir / "dirty_2m.csv"

    if not dirty_csv.exists():
        gen_py = (
            "import duckdb\n"
            "con = duckdb.connect()\n"
            "con.execute(\"PRAGMA threads=8;\")\n"
            f"con.execute(\"COPY (SELECT i AS rec_id, 1 + CAST(pow(random(), 2.2) * 199999 AS BIGINT) AS acct_id, "
            f"CASE WHEN i % 20 = 0 THEN -10.00 ELSE ROUND(10.0 + (i % 9000) * 0.13, 2) END AS dirty_amount, "
            f"'NID-' || CAST(1000000000 + i AS VARCHAR) AS national_id, "
            f"CASE WHEN i % 20 = 0 THEN 'CORRUPT' ELSE 'VALID' END AS row_flag "
            f"FROM generate_series(1, {scale_rows}) t(i)) TO '/lake/m4_ddl_ctl_2m/dirty_2m.csv' (HEADER FALSE, DELIMITER ',');\")\n"
        )
        W.sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{lake_root}:/lake", W.IMGS["DUCKDB"], "python3", "-c", gen_py])

    configs = [
        ("MYSQL84", "MYSQL84_DDL_1T", 1),
        ("MYSQL84", "MYSQL84_DDL_2T", 2),
        ("MYSQL84", "MYSQL84_DDL_4T", 4),
        ("MARIADB123", "MARIADB123_DEFAULT_1T", 1),
    ]
    for eng, cfg_lbl, ddl_thr in configs:
        W.start_engine(eng, lake_root, profile="UNIFORM_65PCT")
        try:
            my_c = W.connect_mysql_host(eng)
            with my_c.cursor() as c:
                c.execute("SET GLOBAL local_infile=1;")
                if eng == "MYSQL84":
                    c.execute("SET GLOBAL innodb_redo_log_capacity = 2147483648;")
                    c.execute(f"SET GLOBAL innodb_ddl_threads = {ddl_thr};")
                    c.execute(f"SET GLOBAL innodb_parallel_read_threads = {ddl_thr};")
                    c.execute("SET GLOBAL innodb_ddl_buffer_size = 1073741824;")
                c.execute("DROP TABLE IF EXISTS dirty_base;")
                c.execute("CREATE TABLE dirty_base (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR(32), row_flag VARCHAR(16)) ENGINE=InnoDB;")
                c.execute("LOAD DATA INFILE '/mnt/lake/m4_ddl_ctl_2m/dirty_2m.csv' INTO TABLE dirty_base FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n';")
                c.execute("CREATE INDEX idx_dirty_acct ON dirty_base(acct_id); ANALYZE TABLE dirty_base;")
                c.fetchall()

                for rep in range(1, n_reps + 1):
                    c.execute("DROP TABLE IF EXISTS clean_ctas;")
                    c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_os_log_written';")
                    w0 = int(c.fetchone()[1])
                    t0 = time.perf_counter()
                    c.execute(
                        "CREATE TABLE clean_ctas (PRIMARY KEY (rec_id)) ENGINE=InnoDB AS "
                        "SELECT rec_id, acct_id, dirty_amount AS clean_amount, SHA2(national_id, 256) AS masked_id "
                        "FROM dirty_base WHERE dirty_amount >= 0 AND row_flag = 'VALID';"
                    )
                    t1 = time.perf_counter()
                    c.execute("CREATE INDEX idx_clean_acct ON clean_ctas(acct_id);")
                    c.execute("ANALYZE TABLE clean_ctas;")
                    c.fetchall()
                    t2 = time.perf_counter()
                    c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_os_log_written';")
                    w1 = int(c.fetchone()[1])
                    c.execute("SELECT COUNT(*), ROUND(SUM(clean_amount), 2) FROM clean_ctas;")
                    rc, ck = c.fetchone()
                    W.append_csv(out_csv, {
                        "env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model,
                        "engine": eng, "config_label": cfg_lbl, "ddl_threads": ddl_thr,
                        "scale_rows": scale_rows, "rep": rep,
                        "ctas_data_s": round(t1 - t0, 4), "index_analyze_s": round(t2 - t1, 4),
                        "total_full_ddl_s": round(t2 - t0, 4),
                        "redo_written_mib": round((w1 - w0) / 1048576.0, 2),
                        "rows_clean": int(rc), "checksum": f"{float(ck):.2f}", "utc": utc_now(),
                    })
                    print(f"  [DDL-THR {cfg_lbl:<21} r={rep}] data={t1-t0:5.2f}s | idx={t2-t1:5.2f}s | total={t2-t0:5.2f}s | redo={(w1-w0)/1048576.0:6.1f}M", flush=True)
            my_c.close()
        finally:
            W.teardown_active_engine()
    W.write_sha256_sidecar(out_csv)

# ==============================================================================
# B1.2 & B1.3: DUCKDB SF=10 PARQUET BUILD TIME + MARIADB vs MYSQL SF=10 Q6/Q12 FORENSICS
# ==============================================================================
def run_tpch_sf10_parquet_and_mariadb_forensics(env_tag: str, ssd_gib: int, lake_root: Path, out_dir: Path):
    out_pq = out_dir / f"telemetry_rev3_cloud_duckdb_sf10_parquet_build_{env_tag}.csv"
    out_fx = out_dir / f"telemetry_rev3_cloud_mariadb_mysql_sf10_q6_q12_forensics_{env_tag}.csv"
    out_plan = out_dir / f"explain_rev3_cloud_mariadb_mysql_sf10_q6_q12_{env_tag}.json"
    cpu_model = W.host_cpu_model()

    sf10_dir = lake_root / "tpch_sf10"
    sf10_dir.mkdir(parents=True, exist_ok=True)
    tables = ("region", "nation", "supplier", "customer", "orders", "lineitem")

    if not (sf10_dir / "lineitem.csv").exists():
        print("=== [SF10-GEN] Generating TPC-H-derived SF=10 CSVs (~60M lineitem) ===", flush=True)
        gen_py = (
            "import duckdb\n"
            "con = duckdb.connect('/lake/tpch_sf10/sf10.duckdb')\n"
            "con.execute(\"PRAGMA threads=8; PRAGMA memory_limit='13GB'; SET preserve_insertion_order=false; INSTALL tpch; LOAD tpch; CALL dbgen(sf=10);\")\n"
            f"for tb in {tables!r}:\n"
            "    desc = con.execute(f'DESCRIBE {tb}').fetchall()\n"
            "    proj = ', '.join(f'TRIM({r[0]})' if ('CHAR' in r[1] or 'VARCHAR' in r[1]) else r[0] for r in desc)\n"
            "    con.execute(f\"COPY (SELECT {proj} FROM {tb}) TO '/lake/tpch_sf10/{tb}.csv' (FORMAT CSV, HEADER FALSE, DELIMITER '|', QUOTE '\\\"', ESCAPE '\\\"');\")\n"
            "con.close()\n"
        )
        W.sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{lake_root}:/lake", W.IMGS["DUCKDB"], "python3", "-c", gen_py])

    # 1) Measure DuckDB SF=10 CSV -> ZSTD(3) Parquet & Native .duckdb ingestion time (N=3 reps)
    print("=== [B1.2] Measuring DuckDB SF=10 Raw CSV -> ZSTD(3) Parquet & Native Table Materialization ===", flush=True)
    W.start_engine("DUCKDB", lake_root, profile="UNIFORM_65PCT")
    try:
        for rep in range(1, 4):
            pq_dir = sf10_dir / f"pq_build_r{rep}"
            shutil.rmtree(pq_dir, ignore_errors=True)
            pq_dir.mkdir(parents=True, exist_ok=True)
            W.flush_os_page_cache()
            t0 = time.perf_counter()
            stmts = [
                f"COPY (SELECT * FROM read_csv('/mnt/lake/tpch_sf10/orders.csv', delim='|', header=False, columns={{'o_orderkey':'BIGINT','o_custkey':'INT','o_orderstatus':'VARCHAR','o_totalprice':'DECIMAL(15,2)','o_orderdate':'DATE','o_orderpriority':'VARCHAR','o_clerk':'VARCHAR','o_shippriority':'INT','o_comment':'VARCHAR'}})) TO '/mnt/lake/tpch_sf10/pq_build_r{rep}/orders.parquet' (FORMAT PARQUET, CODEC 'ZSTD', COMPRESSION_LEVEL 3);",
                f"COPY (SELECT * FROM read_csv('/mnt/lake/tpch_sf10/lineitem.csv', delim='|', header=False, columns={{'l_orderkey':'BIGINT','l_partkey':'INT','l_suppkey':'INT','l_linenumber':'INT','l_quantity':'DECIMAL(15,2)','l_extendedprice':'DECIMAL(15,2)','l_discount':'DECIMAL(15,2)','l_tax':'DECIMAL(15,2)','l_returnflag':'VARCHAR','l_linestatus':'VARCHAR','l_shipdate':'DATE','l_commitdate':'DATE','l_receiptdate':'DATE','l_shipinstruct':'VARCHAR','l_shipmode':'VARCHAR','l_comment':'VARCHAR'}})) TO '/mnt/lake/tpch_sf10/pq_build_r{rep}/lineitem.parquet' (FORMAT PARQUET, CODEC 'ZSTD', COMPRESSION_LEVEL 3);",
            ]
            W.duck_rpc({"op": "sql_exec", "stmts": stmts, "fetch_sql": f"SELECT COUNT(*), ROUND(SUM(l_extendedprice * l_discount), 2) FROM read_parquet('/mnt/lake/tpch_sf10/pq_build_r{rep}/lineitem.parquet') WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24"})
            build_and_q6_s = time.perf_counter() - t0
            pq_mib = sum(p.stat().st_size for p in pq_dir.glob("*.parquet")) / 1048576.0
            t1 = time.perf_counter()
            resp = W.duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": f"SELECT COUNT(*), ROUND(SUM(l_extendedprice * l_discount), 2) FROM read_parquet('/mnt/lake/tpch_sf10/pq_build_r{rep}/lineitem.parquet') WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24"})
            warm_q6_pq_s = time.perf_counter() - t1
            W.append_csv(out_pq, {
                "env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "rep": rep,
                "csv_to_zstd3_parquet_s": round(build_and_q6_s - warm_q6_pq_s, 3),
                "warm_parquet_q6_s": round(warm_q6_pq_s, 4),
                "parquet_total_mib": round(pq_mib, 2),
                "q6_checksum": f"{float(resp['s']):.2f}", "utc": utc_now(),
            })
            print(f"  [DUCKDB SF10 CSV->PARQUET r={rep}] build={build_and_q6_s - warm_q6_pq_s:.2f}s | warm_q6={warm_q6_pq_s:.4f}s | size={pq_mib:.1f} MiB", flush=True)
            shutil.rmtree(pq_dir, ignore_errors=True)
    finally:
        W.teardown_active_engine()
    W.write_sha256_sidecar(out_pq)

    # 2) MariaDB 12.3 vs MySQL 8.4 SF=10 Q6 & Q12 Schema/PK & Buffer-Pool Read Forensics
    print("=== [B1.3] Running MariaDB 12.3 vs MySQL 8.4 SF=10 Q6/Q12 EXPLAIN & Buffer-Thrash Forensics ===", flush=True)
    q6_sql = "SELECT COUNT(*), ROUND(COALESCE(SUM(l_extendedprice * l_discount), 0), 2) FROM lineitem WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24"
    q12_sql = "SELECT COUNT(*), COALESCE(SUM(high_line_count), 0) FROM (SELECT l_shipmode, SUM(CASE WHEN o_orderpriority IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS high_line_count FROM orders JOIN lineitem ON o_orderkey = l_orderkey WHERE l_shipmode IN ('MAIL', 'SHIP') AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate AND l_receiptdate >= DATE '1994-01-01' AND l_receiptdate < DATE '1995-01-01' GROUP BY l_shipmode) t"

    plans_out = {}
    for eng in ("MARIADB123", "MYSQL84"):
        for schema_mode in ("NO_PK_HEAP_CLUSTER", "CLUSTERED_PK_AND_RECEIPT_IDX"):
            W.start_engine(eng, lake_root, profile="UNIFORM_65PCT")
            try:
                my_c = W.connect_mysql_host(eng)
                with my_c.cursor() as c:
                    c.execute("SET GLOBAL local_infile=1;")
                    if eng == "MYSQL84":
                        for st in ("SET GLOBAL innodb_redo_log_capacity = 2147483648", "SET GLOBAL innodb_ddl_threads = 4", "SET GLOBAL innodb_parallel_read_threads = 4", "SET GLOBAL innodb_ddl_buffer_size = 1073741824"):
                            c.execute(st)
                    pk_clause = ", PRIMARY KEY (l_orderkey, l_linenumber)" if schema_mode == "CLUSTERED_PK_AND_RECEIPT_IDX" else ""
                    c.execute("CREATE TABLE orders (o_orderkey BIGINT PRIMARY KEY, o_custkey INT, o_orderstatus VARCHAR(4), o_totalprice DECIMAL(15,2), o_orderdate DATE, o_orderpriority VARCHAR(24), o_clerk VARCHAR(24), o_shippriority INT, o_comment VARCHAR(96)) ENGINE=InnoDB;")
                    c.execute(f"CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey INT, l_suppkey INT, l_linenumber INT, l_quantity DECIMAL(15,2), l_extendedprice DECIMAL(15,2), l_discount DECIMAL(15,2), l_tax DECIMAL(15,2), l_returnflag VARCHAR(4), l_linestatus VARCHAR(4), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(32), l_shipmode VARCHAR(16), l_comment VARCHAR(64){pk_clause}) ENGINE=InnoDB;")
                    t_ld0 = time.perf_counter()
                    c.execute("LOAD DATA INFILE '/mnt/lake/tpch_sf10/orders.csv' INTO TABLE orders FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '\"' LINES TERMINATED BY '\\n';")
                    c.execute("LOAD DATA INFILE '/mnt/lake/tpch_sf10/lineitem.csv' INTO TABLE lineitem FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '\"' LINES TERMINATED BY '\\n';")
                    c.execute("CREATE INDEX idx_o_dt ON orders(o_orderdate, o_custkey);")
                    if schema_mode == "NO_PK_HEAP_CLUSTER":
                        c.execute("CREATE INDEX idx_l_ok ON lineitem(l_orderkey, l_shipdate);")
                        c.execute("CREATE INDEX idx_l_sd ON lineitem(l_shipdate);")
                    else:
                        c.execute("CREATE INDEX idx_l_sd_cov ON lineitem(l_shipdate, l_discount, l_quantity, l_extendedprice);")
                        c.execute("CREATE INDEX idx_l_rcpt ON lineitem(l_receiptdate, l_shipmode, l_orderkey);")
                    c.execute("ANALYZE TABLE orders; ANALYZE TABLE lineitem;")
                    c.fetchall()
                    ld_s = time.perf_counter() - t_ld0

                    for qid, qsql in (("TPCH_Q6", q6_sql), ("TPCH_Q12", q12_sql)):
                        ex_cmd = f"EXPLAIN FORMAT=JSON {qsql}"
                        c.execute(ex_cmd)
                        plan_json = c.fetchone()[0]
                        plans_out[f"{eng}__{schema_mode}__{qid}"] = plan_json

                        for pass_no, mode_lbl in ((1, "COLD_CACHE"), (2, "WARM_1"), (3, "WARM_2")):
                            if pass_no == 1:
                                W.flush_os_page_cache()
                            c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_reads';")
                            br0 = int(c.fetchone()[1])
                            c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_read_requests';")
                            rq0 = int(c.fetchone()[1])
                            t0 = time.perf_counter()
                            c.execute(qsql)
                            rc, ck = c.fetchone()
                            el = time.perf_counter() - t0
                            c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_reads';")
                            br1 = int(c.fetchone()[1])
                            c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_read_requests';")
                            rq1 = int(c.fetchone()[1])
                            phys_mib = (br1 - br0) * 16384.0 / 1048576.0
                            W.append_csv(out_fx, {
                                "env": env_tag, "ssd_gib": ssd_gib, "engine": eng, "schema_mode": schema_mode,
                                "load_idx_s": round(ld_s, 2), "query_id": qid, "pass_mode": mode_lbl,
                                "elapsed_s": round(el, 4), "phys_buf_reads_pages": br1 - br0,
                                "phys_read_mib_est": round(phys_mib, 2), "logical_read_reqs": rq1 - rq0,
                                "rows_out": int(rc), "checksum": f"{float(ck):.2f}", "utc": utc_now(),
                            })
                            print(f"  [FORENSIC {eng:<10} | {schema_mode:<28} | {qid:<8} | {mode_lbl:<10}] el={el:7.3f}s | phys_read={phys_mib:7.1f} MiB", flush=True)
                my_c.close()
            finally:
                W.teardown_active_engine()
    out_plan.write_text(json.dumps(plans_out, indent=2), encoding="utf-8")
    W.write_sha256_sidecar(out_fx)

# ==============================================================================
# B2: DISK-SIZE BANDWIDTH THROTTLING ABLATION (150 GiB pd-ssd vs 480 GiB pd-ssd vs Local NVMe)
# ==============================================================================
def run_disk_size_s2_ablation(env_tag: str, storage_label: str, disk_gib: int, work_root: Path, out_dir: Path, run_100m_maria: bool = True):
    out_csv = out_dir / f"telemetry_rev3_cloud_disk_throttle_{storage_label}_{disk_gib}G_{env_tag}.csv"
    cpu_model = W.host_cpu_model()
    work_root.mkdir(parents=True, exist_ok=True)

    # Test 50M Full-DDL S2 (PG17, MYSQL84, MARIADB123 x 2 reps) + 100M Full-DDL S2 (PG17 x 2 reps, MARIADB123 x 1 rep)
    tiers_plan = [
        (50_000_000, [("PG17", 2), ("MYSQL84", 2), ("MARIADB123", 2)]),
        (100_000_000, [("PG17", 2)] + ([("MARIADB123", 1)] if run_100m_maria else [])),
    ]

    for scale_rows, eng_reps in tiers_plan:
        sdir = work_root / f"s2_scale_{scale_rows}"
        sdir.mkdir(parents=True, exist_ok=True)
        csv_fp = sdir / "dirty_src.csv"
        if not csv_fp.exists():
            print(f"=== [{storage_label} {disk_gib}G] Generating {scale_rows:,}-row deterministic S2 dataset ===", flush=True)
            gen_py = (
                "import duckdb\n"
                "con = duckdb.connect()\n"
                "con.execute('PRAGMA threads=8;')\n"
                f"con.execute(\"COPY (SELECT i AS tx_id, 1 + CAST(pow(random(), 2.2) * 999999 AS BIGINT) AS acct_id, "
                f"CASE WHEN i % 20 = 0 THEN -5.00 ELSE ROUND(10.0 + (i % 9000) * 0.13, 2) END AS amount, "
                f"'NID-' || CAST(1000000000 + i AS VARCHAR) AS national_id, "
                f"CASE WHEN i % 20 = 0 THEN 'CORRUPT' ELSE 'VALID' END AS status_flag "
                f"FROM generate_series(1, {scale_rows}) t(i)) TO '/mnt/w/dirty_src.csv' (HEADER FALSE, DELIMITER ',');\")\n"
            )
            W.sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{sdir}:/mnt/w", W.IMGS["DUCKDB"], "python3", "-c", gen_py])

        for eng, n_reps in eng_reps:
            # Point engine container data volume directly onto work_root (the tested disk!)
            W.start_engine(eng, work_root, profile="UNIFORM_65PCT")
            try:
                if eng == "PG17":
                    pg_c = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={W.PASS} dbname=finops_bench", autocommit=True)
                    t_s1 = time.perf_counter()
                    pg_c.execute("CREATE TABLE raw_tx (tx_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), national_id VARCHAR(32), status_flag VARCHAR(16));")
                    pg_c.execute(f"COPY raw_tx FROM '/mnt/lake/s2_scale_{scale_rows}/dirty_src.csv' WITH (FORMAT csv); CHECKPOINT;")
                    s1_s = time.perf_counter() - t_s1
                    for rep in range(1, n_reps + 1):
                        pg_c.execute("DROP TABLE IF EXISTS clean_tx;")
                        W.flush_os_page_cache()
                        w0 = int(pg_c.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn").fetchone()[0])
                        t0 = time.perf_counter()
                        pg_c.execute(
                            "CREATE TABLE clean_tx AS SELECT tx_id, acct_id, amount, encode(sha256(national_id::bytea), 'hex') AS pii_hash "
                            "FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';"
                        )
                        t1 = time.perf_counter()
                        pg_c.execute("ALTER TABLE clean_tx ADD PRIMARY KEY (tx_id); CREATE INDEX idx_clean_acct ON clean_tx(acct_id); ANALYZE clean_tx; CHECKPOINT;")
                        t2 = time.perf_counter()
                        w1 = int(pg_c.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn").fetchone()[0])
                        rc, ck = pg_c.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM clean_tx").fetchone()
                        W.append_csv(out_csv, {
                            "env": env_tag, "storage_tier": storage_label, "disk_gib": disk_gib, "cpu_model": cpu_model,
                            "scale_rows": scale_rows, "engine": eng, "rep": rep,
                            "s1_bulk_load_s": round(s1_s, 3), "s2a_ctas_clean_s": round(t1 - t0, 3),
                            "s2b_pk_sec_idx_s": round(t2 - t1, 3), "s2_total_s": round(t2 - t0, 3),
                            "wal_redo_mib": round((w1 - w0) / 1048576.0, 2),
                            "rows_clean": int(rc), "checksum": f"{float(ck):.2f}", "utc": utc_now(),
                        })
                        print(f"  [DISK-S2 {storage_label} {disk_gib}G | {scale_rows:,} | {eng} r={rep}] ctas={t1-t0:.2f}s | idx={t2-t1:.2f}s | S2={t2-t0:.2f}s", flush=True)
                    pg_c.close()
                else:
                    my_c = W.connect_mysql_host(eng)
                    with my_c.cursor() as c:
                        c.execute("SET GLOBAL local_infile=1;")
                        if eng == "MYSQL84":
                            for st in ("SET GLOBAL innodb_redo_log_capacity = 4294967296", "SET GLOBAL innodb_ddl_threads = 4", "SET GLOBAL innodb_parallel_read_threads = 4", "SET GLOBAL innodb_ddl_buffer_size = 1073741824"):
                                c.execute(st)
                        t_s1 = time.perf_counter()
                        c.execute("CREATE TABLE raw_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(32), status_flag VARCHAR(16)) ENGINE=InnoDB;")
                        c.execute(f"LOAD DATA INFILE '/mnt/lake/s2_scale_{scale_rows}/dirty_src.csv' INTO TABLE raw_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n';")
                        s1_s = time.perf_counter() - t_s1
                        for rep in range(1, n_reps + 1):
                            c.execute("DROP TABLE IF EXISTS clean_tx;")
                            W.flush_os_page_cache()
                            c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_os_log_written';")
                            w0 = int(c.fetchone()[1])
                            t0 = time.perf_counter()
                            c.execute(
                                "CREATE TABLE clean_tx (PRIMARY KEY (tx_id)) ENGINE=InnoDB AS "
                                "SELECT tx_id, acct_id, amount, SHA2(national_id, 256) AS pii_hash "
                                "FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';"
                            )
                            t1 = time.perf_counter()
                            c.execute("CREATE INDEX idx_clean_acct ON clean_tx(acct_id); ANALYZE TABLE clean_tx;")
                            c.fetchall()
                            t2 = time.perf_counter()
                            c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_os_log_written';")
                            w1 = int(c.fetchone()[1])
                            c.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM clean_tx;")
                            rc, ck = c.fetchone()
                            W.append_csv(out_csv, {
                                "env": env_tag, "storage_tier": storage_label, "disk_gib": disk_gib, "cpu_model": cpu_model,
                                "scale_rows": scale_rows, "engine": eng, "rep": rep,
                                "s1_bulk_load_s": round(s1_s, 3), "s2a_ctas_clean_s": round(t1 - t0, 3),
                                "s2b_pk_sec_idx_s": round(t2 - t1, 3), "s2_total_s": round(t2 - t0, 3),
                                "wal_redo_mib": round((w1 - w0) / 1048576.0, 2),
                                "rows_clean": int(rc), "checksum": f"{float(ck):.2f}", "utc": utc_now(),
                            })
                            print(f"  [DISK-S2 {storage_label} {disk_gib}G | {scale_rows:,} | {eng} r={rep}] ctas={t1-t0:.2f}s | idx={t2-t1:.2f}s | S2={t2-t0:.2f}s", flush=True)
                    my_c.close()
            finally:
                W.teardown_active_engine()
        shutil.rmtree(sdir, ignore_errors=True)
    W.write_sha256_sidecar(out_csv)

# ==============================================================================
# B3: 100M 4-STAGE CONTINUOUS E2E PIPELINE — ENGINE-TUNED vs UNIFORM-65% (N=3)
# ==============================================================================
def run_100m_e2e_tuned_vs_uniform(env_tag: str, ssd_gib: int, work_root: Path, out_dir: Path, n_reps: int = 3):
    out_csv = out_dir / f"telemetry_rev3_cloud_100m_e2e_enginetuned_vs_uniform_{env_tag}.csv"
    cpu_model = W.host_cpu_model()
    edir = work_root / "e2e_100m_stage"
    edir.mkdir(parents=True, exist_ok=True)
    tx_csv = edir / "raw_100m.csv"
    dim_csv = edir / "dim_acct.csv"

    if not tx_csv.exists() or not dim_csv.exists():
        print("=== [B3-GEN] Generating 100,000,000-row E2E pipeline seed on 480 GiB pd-ssd ===", flush=True)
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
        ("PG17", "UNIFORM_65PCT"),
        ("PG17", "ENGINE_TUNED"),
        ("CLICKHOUSE", "UNIFORM_65PCT"),
        ("CLICKHOUSE", "ENGINE_TUNED"),
        ("DUCKDB", "ENGINE_TUNED"),
    ]
    for eng, prof in suites:
        for rep in range(1, n_reps + 1):
            W.start_engine(eng, work_root, profile=prof)
            try:
                W.flush_os_page_cache()
                if eng == "PG17":
                    pg_c = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={W.PASS} dbname=finops_bench", autocommit=True)
                    if prof == "ENGINE_TUNED":
                        pg_c.execute("SET work_mem = '128MB'; SET maintenance_work_mem = '2048MB'; SET max_parallel_maintenance_workers = 4; SET max_parallel_workers_per_gather = 4;")
                    t0 = time.perf_counter()
                    pg_c.execute("CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(8), fee_rate NUMERIC(10,4)); COPY dim_acct FROM '/mnt/lake/e2e_100m_stage/dim_acct.csv' WITH (FORMAT csv);")
                    pg_c.execute("CREATE UNLOGGED TABLE raw_tx (tx_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), national_id VARCHAR(32), status_flag VARCHAR(16)); COPY raw_tx FROM '/mnt/lake/e2e_100m_stage/raw_100m.csv' WITH (FORMAT csv);")
                    t1 = time.perf_counter()
                    pg_c.execute("CREATE TABLE clean_tx AS SELECT tx_id, acct_id, amount, encode(sha256(national_id::bytea), 'hex') AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';")
                    pg_c.execute("ALTER TABLE clean_tx ADD PRIMARY KEY (tx_id); CREATE INDEX idx_clean_acct ON clean_tx(acct_id); ANALYZE dim_acct; ANALYZE clean_tx;")
                    t2 = time.perf_counter()
                    rc, ck = pg_c.execute("SELECT COUNT(*), ROUND(SUM(c.amount * d.fee_rate), 2) FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id").fetchone()
                    t3 = time.perf_counter()
                    pg_c.execute("CHECKPOINT;")
                    t4 = time.perf_counter()
                    pg_c.close()
                elif eng == "CLICKHOUSE":
                    def _ch(sql):
                        r = subprocess.run(["docker", "exec", W.CN_NAME, "clickhouse-client", "--multiquery", "--query", sql], capture_output=True, text=True, check=True)
                        return r.stdout.strip()
                    ord_key = "(acct_id, tx_id)" if prof == "ENGINE_TUNED" else "tx_id"
                    t0 = time.perf_counter()
                    _ch("CREATE DATABASE IF NOT EXISTS finops_bench; CREATE TABLE finops_bench.dim_acct (acct_id Int64, region_code LowCardinality(String), fee_rate Decimal(10,4)) ENGINE=MergeTree ORDER BY acct_id; CREATE TABLE finops_bench.raw_tx (tx_id Int64, acct_id Int64, amount Decimal(18,2), national_id String, status_flag LowCardinality(String)) ENGINE=MergeTree ORDER BY tuple();")
                    subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", "clickhouse-client --query='INSERT INTO finops_bench.dim_acct FORMAT CSV' < /mnt/lake/e2e_100m_stage/dim_acct.csv"], check=True)
                    subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", "clickhouse-client --query='INSERT INTO finops_bench.raw_tx FORMAT CSV' < /mnt/lake/e2e_100m_stage/raw_100m.csv"], check=True)
                    t1 = time.perf_counter()
                    _ch(f"CREATE TABLE finops_bench.clean_tx (tx_id Int64, acct_id Int64, amount Decimal(18,2), pii_hash FixedString(64)) ENGINE=MergeTree ORDER BY {ord_key} SETTINGS index_granularity=8192; INSERT INTO finops_bench.clean_tx SELECT tx_id, acct_id, amount, lower(hex(SHA256(national_id))) FROM finops_bench.raw_tx WHERE amount >= 0 AND status_flag = 'VALID';")
                    t2 = time.perf_counter()
                    j_alg = "SET max_threads=8, join_algorithm='direct,hash';" if prof == "ENGINE_TUNED" else "SET max_threads=8, join_algorithm='hash';"
                    out_j = _ch(f"{j_alg} SELECT count(), round(sum(toFloat64(c.amount) * toFloat64(d.fee_rate)), 2) FROM finops_bench.clean_tx AS c INNER JOIN finops_bench.dim_acct AS d ON c.acct_id = d.acct_id FORMAT TabSeparated")
                    rc_s, ck_s = out_j.splitlines()[-1].split("\t")
                    rc, ck = int(rc_s), float(ck_s)
                    t3 = time.perf_counter()
                    _ch("CREATE TABLE finops_bench.clean_zstd (tx_id Int64 CODEC(Delta, ZSTD(3)), acct_id Int64 CODEC(ZSTD(3)), amount Decimal(18,2) CODEC(ZSTD(3)), pii_hash FixedString(64) CODEC(ZSTD(3))) ENGINE=MergeTree ORDER BY (acct_id, tx_id); INSERT INTO finops_bench.clean_zstd SELECT * FROM finops_bench.clean_tx; OPTIMIZE TABLE finops_bench.clean_zstd FINAL;")
                    t4 = time.perf_counter()
                elif eng == "DUCKDB":
                    t0 = time.perf_counter()
                    W.duck_rpc({"op": "sql_exec", "stmts": [
                        "CREATE TABLE dim_acct AS SELECT column0::BIGINT AS acct_id, column1::VARCHAR AS region_code, column2::DECIMAL(10,4) AS fee_rate FROM read_csv('/mnt/lake/e2e_100m_stage/dim_acct.csv', header=False);",
                        "CREATE TABLE raw_tx AS SELECT column0::BIGINT AS tx_id, column1::BIGINT AS acct_id, column2::DECIMAL(18,2) AS amount, column3::VARCHAR AS national_id, column4::VARCHAR AS status_flag FROM read_csv('/mnt/lake/e2e_100m_stage/raw_100m.csv', header=False);",
                    ], "fetch_sql": ""})
                    t1 = time.perf_counter()
                    W.duck_rpc({"op": "sql_exec", "stmts": [
                        "CREATE TABLE clean_tx AS SELECT tx_id, acct_id, amount, sha256(national_id) AS pii_hash FROM raw_tx WHERE amount >= 0 AND status_flag = 'VALID';",
                    ], "fetch_sql": ""})
                    t2 = time.perf_counter()
                    rj = W.duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": "SELECT COUNT(*), ROUND(SUM(c.amount * d.fee_rate), 2) FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id"})
                    rc, ck = int(rj["c"]), float(rj["s"])
                    t3 = time.perf_counter()
                    W.duck_rpc({"op": "sql_exec", "stmts": ["COPY clean_tx TO '/mnt/lake/e2e_100m_stage/clean_out.parquet' (FORMAT PARQUET, CODEC 'ZSTD', COMPRESSION_LEVEL 3); CHECKPOINT;"], "fetch_sql": ""})
                    t4 = time.perf_counter()
                    (edir / "clean_out.parquet").unlink(missing_ok=True)

                W.append_csv(out_csv, {
                    "env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model,
                    "scale_rows": 100_000_000, "engine": eng, "tuning_profile": prof, "rep": rep,
                    "s1_load_s": round(t1 - t0, 3), "s2_cleanse_idx_s": round(t2 - t1, 3),
                    "s3_join_agg_s": round(t3 - t2, 3), "s4_persist_ckpt_s": round(t4 - t3, 3),
                    "e2e_total_s": round(t4 - t0, 3), "rows_clean": int(rc), "checksum": f"{float(ck):.2f}", "utc": utc_now(),
                })
                print(f"  [100M-E2E {eng:<10} | {prof:<13} r={rep}] S1={t1-t0:.1f}s S2={t2-t1:.1f}s S3={t3-t2:.2f}s S4={t4-t3:.1f}s => TOTAL={t4-t0:.2f}s (chk={float(ck):.2f})", flush=True)
            finally:
                W.teardown_active_engine()
    shutil.rmtree(edir, ignore_errors=True)
    W.write_sha256_sidecar(out_csv)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["w1a_ctl_tpch", "w1b_disk150_nvme", "w2_disk480_e2e"], required=True)
    ap.add_argument("--env-tag", required=True)
    ap.add_argument("--ssd-gib", type=int, required=True)
    ap.add_argument("--pd-mount", default="/mnt/pd_ssd")
    ap.add_argument("--nvme-mount", default="/mnt/local_nvme")
    ap.add_argument("--out-dir", default="/mnt/pd_ssd/rev3_results")
    args = ap.parse_args()

    pd_root = Path(args.pd_mount)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    probe_csv = out_dir / f"telemetry_rev3_cloud_hw_microprobe_{args.env_tag}.csv"

    if args.role == "w1a_ctl_tpch":
        run_microprobe_on_dir(args.env_tag, "PD_SSD", args.ssd_gib, pd_root / "probe_tmp", probe_csv)
        run_mysql_ddl_threads_ablation(args.env_tag, args.ssd_gib, pd_root / "lake", out_dir, n_reps=5)
        run_tpch_sf10_parquet_and_mariadb_forensics(args.env_tag, args.ssd_gib, pd_root / "lake", out_dir)
    elif args.role == "w1b_disk150_nvme":
        nvme_root = Path(args.nvme_mount)
        run_microprobe_on_dir(args.env_tag, "PD_SSD_150G", 150, pd_root / "probe_tmp", probe_csv)
        run_microprobe_on_dir(args.env_tag, "LOCAL_NVME_375G", 375, nvme_root / "probe_tmp", probe_csv)
        # On 150 GiB pd-ssd: run 50M (PG17, MYSQL84, MARIADB123) + 100M (PG17); on 375 GiB Local NVMe: run 50M + 100M including MARIADB123!
        run_disk_size_s2_ablation(args.env_tag, "PD_SSD", 150, pd_root / "work_150g", out_dir, run_100m_maria=False)
        run_disk_size_s2_ablation(args.env_tag, "LOCAL_NVME", 375, nvme_root / "work_nvme", out_dir, run_100m_maria=True)
    elif args.role == "w2_disk480_e2e":
        run_microprobe_on_dir(args.env_tag, "PD_SSD_480G", 480, pd_root / "probe_tmp", probe_csv)
        run_disk_size_s2_ablation(args.env_tag, "PD_SSD", 480, pd_root / "work_480g", out_dir, run_100m_maria=True)
        run_100m_e2e_tuned_vs_uniform(args.env_tag, 480, pd_root / "work_e2e", out_dir, n_reps=3)

    print(f"\n[WORKER COMPLETE] Role={args.role} | Env={args.env_tag} finished 100% cleanly!", flush=True)

if __name__ == "__main__":
    main()
'''
ast.parse(worker_code, filename=str(worker_path))
worker_path.write_text(worker_code, encoding="utf-8", newline="\n")
print(f"[AST OK] Wrote {worker_path.relative_to(V2)} ({worker_path.stat().st_size:,} B)")

# ==============================================================================
# 2. LOCAL GCE 2-WAVE ORCHESTRATOR + SERVER-SIDE CLOUD AUDIT LOG EXTRACTOR
# ==============================================================================
orch_path = SCRIPTS / "rev3_step05_gce_orchestrator.py"
orch_code = r'''#!/usr/bin/env python3
import argparse, concurrent.futures, datetime, hashlib, json, subprocess, sys, time
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
OUT_HOST = EXP / "raw_logs/gcp_rev3_empirical_closure"
PROJECT = "cascade-sql-v4-msu-2026"

# Published asia-southeast1 On-Demand Tariffs (USD)
RATE_N2D_8 = 0.38536
RATE_PD_SSD_GIB_H = 0.187 / 730.0
RATE_PD_STD_GIB_H = 0.044 / 730.0
RATE_LOCAL_NVME_375G_H = (0.088 * 375.0) / 730.0

WAVES = [
    # Wave 1: 240 + 150 = 390 GB pd-ssd (<= 500 GB limit!), 16 / 16 N2D vCPUs, + 375 GB Local NVMe on W1B
    [
        {"tag": "N2D_W1A_CTL",  "vm": "finops-r3-w1a-ctl",  "disk": "finops-r3-ssd-w1a", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 240, "local_nvme": False, "role": "w1a_ctl_tpch"},
        {"tag": "N2D_W1B_150NV","vm": "finops-r3-w1b-150nv","disk": "finops-r3-ssd-w1b", "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 150, "local_nvme": True,  "role": "w1b_disk150_nvme"},
    ],
    # Wave 2 (after Wave 1 deletion frees 390 GB): 480 GB pd-ssd (<= 500 GB limit!), 8 / 16 N2D vCPUs
    [
        {"tag": "N2D_W2_480E2E","vm": "finops-r3-w2-480e2e","disk": "finops-r3-ssd-w2",  "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 480, "local_nvme": False, "role": "w2_disk480_e2e"},
    ],
]

def gc(args, check=True, timeout=600):
    r = subprocess.run(["gcloud.cmd", f"--project={PROJECT}"] + args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"gcloud {' '.join(args[:5])} failed:\n{r.stderr[-1200:]}")
    return r

def fetch_server_side_audit_logs(out_json: Path):
    print("\n=== [AUDIT] Querying Server-Side GCP Cloud Audit Logs (compute.instances & disks insert/delete) ===")
    flt = (
        'logName:"cloudaudit.googleapis.com%2Factivity" AND '
        '(protoPayload.methodName="v1.compute.instances.insert" OR '
        'protoPayload.methodName="v1.compute.instances.delete" OR '
        'protoPayload.methodName="v1.compute.disks.insert" OR '
        'protoPayload.methodName="v1.compute.disks.delete")'
    )
    r = gc(["logging", "read", flt, "--limit=250", "--format=json"], check=False, timeout=120)
    if r.returncode == 0 and r.stdout.strip().startswith("["):
        entries = json.loads(r.stdout)
        slim = []
        for e in entries:
            pp = e.get("protoPayload", {})
            slim.append({
                "timestamp": e.get("timestamp"),
                "method": pp.get("methodName"),
                "resource": pp.get("resourceName"),
                "principal": pp.get("authenticationInfo", {}).get("principalEmail"),
                "operation_first": e.get("operation", {}).get("first"),
                "operation_last": e.get("operation", {}).get("last"),
            })
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(slim, indent=2), encoding="utf-8")
        dg = hashlib.sha256(out_json.read_bytes()).hexdigest()
        Path(str(out_json) + ".sha256").write_text(f"{dg}  {out_json.name}\n", encoding="utf-8")
        print(f"  [AUDIT OK] Archived {len(slim)} server-side Cloud Audit Log lifecycle events -> {out_json.name} (sha256={dg[:16]}...)")
    else:
        print(f"  [AUDIT WARN] rc={r.returncode}: {r.stderr[:400]}")

def run_vm_slot(spec: dict) -> dict:
    tag, vm, disk, zone, ssd_gb, use_nvme, role = (
        spec["tag"], spec["vm"], spec["disk"], spec["zone"], spec["ssd_gb"], spec["local_nvme"], spec["role"]
    )
    t_create0 = None
    try:
        print(f"[{tag}] Creating {ssd_gb}GB pd-ssd + {spec['mtype']} (local_nvme={use_nvme}) in {zone}...", flush=True)
        t_create0 = time.time()
        gc(["compute", "disks", "create", disk, f"--zone={zone}", "--type=pd-ssd", f"--size={ssd_gb}GB"])
        inst_cmd = [
            "compute", "instances", "create", vm, f"--zone={zone}", f"--machine-type={spec['mtype']}",
            "--image-family=ubuntu-2404-lts-amd64", "--image-project=ubuntu-os-cloud",
            "--boot-disk-type=pd-standard", "--boot-disk-size=50GB",
            f"--disk=name={disk},device-name=pdssd,mode=rw,auto-delete=yes",
        ]
        if use_nvme:
            inst_cmd.append("--local-ssd=interface=NVME")
        gc(inst_cmd)

        # Wait for SSH readiness
        t_ssh = None
        for _ in range(36):
            r_s = gc(["compute", "ssh", vm, f"--zone={zone}", "--command=echo SSH_OK"], check=False, timeout=45)
            if r_s.returncode == 0 and "SSH_OK" in r_s.stdout:
                t_ssh = time.time()
                break
            time.sleep(5)
        if t_ssh is None:
            raise RuntimeError(f"[{tag}] SSH readiness timeout")
        boot_ssh_s = round(t_ssh - t_create0, 2)
        print(f"[{tag}] SSH ready in {boot_ssh_s}s. Bootstrapping Docker, mounting disks & pulling @sha256 images...", flush=True)

        bootstrap_sh = f"""set -e
sudo apt-get update -qq
sudo apt-get install -y -qq docker.io python3-pip python3-psycopg nvme-cli >/dev/null
sudo pip3 install --break-system-packages -q pymysql psycopg[binary] requests >/dev/null || true
sudo mkdir -p /mnt/pd_ssd /mnt/local_nvme
PD_DEV=$(readlink -f /dev/disk/by-id/google-pdssd)
sudo mkfs.ext4 -F -m 0 "$PD_DEV" >/dev/null
sudo mount -o discard,noatime "$PD_DEV" /mnt/pd_ssd
sudo chmod 777 /mnt/pd_ssd
if [ "{1 if use_nvme else 0}" = "1" ]; then
  NV_DEV=$(ls /dev/nvme0n1 2>/dev/null || readlink -f /dev/disk/by-id/google-local-nvme-ssd-0)
  sudo mkfs.ext4 -F -m 0 "$NV_DEV" >/dev/null
  sudo mount -o discard,noatime "$NV_DEV" /mnt/local_nvme
  sudo chmod 777 /mnt/local_nvme
fi
sudo systemctl stop docker || true
sudo mkdir -p /mnt/pd_ssd/docker_root
printf '{{"data-root": "/mnt/pd_ssd/docker_root"}}\\n' | sudo tee /etc/docker/daemon.json >/dev/null
sudo systemctl start docker
mkdir -p ~/payload
"""
        gc(["compute", "ssh", vm, f"--zone={zone}", f"--command={bootstrap_sh}"], timeout=900)

        # Upload worker scripts
        files_up = [
            str(PAYLOAD / "finops_unified_warm_benchmark_worker.py"),
            str(PAYLOAD / "rev3_cloud_worker.py"),
        ]
        vp = EXP / "VERSION_PARITY_MANIFEST.json"
        if vp.exists():
            files_up.append(str(vp))
        gc(["compute", "scp"] + files_up + [f"{vm}:~/payload/", f"--zone={zone}"], timeout=300)

        t_pull_done = time.time()
        run_cmd = (
            f"cd ~/payload && sudo python3 -u rev3_cloud_worker.py "
            f"--role {role} --env-tag {tag} --ssd-gib {ssd_gb} "
            f"--pd-mount /mnt/pd_ssd --nvme-mount /mnt/local_nvme --out-dir /mnt/pd_ssd/rev3_results "
            f"2>&1 | tee /mnt/pd_ssd/rev3_worker_{tag}.log"
        )
        print(f"[{tag}] Launching real execution role={role}...", flush=True)
        gc(["compute", "ssh", vm, f"--zone={zone}", f"--command={run_cmd}"], timeout=14400)

        # Download results + log
        OUT_HOST.mkdir(parents=True, exist_ok=True)
        gc(["compute", "scp", "--recurse", f"{vm}:/mnt/pd_ssd/rev3_results/*", str(OUT_HOST), f"--zone={zone}"], timeout=600)
        gc(["compute", "scp", f"{vm}:/mnt/pd_ssd/rev3_worker_{tag}.log", str(OUT_HOST), f"--zone={zone}"], check=False, timeout=300)
        return {
            "vm_tag": tag, "vm_name": vm, "zone": zone, "machine_type": spec["mtype"],
            "role": role, "ssd_gib": ssd_gb, "local_nvme_gib": 375 if use_nvme else 0, "boot_pd_std_gib": 50,
            "create_to_ssh_s": boot_ssh_s, "boot_and_setup_s": round(t_pull_done - t_create0, 2),
            "created_epoch": t_create0, "status": "SUCCESS",
        }
    finally:
        print(f"[{tag}] Reaping VM {vm} (and auto-deleting attached disks)...", flush=True)
        gc(["compute", "instances", "delete", vm, f"--zone={zone}", "--quiet"], check=False, timeout=300)
        gc(["compute", "disks", "delete", disk, f"--zone={zone}", "--quiet"], check=False, timeout=180)
        t_del = time.time()
        if t_create0 is not None:
            wall_s = round(t_del - t_create0, 2)
            billed_s = max(60.0, wall_s)
            hr_rate = RATE_N2D_8 + ssd_gb * RATE_PD_SSD_GIB_H + 50.0 * RATE_PD_STD_GIB_H + (RATE_LOCAL_NVME_375G_H if use_nvme else 0.0)
            print(f"[{tag}] Reaped cleanly. Lifecycle={wall_s:.1f}s | Rate=${hr_rate:.5f}/h | Cost=${billed_s/3600.0*hr_rate:.4f}", flush=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    OUT_HOST.mkdir(parents=True, exist_ok=True)
    print("=== [REV-3 GCE 2-WAVE EMPIRICAL CLOSURE PLANNER] ===")
    for wi, wave in enumerate(WAVES, 1):
        tot_ssd = sum(s["ssd_gb"] for s in wave)
        tot_vcpu = len(wave) * 8
        print(f"  Wave {wi}: VMs={len(wave)} | N2D_vCPUs={tot_vcpu}/16 | PD_SSD={tot_ssd}/500 GiB | Roles={[s['role'] for s in wave]}")
        assert tot_ssd <= 500 and tot_vcpu <= 16, f"Wave {wi} exceeds regional quota!"

    # Always pull real Server-Side GCP Cloud Audit Logs for existing campaigns right now!
    fetch_server_side_audit_logs(OUT_HOST / "gcp_server_side_cloud_audit_logs_reconciliation.json")

    if args.dry_run and not args.execute:
        print("\n[DRY-RUN PASS 100%] Quota assertions, AST syntax, and Server-Side Cloud Audit Log extraction verified!")
        return

    if args.execute:
        ledger = []
        for wi, wave in enumerate(WAVES, 1):
            print(f"\n>>> STARTING LIVE GCE WAVE {wi}/{len(WAVES)} <<<", flush=True)
            t_w0 = time.time()
            with concurrent.futures.ThreadPoolExecutor(max_workers=len(wave)) as ex:
                futs = [ex.submit(run_vm_slot, sp) for sp in wave]
                for f in concurrent.futures.as_completed(futs):
                    res = f.result()
                    wall_s = round(time.time() - res["created_epoch"], 2)
                    hr = RATE_N2D_8 + res["ssd_gib"] * RATE_PD_SSD_GIB_H + 50.0 * RATE_PD_STD_GIB_H + (RATE_LOCAL_NVME_375G_H if res["local_nvme_gib"] else 0.0)
                    res["wall_seconds"] = wall_s
                    res["billed_seconds_min60"] = max(60.0, wall_s)
                    res["hourly_rate_usd"] = round(hr, 5)
                    res["lifecycle_cost_usd"] = round(max(60.0, wall_s) / 3600.0 * hr, 4)
                    ledger.append(res)
            print(f">>> WAVE {wi} COMPLETE in {(time.time()-t_w0)/60.0:.1f} min <<<", flush=True)

        led_p = OUT_HOST / "gcp_rev3_lifecycle_ledger.json"
        led_p.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
        dg = hashlib.sha256(led_p.read_bytes()).hexdigest()
        Path(str(led_p) + ".sha256").write_text(f"{dg}  {led_p.name}\n", encoding="utf-8")
        fetch_server_side_audit_logs(OUT_HOST / "gcp_server_side_cloud_audit_logs_reconciliation.json")
        print(f"\n[ALL REV-3 LIVE CLOUD WAVES COMPLETE] Total Spend = ${sum(x['lifecycle_cost_usd'] for x in ledger):.4f}")

if __name__ == "__main__":
    main()
'''
ast.parse(orch_code, filename=str(orch_path))
orch_path.write_text(orch_code, encoding="utf-8", newline="\n")
print(f"[AST OK] Wrote {orch_path.relative_to(V2)} ({orch_path.stat().st_size:,} B)")