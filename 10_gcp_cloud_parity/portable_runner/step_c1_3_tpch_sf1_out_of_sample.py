import os
import csv, datetime, hashlib, json, random, shutil, subprocess, sys, time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

V2        = Path(os.environ.get("FINOPS_ROOT", "/mnt/pd_ssd/finops_workspace"))
STACK_DIR = Path(os.environ.get("FINOPS_STACK_DIR", str(V2 / "portable_runner")))
RAW_OUT   = V2 / "07_experiments_v2/raw_logs_5engines_oss"
RAW_OUT.mkdir(parents=True, exist_ok=True)

COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
TPCH_DIR  = Path(os.environ.get("FINOPS_LAKE_DIR", "/mnt/pd_ssd/finops_data_lake") + "/tpch_sf1")
TPCH_DIR.mkdir(parents=True, exist_ok=True)
PASS      = "FinOps2026_Bench"

MAN         = json.loads(MAN_PATH.read_text(encoding="utf-8"))
PY_BASE_IMG = MAN["locked_images"]["py_base"]["locked_digest_ref"]

CSV_OUT = RAW_OUT / "telemetry_onprem_tpch_sf1_5engines_150runs.csv"
GT_FILE = TPCH_DIR / "ground_truth_tpch_sf1.json"

def dec2(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def compose_cmd(args: list, check: bool = True):
    r = subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"compose {args} failed:\n{r.stderr}\n{r.stdout}")
    return r

def stop_all():
    for p in ["pg17", "mysql84", "mariadb_plsql", "clickhouse", "duckdb"]:
        compose_cmd(["--profile", p, "stop"], check=False)

def flush_os_page_cache():
    subprocess.run(
        ["docker", "run", "--rm", "--privileged", PY_BASE_IMG, "sh", "-c", "sync && echo 3 > /proc/sys/vm/drop_caches"],
        check=True, capture_output=True
    )

def reclaim_vhdx_blocks():
    subprocess.run(
        ["docker", "run", "--rm", "--privileged", "--pid=host", PY_BASE_IMG, "nsenter", "-t", "1", "-m", "-u", "-n", "-i", "fstrim", "-av"],
        check=False, capture_output=True
    )

def dexec(cname: str, cmd: list, stdin_txt: str = None, check: bool = True) -> str:
    r = subprocess.run(["docker", "exec", "-i", cname] + cmd, input=stdin_txt, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"exec {cname} failed:\n{r.stderr}\n{r.stdout}")
    return r.stdout.strip()

def wait_ready(prof: str, cname: str):
    for _ in range(90):
        isp = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", cname], capture_output=True, text=True)
        if isp.returncode == 0 and isp.stdout.strip().lower() != "true":
            lg = subprocess.run(["docker", "logs", "--tail", "25", cname], capture_output=True, text=True)
            raise RuntimeError(f"Container {cname} exited:\n{lg.stdout}\n{lg.stderr}")
        try:
            if prof == "pg17":
                dexec(cname, ["env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atc", "SELECT 1;"])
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

def read_cgroup_snapshot(cname: str) -> dict:
    raw = dexec(
        cname,
        [
            "sh", "-c",
            "cat /sys/fs/cgroup/cpu.stat 2>/dev/null; echo '===SEP==='; "
            "cat /sys/fs/cgroup/memory.current 2>/dev/null; echo '===SEP==='; "
            "cat /sys/fs/cgroup/io.stat 2>/dev/null; true"
        ]
    )
    parts = raw.split("===SEP===")
    cpu_txt = parts[0].strip() if len(parts) > 0 else ""
    mem_txt = parts[1].strip() if len(parts) > 1 else ""
    io_txt  = parts[2].strip() if len(parts) > 2 else ""

    cpu_usec = 0
    for ln in cpu_txt.splitlines():
        toks = ln.split()
        if len(toks) >= 2 and toks[0] == "usage_usec":
            cpu_usec = int(toks[1])
            break

    mem_bytes = 0
    for ln in mem_txt.splitlines():
        s = ln.strip()
        if s.isdigit():
            mem_bytes = int(s)
            break

    rbytes = 0
    wbytes = 0
    for ln in io_txt.splitlines():
        for tok in ln.split():
            if tok.startswith("rbytes="):
                rbytes += int(tok.split("=", 1)[1])
            elif tok.startswith("wbytes="):
                wbytes += int(tok.split("=", 1)[1])

    return {"cpu_usec": cpu_usec, "mem_bytes": mem_bytes, "rbytes": rbytes, "wbytes": wbytes}

def ensure_tpch_sf1_files():
    req_tbls = ["region", "nation", "supplier", "customer", "orders", "lineitem"]
    if GT_FILE.exists() and all((TPCH_DIR / f"{t}.tbl").exists() and (TPCH_DIR / f"{t}.tbl").stat().st_size > 0 for t in req_tbls):
        print("=== [TPC-H CHECK] Official TPC-H SF=1 Pipe-Delimited Files & Ground Truth Ready! ===", flush=True)
        return json.loads(GT_FILE.read_text(encoding="utf-8"))

    print("=== [STEP C1.3A] Generating Official TPC-H SF=1 (6,001,215 lineitem rows) via Locked DuckDB dbgen ===", flush=True)
    gen_script = TPCH_DIR / "_gen_tpch_sf1.py"
    gen_script.write_text("""import duckdb, json
from decimal import Decimal, ROUND_HALF_UP

def d2(v):
    return str(Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

con = duckdb.connect(":memory:")
con.execute("SET memory_limit='16GiB'; SET threads=8;")
try:
    con.execute("LOAD tpch;")
except Exception:
    con.execute("INSTALL tpch; LOAD tpch;")

con.execute("CALL dbgen(sf=1);")
tbls = ["region", "nation", "supplier", "customer", "orders", "lineitem"]
counts = {}
for t in tbls:
    cnt = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    counts[t] = int(cnt)
    con.execute(f"COPY {t} TO '/mnt/tpch_rw/{t}.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);")
    print(f"  -> Exported {t}.tbl ({cnt:,} rows)", flush=True)

# Re-load into exact DECIMAL(12,2) schema so 3-way product precision is 36 <= 38 (scale=6 exact)
con.execute("DROP TABLE lineitem;")
con.execute("CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey BIGINT, l_suppkey BIGINT, l_linenumber INT, l_quantity DECIMAL(12,2), l_extendedprice DECIMAL(12,2), l_discount DECIMAL(12,2), l_tax DECIMAL(12,2), l_returnflag VARCHAR, l_linestatus VARCHAR, l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR, l_shipmode VARCHAR, l_comment VARCHAR);")
con.execute("COPY lineitem FROM '/mnt/tpch_rw/lineitem.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);")

q1_c, q1_s = con.execute('''
    SELECT COUNT(*), ROUND(SUM(sum_charge), 2) FROM (
      SELECT l_returnflag, l_linestatus,
             SUM(l_quantity) AS sum_qty,
             SUM(l_extendedprice) AS sum_base_price,
             SUM(l_extendedprice * (1.00::DECIMAL(12,2) - l_discount)) AS sum_disc_price,
             SUM(l_extendedprice * (1.00::DECIMAL(12,2) - l_discount) * (1.00::DECIMAL(12,2) + l_tax)) AS sum_charge,
             COUNT(*) AS count_order
      FROM lineitem WHERE l_shipdate <= DATE '1998-09-02'
      GROUP BY l_returnflag, l_linestatus
    ) t
''').fetchone()

q3_c, q3_s = con.execute('''
    SELECT COUNT(*), ROUND(SUM(revenue), 2) FROM (
      SELECT l_orderkey, SUM(l_extendedprice * (1.00::DECIMAL(12,2) - l_discount)) AS revenue, o_orderdate, o_shippriority
      FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey
      WHERE c_mktsegment = 'BUILDING' AND o_orderdate < DATE '1995-03-15' AND l_shipdate > DATE '1995-03-15'
      GROUP BY l_orderkey, o_orderdate, o_shippriority
      ORDER BY revenue DESC, o_orderdate ASC, l_orderkey ASC LIMIT 10
    ) t
''').fetchone()

q5_c, q5_s = con.execute('''
    SELECT COUNT(*), ROUND(SUM(revenue), 2) FROM (
      SELECT n_name, SUM(l_extendedprice * (1.00::DECIMAL(12,2) - l_discount)) AS revenue
      FROM customer
      JOIN orders ON c_custkey = o_custkey
      JOIN lineitem ON l_orderkey = o_orderkey
      JOIN supplier ON l_suppkey = s_suppkey
      JOIN nation ON s_nationkey = n_nationkey
      JOIN region ON n_regionkey = r_regionkey
      WHERE c_nationkey = s_nationkey AND r_name = 'ASIA'
        AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01'
      GROUP BY n_name
    ) t
''').fetchone()

q6_c, q6_s = con.execute('''
    SELECT 1, ROUND(SUM(l_extendedprice * l_discount), 2)
    FROM lineitem
    WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01'
      AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24
''').fetchone()

q12_c, q12_s = con.execute('''
    SELECT COUNT(*), ROUND(SUM(high_cnt + low_cnt), 2) FROM (
      SELECT l_shipmode,
             SUM(CASE WHEN o_orderpriority IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS high_cnt,
             SUM(CASE WHEN o_orderpriority NOT IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS low_cnt
      FROM orders JOIN lineitem ON o_orderkey = l_orderkey
      WHERE l_shipmode IN ('MAIL', 'SHIP')
        AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate
        AND l_receiptdate >= DATE '1994-01-01' AND l_receiptdate < DATE '1995-01-01'
      GROUP BY l_shipmode
    ) t
''').fetchone()

rf1_c, rf1_s = con.execute('''
    SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM lineitem WHERE l_orderkey <= 60000
''').fetchone()

gt = {
    "scale_factor": 1,
    "table_counts": counts,
    "TPCH_Q1":  {"rows_out": int(q1_c),  "checksum": d2(q1_s)},
    "TPCH_Q3":  {"rows_out": int(q3_c),  "checksum": d2(q3_s)},
    "TPCH_Q5":  {"rows_out": int(q5_c),  "checksum": d2(q5_s)},
    "TPCH_Q6":  {"rows_out": int(q6_c),  "checksum": d2(q6_s)},
    "TPCH_Q12": {"rows_out": int(q12_c), "checksum": d2(q12_s)},
    "TPCH_RF1": {"rows_out": int(rf1_c), "checksum": d2(rf1_s)},
}
with open("/mnt/tpch_rw/ground_truth_tpch_sf1.json", "w", encoding="utf-8") as f:
    json.dump(gt, f, indent=2)
""", encoding="utf-8", newline="\n")

    r = subprocess.run(
        [
            "docker", "run", "--rm", "--dns", "1.1.1.1", "--dns", "8.8.8.8",
            "-v", f"{os.environ.get('FINOPS_LAKE_DIR', '/mnt/pd_ssd/finops_data_lake')}/tpch_sf1:/mnt/tpch_rw:rw",
            "finops/duckdb-locked:v2", "python3", "/mnt/tpch_rw/_gen_tpch_sf1.py"
        ],
        capture_output=True, text=True
    )
    if r.returncode != 0:
        raise RuntimeError(f"TPC-H dbgen failed:\nSTDOUT: {r.stdout}\nSTDERR: {r.stderr}")
    for ln in r.stdout.strip().splitlines():
        print(ln, flush=True)
    assert GT_FILE.exists(), "ground_truth_tpch_sf1.json was not written!"
    gt = json.loads(GT_FILE.read_text(encoding="utf-8"))
    print("  [OK] TPC-H SF=1 Ground Truth:", json.dumps(gt), flush=True)
    return gt

def seed_tpch_engine(eng: str, gt: dict):
    exp_li = gt["table_counts"]["lineitem"]
    if eng == "PG17":
        dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atq"],
              stdin_txt="DROP DATABASE IF EXISTS finops_tpch;\nCREATE DATABASE finops_tpch;\n")
        ddl = """
        CREATE TABLE region (r_regionkey INT PRIMARY KEY, r_name VARCHAR(25), r_comment VARCHAR(152));
        CREATE TABLE nation (n_nationkey INT PRIMARY KEY, n_name VARCHAR(25), n_regionkey INT, n_comment VARCHAR(152));
        CREATE TABLE supplier (s_suppkey BIGINT PRIMARY KEY, s_name VARCHAR(25), s_address VARCHAR(40), s_nationkey INT, s_phone VARCHAR(15), s_acctbal NUMERIC(12,2), s_comment VARCHAR(101));
        CREATE TABLE customer (c_custkey BIGINT PRIMARY KEY, c_name VARCHAR(25), c_address VARCHAR(40), c_nationkey INT, c_phone VARCHAR(15), c_acctbal NUMERIC(12,2), c_mktsegment VARCHAR(10), c_comment VARCHAR(117));
        CREATE TABLE orders (o_orderkey BIGINT PRIMARY KEY, o_custkey BIGINT, o_orderstatus CHAR(1), o_totalprice NUMERIC(12,2), o_orderdate DATE, o_orderpriority VARCHAR(15), o_clerk VARCHAR(15), o_shippriority INT, o_comment VARCHAR(79));
        CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey BIGINT, l_suppkey BIGINT, l_linenumber INT, l_quantity NUMERIC(12,2), l_extendedprice NUMERIC(12,2), l_discount NUMERIC(12,2), l_tax NUMERIC(12,2), l_returnflag CHAR(1), l_linestatus CHAR(1), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(25), l_shipmode VARCHAR(10), l_comment VARCHAR(44), PRIMARY KEY (l_orderkey, l_linenumber));
        COPY region   FROM '/mnt/lake/tpch_sf1/region.tbl'   WITH (FORMAT CSV, DELIMITER '|');
        COPY nation   FROM '/mnt/lake/tpch_sf1/nation.tbl'   WITH (FORMAT CSV, DELIMITER '|');
        COPY supplier FROM '/mnt/lake/tpch_sf1/supplier.tbl' WITH (FORMAT CSV, DELIMITER '|');
        COPY customer FROM '/mnt/lake/tpch_sf1/customer.tbl' WITH (FORMAT CSV, DELIMITER '|');
        COPY orders   FROM '/mnt/lake/tpch_sf1/orders.tbl'   WITH (FORMAT CSV, DELIMITER '|');
        COPY lineitem FROM '/mnt/lake/tpch_sf1/lineitem.tbl' WITH (FORMAT CSV, DELIMITER '|');
        CREATE INDEX idx_o_cust ON orders(o_custkey);
        CREATE INDEX idx_o_date ON orders(o_orderdate);
        CREATE INDEX idx_l_ship ON lineitem(l_shipdate);
        CREATE INDEX idx_l_supp ON lineitem(l_suppkey);
        CREATE INDEX idx_l_rcpt ON lineitem(l_receiptdate);
        ALTER TABLE lineitem SET (parallel_workers = 4);
        ALTER TABLE orders SET (parallel_workers = 4);
        ANALYZE; CHECKPOINT;
        SELECT COUNT(*) FROM lineitem;
        """
        c = int(dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_tpch", "-Atq"], stdin_txt=ddl).splitlines()[-1])
        assert c == exp_li, f"PG17 TPC-H count mismatch: {c}"

    elif eng in ("MYSQL84", "MARIADB123"):
        cname = "finops_mariadb_plsql" if eng == "MARIADB123" else "finops_mysql84"
        cli   = "mariadb" if eng == "MARIADB123" else "mysql"
        ddl = """
        DROP DATABASE IF EXISTS finops_tpch;
        CREATE DATABASE finops_tpch;
        USE finops_tpch;
        CREATE TABLE region (r_regionkey INT PRIMARY KEY, r_name VARCHAR(25), r_comment VARCHAR(152)) ENGINE=InnoDB;
        CREATE TABLE nation (n_nationkey INT PRIMARY KEY, n_name VARCHAR(25), n_regionkey INT, n_comment VARCHAR(152)) ENGINE=InnoDB;
        CREATE TABLE supplier (s_suppkey BIGINT PRIMARY KEY, s_name VARCHAR(25), s_address VARCHAR(40), s_nationkey INT, s_phone VARCHAR(15), s_acctbal DECIMAL(12,2), s_comment VARCHAR(101), INDEX idx_s_nat(s_nationkey)) ENGINE=InnoDB;
        CREATE TABLE customer (c_custkey BIGINT PRIMARY KEY, c_name VARCHAR(25), c_address VARCHAR(40), c_nationkey INT, c_phone VARCHAR(15), c_acctbal DECIMAL(12,2), c_mktsegment VARCHAR(10), c_comment VARCHAR(117), INDEX idx_c_mkt(c_mktsegment), INDEX idx_c_nat(c_nationkey)) ENGINE=InnoDB;
        CREATE TABLE orders (o_orderkey BIGINT PRIMARY KEY, o_custkey BIGINT, o_orderstatus CHAR(1), o_totalprice DECIMAL(12,2), o_orderdate DATE, o_orderpriority VARCHAR(15), o_clerk VARCHAR(15), o_shippriority INT, o_comment VARCHAR(79), INDEX idx_o_cust(o_custkey), INDEX idx_o_date(o_orderdate)) ENGINE=InnoDB;
        CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey BIGINT, l_suppkey BIGINT, l_linenumber INT, l_quantity DECIMAL(12,2), l_extendedprice DECIMAL(12,2), l_discount DECIMAL(12,2), l_tax DECIMAL(12,2), l_returnflag CHAR(1), l_linestatus CHAR(1), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(25), l_shipmode VARCHAR(10), l_comment VARCHAR(44), PRIMARY KEY (l_orderkey, l_linenumber), INDEX idx_l_ship(l_shipdate), INDEX idx_l_supp(l_suppkey), INDEX idx_l_rcpt(l_receiptdate)) ENGINE=InnoDB;
        LOAD DATA INFILE '/mnt/lake/tpch_sf1/region.tbl'   INTO TABLE region   FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
        LOAD DATA INFILE '/mnt/lake/tpch_sf1/nation.tbl'   INTO TABLE nation   FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
        LOAD DATA INFILE '/mnt/lake/tpch_sf1/supplier.tbl' INTO TABLE supplier FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
        LOAD DATA INFILE '/mnt/lake/tpch_sf1/customer.tbl' INTO TABLE customer FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
        LOAD DATA INFILE '/mnt/lake/tpch_sf1/orders.tbl'   INTO TABLE orders   FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
        LOAD DATA INFILE '/mnt/lake/tpch_sf1/lineitem.tbl' INTO TABLE lineitem FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
        ANALYZE TABLE region, nation, supplier, customer, orders, lineitem;
        SELECT COUNT(*) FROM lineitem;
        """
        c = int(dexec(cname, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Ns"], stdin_txt=ddl).splitlines()[-1])
        assert c == exp_li, f"{eng} TPC-H count mismatch: {c}"

    elif eng == "CLICKHOUSE":
        ddl = """
        DROP DATABASE IF EXISTS finops_tpch;
        CREATE DATABASE finops_tpch;
        CREATE TABLE finops_tpch.region (r_regionkey Int32, r_name LowCardinality(String), r_comment String) ENGINE=MergeTree ORDER BY r_regionkey;
        CREATE TABLE finops_tpch.nation (n_nationkey Int32, n_name LowCardinality(String), n_regionkey Int32, n_comment String) ENGINE=MergeTree ORDER BY n_nationkey;
        CREATE TABLE finops_tpch.supplier (s_suppkey Int64, s_name String, s_address String, s_nationkey Int32, s_phone String, s_acctbal Decimal(12,2), s_comment String) ENGINE=MergeTree ORDER BY s_suppkey;
        CREATE TABLE finops_tpch.customer (c_custkey Int64, c_name String, c_address String, c_nationkey Int32, c_phone String, c_acctbal Decimal(12,2), c_mktsegment LowCardinality(String), c_comment String) ENGINE=MergeTree ORDER BY c_custkey;
        CREATE TABLE finops_tpch.orders (o_orderkey Int64, o_custkey Int64, o_orderstatus LowCardinality(String), o_totalprice Decimal(12,2), o_orderdate Date, o_orderpriority LowCardinality(String), o_clerk String, o_shippriority Int32, o_comment String) ENGINE=MergeTree ORDER BY (o_orderdate, o_orderkey);
        CREATE TABLE finops_tpch.lineitem (l_orderkey Int64, l_partkey Int64, l_suppkey Int64, l_linenumber Int32, l_quantity Decimal(12,2), l_extendedprice Decimal(12,2), l_discount Decimal(12,2), l_tax Decimal(12,2), l_returnflag LowCardinality(String), l_linestatus LowCardinality(String), l_shipdate Date, l_commitdate Date, l_receiptdate Date, l_shipinstruct LowCardinality(String), l_shipmode LowCardinality(String), l_comment String) ENGINE=MergeTree ORDER BY (l_shipdate, l_orderkey, l_linenumber);
        INSERT INTO finops_tpch.region   SELECT * FROM file('lake/tpch_sf1/region.tbl',   'CSV', 'r_regionkey Int32, r_name String, r_comment String') SETTINGS format_csv_delimiter='|';
        INSERT INTO finops_tpch.nation   SELECT * FROM file('lake/tpch_sf1/nation.tbl',   'CSV', 'n_nationkey Int32, n_name String, n_regionkey Int32, n_comment String') SETTINGS format_csv_delimiter='|';
        INSERT INTO finops_tpch.supplier SELECT * FROM file('lake/tpch_sf1/supplier.tbl', 'CSV', 's_suppkey Int64, s_name String, s_address String, s_nationkey Int32, s_phone String, s_acctbal Decimal(12,2), s_comment String') SETTINGS format_csv_delimiter='|';
        INSERT INTO finops_tpch.customer SELECT * FROM file('lake/tpch_sf1/customer.tbl', 'CSV', 'c_custkey Int64, c_name String, c_address String, c_nationkey Int32, c_phone String, c_acctbal Decimal(12,2), c_mktsegment String, c_comment String') SETTINGS format_csv_delimiter='|';
        INSERT INTO finops_tpch.orders   SELECT * FROM file('lake/tpch_sf1/orders.tbl',   'CSV', 'o_orderkey Int64, o_custkey Int64, o_orderstatus String, o_totalprice Decimal(12,2), o_orderdate Date, o_orderpriority String, o_clerk String, o_shippriority Int32, o_comment String') SETTINGS format_csv_delimiter='|';
        INSERT INTO finops_tpch.lineitem SELECT * FROM file('lake/tpch_sf1/lineitem.tbl', 'CSV', 'l_orderkey Int64, l_partkey Int64, l_suppkey Int64, l_linenumber Int32, l_quantity Decimal(12,2), l_extendedprice Decimal(12,2), l_discount Decimal(12,2), l_tax Decimal(12,2), l_returnflag String, l_linestatus String, l_shipdate Date, l_commitdate Date, l_receiptdate Date, l_shipinstruct String, l_shipmode String, l_comment String') SETTINGS format_csv_delimiter='|';
        OPTIMIZE TABLE finops_tpch.orders FINAL; OPTIMIZE TABLE finops_tpch.lineitem FINAL;
        SELECT toString(count()) FROM finops_tpch.lineitem;
        """
        c = int(dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "--multiquery"], stdin_txt=ddl).splitlines()[-1])
        assert c == exp_li, f"ClickHouse TPC-H count mismatch: {c}"

    elif eng == "DUCKDB":
        py_s = """
import duckdb, os
dbf = '/var/lib/duckdb/finops_tpch.duckdb'
for ext in ('', '.wal'):
    if os.path.exists(dbf + ext): os.remove(dbf + ext)
con = duckdb.connect(dbf)
con.execute("SET memory_limit='16GiB'; SET threads=8;")
con.execute("CREATE TABLE region (r_regionkey INT, r_name VARCHAR, r_comment VARCHAR); COPY region FROM '/mnt/lake/tpch_sf1/region.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);")
con.execute("CREATE TABLE nation (n_nationkey INT, n_name VARCHAR, n_regionkey INT, n_comment VARCHAR); COPY nation FROM '/mnt/lake/tpch_sf1/nation.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);")
con.execute("CREATE TABLE supplier (s_suppkey BIGINT, s_name VARCHAR, s_address VARCHAR, s_nationkey INT, s_phone VARCHAR, s_acctbal DECIMAL(12,2), s_comment VARCHAR); COPY supplier FROM '/mnt/lake/tpch_sf1/supplier.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);")
con.execute("CREATE TABLE customer (c_custkey BIGINT, c_name VARCHAR, c_address VARCHAR, c_nationkey INT, c_phone VARCHAR, c_acctbal DECIMAL(12,2), c_mktsegment VARCHAR, c_comment VARCHAR); COPY customer FROM '/mnt/lake/tpch_sf1/customer.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);")
con.execute("CREATE TABLE orders (o_orderkey BIGINT, o_custkey BIGINT, o_orderstatus VARCHAR, o_totalprice DECIMAL(12,2), o_orderdate DATE, o_orderpriority VARCHAR, o_clerk VARCHAR, o_shippriority INT, o_comment VARCHAR); COPY orders FROM '/mnt/lake/tpch_sf1/orders.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);")
con.execute("CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey BIGINT, l_suppkey BIGINT, l_linenumber INT, l_quantity DECIMAL(12,2), l_extendedprice DECIMAL(12,2), l_discount DECIMAL(12,2), l_tax DECIMAL(12,2), l_returnflag VARCHAR, l_linestatus VARCHAR, l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR, l_shipmode VARCHAR, l_comment VARCHAR); COPY lineitem FROM '/mnt/lake/tpch_sf1/lineitem.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);")
con.execute("CHECKPOINT;")
print(con.execute("SELECT COUNT(*) FROM lineitem").fetchone()[0])
con.close()
"""
        c = int(dexec("finops_duckdb", ["python3", "-"], stdin_txt=py_s).splitlines()[-1])
        assert c == exp_li, f"DuckDB TPC-H count mismatch: {c}"

def purge_tpch_engine(eng: str):
    if eng == "PG17":
        dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atqc", "DROP DATABASE IF EXISTS finops_tpch WITH (FORCE);"], check=False)
    elif eng == "MYSQL84":
        dexec("finops_mysql84", ["mysql", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "DROP DATABASE IF EXISTS finops_tpch WITH (FORCE);"], check=False)
    elif eng == "MARIADB123":
        dexec("finops_mariadb_plsql", ["mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "DROP DATABASE IF EXISTS finops_tpch WITH (FORCE);"], check=False)
    elif eng == "CLICKHOUSE":
        dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "-q", "DROP DATABASE IF EXISTS finops_tpch WITH (FORCE);"], check=False)
    elif eng == "DUCKDB":
        dexec("finops_duckdb", ["sh", "-c", "rm -f /var/lib/duckdb/finops_tpch.duckdb*"], check=False)

def run_tpch_query(eng: str, qid: str):
    # Pure 2-column ANSI SQL shared identically across PG17, MySQL 8.4, MariaDB 12.3, and DuckDB
    ansi_queries = {
        "TPCH_Q1": """
            SELECT COUNT(*), ROUND(SUM(sum_charge), 2) FROM (
              SELECT l_returnflag, l_linestatus,
                     SUM(l_quantity) AS sum_qty, SUM(l_extendedprice) AS sum_base_price,
                     SUM(l_extendedprice * (1.00 - l_discount)) AS sum_disc_price,
                     SUM(l_extendedprice * (1.00 - l_discount) * (1.00 + l_tax)) AS sum_charge,
                     COUNT(*) AS count_order
              FROM lineitem WHERE l_shipdate <= DATE '1998-09-02'
              GROUP BY l_returnflag, l_linestatus
            ) t
        """,
        "TPCH_Q3": """
            SELECT COUNT(*), ROUND(SUM(revenue), 2) FROM (
              SELECT l_orderkey, SUM(l_extendedprice * (1.00 - l_discount)) AS revenue, o_orderdate, o_shippriority
              FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey
              WHERE c_mktsegment = 'BUILDING' AND o_orderdate < DATE '1995-03-15' AND l_shipdate > DATE '1995-03-15'
              GROUP BY l_orderkey, o_orderdate, o_shippriority
              ORDER BY revenue DESC, o_orderdate ASC, l_orderkey ASC LIMIT 10
            ) t
        """,
        "TPCH_Q5": """
            SELECT COUNT(*), ROUND(SUM(revenue), 2) FROM (
              SELECT n_name, SUM(l_extendedprice * (1.00 - l_discount)) AS revenue
              FROM customer
              JOIN orders ON c_custkey = o_custkey
              JOIN lineitem ON l_orderkey = o_orderkey
              JOIN supplier ON l_suppkey = s_suppkey
              JOIN nation ON s_nationkey = n_nationkey
              JOIN region ON n_regionkey = r_regionkey
              WHERE c_nationkey = s_nationkey AND r_name = 'ASIA'
                AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01'
              GROUP BY n_name
            ) t
        """,
        "TPCH_Q6": """
            SELECT 1, ROUND(SUM(l_extendedprice * l_discount), 2)
            FROM lineitem
            WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01'
              AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24
        """,
        "TPCH_Q12": """
            SELECT COUNT(*), ROUND(SUM(high_cnt + low_cnt), 2) FROM (
              SELECT l_shipmode,
                     SUM(CASE WHEN o_orderpriority IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS high_cnt,
                     SUM(CASE WHEN o_orderpriority NOT IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS low_cnt
              FROM orders JOIN lineitem ON o_orderkey = l_orderkey
              WHERE l_shipmode IN ('MAIL', 'SHIP')
                AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate
                AND l_receiptdate >= DATE '1994-01-01' AND l_receiptdate < DATE '1995-01-01'
              GROUP BY l_shipmode
            ) t
        """,
        "TPCH_RF1": """
            DROP TABLE IF EXISTS rf1_out;
            CREATE TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000;
            SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out;
            DROP TABLE rf1_out;
        """,
    }

    if eng == "PG17":
        out = dexec(
            "finops_pg17",
            ["env", f"PGPASSWORD={PASS}", "psql", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_tpch", "-Atq", "-F", "|"],
            stdin_txt=f"SET max_parallel_workers_per_gather = 4;\n{ansi_queries[qid]};"
        ).splitlines()[-1]
        c, s = out.split("|")
        return int(c), dec2(s)

    if eng in ("MYSQL84", "MARIADB123"):
        cname = "finops_mariadb_plsql" if eng == "MARIADB123" else "finops_mysql84"
        cli   = "mariadb" if eng == "MARIADB123" else "mysql"
        out = dexec(
            cname,
            [cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Ns", "finops_tpch"],
            stdin_txt=f"{ansi_queries[qid]};"
        ).splitlines()[-1]
        c, s = out.split("\t")
        return int(c), dec2(s)

    if eng == "CLICKHOUSE":
        ch_queries = {
            "TPCH_Q1": """
                SELECT toString(count()), toString(round(sum(sum_charge), 2)) FROM (
                  SELECT l_returnflag, l_linestatus,
                         sum(l_quantity) AS sum_qty, sum(l_extendedprice) AS sum_base_price,
                         sum(toDecimal128(l_extendedprice,2) * (toDecimal128('1.00',2) - toDecimal128(l_discount,2))) AS sum_disc_price,
                         sum(toDecimal256(l_extendedprice,2) * (toDecimal256('1.00',2) - toDecimal256(l_discount,2)) * (toDecimal256('1.00',2) + toDecimal256(l_tax,2))) AS sum_charge,
                         count() AS count_order
                  FROM lineitem WHERE l_shipdate <= toDate('1998-09-02')
                  GROUP BY l_returnflag, l_linestatus
                ) SETTINGS max_threads=4 FORMAT TabSeparated;
            """,
            "TPCH_Q3": """
                SELECT toString(count()), toString(round(sum(revenue), 2)) FROM (
                  SELECT l.l_orderkey,
                         sum(toDecimal128(l.l_extendedprice,2) * (toDecimal128('1.00',2) - toDecimal128(l.l_discount,2))) AS revenue,
                         o.o_orderdate, o.o_shippriority
                  FROM customer c
                  INNER JOIN orders o ON c.c_custkey = o.o_custkey
                  INNER JOIN lineitem l ON l.l_orderkey = o.o_orderkey
                  WHERE c.c_mktsegment = 'BUILDING' AND o.o_orderdate < toDate('1995-03-15') AND l.l_shipdate > toDate('1995-03-15')
                  GROUP BY l.l_orderkey, o.o_orderdate, o.o_shippriority
                  ORDER BY revenue DESC, o.o_orderdate ASC, l.l_orderkey ASC LIMIT 10
                ) SETTINGS max_threads=4 FORMAT TabSeparated;
            """,
            "TPCH_Q5": """
                SELECT toString(count()), toString(round(sum(revenue), 2)) FROM (
                  SELECT n.n_name,
                         sum(toDecimal128(l.l_extendedprice,2) * (toDecimal128('1.00',2) - toDecimal128(l.l_discount,2))) AS revenue
                  FROM customer c
                  INNER JOIN orders o ON c.c_custkey = o.o_custkey
                  INNER JOIN lineitem l ON l.l_orderkey = o.o_orderkey
                  INNER JOIN supplier s ON l.l_suppkey = s.s_suppkey
                  INNER JOIN nation n ON s.s_nationkey = n.n_nationkey
                  INNER JOIN region r ON n.n_regionkey = r.r_regionkey
                  WHERE c.c_nationkey = s.s_nationkey AND r.r_name = 'ASIA'
                    AND o.o_orderdate >= toDate('1994-01-01') AND o.o_orderdate < toDate('1995-01-01')
                  GROUP BY n.n_name
                ) SETTINGS max_threads=4 FORMAT TabSeparated;
            """,
            "TPCH_Q6": """
                SELECT '1', toString(round(sum(toDecimal128(l_extendedprice,2) * toDecimal128(l_discount,2)), 2))
                FROM lineitem
                WHERE l_shipdate >= toDate('1994-01-01') AND l_shipdate < toDate('1995-01-01')
                  AND l_discount BETWEEN toDecimal64('0.05',2) AND toDecimal64('0.07',2) AND l_quantity < toDecimal64('24.00',2)
                SETTINGS max_threads=4 FORMAT TabSeparated;
            """,
            "TPCH_Q12": """
                SELECT toString(count()), toString(round(sum(high_cnt + low_cnt), 2)) FROM (
                  SELECT l.l_shipmode,
                         sum(multiIf(o.o_orderpriority IN ('1-URGENT', '2-HIGH'), 1, 0)) AS high_cnt,
                         sum(multiIf(o.o_orderpriority NOT IN ('1-URGENT', '2-HIGH'), 1, 0)) AS low_cnt
                  FROM orders o INNER JOIN lineitem l ON o.o_orderkey = l.l_orderkey
                  WHERE l.l_shipmode IN ('MAIL', 'SHIP')
                    AND l.l_commitdate < l.l_receiptdate AND l.l_shipdate < l.l_commitdate
                    AND l.l_receiptdate >= toDate('1994-01-01') AND l.l_receiptdate < toDate('1995-01-01')
                  GROUP BY l.l_shipmode
                ) SETTINGS max_threads=4 FORMAT TabSeparated;
            """,
            "TPCH_RF1": """
                DROP TABLE IF EXISTS rf1_out;
                CREATE TABLE rf1_out ENGINE=MergeTree ORDER BY (l_orderkey, l_linenumber) AS SELECT * FROM lineitem WHERE l_orderkey <= 60000;
                SELECT toString(count()), toString(round(sum(l_extendedprice), 2)) FROM rf1_out FORMAT TabSeparated;
                DROP TABLE rf1_out;
            """,
        }
        out = dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "-d", "finops_tpch", "--multiquery"], stdin_txt=ch_queries[qid]).splitlines()[-1]
        c, s = out.split("\t")
        return int(c), dec2(s)

    if eng == "DUCKDB":
        if qid == "TPCH_RF1":
            py_s = """
import duckdb
con = duckdb.connect('/var/lib/duckdb/finops_tpch.duckdb')
con.execute("SET memory_limit='16GiB'; SET threads=4;")
con.execute("CREATE OR REPLACE TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000;")
c, s = con.execute("SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out").fetchone()
con.execute("DROP TABLE IF EXISTS rf1_out;")
print(f"{c}|{s}")
con.close()
"""
        else:
            py_s = f"""
import duckdb
con = duckdb.connect('/var/lib/duckdb/finops_tpch.duckdb')
con.execute("SET memory_limit='16GiB'; SET threads=4;")
c, s = con.execute({ansi_queries[qid]!r}).fetchone()
print(f"{{c}}|{{s}}")
con.close()
"""
        c, s = dexec("finops_duckdb", ["python3", "-"], stdin_txt=py_s).splitlines()[-1].split("|")
        return int(c), dec2(s)

def main():
    gt = ensure_tpch_sf1_files()
    ENGINES = [
        ("PG17",       "pg17",          "finops_pg17"),
        ("MYSQL84",    "mysql84",       "finops_mysql84"),
        ("MARIADB123", "mariadb_plsql", "finops_mariadb_plsql"),
        ("CLICKHOUSE", "clickhouse",    "finops_clickhouse"),
        ("DUCKDB",     "duckdb",        "finops_duckdb"),
    ]
    QUERIES = ["TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"]
    FIELDS  = [
        "run_id", "env", "benchmark", "scale_rows", "engine", "rep_no", "query_id",
        "rows_out", "checksum", "elapsed_s", "cgroup_cpu_s", "cgroup_mem_mb",
        "blk_read_mb", "blk_write_mb", "captured_utc"
    ]

    done = set()
    next_id = 1
    if CSV_OUT.exists():
        with open(CSV_OUT, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done.add((r["engine"], int(r["rep_no"]), r["query_id"]))
                next_id = max(next_id, int(r["run_id"]) + 1)

    rng_eng = random.Random(20269901)
    eng_order = list(ENGINES)
    rng_eng.shuffle(eng_order)

    write_hdr = not CSV_OUT.exists()
    with open(CSV_OUT, "a", encoding="utf-8", newline="\n") as cf:
        wr = csv.DictWriter(cf, fieldnames=FIELDS)
        if write_hdr:
            wr.writeheader()

        for eng_name, prof, cname in eng_order:
            pending = [(rep, q) for rep in range(1, 6) for q in QUERIES if (eng_name, rep, q) not in done]
            if not pending:
                print(f"  [SKIP] {eng_name} TPC-H SF=1 already completed (30/30 runs).", flush=True)
                continue

            print(f"\n======================================================================", flush=True)
            print(f"=== [TPC-H SF=1 OUT-OF-SAMPLE: {eng_name}] Seeding 6,001,215 lineitems ===", flush=True)
            print(f"======================================================================", flush=True)
            stop_all()
            compose_cmd(["--profile", prof, "up", "-d"])
            wait_ready(prof, cname)
            t_s0 = time.perf_counter()
            seed_tpch_engine(eng_name, gt)
            print(f"  [SEEDED {eng_name}] Official TPC-H SF=1 loaded & indexed in {time.perf_counter()-t_s0:.1f}s", flush=True)

            for rep in range(1, 6):
                q_perm = list(QUERIES)
                random.Random(20269900 + rep * 17).shuffle(q_perm)
                for qid in q_perm:
                    if (eng_name, rep, qid) in done:
                        continue
                    flush_os_page_cache()
                    s0 = read_cgroup_snapshot(cname)
                    t0 = time.perf_counter()
                    rc, rs = run_tpch_query(eng_name, qid)
                    elap = time.perf_counter() - t0
                    s1 = read_cgroup_snapshot(cname)

                    exp_r = int(gt[qid]["rows_out"])
                    exp_s = dec2(gt[qid]["checksum"])
                    assert rc == exp_r and rs == exp_s, f"TPC-H Parity Fail {eng_name} {qid}: got ({rc}, {rs}) vs ({exp_r}, {exp_s})"

                    cpu_s = max(0.0, (s1["cpu_usec"] - s0["cpu_usec"]) / 1e6)
                    row = {
                        "run_id": next_id, "env": os.environ.get("FINOPS_ENV_TAG", "GCE_CLOUD_PDSSD"), "benchmark": "TPCH_SF1",
                        "scale_rows": gt["table_counts"]["lineitem"], "engine": eng_name,
                        "rep_no": rep, "query_id": qid, "rows_out": rc, "checksum": f"{rs:.2f}",
                        "elapsed_s": f"{elap:.4f}", "cgroup_cpu_s": f"{cpu_s:.4f}",
                        "cgroup_mem_mb": f"{s1['mem_bytes']/1048576.0:.2f}",
                        "blk_read_mb": f"{max(0.0,(s1['rbytes']-s0['rbytes'])/1048576.0):.2f}",
                        "blk_write_mb": f"{max(0.0,(s1['wbytes']-s0['wbytes'])/1048576.0):.2f}",
                        "captured_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }
                    wr.writerow(row); cf.flush()
                    done.add((eng_name, rep, qid))
                    print(f"  [TPC-H #{next_id:03d}/150 | Rep {rep}/5] {eng_name:<10} {qid:<8} -> {elap:7.4f}s (cpu={cpu_s:6.3f}s) | sum={rs:>15,.2f}", flush=True)
                    next_id += 1

            purge_tpch_engine(eng_name)
            stop_all()
            reclaim_vhdx_blocks()
            print(f"  [CLEANED {eng_name}] Purged finops_tpch & trimmed VHDX -> E:\\ Free = {shutil.disk_usage('/mnt/pd_ssd' if os.name != 'nt' else ('/mnt/pd_ssd' if os.name != 'nt' else 'E:\\')).free/(1024**3):.2f} GiB", flush=True)

    sha = hashlib.sha256(CSV_OUT.read_bytes()).hexdigest()
    (RAW_OUT / "tpch_sf1_sha256.txt").write_text(f"{sha}  {CSV_OUT.name}\n", encoding="utf-8", newline="\n")
    print(f"\n=== [STEP C1.3 COMPLETE: 150/150 TPC-H SF=1 OUT-OF-SAMPLE RUNS VERIFIED!] SHA-256 = {sha[:24]}... ===", flush=True)

if __name__ == "__main__":
    main()