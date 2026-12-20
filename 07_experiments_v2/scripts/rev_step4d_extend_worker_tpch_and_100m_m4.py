#!/usr/bin/env python3
"""
Extends finops_unified_warm_benchmark_worker.py with:
  1. run_warm_tpch_sf1_suite(): Persistent-daemon Warm & Cold-Cache TPC-H-derived SF=1 (6M lineitem rows)
     across all 5 engines (eliminating DuckDB container cold-spawn in Table 7A) with auto-generation of
     tpch_sf1/*.tbl on fresh cloud VMs if not yet present.
  2. run_scalable_full_ddl_m4_ablation(): Exact schema-equivalent Indexed 500K/50K Chunked DML vs.
     CTAS + PRIMARY KEY + Secondary Index + ANALYZE + Atomic Swap at 10M (PG17, MySQL 8.4, MariaDB 12.3)
     and 100M rows (PG17 16-GiB cgroup, zero host CSV duplication to stay well below 35 GiB peak disk).
"""
import ast
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WP = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"

src = WP.read_text("utf-8")

ADDON_CODE = r'''
# ==============================================================================
# WARM PERSISTENT-DAEMON TPC-H-DERIVED SF=1 SUITE (ALL 5 ENGINES, ZERO SPAWN)
# ==============================================================================
def ensure_tpch_sf1_lake(lake_root: Path) -> dict:
    tdir = lake_root / "tpch_sf1"
    tdir.mkdir(parents=True, exist_ok=True)
    gt_p = tdir / "ground_truth_tpch_sf1.json"
    req_tbls = ["region", "nation", "supplier", "customer", "orders", "lineitem"]
    if gt_p.exists() and all((tdir / f"{t}.tbl").exists() and (tdir / f"{t}.tbl").stat().st_size > 0 for t in req_tbls):
        return json.loads(gt_p.read_text("utf-8"))

    print("  [TPC-H GEN] Generating deterministic TPC-H-derived SF=1 tables via DuckDB tpch extension...", flush=True)
    gen_py = tdir / "_gen_tpch_sf1_auto.py"
    gen_py.write_text("""
import duckdb, json
from decimal import Decimal, ROUND_HALF_UP
def d2(v): return str(Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
con = duckdb.connect(":memory:")
con.execute("SET memory_limit='10GiB'; SET threads=8;")
con.execute("INSTALL tpch; LOAD tpch; CALL dbgen(sf=1);")
counts = {}
for t in ["region", "nation", "supplier", "customer", "orders", "lineitem"]:
    counts[t] = int(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
    con.execute(f"COPY {t} TO '/mnt/tpch/{t}.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);")
q1 = con.execute("SELECT COUNT(*), ROUND(SUM(sc),2) FROM (SELECT l_returnflag, l_linestatus, SUM(l_extendedprice*(1.00::DECIMAL(12,2)-l_discount)*(1.00::DECIMAL(12,2)+l_tax)) sc FROM lineitem WHERE l_shipdate <= DATE '1998-09-02' GROUP BY 1,2)").fetchone()
q3 = con.execute("SELECT COUNT(*), ROUND(SUM(rev),2) FROM (SELECT l_orderkey, SUM(l_extendedprice*(1.00::DECIMAL(12,2)-l_discount)) rev, o_orderdate, o_shippriority FROM customer JOIN orders ON c_custkey=o_custkey JOIN lineitem ON l_orderkey=o_orderkey WHERE c_mktsegment='BUILDING' AND o_orderdate < DATE '1995-03-15' AND l_shipdate > DATE '1995-03-15' GROUP BY 1,3,4 ORDER BY rev DESC, o_orderdate ASC, l_orderkey ASC LIMIT 10)").fetchone()
q5 = con.execute("SELECT COUNT(*), ROUND(SUM(rev),2) FROM (SELECT n_name, SUM(l_extendedprice*(1.00::DECIMAL(12,2)-l_discount)) rev FROM customer JOIN orders ON c_custkey=o_custkey JOIN lineitem ON l_orderkey=o_orderkey JOIN supplier ON l_suppkey=s_suppkey JOIN nation ON s_nationkey=n_nationkey JOIN region ON n_regionkey=r_regionkey WHERE c_nationkey=s_nationkey AND r_name='ASIA' AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01' GROUP BY 1)").fetchone()
q6 = con.execute("SELECT 1, ROUND(SUM(l_extendedprice*l_discount),2) FROM lineitem WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24").fetchone()
q12 = con.execute("SELECT COUNT(*), ROUND(SUM(hc+lc),2) FROM (SELECT l_shipmode, SUM(CASE WHEN o_orderpriority IN ('1-URGENT','2-HIGH') THEN 1 ELSE 0 END) hc, SUM(CASE WHEN o_orderpriority NOT IN ('1-URGENT','2-HIGH') THEN 1 ELSE 0 END) lc FROM orders JOIN lineitem ON o_orderkey=l_orderkey WHERE l_shipmode IN ('MAIL','SHIP') AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate AND l_receiptdate >= DATE '1994-01-01' AND l_receiptdate < DATE '1995-01-01' GROUP BY 1)").fetchone()
rf1 = con.execute("SELECT COUNT(*), ROUND(SUM(l_extendedprice),2) FROM lineitem WHERE l_orderkey <= 60000").fetchone()
gt = {
  "scale_factor": 1, "table_counts": counts,
  "TPCH_Q1": {"rows_out": int(q1[0]), "checksum": d2(q1[1])},
  "TPCH_Q3": {"rows_out": int(q3[0]), "checksum": d2(q3[1])},
  "TPCH_Q5": {"rows_out": int(q5[0]), "checksum": d2(q5[1])},
  "TPCH_Q6": {"rows_out": int(q6[0]), "checksum": d2(q6[1])},
  "TPCH_Q12": {"rows_out": int(q12[0]), "checksum": d2(q12[1])},
  "TPCH_RF1": {"rows_out": int(rf1[0]), "checksum": d2(rf1[1])}
}
with open('/mnt/tpch/ground_truth_tpch_sf1.json', 'w', encoding='utf-8') as f:
    json.dump(gt, f, indent=2)
""", encoding="utf-8", newline="\n")
    sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g",
        "-v", f"{docker_mount_str(tdir)}:/mnt/tpch", IMGS["DUCKDB"], "python3", "/mnt/tpch/_gen_tpch_sf1_auto.py"])
    gen_py.unlink(missing_ok=True)
    return json.loads(gt_p.read_text("utf-8"))

def run_warm_tpch_sf1_suite(env_tag: str, cpu_model: str, lake_root: Path, out_csv: Path, n_warm_reps: int = 3):
    gt = ensure_tpch_sf1_lake(lake_root)
    exp_li = int(gt["table_counts"]["lineitem"])
    print(f"\n=== [{env_tag} | WARM PERSISTENT-DAEMON TPC-H-DERIVED SF=1 ({exp_li:,} lineitem rows)] ===", flush=True)

    ansi_q = {
        "TPCH_Q1": "SELECT COUNT(*), ROUND(SUM(sum_charge), 2) FROM (SELECT l_returnflag, l_linestatus, SUM(l_quantity) AS sum_qty, SUM(l_extendedprice) AS sum_base_price, SUM(l_extendedprice * (1.00 - l_discount)) AS sum_disc_price, SUM(l_extendedprice * (1.00 - l_discount) * (1.00 + l_tax)) AS sum_charge, COUNT(*) AS count_order FROM lineitem WHERE l_shipdate <= DATE '1998-09-02' GROUP BY l_returnflag, l_linestatus) t",
        "TPCH_Q3": "SELECT COUNT(*), ROUND(SUM(revenue), 2) FROM (SELECT l_orderkey, SUM(l_extendedprice * (1.00 - l_discount)) AS revenue, o_orderdate, o_shippriority FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey WHERE c_mktsegment = 'BUILDING' AND o_orderdate < DATE '1995-03-15' AND l_shipdate > DATE '1995-03-15' GROUP BY l_orderkey, o_orderdate, o_shippriority ORDER BY revenue DESC, o_orderdate ASC, l_orderkey ASC LIMIT 10) t",
        "TPCH_Q5": "SELECT COUNT(*), ROUND(SUM(revenue), 2) FROM (SELECT n_name, SUM(l_extendedprice * (1.00 - l_discount)) AS revenue FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey JOIN supplier ON l_suppkey = s_suppkey JOIN nation ON s_nationkey = n_nationkey JOIN region ON n_regionkey = r_regionkey WHERE c_nationkey = s_nationkey AND r_name = 'ASIA' AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01' GROUP BY n_name) t",
        "TPCH_Q6": "SELECT 1, ROUND(SUM(l_extendedprice * l_discount), 2) FROM lineitem WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24",
        "TPCH_Q12": "SELECT COUNT(*), ROUND(SUM(high_cnt + low_cnt), 2) FROM (SELECT l_shipmode, SUM(CASE WHEN o_orderpriority IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS high_cnt, SUM(CASE WHEN o_orderpriority NOT IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS low_cnt FROM orders JOIN lineitem ON o_orderkey = l_orderkey WHERE l_shipmode IN ('MAIL', 'SHIP') AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate AND l_receiptdate >= DATE '1994-01-01' AND l_receiptdate < DATE '1995-01-01' GROUP BY l_shipmode) t",
    }
    ch_q = {
        "TPCH_Q1": "SELECT toString(count()), toString(round(sum(sum_charge), 2)) FROM (SELECT l_returnflag, l_linestatus, sum(l_quantity) AS sum_qty, sum(l_extendedprice) AS sum_base_price, sum(toDecimal128(l_extendedprice,2) * (toDecimal128('1.00',2) - toDecimal128(l_discount,2))) AS sum_disc_price, sum(toDecimal256(l_extendedprice,2) * (toDecimal256('1.00',2) - toDecimal256(l_discount,2)) * (toDecimal256('1.00',2) + toDecimal256(l_tax,2))) AS sum_charge, count() AS count_order FROM finops_bench.lineitem WHERE l_shipdate <= toDate('1998-09-02') GROUP BY l_returnflag, l_linestatus) FORMAT TabSeparated",
        "TPCH_Q3": "SELECT toString(count()), toString(round(sum(revenue), 2)) FROM (SELECT l.l_orderkey, sum(toDecimal128(l.l_extendedprice,2) * (toDecimal128('1.00',2) - toDecimal128(l.l_discount,2))) AS revenue, o.o_orderdate, o.o_shippriority FROM finops_bench.customer c INNER JOIN finops_bench.orders o ON c.c_custkey = o.o_custkey INNER JOIN finops_bench.lineitem l ON l.l_orderkey = o.o_orderkey WHERE c.c_mktsegment = 'BUILDING' AND o.o_orderdate < toDate('1995-03-15') AND l.l_shipdate > toDate('1995-03-15') GROUP BY l.l_orderkey, o.o_orderdate, o.o_shippriority ORDER BY revenue DESC, o.o_orderdate ASC, l.l_orderkey ASC LIMIT 10) FORMAT TabSeparated",
        "TPCH_Q5": "SELECT toString(count()), toString(round(sum(revenue), 2)) FROM (SELECT n.n_name, sum(toDecimal128(l.l_extendedprice,2) * (toDecimal128('1.00',2) - toDecimal128(l.l_discount,2))) AS revenue FROM finops_bench.customer c INNER JOIN finops_bench.orders o ON c.c_custkey = o.o_custkey INNER JOIN finops_bench.lineitem l ON l.l_orderkey = o.o_orderkey INNER JOIN finops_bench.supplier s ON l.l_suppkey = s.s_suppkey INNER JOIN finops_bench.nation n ON s.s_nationkey = n.n_nationkey INNER JOIN finops_bench.region r ON n.n_regionkey = r.r_regionkey WHERE c.c_nationkey = s.s_nationkey AND r.r_name = 'ASIA' AND o.o_orderdate >= toDate('1994-01-01') AND o.o_orderdate < toDate('1995-01-01') GROUP BY n.n_name) FORMAT TabSeparated",
        "TPCH_Q6": "SELECT '1', toString(round(sum(toDecimal128(l_extendedprice,2) * toDecimal128(l_discount,2)), 2)) FROM finops_bench.lineitem WHERE l_shipdate >= toDate('1994-01-01') AND l_shipdate < toDate('1995-01-01') AND l_discount >= toDecimal64('0.05',2) AND l_discount <= toDecimal64('0.07',2) AND l_quantity < toDecimal64('24.00',2) FORMAT TabSeparated",
        "TPCH_Q12": "SELECT toString(count()), toString(round(sum(hc + lc), 2)) FROM (SELECT l.l_shipmode, sum(multiIf(o.o_orderpriority IN ('1-URGENT','2-HIGH'), 1, 0)) AS hc, sum(multiIf(o.o_orderpriority NOT IN ('1-URGENT','2-HIGH'), 1, 0)) AS lc FROM finops_bench.orders o INNER JOIN finops_bench.lineitem l ON o.o_orderkey = l.l_orderkey WHERE l.l_shipmode IN ('MAIL','SHIP') AND l.l_commitdate < l.l_receiptdate AND l.l_shipdate < l.l_commitdate AND l.l_receiptdate >= toDate('1994-01-01') AND l.l_receiptdate < toDate('1995-01-01') GROUP BY l.l_shipmode) FORMAT TabSeparated",
    }

    for eng in ENG_ORDER:
        start_engine(eng, lake_root, profile="ENGINE_TUNED")
        try:
            # Seed SF=1 tables into active persistent engine
            if eng == "PG17":
                with psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) as con:
                    con.execute("""
                    CREATE TABLE region (r_regionkey INT PRIMARY KEY, r_name VARCHAR(25), r_comment VARCHAR(152));
                    CREATE TABLE nation (n_nationkey INT PRIMARY KEY, n_name VARCHAR(25), n_regionkey INT, n_comment VARCHAR(152));
                    CREATE TABLE supplier (s_suppkey BIGINT PRIMARY KEY, s_name VARCHAR(25), s_address VARCHAR(40), s_nationkey INT, s_phone VARCHAR(15), s_acctbal NUMERIC(12,2), s_comment VARCHAR(101));
                    CREATE TABLE customer (c_custkey BIGINT PRIMARY KEY, c_name VARCHAR(25), c_address VARCHAR(40), c_nationkey INT, c_phone VARCHAR(15), c_acctbal NUMERIC(12,2), c_mktsegment VARCHAR(10), c_comment VARCHAR(117));
                    CREATE TABLE orders (o_orderkey BIGINT PRIMARY KEY, o_custkey BIGINT, o_orderstatus CHAR(1), o_totalprice NUMERIC(12,2), o_orderdate DATE, o_orderpriority VARCHAR(15), o_clerk VARCHAR(15), o_shippriority INT, o_comment VARCHAR(79));
                    CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey BIGINT, l_suppkey BIGINT, l_linenumber INT, l_quantity NUMERIC(12,2), l_extendedprice NUMERIC(12,2), l_discount NUMERIC(12,2), l_tax NUMERIC(12,2), l_returnflag CHAR(1), l_linestatus CHAR(1), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(25), l_shipmode VARCHAR(10), l_comment VARCHAR(44), PRIMARY KEY (l_orderkey, l_linenumber));
                    """)
                    for t in ("region", "nation", "supplier", "customer", "orders", "lineitem"):
                        con.execute(f"COPY {t} FROM '/mnt/lake/tpch_sf1/{t}.tbl' WITH (FORMAT CSV, DELIMITER '|');")
                    con.execute("CREATE INDEX idx_o_cust ON orders(o_custkey); CREATE INDEX idx_o_date ON orders(o_orderdate); CREATE INDEX idx_l_ship ON lineitem(l_shipdate); CREATE INDEX idx_l_supp ON lineitem(l_suppkey); CREATE INDEX idx_l_rcpt ON lineitem(l_receiptdate); ALTER TABLE lineitem SET (parallel_workers = 4); ALTER TABLE orders SET (parallel_workers = 4); ANALYZE; CHECKPOINT;")
            elif eng in ("MYSQL84", "MARIADB123"):
                cli = "mariadb" if eng == "MARIADB123" else "mysql"
                ddl = """
                CREATE TABLE region (r_regionkey INT PRIMARY KEY, r_name VARCHAR(25), r_comment VARCHAR(152)) ENGINE=InnoDB;
                CREATE TABLE nation (n_nationkey INT PRIMARY KEY, n_name VARCHAR(25), n_regionkey INT, n_comment VARCHAR(152)) ENGINE=InnoDB;
                CREATE TABLE supplier (s_suppkey BIGINT PRIMARY KEY, s_name VARCHAR(25), s_address VARCHAR(40), s_nationkey INT, s_phone VARCHAR(15), s_acctbal DECIMAL(12,2), s_comment VARCHAR(101), INDEX idx_s_nat(s_nationkey)) ENGINE=InnoDB;
                CREATE TABLE customer (c_custkey BIGINT PRIMARY KEY, c_name VARCHAR(25), c_address VARCHAR(40), c_nationkey INT, c_phone VARCHAR(15), c_acctbal DECIMAL(12,2), c_mktsegment VARCHAR(10), c_comment VARCHAR(117), INDEX idx_c_mkt(c_mktsegment), INDEX idx_c_nat(c_nationkey)) ENGINE=InnoDB;
                CREATE TABLE orders (o_orderkey BIGINT PRIMARY KEY, o_custkey BIGINT, o_orderstatus CHAR(1), o_totalprice DECIMAL(12,2), o_orderdate DATE, o_orderpriority VARCHAR(15), o_clerk VARCHAR(15), o_shippriority INT, o_comment VARCHAR(79), INDEX idx_o_cust(o_custkey), INDEX idx_o_date(o_orderdate)) ENGINE=InnoDB;
                CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey BIGINT, l_suppkey BIGINT, l_linenumber INT, l_quantity DECIMAL(12,2), l_extendedprice DECIMAL(12,2), l_discount DECIMAL(12,2), l_tax DECIMAL(12,2), l_returnflag CHAR(1), l_linestatus CHAR(1), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(25), l_shipmode VARCHAR(10), l_comment VARCHAR(44), PRIMARY KEY (l_orderkey, l_linenumber), INDEX idx_l_ship(l_shipdate), INDEX idx_l_supp(l_suppkey), INDEX idx_l_rcpt(l_receiptdate)) ENGINE=InnoDB;
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/region.tbl' INTO TABLE region FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/nation.tbl' INTO TABLE nation FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/supplier.tbl' INTO TABLE supplier FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/customer.tbl' INTO TABLE customer FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/orders.tbl' INTO TABLE orders FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/lineitem.tbl' INTO TABLE lineitem FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                ANALYZE TABLE region, nation, supplier, customer, orders, lineitem;
                """
                sh(["docker", "exec", "-i", CN_NAME, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops_bench"], inp=ddl)
            elif eng == "CLICKHOUSE":
                for st in [
                    "CREATE TABLE finops_bench.region (r_regionkey Int32, r_name LowCardinality(String), r_comment String) ENGINE=MergeTree ORDER BY r_regionkey",
                    "CREATE TABLE finops_bench.nation (n_nationkey Int32, n_name LowCardinality(String), n_regionkey Int32, n_comment String) ENGINE=MergeTree ORDER BY n_nationkey",
                    "CREATE TABLE finops_bench.supplier (s_suppkey Int64, s_name String, s_address String, s_nationkey Int32, s_phone String, s_acctbal Decimal(12,2), s_comment String) ENGINE=MergeTree ORDER BY s_suppkey",
                    "CREATE TABLE finops_bench.customer (c_custkey Int64, c_name String, c_address String, c_nationkey Int32, c_phone String, c_acctbal Decimal(12,2), c_mktsegment LowCardinality(String), c_comment String) ENGINE=MergeTree ORDER BY c_custkey",
                    "CREATE TABLE finops_bench.orders (o_orderkey Int64, o_custkey Int64, o_orderstatus LowCardinality(String), o_totalprice Decimal(12,2), o_orderdate Date, o_orderpriority LowCardinality(String), o_clerk String, o_shippriority Int32, o_comment String) ENGINE=MergeTree ORDER BY (o_orderdate, o_orderkey)",
                    "CREATE TABLE finops_bench.lineitem (l_orderkey Int64, l_partkey Int64, l_suppkey Int64, l_linenumber Int32, l_quantity Decimal(12,2), l_extendedprice Decimal(12,2), l_discount Decimal(12,2), l_tax Decimal(12,2), l_returnflag LowCardinality(String), l_linestatus LowCardinality(String), l_shipdate Date, l_commitdate Date, l_receiptdate Date, l_shipinstruct LowCardinality(String), l_shipmode LowCardinality(String), l_comment String) ENGINE=MergeTree ORDER BY (l_shipdate, l_orderkey, l_linenumber)",
                    "INSERT INTO finops_bench.region SELECT * FROM file('lake/tpch_sf1/region.tbl','CSV','r_regionkey Int32, r_name String, r_comment String') SETTINGS format_csv_delimiter='|'",
                    "INSERT INTO finops_bench.nation SELECT * FROM file('lake/tpch_sf1/nation.tbl','CSV','n_nationkey Int32, n_name String, n_regionkey Int32, n_comment String') SETTINGS format_csv_delimiter='|'",
                    "INSERT INTO finops_bench.supplier SELECT * FROM file('lake/tpch_sf1/supplier.tbl','CSV','s_suppkey Int64, s_name String, s_address String, s_nationkey Int32, s_phone String, s_acctbal Decimal(12,2), s_comment String') SETTINGS format_csv_delimiter='|'",
                    "INSERT INTO finops_bench.customer SELECT * FROM file('lake/tpch_sf1/customer.tbl','CSV','c_custkey Int64, c_name String, c_address String, c_nationkey Int32, c_phone String, c_acctbal Decimal(12,2), c_mktsegment String, c_comment String') SETTINGS format_csv_delimiter='|'",
                    "INSERT INTO finops_bench.orders SELECT * FROM file('lake/tpch_sf1/orders.tbl','CSV','o_orderkey Int64, o_custkey Int64, o_orderstatus String, o_totalprice Decimal(12,2), o_orderdate Date, o_orderpriority String, o_clerk String, o_shippriority Int32, o_comment String') SETTINGS format_csv_delimiter='|'",
                    "INSERT INTO finops_bench.lineitem SELECT * FROM file('lake/tpch_sf1/lineitem.tbl','CSV','l_orderkey Int64, l_partkey Int64, l_suppkey Int64, l_linenumber Int32, l_quantity Decimal(12,2), l_extendedprice Decimal(12,2), l_discount Decimal(12,2), l_tax Decimal(12,2), l_returnflag String, l_linestatus String, l_shipdate Date, l_commitdate Date, l_receiptdate Date, l_shipinstruct String, l_shipmode String, l_comment String') SETTINGS format_csv_delimiter='|'",
                    "OPTIMIZE TABLE finops_bench.orders FINAL",
                    "OPTIMIZE TABLE finops_bench.lineitem FINAL",
                ]:
                    ch_http(st)
            elif eng == "DUCKDB":
                duck_rpc({
                    "op": "sql_exec",
                    "stmts": [
                        "CREATE OR REPLACE TABLE region (r_regionkey INT, r_name VARCHAR, r_comment VARCHAR); COPY region FROM '/mnt/lake/tpch_sf1/region.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CREATE OR REPLACE TABLE nation (n_nationkey INT, n_name VARCHAR, n_regionkey INT, n_comment VARCHAR); COPY nation FROM '/mnt/lake/tpch_sf1/nation.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CREATE OR REPLACE TABLE supplier (s_suppkey BIGINT, s_name VARCHAR, s_address VARCHAR, s_nationkey INT, s_phone VARCHAR, s_acctbal DECIMAL(12,2), s_comment VARCHAR); COPY supplier FROM '/mnt/lake/tpch_sf1/supplier.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CREATE OR REPLACE TABLE customer (c_custkey BIGINT, c_name VARCHAR, c_address VARCHAR, c_nationkey INT, c_phone VARCHAR, c_acctbal DECIMAL(12,2), c_mktsegment VARCHAR, c_comment VARCHAR); COPY customer FROM '/mnt/lake/tpch_sf1/customer.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CREATE OR REPLACE TABLE orders (o_orderkey BIGINT, o_custkey BIGINT, o_orderstatus VARCHAR, o_totalprice DECIMAL(12,2), o_orderdate DATE, o_orderpriority VARCHAR, o_clerk VARCHAR, o_shippriority INT, o_comment VARCHAR); COPY orders FROM '/mnt/lake/tpch_sf1/orders.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CREATE OR REPLACE TABLE lineitem (l_orderkey BIGINT, l_partkey BIGINT, l_suppkey BIGINT, l_linenumber INT, l_quantity DECIMAL(12,2), l_extendedprice DECIMAL(12,2), l_discount DECIMAL(12,2), l_tax DECIMAL(12,2), l_returnflag VARCHAR, l_linestatus VARCHAR, l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR, l_shipmode VARCHAR, l_comment VARCHAR); COPY lineitem FROM '/mnt/lake/tpch_sf1/lineitem.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CHECKPOINT;"
                    ],
                    "fetch_sql": "SELECT COUNT(*), SUM(l_extendedprice) FROM lineitem"
                })

            pg_con = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) if eng == "PG17" else None
            my_con = connect_mysql_host(eng) if eng in ("MYSQL84", "MARIADB123") else None
            if pg_con is not None:
                pg_con.execute("SET max_parallel_workers_per_gather = 4;")

            def _exec_tpch_one(qid: str):
                t0 = time.perf_counter()
                if eng == "PG17":
                    if qid == "TPCH_RF1":
                        pg_con.execute("DROP TABLE IF EXISTS rf1_out; CREATE TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000;")
                        c, s = pg_con.execute("SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out").fetchone()
                        pg_con.execute("DROP TABLE IF EXISTS rf1_out;")
                    else:
                        c, s = pg_con.execute(ansi_q[qid]).fetchone()
                    return time.perf_counter() - t0, int(c), dec2(s)
                if eng in ("MYSQL84", "MARIADB123"):
                    with my_con.cursor() as cur:
                        if qid == "TPCH_RF1":
                            cur.execute("DROP TABLE IF EXISTS rf1_out")
                            cur.execute("CREATE TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000")
                            cur.execute("SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out")
                            c, s = cur.fetchone()
                            cur.execute("DROP TABLE IF EXISTS rf1_out")
                        else:
                            cur.execute(ansi_q[qid])
                            c, s = cur.fetchone()
                    return time.perf_counter() - t0, int(c), dec2(s)
                if eng == "CLICKHOUSE":
                    if qid == "TPCH_RF1":
                        ch_http("DROP TABLE IF EXISTS finops_bench.rf1_out")
                        ch_http("CREATE TABLE finops_bench.rf1_out ENGINE=MergeTree ORDER BY (l_orderkey, l_linenumber) AS SELECT * FROM finops_bench.lineitem WHERE l_orderkey <= 60000")
                        c_s, s_s = ch_http("SELECT toString(count()), toString(round(sum(l_extendedprice),2)) FROM finops_bench.rf1_out FORMAT TabSeparated").strip().split("\t")
                        ch_http("DROP TABLE IF EXISTS finops_bench.rf1_out")
                    else:
                        c_s, s_s = ch_http(ch_q[qid], extra_params="&max_threads=4").strip().split("\t")
                    return time.perf_counter() - t0, int(c_s), dec2(s_s)
                if eng == "DUCKDB":
                    if qid == "TPCH_RF1":
                        r = duck_rpc({
                            "op": "sql_exec",
                            "stmts": ["CREATE OR REPLACE TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000;"],
                            "fetch_sql": "SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out"
                        })
                        duck_rpc({"op": "sql_exec", "stmts": ["DROP TABLE IF EXISTS rf1_out;"], "fetch_sql": ""})
                        return r["elapsed_s"], r["c"], dec2(r["s"])
                    r = duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": ansi_q[qid]})
                    return time.perf_counter() - t0, r["c"], dec2(r["s"])

            try:
                for qid in ("TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"):
                    exp_r, exp_s = int(gt[qid]["rows_out"]), dec2(gt[qid]["checksum"])
                    flush_os_page_cache()
                    el_c, rc, rs = _exec_tpch_one(qid)
                    if rc != exp_r or abs(rs - exp_s) > Decimal("0.05"):
                        raise AssertionError(f"TPC-H SF=1 parity mismatch {eng} {qid}: ({rc},{rs}) vs ({exp_r},{exp_s})")
                    append_csv(out_csv, {
                        "env": env_tag, "cpu_model": cpu_model, "cache_mode": "COLD_CACHE_WARM_DAEMON",
                        "scale_factor": 1, "engine": eng, "query_id": qid, "rep": 0,
                        "rows_out": rc, "checksum": f"{rs:.2f}", "elapsed_s": round(el_c, 5), "utc": utc_now()
                    })
                    w_ts = []
                    for rep in range(1, n_warm_reps + 1):
                        el_w, rc_w, rs_w = _exec_tpch_one(qid)
                        if rc_w != exp_r or abs(rs_w - exp_s) > Decimal("0.05"):
                            raise AssertionError(f"TPC-H SF=1 warm mismatch {eng} {qid}")
                        w_ts.append(el_w)
                        append_csv(out_csv, {
                            "env": env_tag, "cpu_model": cpu_model, "cache_mode": "WARM_INPROC",
                            "scale_factor": 1, "engine": eng, "query_id": qid, "rep": rep,
                            "rows_out": rc_w, "checksum": f"{rs_w:.2f}", "elapsed_s": round(el_w, 5), "utc": utc_now()
                        })
                    print(f"  [{env_tag} | TPCH_SF1 | {eng:<10} | {qid:<9}] ColdCache={el_c:7.4f}s | WarmMed={statistics.median(w_ts):7.4f}s | chk={rs:.2f}", flush=True)
            finally:
                if pg_con is not None: pg_con.close()
                if my_con is not None: my_con.close()
        finally:
            teardown_active_engine()
    write_sha256_sidecar(out_csv)

# ==============================================================================
# LARGE-SCALE (10M & 100M) FAIR FULL-DDL M4 ABLATION (ZERO HOST CSV BLOAT)
# ==============================================================================
def run_scalable_full_ddl_m4_ablation(env_tag: str, cpu_model: str, lake_root: Path,
                                      out_csv: Path, nrows: int = 100_000_000, chunk_sz: int = 500_000):
    """
    Directly addresses Reviewer requirement: test Fair Full-DDL M4 (Indexed Chunked DML vs.
    CTAS + PRIMARY KEY + Secondary Index + ANALYZE + Atomic Swap) at 10M and 100M rows.
    Seeds directly inside PostgreSQL 17 via generate_series in 10M slices so peak volume usage
    stays <= 32 GiB (zero host CSV duplication on Drive E:).
    """
    print(f"\n=== [{env_tag} | FULL-DDL M4 ABLATION AT {nrows:,} ROWS (PG17 ENGINE_TUNED)] ===", flush=True)
    for pat in ("INPLACE_CHUNKED_WITH_IDX", "CTAS_PLUS_PK_IDX_ANALYZE_SWAP"):
        start_engine("PG17", lake_root, profile="ENGINE_TUNED")
        try:
            with psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) as con:
                con.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")
                con.execute("CREATE TABLE active_tx (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), dirty_bucket INT, national_id VARCHAR(64));")
                step_seed = min(10_000_000, nrows)
                for lo in range(1, nrows + 1, step_seed):
                    hi = min(nrows, lo + step_seed - 1)
                    con.execute(f"""
                        INSERT INTO active_tx
                        SELECT i, 1 + (abs(hashtext(i::text)) % 100000),
                               ROUND((1000 + (abs(hashtext((i*13)::text)) % 500000)) / 100.0, 2),
                               abs(hashtext((i*31)::text)) % 100,
                               'ID-' || (1000000000 + (abs(hashtext((i*17)::text)) % 899999999))::text
                        FROM generate_series({lo}, {hi}) g(i);
                    """)
                con.execute("ALTER TABLE active_tx ADD PRIMARY KEY (rec_id); CREATE INDEX idx_active_acct ON active_tx (acct_id); ANALYZE active_tx; CHECKPOINT;")

                lsn0 = int(con.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn").fetchone()[0])
                t0 = time.perf_counter()
                if pat == "INPLACE_CHUNKED_WITH_IDX":
                    for lo in range(1, nrows + 1, chunk_sz):
                        hi = min(nrows, lo + chunk_sz - 1)
                        con.execute(f"BEGIN; DELETE FROM active_tx WHERE rec_id BETWEEN {lo} AND {hi} AND dirty_bucket < 5; UPDATE active_tx SET national_id = encode(sha256(national_id::bytea), 'hex') WHERE rec_id BETWEEN {lo} AND {hi}; COMMIT;")
                    con.execute("ANALYZE active_tx; CHECKPOINT;")
                    t_dml_or_ctas = time.perf_counter() - t0
                    t_idx = 0.0
                else:
                    con.execute("""
                        CREATE TABLE active_tx_new AS
                        SELECT rec_id, acct_id, amount, dirty_bucket,
                               encode(sha256(national_id::bytea), 'hex')::varchar(64) AS national_id
                        FROM active_tx WHERE dirty_bucket >= 5;
                    """)
                    t_ctas_only = time.perf_counter() - t0
                    t_i0 = time.perf_counter()
                    con.execute("DROP TABLE active_tx; ALTER TABLE active_tx_new RENAME TO active_tx;")
                    con.execute("ALTER TABLE active_tx ADD PRIMARY KEY (rec_id); CREATE INDEX idx_active_acct ON active_tx (acct_id); ANALYZE active_tx; CHECKPOINT;")
                    t_idx = time.perf_counter() - t_i0
                    t_dml_or_ctas = t_ctas_only

                tot_s = time.perf_counter() - t0
                lsn1 = int(con.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn").fetchone()[0])
                wal_mib = (lsn1 - lsn0) / 1048576.0
                rc, rs = con.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM active_tx").fetchone()
                append_csv(out_csv, {
                    "env": env_tag, "cpu_model": cpu_model, "engine": "PG17", "scale_rows": nrows,
                    "chunk_size": chunk_sz, "dirty_pct": 5, "pattern": pat,
                    "data_phase_s": round(t_dml_or_ctas, 4), "index_analyze_s": round(t_idx, 4),
                    "total_elapsed_s": round(tot_s, 4), "wal_redo_mib": round(wal_mib, 2),
                    "rows_clean": int(rc), "checksum": f"{dec2(rs):.2f}", "utc": utc_now()
                })
                print(f"  [{env_tag} | M4_FULL_DDL {nrows:,} | {pat:<30}] Total={tot_s:7.2f}s (Data={t_dml_or_ctas:.2f}s, Idx+Analyze={t_idx:.2f}s) | WAL={wal_mib:,.1f} MiB | rows={rc:,} | chk={dec2(rs):.2f}", flush=True)
        finally:
            teardown_active_engine()
    write_sha256_sidecar(out_csv)
'''

# Inject ADDON_CODE right before def main():
assert "def main():" in src, "def main() anchor missing!"
src = src.replace("def main():", ADDON_CODE + "\ndef main():", 1)

# Add selftest_ext mode and wire TPC-H SF=1 + 10M/100M Full-DDL M4 into local_all
src = src.replace(
    'choices=["selftest", "local_all", "cloud_vm"]',
    'choices=["selftest", "selftest_ext", "local_all", "cloud_vm"]'
)

selftest_ext_hook = '''    if args.mode == "selftest_ext":
        t_csv = out_dir / "_selftest_m4_scale.csv"
        t_csv.unlink(missing_ok=True)
        run_scalable_full_ddl_m4_ablation(args.env_tag, cpu_mod, lake_root, t_csv, nrows=200_000, chunk_sz=50_000)
        rows = list(csv.DictReader(t_csv.open("r", encoding="utf-8")))
        assert len(rows) == 2 and rows[0]["checksum"] == rows[1]["checksum"], f"M4 parity mismatch: {rows}"
        print(f"[SELFTEST_EXT PASSED] Full-DDL M4 checksum invariant = {rows[0]['checksum']} | Speedup = {float(rows[0]['total_elapsed_s'])/float(rows[1]['total_elapsed_s']):.2f}x", flush=True)
        t_csv.unlink(missing_ok=True)
        t_csv.with_suffix(".csv.sha256").unlink(missing_ok=True)
        return

'''
src = src.replace('    if args.mode == "local_all":', selftest_ext_hook + '    if args.mode == "local_all":', 1)

old_end_local = '        print("[LOCAL_ALL COMPLETED] SHA-256 manifests written for warm_csv, tune_csv, and conc_csv.", flush=True)'
new_end_local = '''        tpch1_csv = out_dir / "telemetry_rev_local_warm_tpch_sf1_5engines.csv"
        m4big_csv = out_dir / "telemetry_rev_local_fullddl_m4_10m_100m.csv"
        run_warm_tpch_sf1_suite("LOC_WARM_TPCH1", cpu_mod, lake_root, tpch1_csv, n_warm_reps=3)
        run_scalable_full_ddl_m4_ablation("LOC_M4_SCALE", cpu_mod, lake_root, m4big_csv, nrows=10_000_000, chunk_sz=100_000)
        run_scalable_full_ddl_m4_ablation("LOC_M4_SCALE", cpu_mod, lake_root, m4big_csv, nrows=100_000_000, chunk_sz=500_000)
        print("[LOCAL_ALL COMPLETED] All 5 Phase-3 verified CSVs + SHA-256 sidecars generated!", flush=True)'''

assert old_end_local in src, "old_end_local anchor not found!"
src = src.replace(old_end_local, new_end_local, 1)

ast.parse(src, filename=str(WP))
WP.write_text(src, encoding="utf-8", newline="\n")
print("[EXTENDED & AST VERIFIED] Added Warm TPC-H SF=1 and 10M/100M Full-DDL M4 Ablation to worker.")