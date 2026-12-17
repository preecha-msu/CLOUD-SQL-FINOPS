from pathlib import Path

p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\gcp_cloud_payload\phaseC_remote_vm_worker.py")
s = p.read_text(encoding="utf-8")

# 1. Ensure 0777 permissions on DATA, STAGE, and per-run db_sub directories for non-root container UIDs
s = s.replace(
    "STAGE.mkdir(parents=True, exist_ok=True)",
    "STAGE.mkdir(parents=True, exist_ok=True)\nos.chmod(DATA, 0o777)\nos.chmod(STAGE, 0o777)"
)
s = s.replace(
    "db_sub.mkdir(parents=True, exist_ok=True)",
    "db_sub.mkdir(parents=True, exist_ok=True)\n        os.chmod(db_sub, 0o777)"
)
# Fix indentation for the second occurrence inside run_e2e_tier (12 spaces)
s = s.replace(
    "            db_sub.mkdir(parents=True, exist_ok=True)\n        os.chmod(db_sub, 0o777)",
    "            db_sub.mkdir(parents=True, exist_ok=True)\n            os.chmod(db_sub, 0o777)"
)

# 2. Replace DuckDB in-memory ART index build (OOM hazard at 95M rows) with spill-safe physical Zone-Map ordering
s = s.replace(
    """CREATE TABLE clean_tx AS
SELECT rec_id, acct_id, CAST(amount AS DECIMAL(18,2)) AS amount, sha256(national_id) AS pii_hash
FROM raw_tx WHERE dirty_bucket >= 5;
DROP TABLE raw_tx;
CREATE INDEX idx_clean_acct ON clean_tx(acct_id);""",
    """CREATE TABLE clean_tx AS
SELECT rec_id, acct_id, CAST(amount AS DECIMAL(18,2)) AS amount, sha256(national_id) AS pii_hash
FROM raw_tx WHERE dirty_bucket >= 5
ORDER BY acct_id;
DROP TABLE raw_tx;"""
)

# 3. Cap ClickHouse query/merge memory inside 16 GiB container cgroup (--max_memory_usage=11000000000)
s = s.replace(
    '"clickhouse-client", "--multiquery", "--query"',
    '"clickhouse-client", "--max_memory_usage=11000000000", "--max_bytes_before_external_group_by=6000000000", "--max_bytes_before_external_sort=6000000000", "--multiquery", "--query"'
)
s = s.replace(
    '"clickhouse-client", "--query", "SELECT count()',
    '"clickhouse-client", "--max_memory_usage=11000000000", "--query", "SELECT count()'
)

# 4. Remove mid-pipeline drop_caches() inside PG17 so all 5 engines execute continuous sessions identically,
#    and use InnoDB post-CTAS sorted index build on MySQL/MariaDB to prevent random B+Tree buffer thrashing at 100M
s = s.replace(
    """                    CHECKPOINT;
                \"\"\")
                drop_caches()
                t1 = time.perf_counter()""",
    """                    CHECKPOINT;
                \"\"\")
                t1 = time.perf_counter()"""
)
s = s.replace(
    """                    CREATE TABLE clean_tx (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), pii_hash CHAR(64), INDEX idx_acct (acct_id))
                    AS SELECT rec_id, acct_id, amount, CAST(SHA2(national_id, 256) AS CHAR(64)) AS pii_hash FROM raw_tx WHERE dirty_bucket >= 5;""",
    """                    CREATE TABLE clean_tx (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), pii_hash CHAR(64))
                    AS SELECT rec_id, acct_id, amount, CAST(SHA2(national_id, 256) AS CHAR(64)) AS pii_hash FROM raw_tx WHERE dirty_bucket >= 5;
                    CREATE INDEX idx_acct ON clean_tx (acct_id);"""
)

compile(s, str(p), "exec")
p.write_text(s, encoding="utf-8")
print("[WORKER PATCHED & AST VERIFIED] OOM guards, cgroup caps, and sorted index builds applied.")