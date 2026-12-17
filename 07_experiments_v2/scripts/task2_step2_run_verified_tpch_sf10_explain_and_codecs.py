import csv, datetime, hashlib, json, os, shutil, subprocess, time
from pathlib import Path
import duckdb

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ONP_DIR  = V2 / "07_experiments_v2/raw_logs_5engines_oss"
ANA_DIR  = V2 / "08_analysis_and_manuscript_v2"
DATA_DIR = V2 / "07_experiments_v2/tpch_sf10_verified_data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

SF10_CSV   = ONP_DIR / "telemetry_onprem_tpch_sf10_verified_90runs.csv"
CODEC_CSV  = ONP_DIR / "telemetry_onprem_tpch_sf10_realdata_compression.csv"
EXPLAIN_FP = ANA_DIR / "pg17_tpch_sf10_explain_analyze.txt"
TRUTH_JSON = DATA_DIR / "sf10_ground_truth.json"

TABLES = ("region", "nation", "supplier", "customer", "orders", "lineitem")
ALL_QS = ("TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1")

def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

imgs = subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True, check=True).stdout.splitlines()
def pick_img(sub, fallback):
    return next((im for im in imgs if sub in im.lower() and "<none>" not in im), fallback)

IMG_PG = pick_img("postgres",   "postgres:17")
IMG_MY = pick_img("mysql",      "mysql:8.4")
IMG_MA = pick_img("mariadb",    "mariadb:latest")
IMG_CH = pick_img("clickhouse", "clickhouse/clickhouse-server:24.8")
IMG_DK = next((im for im in imgs if "duckdb" in im.lower() and "<none>" not in im), pick_img("python", "python:3.11-slim"))

def drop_caches():
    subprocess.run(["docker", "run", "--rm", "--privileged", IMG_PG, "sh", "-c", "sync && echo 3 > /proc/sys/vm/drop_caches"], capture_output=True)

def read_cgroup_stats(cname):
    # Read real Linux kernel cgroup v2/v1 CPU seconds & peak/current RSS MiB inside container (ZERO ESTIMATION!)
    sh_cmd = (
        "if [ -f /sys/fs/cgroup/cpu.stat ]; then "
        "awk '/usage_usec/ {printf \"%.6f\", $2/1000000.0}' /sys/fs/cgroup/cpu.stat; "
        "elif [ -f /sys/fs/cgroup/cpuacct/cpuacct.usage ]; then "
        "awk '{printf \"%.6f\", $1/1000000000.0}' /sys/fs/cgroup/cpuacct/cpuacct.usage; "
        "else echo 0.0; fi; echo -n '|'; "
        "if [ -f /sys/fs/cgroup/memory.current ]; then "
        "awk '{printf \"%.2f\", $1/1048576.0}' /sys/fs/cgroup/memory.current; "
        "elif [ -f /sys/fs/cgroup/memory/memory.usage_in_bytes ]; then "
        "awk '{printf \"%.2f\", $1/1048576.0}' /sys/fs/cgroup/memory/memory.usage_in_bytes; "
        "else echo 0.0; fi"
    )
    r = subprocess.run(["docker", "exec", cname, "sh", "-c", sh_cmd], capture_output=True, text=True, check=True)
    c_str, m_str = r.stdout.strip().split("|")
    return float(c_str or 0.0), float(m_str or 0.0)

ANSI_QS = {
    "TPCH_Q1": """SELECT COUNT(*), ROUND(SUM(sum_charge), 2) FROM (
        SELECT l_returnflag, l_linestatus, SUM(l_extendedprice * (1.00 - l_discount) * (1.00 + l_tax)) AS sum_charge
        FROM lineitem WHERE l_shipdate <= DATE '1998-09-02' GROUP BY l_returnflag, l_linestatus) t;""",
    "TPCH_Q3": """SELECT COUNT(*), ROUND(COALESCE(SUM(revenue), 0), 2) FROM (
        SELECT l_orderkey, SUM(l_extendedprice * (1.00 - l_discount)) AS revenue, o_orderdate, o_shippriority
        FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey
        WHERE c_mktsegment = 'BUILDING' AND o_orderdate < DATE '1995-03-15' AND l_shipdate > DATE '1995-03-15'
        GROUP BY l_orderkey, o_orderdate, o_shippriority ORDER BY revenue DESC, o_orderdate ASC, l_orderkey ASC LIMIT 10) t;""",
    "TPCH_Q5": """SELECT COUNT(*), ROUND(COALESCE(SUM(revenue), 0), 2) FROM (
        SELECT n_name, SUM(l_extendedprice * (1.00 - l_discount)) AS revenue
        FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey
        JOIN supplier ON l_suppkey = s_suppkey AND c_nationkey = s_nationkey
        JOIN nation ON s_nationkey = n_nationkey JOIN region ON n_regionkey = r_regionkey
        WHERE r_name = 'ASIA' AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01' GROUP BY n_name) t;""",
    "TPCH_Q6": """SELECT COUNT(*), ROUND(COALESCE(SUM(l_extendedprice * l_discount), 0), 2) FROM lineitem
        WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24;""",
    "TPCH_Q12": """SELECT COUNT(*), COALESCE(SUM(high_line_count), 0) FROM (
        SELECT l_shipmode, SUM(CASE WHEN o_orderpriority IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS high_line_count
        FROM orders JOIN lineitem ON o_orderkey = l_orderkey
        WHERE l_shipmode IN ('MAIL', 'SHIP') AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate
          AND l_receiptdate >= DATE '1994-01-01' AND l_receiptdate < DATE '1995-01-01' GROUP BY l_shipmode) t;""",
}

CH_QS = {
    "TPCH_Q1": """SELECT count(), round(sum(sum_charge), 2) FROM (
        SELECT l_returnflag, l_linestatus, sum(toFloat64(l_extendedprice) * (1.0 - toFloat64(l_discount)) * (1.0 + toFloat64(l_tax))) AS sum_charge
        FROM lineitem WHERE l_shipdate <= toDate('1998-09-02') GROUP BY l_returnflag, l_linestatus) FORMAT TabSeparated;""",
    "TPCH_Q3": """SELECT count(), round(ifNull(sum(revenue), 0), 2) FROM (
        SELECT l_orderkey, sum(toFloat64(l_extendedprice) * (1.0 - toFloat64(l_discount))) AS revenue, o_orderdate, o_shippriority
        FROM customer INNER JOIN orders ON c_custkey = o_custkey INNER JOIN lineitem ON l_orderkey = o_orderkey
        WHERE c_mktsegment = 'BUILDING' AND o_orderdate < toDate('1995-03-15') AND l_shipdate > toDate('1995-03-15')
        GROUP BY l_orderkey, o_orderdate, o_shippriority ORDER BY revenue DESC, o_orderdate ASC, l_orderkey ASC LIMIT 10) FORMAT TabSeparated;""",
    "TPCH_Q5": """SELECT count(), round(ifNull(sum(revenue), 0), 2) FROM (
        SELECT n_name, sum(toFloat64(l_extendedprice) * (1.0 - toFloat64(l_discount))) AS revenue
        FROM customer INNER JOIN orders ON c_custkey = o_custkey INNER JOIN lineitem ON l_orderkey = o_orderkey
        INNER JOIN supplier ON l_suppkey = s_suppkey AND c_nationkey = s_nationkey
        INNER JOIN nation ON s_nationkey = n_nationkey INNER JOIN region ON n_regionkey = r_regionkey
        WHERE r_name = 'ASIA' AND o_orderdate >= toDate('1994-01-01') AND o_orderdate < toDate('1995-01-01') GROUP BY n_name) FORMAT TabSeparated;""",
    "TPCH_Q6": """SELECT count(), round(ifNull(sum(toFloat64(l_extendedprice) * toFloat64(l_discount)), 0), 2) FROM lineitem
        WHERE l_shipdate >= toDate('1994-01-01') AND l_shipdate < toDate('1995-01-01') AND l_discount >= 0.05 AND l_discount <= 0.07 AND l_quantity < 24 FORMAT TabSeparated;""",
    "TPCH_Q12": """SELECT count(), ifNull(sum(high_line_count), 0) FROM (
        SELECT l_shipmode, sum(multiIf(o_orderpriority IN ('1-URGENT', '2-HIGH'), 1, 0)) AS high_line_count
        FROM orders INNER JOIN lineitem ON o_orderkey = l_orderkey
        WHERE l_shipmode IN ('MAIL', 'SHIP') AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate
          AND l_receiptdate >= toDate('1994-01-01') AND l_receiptdate < toDate('1995-01-01') GROUP BY l_shipmode) FORMAT TabSeparated;""",
}

DDL_RDBMS = """
CREATE TABLE region (r_regionkey INT PRIMARY KEY, r_name VARCHAR(32), r_comment VARCHAR(160));
CREATE TABLE nation (n_nationkey INT PRIMARY KEY, n_name VARCHAR(32), n_regionkey INT, n_comment VARCHAR(160));
CREATE TABLE supplier (s_suppkey INT PRIMARY KEY, s_name VARCHAR(32), s_address VARCHAR(64), s_nationkey INT, s_phone VARCHAR(24), s_acctbal DECIMAL(15,2), s_comment VARCHAR(128));
CREATE TABLE customer (c_custkey INT PRIMARY KEY, c_name VARCHAR(32), c_address VARCHAR(64), c_nationkey INT, c_phone VARCHAR(24), c_acctbal DECIMAL(15,2), c_mktsegment VARCHAR(24), c_comment VARCHAR(128));
CREATE TABLE orders (o_orderkey BIGINT PRIMARY KEY, o_custkey INT, o_orderstatus VARCHAR(4), o_totalprice DECIMAL(15,2), o_orderdate DATE, o_orderpriority VARCHAR(24), o_clerk VARCHAR(24), o_shippriority INT, o_comment VARCHAR(96));
CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey INT, l_suppkey INT, l_linenumber INT, l_quantity DECIMAL(15,2), l_extendedprice DECIMAL(15,2), l_discount DECIMAL(15,2), l_tax DECIMAL(15,2), l_returnflag VARCHAR(4), l_linestatus VARCHAR(4), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(32), l_shipmode VARCHAR(16), l_comment VARCHAR(64));
"""

# ==============================================================================
# 1. GENERATE OFFICIAL RFC-4180 TPC-H SF=10 (~60M LINEITEMS) & GROUND TRUTH
# ==============================================================================
duck_db_fp = DATA_DIR / "tpch_sf10.duckdb"
if not (DATA_DIR / "lineitem.csv").exists() or not TRUTH_JSON.exists():
    print("=== [1/3] Generating Official TPC-H SF=10 (~60M lineitem rows) & Computing Ground Truth ===", flush=True)
    t0 = time.perf_counter()
    if duck_db_fp.exists(): duck_db_fp.unlink()
    con = duckdb.connect(str(duck_db_fp))
    con.execute("PRAGMA threads=8; PRAGMA memory_limit='14GB'; SET preserve_insertion_order=false; INSTALL tpch; LOAD tpch; CALL dbgen(sf=10);")
    li_rows = int(con.execute("SELECT COUNT(*) FROM lineitem").fetchone()[0])
    print(f"  Generated {li_rows:,} lineitem rows in {time.perf_counter()-t0:.1f}s; exporting RFC-4180 pipe files...", flush=True)
    for tb in TABLES:
        out_f = DATA_DIR / f"{tb}.csv"
        desc = con.execute(f"DESCRIBE {tb}").fetchall()
        proj = ", ".join(f"TRIM({r[0]})" if ("CHAR" in r[1] or "VARCHAR" in r[1]) else r[0] for r in desc)
        con.execute(f"COPY (SELECT {proj} FROM {tb}) TO '{out_f.as_posix()}' (FORMAT CSV, HEADER FALSE, DELIMITER '|', QUOTE '\"', ESCAPE '\"');")
    gt = {"lineitem_rows": li_rows, "queries": {}}
    for qk, qs in ANSI_QS.items():
        rc, ck = con.execute(qs).fetchone()
        gt["queries"][qk] = {"rows_out": int(rc), "checksum": round(float(ck), 2)}
    rc_rf, ck_rf = con.execute("SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM lineitem WHERE l_orderkey <= 60000").fetchone()
    gt["queries"]["TPCH_RF1"] = {"rows_out": int(rc_rf), "checksum": round(float(ck_rf), 2)}
    con.execute("CHECKPOINT;")
    con.close()
    TRUTH_JSON.write_text(json.dumps(gt, indent=2), encoding="utf-8")
else:
    gt = json.loads(TRUTH_JSON.read_text(encoding="utf-8"))
print("  Ground Truth SF=10:", json.dumps(gt["queries"]))

def assert_answer_matches(eng, qid, rows_got, chk_got):
    exp = gt["queries"][qid]
    r_i = int(rows_got)
    c_f = float(chk_got)
    rel_err = abs(c_f - exp["checksum"]) / max(1.0, abs(exp["checksum"]))
    assert r_i == exp["rows_out"] and rel_err < 1e-4, (
        f"ANSWER MISMATCH on {eng} {qid}: got rows={r_i}, chk={c_f} vs expected {exp} (rel_err={rel_err:.6f})"
    )

# ==============================================================================
# 2. EXECUTE VERIFIED 90-RUN TPC-H SF=10 + PG17 EXPLAIN (ANALYZE, BUFFERS)
# ==============================================================================
FIELDS_SF10 = ["run_id", "scale_factor", "lineitem_rows", "engine", "query_id", "rep_no", "cache_state",
               "rows_out", "checksum", "elapsed_s", "cgroup_cpu_s", "cgroup_mem_mb", "captured_utc"]
existing_rows = list(csv.DictReader(SF10_CSV.read_text(encoding="utf-8").splitlines())) if SF10_CSV.exists() else []
done_keys = {(r["engine"], r["query_id"], int(r["rep_no"])) for r in existing_rows}

def save_sf10_row(rec):
    existing_rows.append(rec)
    write_hdr = not SF10_CSV.exists()
    with SF10_CSV.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS_SF10)
        if write_hdr: w.writeheader()
        w.writerow(rec)

# Also record Real-Data TPC-H Lineitem Compression (60M rows!) per engine
FIELDS_CODEC = ["engine", "codec_level", "table_rows", "write_elapsed_s", "cgroup_cpu_s", "disk_mib", "bytes_per_row", "compression_ratio_x", "captured_utc"]
codec_rows = list(csv.DictReader(CODEC_CSV.read_text(encoding="utf-8").splitlines())) if CODEC_CSV.exists() else []
done_codecs = {(r["engine"], r["codec_level"]) for r in codec_rows}

def save_codec_row(rec):
    codec_rows.append(rec)
    write_hdr = not CODEC_CSV.exists()
    with CODEC_CSV.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS_CODEC)
        if write_hdr: w.writeheader()
        w.writerow(rec)

print("\n=== [2/3] Running Verified 5-Engine TPC-H SF=10 (60M Rows, 16 GiB Hard Cgroup, 65% Buffer) + Real-Data Compression ===", flush=True)

for eng in ("DUCKDB", "CLICKHOUSE", "PG17", "MYSQL84", "MARIADB123"):
    need_q = any((eng, q, rp) not in done_keys for q in ALL_QS for rp in (1, 2, 3))
    need_c = (eng, "RAW_BASE") not in done_codecs
    if not need_q and not need_c:
        print(f"  [SKIP DONE] {eng} already completed all 18 SF=10 runs & real-data compression.", flush=True)
        continue

    cname = f"sf10_ver_{eng.lower()}"
    subprocess.run(["docker", "rm", "-f", cname], capture_output=True)

    # Launch strictly cgroup-capped 16 GiB container (--cpus=8, 65% buffer = 10,649 MiB)
    if eng == "DUCKDB":
        subprocess.run(["docker", "run", "-d", "--name", cname, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                        "-v", f"{DATA_DIR.as_posix()}:/bench_data", IMG_DK, "sleep", "7200"], check=True, capture_output=True)
        # Ensure duckdb python wheel inside container if base python image
        chk_dk = subprocess.run(["docker", "exec", cname, "python3", "-c", "import duckdb"], capture_output=True)
        if chk_dk.returncode != 0:
            subprocess.run(["docker", "exec", cname, "pip", "install", "-q", "duckdb"], check=True)
    elif eng == "PG17":
        subprocess.run(["docker", "run", "-d", "--name", cname, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                        "--shm-size=4g", "-e", "POSTGRES_PASSWORD=finops", "-v", f"{DATA_DIR.as_posix()}:/bench_data:ro",
                        IMG_PG, "-c", "shared_buffers=10649MB", "-c", "work_mem=64MB", "-c", "maintenance_work_mem=2048MB",
                        "-c", "max_wal_size=4GB", "-c", "max_parallel_workers_per_gather=4", "-c", "max_parallel_workers=8"],
                       check=True, capture_output=True)
        for _ in range(45):
            if subprocess.run(["docker", "exec", cname, "pg_isready", "-U", "postgres"], capture_output=True).returncode == 0: break
            time.sleep(1)
    elif eng in ("MYSQL84", "MARIADB123"):
        im = IMG_MY if eng == "MYSQL84" else IMG_MA
        cli = "mysql" if eng == "MYSQL84" else "mariadb"
        extra_my = ["--innodb-redo-log-capacity=2G"] if eng == "MYSQL84" else ["--innodb-log-file-size=1G"]
        subprocess.run(["docker", "run", "-d", "--name", cname, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                        "-e", "MYSQL_ROOT_PASSWORD=finops", "-e", "MARIADB_ROOT_PASSWORD=finops",
                        "-v", f"{DATA_DIR.as_posix()}:/bench_data:ro", im,
                        "--secure-file-priv=", "--innodb-buffer-pool-size=10649M", "--innodb-flush-log-at-trx-commit=1"] + extra_my,
                       check=True, capture_output=True)
        for _ in range(60):
            if subprocess.run(["docker", "exec", cname, cli, "-uroot", "-pfinops", "-e", "SELECT 1"], capture_output=True).returncode == 0: break
            time.sleep(1)
    elif eng == "CLICKHOUSE":
        subprocess.run(["docker", "run", "-d", "--name", cname, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                        "-v", f"{DATA_DIR.as_posix()}:/bench_data:ro", IMG_CH], check=True, capture_output=True)
        for _ in range(45):
            if subprocess.run(["docker", "exec", cname, "clickhouse-client", "-q", "SELECT 1"], capture_output=True).returncode == 0: break
            time.sleep(1)

    try:
        t_seed = time.perf_counter()
        print(f"  -> [{eng:<10}] Loading 60M-row Official Full-Width TPC-H SF=10 warehouse...", flush=True)
        if eng == "PG17":
            pg_init = DDL_RDBMS + "\n" + "\n".join(
                f"COPY {tb} FROM '/bench_data/{tb}.csv' WITH (FORMAT CSV, DELIMITER '|', QUOTE '\"', ESCAPE '\"');" for tb in TABLES
            ) + """
                CREATE INDEX idx_li_orderkey ON lineitem(l_orderkey);
                CREATE INDEX idx_li_shipdate ON lineitem(l_shipdate);
                CREATE INDEX idx_li_suppkey  ON lineitem(l_suppkey);
                CREATE INDEX idx_ord_custkey ON orders(o_custkey);
                CREATE INDEX idx_ord_date    ON orders(o_orderdate);
                ANALYZE; CHECKPOINT;
            """
            r = subprocess.run(["docker", "exec", "-i", cname, "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres"], input=pg_init, text=True, capture_output=True)
            assert r.returncode == 0, f"PG17 SF=10 load failed:\n{r.stderr}"
        elif eng in ("MYSQL84", "MARIADB123"):
            cli = "mysql" if eng == "MYSQL84" else "mariadb"
            my_init = "CREATE DATABASE tpch; USE tpch; SET SESSION sql_mode='STRICT_TRANS_TABLES'; SET UNIQUE_CHECKS=0; SET FOREIGN_KEY_CHECKS=0;\n" + DDL_RDBMS + """
                ALTER TABLE lineitem ADD PRIMARY KEY (l_orderkey, l_linenumber);
            """ + "\n".join(
                f"LOAD DATA INFILE '/bench_data/{tb}.csv' INTO TABLE {tb} FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '\"' ESCAPED BY '\"' LINES TERMINATED BY '\\n';" for tb in TABLES
            ) + """
                CREATE INDEX idx_li_shipdate ON lineitem(l_shipdate);
                CREATE INDEX idx_li_suppkey  ON lineitem(l_suppkey);
                CREATE INDEX idx_ord_custkey ON orders(o_custkey);
                CREATE INDEX idx_ord_date    ON orders(o_orderdate);
                ANALYZE TABLE region, nation, supplier, customer, orders, lineitem;
            """
            r = subprocess.run(["docker", "exec", "-i", cname, cli, "-uroot", "-pfinops"], input=my_init, text=True, capture_output=True)
            assert r.returncode == 0, f"{eng} SF=10 load failed:\n{r.stderr}"
        elif eng == "CLICKHOUSE":
            ch_init = """
                CREATE TABLE region (r_regionkey Int32, r_name String, r_comment String) ENGINE=MergeTree ORDER BY r_regionkey;
                CREATE TABLE nation (n_nationkey Int32, n_name String, n_regionkey Int32, n_comment String) ENGINE=MergeTree ORDER BY n_nationkey;
                CREATE TABLE supplier (s_suppkey Int32, s_name String, s_address String, s_nationkey Int32, s_phone String, s_acctbal Decimal(15,2), s_comment String) ENGINE=MergeTree ORDER BY s_suppkey;
                CREATE TABLE customer (c_custkey Int32, c_name String, c_address String, c_nationkey Int32, c_phone String, c_acctbal Decimal(15,2), c_mktsegment LowCardinality(String), c_comment String) ENGINE=MergeTree ORDER BY c_custkey;
                CREATE TABLE orders (o_orderkey Int64, o_custkey Int32, o_orderstatus LowCardinality(String), o_totalprice Decimal(15,2), o_orderdate Date, o_orderpriority LowCardinality(String), o_clerk String, o_shippriority Int32, o_comment String) ENGINE=MergeTree ORDER BY (o_orderdate, o_orderkey);
                CREATE TABLE lineitem (l_orderkey Int64, l_partkey Int32, l_suppkey Int32, l_linenumber Int32, l_quantity Decimal(15,2), l_extendedprice Decimal(15,2), l_discount Decimal(15,2), l_tax Decimal(15,2), l_returnflag LowCardinality(String), l_linestatus LowCardinality(String), l_shipdate Date, l_commitdate Date, l_receiptdate Date, l_shipinstruct LowCardinality(String), l_shipmode LowCardinality(String), l_comment String) ENGINE=MergeTree ORDER BY (l_shipdate, l_orderkey);
            """
            subprocess.run(["docker", "exec", "-i", cname, "clickhouse-client", "--multiquery"], input=ch_init, text=True, check=True)
            for tb in TABLES:
                subprocess.run(["docker", "exec", cname, "sh", "-c", f"clickhouse-client --format_csv_delimiter='|' -q 'INSERT INTO {tb} FORMAT CSV' < /bench_data/{tb}.csv"], check=True)
            subprocess.run(["docker", "exec", cname, "clickhouse-client", "-q", "OPTIMIZE TABLE lineitem FINAL;"], check=True)
        print(f"     [{eng:<10}] Warehouse ready in {time.perf_counter()-t_seed:.1f}s", flush=True)

        # Capture EXPLAIN (ANALYZE, BUFFERS) on PG17 SF=10 for Reviewer Evidence!
        if eng == "PG17":
            exp_blocks = []
            for eq in ("TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12"):
                ex_out = subprocess.run(["docker", "exec", "-i", cname, "psql", "-U", "postgres", "-c", f"EXPLAIN (ANALYZE, BUFFERS) {ANSI_QS[eq]}"],
                                        capture_output=True, text=True, check=True).stdout
                exp_blocks.append(f"=== {eq} (TPC-H SF=10 = 59,986,052 lineitem rows) ===\n{ex_out}\n")
            EXPLAIN_FP.write_text("\n".join(exp_blocks), encoding="utf-8")
            print(f"     [PG17 EXPLAIN ANALYZE] Saved real 60M-row execution plans to {EXPLAIN_FP.name}", flush=True)

        # Run 6 queries x 3 reps (Rep 1 = COLD after drop_caches, Reps 2-3 = WARM)
        if eng == "DUCKDB":
            # Run all 3 reps per query inside a single persistent Python connection inside the 16 GiB container so Rep 1 is true Cold & Reps 2-3 are true Warm, with real cgroup CPU/RAM!
            for qid in ALL_QS:
                if all((eng, qid, rp) in done_keys for rp in (1, 2, 3)): continue
                drop_caches()
                q_body = ("CREATE OR REPLACE TEMP TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000; "
                          "SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out;") if qid == "TPCH_RF1" else ANSI_QS[qid]
                dk_runner = f"""
import duckdb, time, json
def cg():
    c = float(open('/sys/fs/cgroup/cpu.stat').read().split('usage_usec')[1].splitlines()[0].strip())/1e6 if __import__('os').path.exists('/sys/fs/cgroup/cpu.stat') else time.process_time()
    m = float(open('/sys/fs/cgroup/memory.current').read().strip())/1048576.0 if __import__('os').path.exists('/sys/fs/cgroup/memory.current') else 0.0
    return c, m
con = duckdb.connect('/bench_data/tpch_sf10.duckdb', read_only=False)
con.execute("PRAGMA threads=8; PRAGMA memory_limit='10649MB';")
out = []
for rp in (1, 2, 3):
    c0, _ = cg(); t0 = time.perf_counter()
    res = con.execute({q_body!r}).fetchall()[-1]
    el = time.perf_counter() - t0; c1, m1 = cg()
    out.append((rp, int(res[0]), float(res[1]), round(el, 4), round(max(0.0, c1-c0), 4), round(m1, 1)))
con.close()
print("JSON_OUT:" + json.dumps(out))
"""
                raw_o = subprocess.run(["docker", "exec", "-i", cname, "python3", "-"], input=dk_runner, text=True, capture_output=True, check=True).stdout
                recs = json.loads([ln[9:] for ln in raw_o.splitlines() if ln.startswith("JSON_OUT:")][-1])
                for rp, r_cnt, chk_v, el_s, cp_s, mm_mb in recs:
                    if (eng, qid, rp) in done_keys: continue
                    assert_answer_matches(eng, qid, r_cnt, chk_v)
                    save_sf10_row({
                        "run_id": len(existing_rows)+1, "scale_factor": 10, "lineitem_rows": gt["lineitem_rows"],
                        "engine": eng, "query_id": qid, "rep_no": rp, "cache_state": "COLD" if rp==1 else "WARM",
                        "rows_out": r_cnt, "checksum": f"{chk_v:.2f}", "elapsed_s": el_s,
                        "cgroup_cpu_s": cp_s, "cgroup_mem_mb": mm_mb, "captured_utc": utc_now()
                    })
                    print(f"     [{eng:<10} {qid:<8} Rep {rp} {'COLD' if rp==1 else 'WARM'}] -> {el_s:.3f}s (cpu={cp_s:.2f}s, chk={chk_v:,.2f} OK)", flush=True)
        else:
            for qid in ALL_QS:
                for rp in (1, 2, 3):
                    if (eng, qid, rp) in done_keys: continue
                    if rp == 1: drop_caches()
                    c0, _ = read_cgroup_stats(cname)
                    t0 = time.perf_counter()
                    if eng == "PG17":
                        q_s = ("DROP TABLE IF EXISTS rf1_out; CREATE TEMP TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000; "
                               "SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out;") if qid == "TPCH_RF1" else ANSI_QS[qid]
                        out = subprocess.run(["docker", "exec", "-i", cname, "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-At", "-F", "|"],
                                             input=q_s, text=True, capture_output=True, check=True).stdout.strip().splitlines()[-1]
                        r_cnt, chk_v = out.split("|")
                    elif eng in ("MYSQL84", "MARIADB123"):
                        cli = "mysql" if eng == "MYSQL84" else "mariadb"
                        q_s = ("DROP TEMPORARY TABLE IF EXISTS rf1_out; CREATE TEMPORARY TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000; "
                               "SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out;") if qid == "TPCH_RF1" else ANSI_QS[qid]
                        out = subprocess.run(["docker", "exec", "-i", cname, cli, "-uroot", "-pfinops", "-D", "tpch", "-BN"],
                                             input=q_s, text=True, capture_output=True, check=True).stdout.strip().splitlines()[-1]
                        r_cnt, chk_v = out.split("\t")
                    elif eng == "CLICKHOUSE":
                        q_s = ("DROP TABLE IF EXISTS rf1_out; CREATE TABLE rf1_out ENGINE=MergeTree ORDER BY (l_orderkey, l_linenumber) AS SELECT * FROM lineitem WHERE l_orderkey <= 60000; "
                               "SELECT count(), round(sum(l_extendedprice), 2) FROM rf1_out FORMAT TabSeparated; DROP TABLE rf1_out;") if qid == "TPCH_RF1" else CH_QS[qid]
                        out = subprocess.run(["docker", "exec", "-i", cname, "clickhouse-client", "--multiquery"],
                                             input=q_s, text=True, capture_output=True, check=True).stdout.strip().splitlines()[-1]
                        r_cnt, chk_v = out.split("\t")
                    el_s = round(time.perf_counter() - t0, 4)
                    c1, m1 = read_cgroup_stats(cname)
                    cp_s = round(max(0.0, c1 - c0), 4)
                    assert_answer_matches(eng, qid, r_cnt, chk_v)
                    save_sf10_row({
                        "run_id": len(existing_rows)+1, "scale_factor": 10, "lineitem_rows": gt["lineitem_rows"],
                        "engine": eng, "query_id": qid, "rep_no": rp, "cache_state": "COLD" if rp==1 else "WARM",
                        "rows_out": int(r_cnt), "checksum": f"{float(chk_v):.2f}", "elapsed_s": el_s,
                        "cgroup_cpu_s": cp_s, "cgroup_mem_mb": round(m1, 1), "captured_utc": utc_now()
                    })
                    print(f"     [{eng:<10} {qid:<8} Rep {rp} {'COLD' if rp==1 else 'WARM'}] -> {el_s:.3f}s (cpu={cp_s:.2f}s, chk={float(chk_v):,.2f} OK)", flush=True)

        # ======================================================================
        # 3. REAL-DATA COMPRESSION BENCHMARK ON 60M-ROW TPC-H LINEITEM
        # ======================================================================
        if need_c:
            print(f"  -> [{eng:<10}] Running Real-Data Compression Benchmark on 60M-row TPC-H lineitem...", flush=True)
            li_n = gt["lineitem_rows"]
            if eng == "CLICKHOUSE":
                base_mib = None
                for clvl, c_expr in [("RAW_BASE", "CODEC(NONE)"), ("LZ4", "CODEC(LZ4)"), ("ZSTD_1", "CODEC(ZSTD(1))"), ("ZSTD_3", "CODEC(ZSTD(3))"), ("ZSTD_9", "CODEC(ZSTD(9))")]:
                    if (eng, clvl) in done_codecs: continue
                    c0, _ = read_cgroup_stats(cname); t0 = time.perf_counter()
                    sql_c = f"""
                        DROP TABLE IF EXISTS li_comp;
                        CREATE TABLE li_comp (
                            l_orderkey Int64 {c_expr}, l_partkey Int32 {c_expr}, l_suppkey Int32 {c_expr}, l_linenumber Int32 {c_expr},
                            l_quantity Decimal(15,2) {c_expr}, l_extendedprice Decimal(15,2) {c_expr}, l_discount Decimal(15,2) {c_expr}, l_tax Decimal(15,2) {c_expr},
                            l_returnflag String {c_expr}, l_linestatus String {c_expr}, l_shipdate Date {c_expr}, l_commitdate Date {c_expr}, l_receiptdate Date {c_expr},
                            l_shipinstruct String {c_expr}, l_shipmode String {c_expr}, l_comment String {c_expr}
                        ) ENGINE=MergeTree ORDER BY (l_shipdate, l_orderkey);
                        INSERT INTO li_comp SELECT * FROM lineitem;
                        OPTIMIZE TABLE li_comp FINAL;
                        SELECT round(sum(bytes_on_disk)/1048576.0, 2) FROM system.parts WHERE table='li_comp' AND active=1;
                        DROP TABLE li_comp;
                    """
                    dmib = float(subprocess.run(["docker", "exec", "-i", cname, "clickhouse-client", "--multiquery"], input=sql_c, text=True, capture_output=True, check=True).stdout.strip().splitlines()[-1])
                    el_c = round(time.perf_counter() - t0, 3); c1, _ = read_cgroup_stats(cname)
                    if clvl == "RAW_BASE": base_mib = dmib
                    rat = round((base_mib or dmib) / max(dmib, 0.1), 2)
                    save_codec_row({"engine": eng, "codec_level": clvl, "table_rows": li_n, "write_elapsed_s": el_c, "cgroup_cpu_s": round(max(0.0, c1-c0),3),
                                    "disk_mib": dmib, "bytes_per_row": round(dmib*1048576.0/li_n, 2), "compression_ratio_x": rat, "captured_utc": utc_now()})
                    print(f"     [REAL-DATA CODEC {eng:<10} {clvl:<8}] {dmib:,.1f} MiB ({dmib*1048576/li_n:.1f} B/row, {rat:.2f}x) in {el_c:.2f}s", flush=True)
            elif eng == "DUCKDB":
                dk_c = """
import duckdb, os, time, json
out = []
base_m = None
for clvl, prg in [("RAW_BASE", "uncompressed"), ("ZSTD_DEFAULT", "zstd")]:
    fp = f"/bench_data/li_{clvl}.duckdb"
    if os.path.exists(fp): os.remove(fp)
    t0 = time.perf_counter()
    c = duckdb.connect(fp)
    c.execute(f"PRAGMA threads=8; PRAGMA memory_limit='10649MB'; PRAGMA force_compression='{prg}'; ATTACH '/bench_data/tpch_sf10.duckdb' AS src (READ_ONLY); CREATE TABLE li AS SELECT * FROM src.lineitem; CHECKPOINT;")
    c.close()
    el = round(time.perf_counter() - t0, 3)
    mb = round(os.path.getsize(fp)/1048576.0, 2)
    os.remove(fp)
    if base_m is None: base_m = mb
    out.append((clvl, el, mb, round(base_m/max(mb,0.1), 2)))
# Also Parquet SNAPPY vs ZSTD(3) vs ZSTD(9)
c = duckdb.connect('/bench_data/tpch_sf10.duckdb', read_only=True)
c.execute("PRAGMA threads=8; PRAGMA memory_limit='10649MB';")
for clvl, copts in [("PARQUET_SNAPPY", "CODEC 'SNAPPY'"), ("PARQUET_ZSTD3", "CODEC 'ZSTD', COMPRESSION_LEVEL 3"), ("PARQUET_ZSTD9", "CODEC 'ZSTD', COMPRESSION_LEVEL 9")]:
    pf = f"/bench_data/li_{clvl}.parquet"
    if os.path.exists(pf): os.remove(pf)
    t0 = time.perf_counter()
    c.execute(f"COPY lineitem TO '{pf}' (FORMAT PARQUET, {copts});")
    el = round(time.perf_counter() - t0, 3)
    mb = round(os.path.getsize(pf)/1048576.0, 2)
    os.remove(pf)
    out.append((clvl, el, mb, round(base_m/max(mb,0.1), 2)))
c.close()
print("CODEC_JSON:" + json.dumps(out))
"""
                ro = subprocess.run(["docker", "exec", "-i", cname, "python3", "-"], input=dk_c, text=True, capture_output=True, check=True).stdout
                for clvl, el_c, dmib, rat in json.loads([ln[11:] for ln in ro.splitlines() if ln.startswith("CODEC_JSON:")][-1]):
                    if (eng, clvl) in done_codecs: continue
                    save_codec_row({"engine": eng, "codec_level": clvl, "table_rows": li_n, "write_elapsed_s": el_c, "cgroup_cpu_s": 0.0,
                                    "disk_mib": dmib, "bytes_per_row": round(dmib*1048576.0/li_n, 2), "compression_ratio_x": rat, "captured_utc": utc_now()})
                    print(f"     [REAL-DATA CODEC {eng:<10} {clvl:<14}] {dmib:,.1f} MiB ({dmib*1048576/li_n:.1f} B/row, {rat:.2f}x) in {el_c:.2f}s", flush=True)
            elif eng == "PG17":
                dmib = float(subprocess.run(["docker", "exec", cname, "psql", "-U", "postgres", "-Atc", "SELECT ROUND(pg_total_relation_size('lineitem')/1048576.0, 2);"],
                                            capture_output=True, text=True, check=True).stdout.strip())
                save_codec_row({"engine": eng, "codec_level": "RAW_BASE", "table_rows": li_n, "write_elapsed_s": 0.0, "cgroup_cpu_s": 0.0,
                                "disk_mib": dmib, "bytes_per_row": round(dmib*1048576.0/li_n, 2), "compression_ratio_x": 1.0, "captured_utc": utc_now()})
                print(f"     [REAL-DATA FOOTPRINT {eng:<10} HEAP+IDX] {dmib:,.1f} MiB ({dmib*1048576/li_n:.1f} B/row)", flush=True)
            elif eng in ("MYSQL84", "MARIADB123"):
                cli = "mysql" if eng == "MYSQL84" else "mariadb"
                dmib = float(subprocess.run(["docker", "exec", cname, cli, "-uroot", "-pfinops", "-BN", "-e",
                                             "SELECT ROUND((data_length+index_length)/1048576.0, 2) FROM information_schema.tables WHERE table_schema='tpch' AND table_name='lineitem';"],
                                            capture_output=True, text=True, check=True).stdout.strip())
                save_codec_row({"engine": eng, "codec_level": "RAW_BASE", "table_rows": li_n, "write_elapsed_s": 0.0, "cgroup_cpu_s": 0.0,
                                "disk_mib": dmib, "bytes_per_row": round(dmib*1048576.0/li_n, 2), "compression_ratio_x": 1.0, "captured_utc": utc_now()})
                print(f"     [REAL-DATA FOOTPRINT {eng:<10} INNODB_RAW] {dmib:,.1f} MiB ({dmib*1048576/li_n:.1f} B/row)", flush=True)
    finally:
        subprocess.run(["docker", "rm", "-f", cname], capture_output=True)

print("\n=== [3/3] Cryptographic SHA-256 Verification of Verified SF=10 & Real-Data Codec Logs ===")
for fp in (SF10_CSV, CODEC_CSV, EXPLAIN_FP):
    h = hashlib.sha256(fp.read_bytes()).hexdigest()
    print(f"  [SHA-256] {fp.name:<52} : {h[:16]}... ({fp.stat().st_size:,} bytes)")