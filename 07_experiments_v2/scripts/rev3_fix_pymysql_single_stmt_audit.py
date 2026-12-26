import ast, re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
WORKER = V2 / "07_experiments_v2/gcp_cloud_payload/rev3_cloud_worker.py"

wt = WORKER.read_text("utf-8")

replacements = [
    # 0) DuckDB SF=10 generator single-statement loop
    (
        'con.execute("PRAGMA threads=8; PRAGMA memory_limit=\'13GB\'; SET preserve_insertion_order=false; INSTALL tpch; LOAD tpch; CALL dbgen(sf=10);")',
        'for _dks in ("PRAGMA threads=8", "PRAGMA memory_limit=\'13GB\'", "SET preserve_insertion_order=false", "INSTALL tpch", "LOAD tpch", "CALL dbgen(sf=10)"):\n    con.execute(_dks)'
    ),
    # 1) B1.1 MySQL/MariaDB 2M DDL-thread setup
    (
        'c.execute("CREATE INDEX idx_dirty_acct ON dirty_base(acct_id); ANALYZE TABLE dirty_base;")\n                c.fetchall()',
        'c.execute("CREATE INDEX idx_dirty_acct ON dirty_base(acct_id)")\n                c.execute("ANALYZE TABLE dirty_base")\n                c.fetchall()'
    ),
    # 2) B1.3 SF=10 Q6/Q12 Forensics ANALYZE TABLE orders + lineitem
    (
        'c.execute("ANALYZE TABLE orders; ANALYZE TABLE lineitem;")\n                    c.fetchall()',
        'c.execute("ANALYZE TABLE orders")\n                    c.fetchall()\n                    c.execute("ANALYZE TABLE lineitem")\n                    c.fetchall()'
    ),
    # 3) B2 Disk-Size S2 Ablation MySQL/MariaDB index + analyze
    (
        'c.execute("CREATE INDEX idx_clean_acct ON clean_tx(acct_id); ANALYZE TABLE clean_tx;")\n                            c.fetchall()',
        'c.execute("CREATE INDEX idx_clean_acct ON clean_tx(acct_id)")\n                            c.execute("ANALYZE TABLE clean_tx")\n                            c.fetchall()'
    ),
    # 4) B2 & B3 PostgreSQL psycopg single-statement hygiene
    (
        'pg_c.execute(f"COPY raw_tx FROM \'/mnt/lake/s2_scale_{scale_rows}/dirty_src.csv\' WITH (FORMAT csv); CHECKPOINT;")',
        'pg_c.execute(f"COPY raw_tx FROM \'/mnt/lake/s2_scale_{scale_rows}/dirty_src.csv\' WITH (FORMAT csv)")\n                    pg_c.execute("CHECKPOINT")'
    ),
    (
        'pg_c.execute("ALTER TABLE clean_tx ADD PRIMARY KEY (tx_id); CREATE INDEX idx_clean_acct ON clean_tx(acct_id); ANALYZE clean_tx; CHECKPOINT;")',
        'pg_c.execute("ALTER TABLE clean_tx ADD PRIMARY KEY (tx_id)")\n                        pg_c.execute("CREATE INDEX idx_clean_acct ON clean_tx(acct_id)")\n                        pg_c.execute("ANALYZE clean_tx")\n                        pg_c.execute("CHECKPOINT")'
    ),
    (
        'pg_c.execute("SET work_mem = \'128MB\'; SET maintenance_work_mem = \'2048MB\'; SET max_parallel_maintenance_workers = 4; SET max_parallel_workers_per_gather = 4;")',
        'for _pgs in ("SET work_mem = \'128MB\'", "SET maintenance_work_mem = \'2048MB\'", "SET max_parallel_maintenance_workers = 4", "SET max_parallel_workers_per_gather = 4"):\n                            pg_c.execute(_pgs)'
    ),
    (
        'pg_c.execute("CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(8), fee_rate NUMERIC(10,4)); COPY dim_acct FROM \'/mnt/lake/e2e_100m_stage/dim_acct.csv\' WITH (FORMAT csv);")',
        'pg_c.execute("CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(8), fee_rate NUMERIC(10,4))")\n                    pg_c.execute("COPY dim_acct FROM \'/mnt/lake/e2e_100m_stage/dim_acct.csv\' WITH (FORMAT csv)")'
    ),
    (
        'pg_c.execute("CREATE UNLOGGED TABLE raw_tx (tx_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), national_id VARCHAR(32), status_flag VARCHAR(16)); COPY raw_tx FROM \'/mnt/lake/e2e_100m_stage/raw_100m.csv\' WITH (FORMAT csv);")',
        'pg_c.execute("CREATE UNLOGGED TABLE raw_tx (tx_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), national_id VARCHAR(32), status_flag VARCHAR(16))")\n                    pg_c.execute("COPY raw_tx FROM \'/mnt/lake/e2e_100m_stage/raw_100m.csv\' WITH (FORMAT csv)")'
    ),
    (
        'pg_c.execute("ALTER TABLE clean_tx ADD PRIMARY KEY (tx_id); CREATE INDEX idx_clean_acct ON clean_tx(acct_id); ANALYZE dim_acct; ANALYZE clean_tx;")',
        'pg_c.execute("ALTER TABLE clean_tx ADD PRIMARY KEY (tx_id)")\n                    pg_c.execute("CREATE INDEX idx_clean_acct ON clean_tx(acct_id)")\n                    pg_c.execute("ANALYZE dim_acct")\n                    pg_c.execute("ANALYZE clean_tx")'
    ),
]

for old_s, new_s in replacements:
    if new_s in wt:
        continue
    assert old_s in wt, f"Replacement target not found:\n{old_s}"
    wt = wt.replace(old_s, new_s, 1)

# Static Audit across EVERY .execute(...) call (pymysql, psycopg, and duckdb): ZERO multi-statement strings!
multi_hits = []
for lineno, line in enumerate(wt.splitlines(), 1):
    if ".execute(" in line and ";" in line:
        m = re.search(r'\.execute\(f?["\'](.*)["\']\)', line.strip())
        if m:
            inner = m.group(1).strip()
            if ";" in inner[:-1]:
                multi_hits.append((lineno, line.strip()))

assert len(multi_hits) == 0, f"FATAL: Found remaining multi-statement .execute() calls: {multi_hits}"
ast.parse(wt, filename=str(WORKER))
WORKER.write_text(wt, encoding="utf-8", newline="\n")
print(f"[ZERO-MULTI-STMT AUDIT PASS 100%] Patched, AST-verified & SAVED {WORKER.name} ({WORKER.stat().st_size:,} B)")