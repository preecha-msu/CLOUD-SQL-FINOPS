from pathlib import Path

p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\gcp_cloud_payload\gce_remote_3tier_and_100m_5engines.py")
s = p.read_text(encoding="utf-8")

# 1. Force TCP 127.0.0.1 on pg_isready & mysql/mariadb readiness probes (immune to Unix-socket temp init server!)
s = s.replace(
    '["docker", "exec", cn, "pg_isready", "-U", "postgres"]',
    '["docker", "exec", cn, "pg_isready", "-h", "127.0.0.1", "-p", "5432", "-U", "postgres"]'
)
s = s.replace(
    '["docker", "exec", cn, cli, "-uroot", f"-p{PASS}", "-e", "SELECT 1"]',
    '["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-e", "SELECT 1"]'
)

# 2. Force TCP 127.0.0.1 on all psql & mysql/mariadb client calls
s = s.replace(
    '"psql", "-q",',
    '"psql", "-h", "127.0.0.1", "-q",'
)
s = s.replace(
    'cli, "-uroot",',
    'cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot",'
)

# 3. Disable autovacuum spikes during benchmark & segment PG17 100M COPY per table with CHECKPOINT + cache drop
if '"autovacuum=off"' not in s:
    s = s.replace(
        '"-c", "synchronous_commit=on"])',
        '"-c", "synchronous_commit=on", "-c", "autovacuum=off", "-c", "wal_buffers=16MB"])'
    )

old_marker_start = 'pg_seed = f"""'
old_marker_end   = 'inp=pg_seed).stdout.strip().splitlines()[-1].split("|")'
if old_marker_start in s and old_marker_end in s:
    i0 = s.index(old_marker_start)
    i1 = s.index(old_marker_end, i0) + len(old_marker_end)
    segmented_pg = '''pg_ddl = """
                CREATE DATABASE finops_scale;
                \\c finops_scale
                CREATE EXTENSION IF NOT EXISTS file_fdw;
                CREATE SERVER lake_srv FOREIGN DATA WRAPPER file_fdw;
                CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(20), credit_limit NUMERIC(18,2));
                CREATE TABLE fact_tx (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), amount NUMERIC(18,2), fee_rate NUMERIC(18,4), channel VARCHAR(16), anomaly_score NUMERIC(18,4));
                CREATE TABLE dirty_src (rec_id BIGINT, acct_id BIGINT, dirty_amount NUMERIC(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24));
                """
                sh(["docker", "exec", "-i", cn, "env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-q", "-v", "ON_ERROR_STOP=1", "-U", "postgres"], inp=pg_ddl)
                for tb_n in ("master_accounts", "fact_tx", "dirty_src"):
                    cp_sql = f"COPY {tb_n} FROM '/mnt/lake/{tag}/{tb_n}.csv' WITH (FORMAT CSV, HEADER TRUE); CHECKPOINT;"
                    sh(["docker", "exec", "-i", cn, "env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-q", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "finops_scale"], inp=cp_sql)
                    drop_host_caches()
                ro = sh(["docker", "exec", "-i", cn, "env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-q", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "finops_scale", "-At", "-F", "|"],
                        inp="ANALYZE; CHECKPOINT; SELECT COUNT(*), SUM(amount) FROM fact_tx;").stdout.strip().splitlines()[-1].split("|")'''
    s = s[:i0] + segmented_pg + s[i1:]

compile(s, str(p), "exec")
p.write_text(s, encoding="utf-8")

assert '"pg_isready", "-h", "127.0.0.1"' in s, "Missing TCP pg_isready"
assert '"--protocol=TCP", "-h", "127.0.0.1"' in s, "Missing TCP mysql/mariadb"
assert 'for tb_n in ("master_accounts", "fact_tx", "dirty_src"):' in s, "Missing segmented PG17 COPY"
print("[PATCH VERIFIED 100%] TCP 127.0.0.1 readiness + Segmented PG17 COPY + AST check passed!")