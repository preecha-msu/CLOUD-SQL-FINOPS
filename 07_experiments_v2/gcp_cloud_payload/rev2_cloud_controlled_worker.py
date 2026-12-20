#!/usr/bin/env python3
import argparse, csv, datetime, hashlib, json, os, shutil, statistics, subprocess, sys, threading, time
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, "/tmp")
import psycopg
import pymysql
import finops_worker as W

def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def run_cloud_hw_microprobe(env_tag: str, machine_type: str, zone: str, ssd_gb: int, cpu_model: str, out_dir: Path, n_reps: int = 5):
    out_csv = out_dir / f"telemetry_rev2_cloud_hw_microprobe_{env_tag}.csv"
    if out_csv.exists() and sum(1 for _ in out_csv.open("r", encoding="utf-8")) > n_reps:
        print(f"  [RESUME SKIP] Micro-probe already complete on {env_tag}", flush=True)
        return
    print(f"\n=== [{env_tag}] CLOUD HARDWARE & DISK MICRO-PROBE ({ssd_gb} GiB pd-ssd, N={n_reps}) ===", flush=True)
    probe_dir = Path("/mnt/pdssd/lake/_probe")
    probe_dir.mkdir(parents=True, exist_ok=True)
    p = probe_dir / "probe.bin"
    buf = os.urandom(1024 * 1024)
    blk16 = buf[:16384]
    for rep in range(1, n_reps + 1):
        W.flush_os_page_cache()
        t0 = time.perf_counter()
        with open(p, "wb", buffering=0) as f:
            for _ in range(256):
                f.write(buf)
            os.fsync(f.fileno())
        t_sw = time.perf_counter() - t0
        W.flush_os_page_cache()
        t0 = time.perf_counter()
        with open(p, "rb", buffering=0) as f:
            while f.read(1024 * 1024):
                pass
        t_sr = time.perf_counter() - t0
        t0 = time.perf_counter()
        with open(p, "r+b", buffering=0) as f:
            for i in range(500):
                f.seek((i * 16384) % (64 * 1048576))
                f.write(blk16)
                os.fdatasync(f.fileno())
        t_sy = time.perf_counter() - t0
        t0 = time.perf_counter()
        h = b"finops-calib-seed"
        for i in range(200000):
            h = hashlib.sha256(h + i.to_bytes(4, "little")).digest()
        t_cpu = time.perf_counter() - t0
        p.unlink(missing_ok=True)
        row = {
            "env": env_tag, "machine_type": machine_type, "zone": zone, "ssd_gb": ssd_gb,
            "cpu_model": cpu_model, "rep": rep,
            "seq_write_mib_s": round(256.0 / max(t_sw, 1e-6), 2),
            "seq_read_mib_s": round(256.0 / max(t_sr, 1e-6), 2),
            "sync_16k_iops": round(500.0 / max(t_sy, 1e-6), 2),
            "sync_16k_lat_ms": round((t_sy / 500.0) * 1000.0, 4),
            "cpu1_sha256_kops_s": round(200.0 / max(t_cpu, 1e-6), 2),
            "utc": utc_now(),
        }
        W.append_csv(out_csv, row)
        print(f"  [{env_tag} PROBE r={rep}] SeqW={row['seq_write_mib_s']} MiB/s | SeqR={row['seq_read_mib_s']} MiB/s | Sync16K={row['sync_16k_iops']} IOPS | CPU1={row['cpu1_sha256_kops_s']} kops/s", flush=True)
    W.write_sha256_sidecar(out_csv)

# ==============================================================================
# B2 & B3: 3-RDBMS FIXED-CHUNK FULL-DDL M4 (N=5) + CONTROLLED MARIADB/MYSQL DDL THREADS
# ==============================================================================
def ensure_m4_seed_csv(lake_root: Path, nrows: int) -> Path:
    sdir = lake_root / f"m4_seed_{nrows}"
    sdir.mkdir(parents=True, exist_ok=True)
    fp = sdir / "m4_base.csv"
    if fp.exists() and fp.stat().st_size > nrows * 25:
        return fp
    print(f"  [M4 SEED GEN] Generating deterministic {nrows:,}-row CSV via DuckDB in-container...", flush=True)
    gen_py = f"""
import duckdb
con = duckdb.connect()
con.execute("PRAGMA threads=8; PRAGMA memory_limit='12GB';")
con.execute('''
COPY (
    SELECT i AS rec_id,
           1 + (abs(hash(i)) % 100000) AS acct_id,
           ROUND((1000 + (abs(hash(i * 13)) % 500000)) / 100.0, 2) AS amount,
           CAST(abs(hash(i * 31)) % 100 AS INTEGER) AS dirty_bucket,
           'ID-' || CAST(1000000000 + (abs(hash(i * 17)) % 899999999) AS VARCHAR) AS national_id
    FROM range(1, {nrows + 1}) t(i)
) TO '/lake/m4_seed_{nrows}/m4_base.csv' (FORMAT CSV, HEADER FALSE, DELIMITER ',');
''')
"""
    W.sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{lake_root}:/lake", W.IMGS["DUCKDB"], "python3", "-c", gen_py])
    return fp

def read_mysql_redo_bytes(con) -> int:
    with con.cursor() as c:
        c.execute("SHOW GLOBAL STATUS LIKE 'Innodb_os_log_written'")
        r = c.fetchone()
        if r:
            return int(r[1])
    return 0

def run_3rdbms_fullddl_and_ddl_thread_control(env_tag: str, cpu_model: str, lake_root: Path, out_dir: Path):
    m4_csv  = out_dir / f"telemetry_rev2_cloud_3rdbms_fullddl_fixedchunk_{env_tag}.csv"
    ctl_csv = out_dir / f"telemetry_rev2_cloud_controlled_ddl_threads_{env_tag}.csv"

    done_m4 = set()
    if m4_csv.exists():
        with m4_csv.open("r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done_m4.add((r["engine"], int(r["scale_rows"]), r["pattern"], int(r["chunk_size"]), int(r["rep"])))

    # Scale & Fixed-Chunk matrix (eliminates chunk-size confounding; N=5 reps at 2M & 10M, N=3..5 at 100M within budget)
    # Every scale tests fixed chunk=250,000 across ALL 3 RDBMSs; 2M & 10M also sweep chunk in {50K, 250K, 1M}!
    plan = [
        (2_000_000,   [("CTAS_FULL_DDL", 0), ("CHUNKED_DML_IDX", 50_000), ("CHUNKED_DML_IDX", 250_000), ("CHUNKED_DML_IDX", 1_000_000)], 5),
        (10_000_000,  [("CTAS_FULL_DDL", 0), ("CHUNKED_DML_IDX", 50_000), ("CHUNKED_DML_IDX", 250_000), ("CHUNKED_DML_IDX", 1_000_000)], 5),
        (100_000_000, [("CTAS_FULL_DDL", 0), ("CHUNKED_DML_IDX", 250_000)], 5),
    ]

    for nrows, variants, n_reps in plan:
        seed_fp = ensure_m4_seed_csv(lake_root, nrows)
        rel_csv = f"/mnt/lake/m4_seed_{nrows}/m4_base.csv"
        for eng in ("PG17", "MYSQL84", "MARIADB123"):
            pending = [(pat, csz, rep) for pat, csz in variants for rep in range(1, n_reps + 1) if (eng, nrows, pat, csz, rep) not in done_m4]
            if not pending:
                print(f"  [RESUME SKIP] B2 Full-DDL {eng} @ {nrows:,} complete.", flush=True)
                continue

            W.start_engine(eng, lake_root, profile="ENGINE_TUNED")
            try:
                pg_c = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={W.PASS} dbname=finops_bench", autocommit=True) if eng == "PG17" else None
                my_c = W.connect_mysql_host(eng) if eng in ("MYSQL84", "MARIADB123") else None
                if eng == "PG17":
                    pg_c.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")
                    pg_c.execute("DROP TABLE IF EXISTS seed_master;")
                    pg_c.execute("CREATE UNLOGGED TABLE seed_master (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), dirty_bucket INT, national_id VARCHAR(64));")
                    pg_c.execute(f"COPY seed_master FROM '{rel_csv}' WITH (FORMAT csv);")
                else:
                    with my_c.cursor() as c:
                        c.execute("SET GLOBAL local_infile=1;")
                        if eng == "MYSQL84":
                            for _st in ("SET GLOBAL innodb_redo_log_capacity = 2147483648", "SET GLOBAL innodb_ddl_threads = 4", "SET GLOBAL innodb_parallel_read_threads = 4", "SET GLOBAL innodb_ddl_buffer_size = 1073741824"): c.execute(_st)
                        else:
                            c.execute("SET SESSION sort_buffer_size = 67108864;")

                for pat, csz, rep in pending:
                    # Fresh indexed `active_tx` before each timed run
                    if eng == "PG17":
                        pg_c.execute("DROP TABLE IF EXISTS active_tx, active_tx_new;")
                        pg_c.execute("CREATE TABLE active_tx AS SELECT * FROM seed_master;")
                        pg_c.execute("ALTER TABLE active_tx ADD PRIMARY KEY (rec_id); CREATE INDEX idx_active_acct ON active_tx (acct_id); ANALYZE active_tx; CHECKPOINT;")
                        w0 = int(pg_c.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn").fetchone()[0])
                        t0 = time.perf_counter()
                        if pat == "CHUNKED_DML_IDX":
                            for lo in range(1, nrows + 1, csz):
                                hi = min(nrows, lo + csz - 1)
                                pg_c.execute(f"BEGIN; DELETE FROM active_tx WHERE rec_id BETWEEN {lo} AND {hi} AND dirty_bucket < 5; UPDATE active_tx SET national_id = encode(sha256(national_id::bytea), 'hex') WHERE rec_id BETWEEN {lo} AND {hi}; COMMIT;")
                            pg_c.execute("ANALYZE active_tx; CHECKPOINT;")
                            t_data, t_idx = time.perf_counter() - t0, 0.0
                        else:
                            pg_c.execute("CREATE TABLE active_tx_new AS SELECT rec_id, acct_id, amount, dirty_bucket, encode(sha256(national_id::bytea), 'hex')::varchar(64) AS national_id FROM active_tx WHERE dirty_bucket >= 5;")
                            t_data = time.perf_counter() - t0
                            ti = time.perf_counter()
                            pg_c.execute("DROP TABLE active_tx; ALTER TABLE active_tx_new RENAME TO active_tx; ALTER TABLE active_tx ADD PRIMARY KEY (rec_id); CREATE INDEX idx_active_acct ON active_tx (acct_id); ANALYZE active_tx; CHECKPOINT;")
                            t_idx = time.perf_counter() - ti
                        tot_s = time.perf_counter() - t0
                        wal_mib = (int(pg_c.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn").fetchone()[0]) - w0) / 1048576.0
                        rc, rs = pg_c.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM active_tx").fetchone()
                        pg_c.execute("DROP TABLE IF EXISTS active_tx, active_tx_new;")
                    else:
                        with my_c.cursor() as c:
                            c.execute("DROP TABLE IF EXISTS active_tx, active_tx_new;")
                            c.execute("CREATE TABLE active_tx (rec_id BIGINT NOT NULL PRIMARY KEY, acct_id BIGINT NOT NULL, amount DECIMAL(18,2) NOT NULL, dirty_bucket INT NOT NULL, national_id VARCHAR(64) NOT NULL) ENGINE=InnoDB;")
                            c.execute(f"LOAD DATA INFILE '{rel_csv}' INTO TABLE active_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n';")
                            c.execute("CREATE INDEX idx_active_acct ON active_tx (acct_id)")
                            c.execute("ANALYZE TABLE active_tx")
                            c.fetchall()
                        w0 = read_mysql_redo_bytes(my_c)
                        t0 = time.perf_counter()
                        with my_c.cursor() as c:
                            if pat == "CHUNKED_DML_IDX":
                                for lo in range(1, nrows + 1, csz):
                                    hi = min(nrows, lo + csz - 1)
                                    c.execute(f"DELETE FROM active_tx WHERE rec_id BETWEEN {lo} AND {hi} AND dirty_bucket < 5;")
                                    c.execute(f"UPDATE active_tx SET national_id = SHA2(national_id, 256) WHERE rec_id BETWEEN {lo} AND {hi};")
                                    my_c.commit()
                                c.execute("ANALYZE TABLE active_tx;")
                                c.fetchall()
                                t_data, t_idx = time.perf_counter() - t0, 0.0
                            else:
                                c.execute("CREATE TABLE active_tx_new (rec_id BIGINT NOT NULL PRIMARY KEY, acct_id BIGINT NOT NULL, amount DECIMAL(18,2) NOT NULL, dirty_bucket INT NOT NULL, national_id VARCHAR(64) NOT NULL) ENGINE=InnoDB AS SELECT rec_id, acct_id, amount, dirty_bucket, CAST(SHA2(national_id, 256) AS CHAR(64)) AS national_id FROM active_tx WHERE dirty_bucket >= 5;")
                                my_c.commit()
                                t_data = time.perf_counter() - t0
                                ti = time.perf_counter()
                                c.execute("DROP TABLE active_tx")
                                c.execute("RENAME TABLE active_tx_new TO active_tx")
                                c.execute("CREATE INDEX idx_active_acct ON active_tx (acct_id);")
                                c.execute("ANALYZE TABLE active_tx;")
                                c.fetchall()
                                my_c.commit()
                                t_idx = time.perf_counter() - ti
                        tot_s = time.perf_counter() - t0
                        wal_mib = max(0.0, (read_mysql_redo_bytes(my_c) - w0) / 1048576.0)
                        with my_c.cursor() as c:
                            c.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM active_tx;")
                            rc, rs = c.fetchone()
                            c.execute("DROP TABLE IF EXISTS active_tx, active_tx_new;")

                    row = {
                        "env": env_tag, "cpu_model": cpu_model, "engine": eng, "scale_rows": nrows,
                        "pattern": pat, "chunk_size": csz, "rep": rep,
                        "data_phase_s": round(t_data, 4), "index_analyze_s": round(t_idx, 4),
                        "total_elapsed_s": round(tot_s, 4), "wal_redo_mib": round(wal_mib, 2),
                        "rows_clean": int(rc), "checksum": f"{W.dec2(rs):.2f}", "utc": utc_now()
                    }
                    W.append_csv(m4_csv, row)
                    print(f"  [B2 {eng:<10} | {nrows:>11,} | {pat:<16} | chunk={csz:>7} | r={rep}] Tot={tot_s:7.2f}s (Data={t_data:.2f}s, Idx={t_idx:.2f}s) | WAL={wal_mib:,.1f}M | chk={row['checksum']}", flush=True)
                if pg_c: pg_c.close()
                if my_c: my_c.close()
            finally:
                W.teardown_active_engine()
            W.write_sha256_sidecar(m4_csv)

        # B3: Controlled Secondary-Index Thread & Spill Experiment at 10M & 100M
        if nrows in (10_000_000, 100_000_000):
            done_ctl = set()
            if ctl_csv.exists():
                with ctl_csv.open("r", encoding="utf-8") as f:
                    for r in csv.DictReader(f):
                        done_ctl.add((int(r["scale_rows"]), r["config_id"], int(r["rep"])))
            ctl_configs = [
                ("MYSQL84_DDL_THREADS_4", "MYSQL84", 4),
                ("MYSQL84_DDL_THREADS_1", "MYSQL84", 1),
                ("MARIADB123_DEFAULT_1T", "MARIADB123", 1),
            ]
            for cfg_id, eng, ddl_thr in ctl_configs:
                reps_todo = [r_i for r_i in range(1, 6) if (nrows, cfg_id, r_i) not in done_ctl]
                if not reps_todo:
                    continue
                W.start_engine(eng, lake_root, profile="ENGINE_TUNED")
                try:
                    my_c = W.connect_mysql_host(eng)
                    with my_c.cursor() as c:
                        c.execute("SET GLOBAL local_infile=1;")
                        if eng == "MYSQL84":
                            for _st in (f"SET GLOBAL innodb_ddl_threads = {ddl_thr}", f"SET GLOBAL innodb_parallel_read_threads = {ddl_thr}", "SET GLOBAL innodb_ddl_buffer_size = 1073741824"): c.execute(_st)
                        else:
                            c.execute("SET SESSION sort_buffer_size = 67108864;")
                        c.execute("CREATE TABLE idx_bench (rec_id BIGINT NOT NULL PRIMARY KEY, acct_id BIGINT NOT NULL, amount DECIMAL(18,2) NOT NULL, dirty_bucket INT NOT NULL, national_id VARCHAR(64) NOT NULL) ENGINE=InnoDB;")
                        c.execute(f"LOAD DATA INFILE '{rel_csv}' INTO TABLE idx_bench FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n';")
                    for rep in reps_todo:
                        with my_c.cursor() as c:
                            try:
                                c.execute("DROP INDEX idx_acct_ctl ON idx_bench;")
                            except Exception:
                                pass
                        stop_ev = threading.Event()
                        samples_thr, samples_tmp = [], []
                        def sampler():
                            sh_probe = (
                                "awk '{if ($3==\"R\" || $3==\"D\") c++} END {print c+0}' /proc/[0-9]*/task/*/stat 2>/dev/null || echo 0; "
                                "du -sm /tmp /var/lib/mysql/#innodb_temp 2>/dev/null | awk '{s+=$1} END {print s+0}'"
                            )
                            while not stop_ev.is_set():
                                rp = subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", sh_probe], capture_output=True, text=True)
                                if rp.returncode == 0 and len(rp.stdout.splitlines()) >= 2:
                                    lns = rp.stdout.splitlines()
                                    samples_thr.append(int(lns[0].strip() or "0"))
                                    samples_tmp.append(float(lns[1].strip() or "0"))
                                time.sleep(0.3)
                        th = threading.Thread(target=sampler, daemon=True)
                        th.start()
                        t0 = time.perf_counter()
                        with my_c.cursor() as c:
                            c.execute("CREATE INDEX idx_acct_ctl ON idx_bench (acct_id, dirty_bucket);")
                        el_idx = time.perf_counter() - t0
                        stop_ev.set()
                        th.join(timeout=3.0)
                        pk_thr = max(samples_thr) if samples_thr else 1
                        mn_thr = round(statistics.mean(samples_thr), 2) if samples_thr else 1.0
                        pk_tmp = max(samples_tmp) if samples_tmp else 0.0
                        W.append_csv(ctl_csv, {
                            "env": env_tag, "cpu_model": cpu_model, "scale_rows": nrows,
                            "config_id": cfg_id, "engine": eng, "configured_ddl_threads": ddl_thr,
                            "rep": rep, "create_index_s": round(el_idx, 4),
                            "peak_active_kernel_threads": pk_thr, "mean_active_kernel_threads": mn_thr,
                            "peak_temp_spill_mib": round(pk_tmp, 1), "utc": utc_now()
                        })
                        print(f"  [B3-CTL {nrows:>11,} | {cfg_id:<22} | r={rep}] IdxBuild={el_idx:7.2f}s | PeakActiveThreads={pk_thr} (Mean={mn_thr}) | TempSpill={pk_tmp:.1f} MiB", flush=True)
                        with my_c.cursor() as c:
                            c.execute("DROP INDEX idx_acct_ctl ON idx_bench;")
                    my_c.close()
                finally:
                    W.teardown_active_engine()
                W.write_sha256_sidecar(ctl_csv)
        seed_fp.unlink(missing_ok=True)

# ==============================================================================
# B4: LIVE CLOUD GCE TPC-H-DERIVED SF=10 (~60M LINEITEM, N=5) + TUNED CLICKHOUSE
# ==============================================================================
def run_cloud_tpch_sf10_with_tuned_ch(env_tag: str, cpu_model: str, lake_root: Path, out_dir: Path, n_warm_reps: int = 5):
    out_csv = out_dir / f"telemetry_rev2_cloud_tpch_sf10_6configs_{env_tag}.csv"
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
    ch_qs = {
        "TPCH_Q1": "SELECT count(), round(ifNull(sum(sum_charge), 0), 2) FROM (SELECT l_returnflag, l_linestatus, sum(toFloat64(l_extendedprice) * (1.0 - toFloat64(l_discount)) * (1.0 + toFloat64(l_tax))) AS sum_charge FROM finops_bench.lineitem WHERE l_shipdate <= toDate('1998-09-02') GROUP BY l_returnflag, l_linestatus) FORMAT TabSeparated",
        "TPCH_Q3": "SELECT count(), round(ifNull(sum(revenue), 0), 2) FROM (SELECT l.l_orderkey, sum(toFloat64(l.l_extendedprice) * (1.0 - toFloat64(l.l_discount))) AS revenue, o.o_orderdate, o.o_shippriority FROM finops_bench.customer AS c INNER JOIN finops_bench.orders AS o ON c.c_custkey = o.o_custkey INNER JOIN finops_bench.lineitem AS l ON l.l_orderkey = o.o_orderkey WHERE c.c_mktsegment = 'BUILDING' AND o.o_orderdate < toDate('1995-03-15') AND l.l_shipdate > toDate('1995-03-15') GROUP BY l.l_orderkey, o.o_orderdate, o.o_shippriority ORDER BY revenue DESC, o.o_orderdate ASC, l.l_orderkey ASC LIMIT 10) FORMAT TabSeparated",
        "TPCH_Q5": "SELECT count(), round(ifNull(sum(revenue), 0), 2) FROM (SELECT n.n_name, sum(toFloat64(l.l_extendedprice) * (1.0 - toFloat64(l.l_discount))) AS revenue FROM finops_bench.customer AS c INNER JOIN finops_bench.orders AS o ON c.c_custkey = o.o_custkey INNER JOIN finops_bench.lineitem AS l ON l.l_orderkey = o.o_orderkey INNER JOIN finops_bench.supplier AS s ON l.l_suppkey = s.s_suppkey AND c.c_nationkey = s.s_nationkey INNER JOIN finops_bench.nation AS n ON s.s_nationkey = n.n_nationkey INNER JOIN finops_bench.region AS r ON n.n_regionkey = r.r_regionkey WHERE r.r_name = 'ASIA' AND o.o_orderdate >= toDate('1994-01-01') AND o.o_orderdate < toDate('1995-01-01') GROUP BY n.n_name) FORMAT TabSeparated",
        "TPCH_Q6": "SELECT count(), round(ifNull(sum(toFloat64(l_extendedprice) * toFloat64(l_discount)), 0), 2) FROM finops_bench.lineitem WHERE l_shipdate >= toDate('1994-01-01') AND l_shipdate < toDate('1995-01-01') AND toFloat64(l_discount) >= 0.05 AND toFloat64(l_discount) <= 0.07 AND toFloat64(l_quantity) < 24.0 FORMAT TabSeparated",
        "TPCH_Q12": "SELECT count(), ifNull(sum(high_line_count), 0) FROM (SELECT l.l_shipmode, sum(multiIf(o.o_orderpriority IN ('1-URGENT', '2-HIGH'), 1, 0)) AS high_line_count FROM finops_bench.orders AS o INNER JOIN finops_bench.lineitem AS l ON o.o_orderkey = l.l_orderkey WHERE l.l_shipmode IN ('MAIL', 'SHIP') AND l.l_commitdate < l.l_receiptdate AND l.l_shipdate < l.l_commitdate AND l.l_receiptdate >= toDate('1994-01-01') AND l.l_receiptdate < toDate('1995-01-01') GROUP BY l.l_shipmode) FORMAT TabSeparated",
        "TPCH_RF1": "SELECT count(), round(ifNull(sum(toFloat64(l_extendedprice)), 0), 2) FROM finops_bench.lineitem WHERE l_orderkey <= 60000 FORMAT TabSeparated",
    }

    if not (sf10_dir / "lineitem.csv").exists() or not truth_p.exists():
        print("=== [B4-GEN] Generating TPC-H-derived SF=10 (~60M lineitem) via DuckDB ===", flush=True)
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
con.execute("CHECKPOINT;")
con.close()
open('/lake/tpch_sf10/sf10_truth.json', 'w').write(json.dumps(gt, indent=2))
"""
        W.sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{lake_root}:/lake", W.IMGS["DUCKDB"], "python3", "-c", gen_py])
    gt = json.loads(truth_p.read_text("utf-8"))

    done = set()
    if out_csv.exists():
        with out_csv.open("r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done.add((r["engine_config"], r["query_id"], r["cache_mode"], int(r["rep"])))

    configs = ["DUCKDB", "CLICKHOUSE_UNINDEXED", "CLICKHOUSE_TUNED", "PG17", "MYSQL84", "MARIADB123"]
    ddl_cols = [
        ("region",   "r_regionkey INT PRIMARY KEY, r_name VARCHAR(32), r_comment VARCHAR(160)"),
        ("nation",   "n_nationkey INT PRIMARY KEY, n_name VARCHAR(32), n_regionkey INT, n_comment VARCHAR(160)"),
        ("supplier", "s_suppkey INT PRIMARY KEY, s_name VARCHAR(32), s_address VARCHAR(64), s_nationkey INT, s_phone VARCHAR(24), s_acctbal DECIMAL(15,2), s_comment VARCHAR(128)"),
        ("customer", "c_custkey INT PRIMARY KEY, c_name VARCHAR(32), c_address VARCHAR(64), c_nationkey INT, c_phone VARCHAR(24), c_acctbal DECIMAL(15,2), c_mktsegment VARCHAR(24), c_comment VARCHAR(128)"),
        ("orders",   "o_orderkey BIGINT PRIMARY KEY, o_custkey INT, o_orderstatus VARCHAR(4), o_totalprice DECIMAL(15,2), o_orderdate DATE, o_orderpriority VARCHAR(24), o_clerk VARCHAR(24), o_shippriority INT, o_comment VARCHAR(96)"),
        ("lineitem", "l_orderkey BIGINT, l_partkey INT, l_suppkey INT, l_linenumber INT, l_quantity DECIMAL(15,2), l_extendedprice DECIMAL(15,2), l_discount DECIMAL(15,2), l_tax DECIMAL(15,2), l_returnflag VARCHAR(4), l_linestatus VARCHAR(4), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(32), l_shipmode VARCHAR(16), l_comment VARCHAR(64)"),
    ]

    for cfg in configs:
        if all((cfg, qk, "WARM", r_i) in done for qk in ansi_qs for r_i in range(1, n_warm_reps + 1)):
            print(f"  [RESUME SKIP] Cloud SF=10 {cfg} complete.", flush=True)
            continue
        base_eng = "CLICKHOUSE" if cfg.startswith("CLICKHOUSE") else cfg
        W.start_engine(base_eng, lake_root, profile="ENGINE_TUNED")
        try:
            t_load0 = time.perf_counter()
            if cfg == "DUCKDB":
                # Copy pre-built sf10.duckdb into container volume for instant zero-dup warm/cold benchmarking
                W.duck_rpc({"op": "sql_exec", "stmts": ["ATTACH '/mnt/lake/tpch_sf10/sf10.duckdb' AS sf10 (READ_ONLY);", "USE sf10;"], "fetch_sql": ""})
            elif cfg.startswith("CLICKHOUSE"):
                def _ch_cli(q_str):
                    r_c = subprocess.run(["docker", "exec", W.CN_NAME, "clickhouse-client", "--multiquery", "--query", q_str], capture_output=True, text=True)
                    if r_c.returncode != 0:
                        raise RuntimeError(f"ClickHouse DDL failed ({q_str[:80]}): {r_c.stderr}")
                    return r_c.stdout
                _ch_cli("CREATE DATABASE IF NOT EXISTS finops_bench")
                ch_orders = {
                    "region":   "r_regionkey",
                    "nation":   "(n_regionkey, n_nationkey)",
                    "supplier": "(s_nationkey, s_suppkey)",
                    "customer": "(c_mktsegment, c_custkey)" if cfg == "CLICKHOUSE_TUNED" else "tuple()",
                    "orders":   "(o_orderdate, o_orderkey, o_custkey)" if cfg == "CLICKHOUSE_TUNED" else "tuple()",
                    "lineitem": "(l_orderkey, l_shipdate)" if cfg == "CLICKHOUSE_TUNED" else "tuple()",
                }
                ch_schemas = {
                    "region":   "r_regionkey Int32, r_name String, r_comment String",
                    "nation":   "n_nationkey Int32, n_name String, n_regionkey Int32, n_comment String",
                    "supplier": "s_suppkey Int32, s_name String, s_address String, s_nationkey Int32, s_phone String, s_acctbal Decimal(15,2), s_comment String",
                    "customer": "c_custkey Int32, c_name String, c_address String, c_nationkey Int32, c_phone String, c_acctbal Decimal(15,2), c_mktsegment LowCardinality(String), c_comment String",
                    "orders":   "o_orderkey Int64, o_custkey Int32, o_orderstatus LowCardinality(String), o_totalprice Decimal(15,2), o_orderdate Date, o_orderpriority LowCardinality(String), o_clerk String, o_shippriority Int32, o_comment String",
                    "lineitem": "l_orderkey Int64, l_partkey Int32, l_suppkey Int32, l_linenumber Int32, l_quantity Decimal(15,2), l_extendedprice Decimal(15,2), l_discount Decimal(15,2), l_tax Decimal(15,2), l_returnflag LowCardinality(String), l_linestatus LowCardinality(String), l_shipdate Date, l_commitdate Date, l_receiptdate Date, l_shipinstruct LowCardinality(String), l_shipmode LowCardinality(String), l_comment String",
                }
                for tb in tables:
                    _ch_cli(f"CREATE TABLE finops_bench.{tb} ({ch_schemas[tb]}) ENGINE = MergeTree ORDER BY {ch_orders[tb]}")
                    subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", f"clickhouse-client --format_csv_delimiter='|' --query='INSERT INTO finops_bench.{tb} FORMAT CSV' < /mnt/lake/tpch_sf10/{tb}.csv"], check=True)
                if cfg == "CLICKHOUSE_TUNED":
                    _ch_cli("ALTER TABLE finops_bench.lineitem ADD PROJECTION proj_shipdate (SELECT * ORDER BY l_shipdate, l_discount, l_quantity)")
                    _ch_cli("ALTER TABLE finops_bench.lineitem MATERIALIZE PROJECTION proj_shipdate SETTINGS mutations_sync = 2")
                    _ch_cli("OPTIMIZE TABLE finops_bench.lineitem FINAL")
            elif cfg == "PG17":
                pg_c = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={W.PASS} dbname=finops_bench", autocommit=True)
                for tb, cols in ddl_cols:
                    pg_c.execute(f"CREATE TABLE {tb} ({cols});")
                    pg_c.execute(f"COPY {tb} FROM '/mnt/lake/tpch_sf10/{tb}.csv' WITH (FORMAT csv, DELIMITER '|', QUOTE '\"');")
                pg_c.execute("CREATE INDEX idx_c_mkt ON customer(c_mktsegment, c_custkey); CREATE INDEX idx_o_dt ON orders(o_orderdate, o_custkey); CREATE INDEX idx_l_ok ON lineitem(l_orderkey, l_shipdate); CREATE INDEX idx_l_sd ON lineitem(l_shipdate); ANALYZE; CHECKPOINT;")
            else:
                my_c = W.connect_mysql_host(cfg)
                with my_c.cursor() as c:
                    c.execute("SET GLOBAL local_infile=1;")
                    if cfg == "MYSQL84":
                        for _st in ("SET GLOBAL innodb_redo_log_capacity = 2147483648", "SET GLOBAL innodb_ddl_threads = 4", "SET GLOBAL innodb_parallel_read_threads = 4", "SET GLOBAL innodb_ddl_buffer_size = 1073741824"): c.execute(_st)
                    for tb, cols in ddl_cols:
                        c.execute(f"CREATE TABLE {tb} ({cols}) ENGINE=InnoDB;")
                        c.execute(f"LOAD DATA INFILE '/mnt/lake/tpch_sf10/{tb}.csv' INTO TABLE {tb} FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '\"' LINES TERMINATED BY '\\n';")
                    c.execute("CREATE INDEX idx_c_mkt ON customer(c_mktsegment, c_custkey);")
                    c.execute("CREATE INDEX idx_o_dt ON orders(o_orderdate, o_custkey);")
                    c.execute("CREATE INDEX idx_l_ok ON lineitem(l_orderkey, l_shipdate);")
                    c.execute("CREATE INDEX idx_l_sd ON lineitem(l_shipdate);")
                    for tb in tables:
                        c.execute(f"ANALYZE TABLE {tb};")
                        c.fetchall()
            load_s = time.perf_counter() - t_load0
            print(f"  [B4-LOAD {cfg:<20}] SF=10 Load+Index+Optimize completed in {load_s:.1f}s", flush=True)

            def exec_sf10_q(qid):
                t0 = time.perf_counter()
                if cfg == "DUCKDB":
                    resp = W.duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": ansi_qs[qid]})
                    rc, ck = int(resp["c"]), float(resp["s"])
                elif cfg.startswith("CLICKHOUSE"):
                    set_sql = "SET max_memory_usage = 11166914969, max_threads = 8, optimize_use_projections = 1; " if cfg == "CLICKHOUSE_TUNED" else "SET max_memory_usage = 11166914969, max_threads = 8; "
                    r_ch = subprocess.run(["docker", "exec", W.CN_NAME, "clickhouse-client", "--multiquery", "--query", set_sql + ch_qs[qid]], capture_output=True, text=True)
                    if r_ch.returncode != 0:
                        raise RuntimeError(f"ClickHouse query {qid} failed: {r_ch.stderr}")
                    out = r_ch.stdout.strip().splitlines()[-1].split("\t")
                    rc, ck = int(out[0]), float(out[1])
                elif cfg == "PG17":
                    r = pg_c.execute(ansi_qs[qid]).fetchone()
                    rc, ck = int(r[0]), float(r[1])
                else:
                    with my_c.cursor() as c:
                        c.execute(ansi_qs[qid])
                        r = c.fetchone()
                        rc, ck = int(r[0]), float(r[1])
                return time.perf_counter() - t0, rc, ck

            for qid in ("TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"):
                exp_r, exp_ck = gt[qid]["rows_out"], gt[qid]["checksum"]
                # 1 Cold OS Cache Pass
                W.flush_os_page_cache()
                el_c, rc_c, ck_c = exec_sf10_q(qid)
                assert rc_c == exp_r and abs(ck_c - exp_ck) <= max(0.5, abs(exp_ck) * 1e-5), f"SF10 mismatch {cfg} {qid}: ({rc_c},{ck_c}) vs ({exp_r},{exp_ck})"
                W.append_csv(out_csv, {
                    "env": env_tag, "cpu_model": cpu_model, "scale_factor": 10, "engine_config": cfg,
                    "load_index_s": round(load_s, 2), "query_id": qid, "cache_mode": "COLD_CACHE", "rep": 0,
                    "elapsed_s": round(el_c, 5), "rows_out": rc_c, "checksum": f"{ck_c:.2f}", "utc": utc_now()
                })
                w_list = []
                for rep in range(1, n_warm_reps + 1):
                    el_w, rc_w, ck_w = exec_sf10_q(qid)
                    w_list.append(el_w)
                    W.append_csv(out_csv, {
                        "env": env_tag, "cpu_model": cpu_model, "scale_factor": 10, "engine_config": cfg,
                        "load_index_s": round(load_s, 2), "query_id": qid, "cache_mode": "WARM", "rep": rep,
                        "elapsed_s": round(el_w, 5), "rows_out": rc_w, "checksum": f"{ck_w:.2f}", "utc": utc_now()
                    })
                print(f"  [B4-SF10 {cfg:<20} | {qid:<8}] Cold={el_c:7.3f}s | WarmMed={statistics.median(w_list):7.3f}s | chk={ck_c:.2f}", flush=True)
            if cfg == "PG17": pg_c.close()
            elif cfg in ("MYSQL84", "MARIADB123"): my_c.close()
        finally:
            W.teardown_active_engine()
        W.write_sha256_sidecar(out_csv)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-tag", required=True)
    ap.add_argument("--machine-type", required=True)
    ap.add_argument("--zone", required=True)
    ap.add_argument("--ssd-gb", type=int, required=True)
    ap.add_argument("--role", required=True, choices=["m4_3rdbms_and_ctl", "tpch_sf10_tuned_ch", "probe_only"])
    ap.add_argument("--lake-root", default="/mnt/pdssd/lake")
    ap.add_argument("--out-dir", default="/tmp/finops_gce_results")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    lake_root = Path(args.lake_root)
    out_dir.mkdir(parents=True, exist_ok=True)
    lake_root.mkdir(parents=True, exist_ok=True)
    cpu_m = W.host_cpu_model()

    if args.ssd_gb > 0:
        run_cloud_hw_microprobe(args.env_tag, args.machine_type, args.zone, args.ssd_gb, cpu_m, out_dir, n_reps=5)
    if args.role == "m4_3rdbms_and_ctl":
        run_3rdbms_fullddl_and_ddl_thread_control(args.env_tag, cpu_m, lake_root, out_dir)
    elif args.role == "tpch_sf10_tuned_ch":
        run_cloud_tpch_sf10_with_tuned_ch(args.env_tag, cpu_m, lake_root, out_dir, n_warm_reps=5)
    print(f"\n[ALL ASSIGNED SUITES COMPLETE ON {args.env_tag} ({args.role})]", flush=True)

if __name__ == "__main__":
    main()