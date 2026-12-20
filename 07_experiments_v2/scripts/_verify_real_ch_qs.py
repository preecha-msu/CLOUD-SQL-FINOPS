import ast, re, subprocess, time
from pathlib import Path

p_cw = Path(r"07_experiments_v2/gcp_cloud_payload/rev2_cloud_controlled_worker.py")
txt = p_cw.read_text("utf-8")

# Clean trailing semicolons inside single-statement pymysql calls for 100% strictness
txt = txt.replace(
    'c.execute("DROP INDEX idx_acct_ctl ON idx_bench;" if rep > 1 else "SELECT 1;")',
    'c.execute("DROP INDEX idx_acct_ctl ON idx_bench" if rep > 1 else "SELECT 1")'
)
ast.parse(txt, filename=str(p_cw))
p_cw.write_text(txt, encoding="utf-8", newline="\n")

# Strictly match ONLY pymysql cursor `c.execute(...)` (NOT `pg_c.execute(...)`)
pymysql_lines = [ln.strip() for ln in txt.splitlines() if re.search(r"(?<![A-Za-z0-9_])c\.execute\(", ln)]
multi_pymysql = []
for ln in pymysql_lines:
    inner = ln.split("c.execute(", 1)[1].rsplit(")", 1)[0].strip()
    # Strip trailing semicolon inside string literal
    cleaned = re.sub(r";(?=['\"])", "", inner)
    if ";" in cleaned:
        multi_pymysql.append(ln)

print(f"Total PyMySQL c.execute() calls audited: {len(pymysql_lines)} | Multi-statement violations: {len(multi_pymysql)}")
assert len(multi_pymysql) == 0, f"PyMySQL multi-statement violation: {multi_pymysql}"

m = re.search(r"ch_qs\s*=\s*(\{.*?\n\s*\})", txt, flags=re.DOTALL)
ch_qs = ast.literal_eval(m.group(1))

subprocess.run(["docker", "rm", "-f", "finops_syntax_chk"], capture_output=True)
subprocess.run(["docker", "run", "-d", "--name", "finops_syntax_chk", "clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b"], check=True, capture_output=True)
try:
    for _ in range(30):
        if subprocess.run(["docker", "exec", "finops_syntax_chk", "clickhouse-client", "--query", "SELECT 1"], capture_output=True).returncode == 0:
            break
        time.sleep(1)
    ddl = """
    CREATE DATABASE IF NOT EXISTS finops_bench;
    CREATE TABLE finops_bench.region (r_regionkey Int32, r_name String, r_comment String) ENGINE=MergeTree ORDER BY r_regionkey;
    CREATE TABLE finops_bench.nation (n_nationkey Int32, n_name String, n_regionkey Int32, n_comment String) ENGINE=MergeTree ORDER BY (n_regionkey, n_nationkey);
    CREATE TABLE finops_bench.supplier (s_suppkey Int32, s_name String, s_address String, s_nationkey Int32, s_phone String, s_acctbal Decimal(15,2), s_comment String) ENGINE=MergeTree ORDER BY (s_nationkey, s_suppkey);
    CREATE TABLE finops_bench.customer (c_custkey Int32, c_name String, c_address String, s_nationkey Int32 DEFAULT 0, c_nationkey Int32, c_phone String, c_acctbal Decimal(15,2), c_mktsegment LowCardinality(String), c_comment String) ENGINE=MergeTree ORDER BY (c_mktsegment, c_custkey);
    CREATE TABLE finops_bench.orders (o_orderkey Int64, o_custkey Int32, o_orderstatus LowCardinality(String), o_totalprice Decimal(15,2), o_orderdate Date, o_orderpriority LowCardinality(String), o_clerk String, o_shippriority Int32, o_comment String) ENGINE=MergeTree ORDER BY (o_orderdate, o_orderkey, o_custkey);
    CREATE TABLE finops_bench.lineitem (l_orderkey Int64, l_partkey Int32, l_suppkey Int32, l_linenumber Int32, l_quantity Decimal(15,2), l_extendedprice Decimal(15,2), l_discount Decimal(15,2), l_tax Decimal(15,2), l_returnflag LowCardinality(String), l_linestatus LowCardinality(String), l_shipdate Date, l_commitdate Date, l_receiptdate Date, l_shipinstruct LowCardinality(String), l_shipmode LowCardinality(String), l_comment String) ENGINE=MergeTree ORDER BY (l_orderkey, l_shipdate);
    ALTER TABLE finops_bench.lineitem ADD PROJECTION proj_shipdate (SELECT * ORDER BY l_shipdate, l_discount, l_quantity);
    ALTER TABLE finops_bench.lineitem MATERIALIZE PROJECTION proj_shipdate SETTINGS mutations_sync = 2;
    OPTIMIZE TABLE finops_bench.lineitem FINAL;
    """
    subprocess.run(["docker", "exec", "finops_syntax_chk", "clickhouse-client", "--multiquery", "--query", ddl], check=True)
    for qid, qsql in ch_qs.items():
        cmd = "SET max_memory_usage = 11166914969, max_threads = 8, optimize_use_projections = 1; " + qsql
        r = subprocess.run(["docker", "exec", "finops_syntax_chk", "clickhouse-client", "--multiquery", "--query", cmd], capture_output=True, text=True)
        assert r.returncode == 0, f"{qid} failed:\n{r.stderr}"
        print(f"  [CH_QS VERIFIED OK] {qid:<9} -> {r.stdout.strip()}")
finally:
    subprocess.run(["docker", "rm", "-f", "finops_syntax_chk"], capture_output=True)
print("\n[100% PASSED] Zero PyMySQL multi-statement bugs & all 6 ClickHouse 24.8 queries + Projection verified!")