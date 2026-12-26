import hashlib, json, subprocess, sys
from pathlib import Path
import duckdb, oracledb, psycopg, pymysql

V2       = Path(__file__).resolve().parents[2]
SCRIPTS  = V2 / "07_experiments_v2/scripts"
LAKE_DIR = V2 / "07_experiments_v2/data_lake"
cfg      = json.loads((SCRIPTS / "v2_engines_config.json").read_text(encoding="utf-8"))

print("=== [1/4] Rebuilding DuckDB Tables with Exact Fixed-Point DECIMAL Schema ===")
duck_path = Path(cfg["duckdb_path"])
acct_csv  = (LAKE_DIR / "canonical_master_accounts.csv").as_posix()
fact_csv  = (LAKE_DIR / "canonical_fact_1m.csv").as_posix()

with duckdb.connect(str(duck_path)) as dcon:
    dcon.execute("DROP TABLE IF EXISTS v2_fact_src; DROP TABLE IF EXISTS v2_master_accounts;")
    dcon.execute("""
        CREATE TABLE v2_master_accounts (
            acct_id BIGINT, region_code VARCHAR, risk_tier VARCHAR,
            credit_limit DECIMAL(14,2), active_flag VARCHAR
        )""")
    dcon.execute(f"COPY v2_master_accounts FROM '{acct_csv}' (HEADER TRUE)")
    dcon.execute("""
        CREATE TABLE v2_fact_src (
            tx_id BIGINT, acct_id BIGINT, unif_acct_id BIGINT, tx_type VARCHAR,
            amount DECIMAL(14,2), dirty_amount DECIMAL(14,2), fee_rate DECIMAL(8,4),
            channel VARCHAR, anomaly_score DECIMAL(8,4), national_id VARCHAR, card_pan VARCHAR
        )""")
    dcon.execute(f"COPY v2_fact_src FROM '{fact_csv}' (HEADER TRUE)")
    dcon.execute("CHECKPOINT")
    cnt, sm = dcon.execute("SELECT COUNT(*), ROUND(SUM(amount*(1+fee_rate)),2) FROM v2_fact_src WHERE tx_id <= 20000").fetchone()
print(f"  [OK] DuckDB exact DECIMAL verified -> 20K M1 checksum = {float(sm):,.2f} (rows={cnt:,})")

print("\n=== [2/4] Updating Oracle External Table (NOLOGFILE) & Exact Base-10 M6 Functions ===")
with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=cfg["oracle_dsn"]) as oconn:
    with oconn.cursor() as cur:
        cur.execute("BEGIN EXECUTE IMMEDIATE 'DROP TABLE v2_m3_ext_json PURGE'; EXCEPTION WHEN OTHERS THEN NULL; END;")
        cur.execute("""
            CREATE TABLE v2_m3_ext_json (doc_line VARCHAR2(1000))
            ORGANIZATION EXTERNAL (
                TYPE ORACLE_LOADER DEFAULT DIRECTORY finops_ext_dir_v2
                ACCESS PARAMETERS (RECORDS DELIMITED BY 0x'0A' NOLOGFILE NOBADFILE FIELDS (doc_line CHAR(1000)))
                LOCATION ('nested_events_50k.jsonl')
            ) REJECT LIMIT UNLIMITED""")
        for fn_hdr in [
            "CREATE OR REPLACE FUNCTION fn_v2_fee_uncached(p_acct IN NUMBER) RETURN NUMBER IS",
            "CREATE OR REPLACE FUNCTION fn_v2_fee_cached(p_acct IN NUMBER) RETURN NUMBER RESULT_CACHE IS PRAGMA UDF;"
        ]:
            cur.execute(fn_hdr + """
                v_tier VARCHAR2(20); v_lim NUMBER; v_ add_bp NUMBER(18,6) := 0;
            BEGIN
                SELECT risk_tier, credit_limit INTO v_tier, v_lim FROM v2_master_accounts WHERE acct_id = p_acct;
                FOR i IN 1..8 LOOP
                    v_add_bp := v_add_bp + MOD(p_acct * 31 + i * 17, 97) * 0.000001;
                END LOOP;
                RETURN ROUND((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005000 WHEN 'PLATINUM' THEN 0.008000 ELSE 0.012500 END) * (1 + v_add_bp), 6);
            END;""".replace("v_ add_bp", "v_add_bp"))

pg_dsn = "host=127.0.0.1 port=5432 user=postgres password=FinOps2026_Bench dbname=finops_bench_v2"
with psycopg.connect(pg_dsn, autocommit=True) as pgc:
    for fn_name, vol in [("fn_v2_pg_uncached", "VOLATILE"), ("fn_v2_pg_cached", "IMMUTABLE PARALLEL SAFE")]:
        pgc.execute(f"""
            CREATE OR REPLACE FUNCTION {fn_name}(p_acct BIGINT) RETURNS NUMERIC LANGUAGE plpgsql {vol} AS $$
            DECLARE v_tier VARCHAR(20); v_lim NUMERIC; v_add_bp NUMERIC(18,6) := 0;
            BEGIN
                SELECT risk_tier, credit_limit INTO v_tier, v_lim FROM v2_master_accounts WHERE acct_id = p_acct;
                FOR i IN 1..8 LOOP
                    v_add_bp := v_add_bp + MOD(p_acct * 31 + i * 17, 97) * 0.000001;
                END LOOP;
                RETURN ROUND((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005000 WHEN 'PLATINUM' THEN 0.008000 ELSE 0.012500 END) * (1 + v_add_bp), 6);
            END; $$;""")

with pymysql.connect(host="127.0.0.1", port=cfg["mysql_port"], user="root", password="", database="finops_bench_v2", autocommit=True) as myc:
    with myc.cursor() as cur:
        cur.execute("DROP FUNCTION IF EXISTS fn_v2_my_uncached")
        cur.execute("""
            CREATE FUNCTION fn_v2_my_uncached(p_acct BIGINT) RETURNS DECIMAL(12,6) READS SQL DATA NOT DETERMINISTIC
            BEGIN
                DECLARE v_tier VARCHAR(20); DECLARE v_add_bp DECIMAL(18,6) DEFAULT 0; DECLARE i INT DEFAULT 1;
                SELECT risk_tier INTO v_tier FROM v2_master_accounts WHERE acct_id = p_acct;
                WHILE i <= 8 DO
                    SET v_add_bp = v_add_bp + MOD(p_acct * 31 + i * 17, 97) * 0.000001;
                    SET i = i + 1;
                END WHILE;
                RETURN ROUND((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005000 WHEN 'PLATINUM' THEN 0.008000 ELSE 0.012500 END) * (1 + v_add_bp), 6);
            END""")
print("  [OK] Exact base-10 M6 UDFs synchronized across Oracle, PostgreSQL, MySQL, and DuckDB.")

print("\n=== [3/4] Patching DuckDB M6 Expression in Isolated Worker ===")
worker_py = SCRIPTS / "v2_isolated_worker.py"
w_txt = worker_py.read_text(encoding="utf-8")
old_expr = 'expr = "(CASE m.risk_tier WHEN \'INSTITUTIONAL\' THEN 0.005 WHEN \'PLATINUM\' THEN 0.008 ELSE 0.0125 END) * (1.0 + (" + " + ".join([f"SIN((f.acct_id+{i})%97)*0.0001" for i in range(1,9)]) + "))"'
new_expr = 'expr = "(CASE m.risk_tier WHEN \'INSTITUTIONAL\' THEN 0.005000 WHEN \'PLATINUM\' THEN 0.008000 ELSE 0.012500 END) * (1 + (" + " + ".join([f"MOD(f.acct_id*31+{i}*17, 97)*0.000001" for i in range(1,9)]) + "))"'
assert old_expr in w_txt, "Target M6 expression not found in v2_isolated_worker.py"
w_txt = w_txt.replace(old_expr, new_expr)
worker_py.write_text(w_txt, encoding="utf-8", newline="\n")

# Refresh dataset SHA-256 manifest after updating DuckDB file schema
sha_lines = []
for f in sorted(LAKE_DIR.glob("canonical_*")) + sorted(LAKE_DIR.glob("nested_*")) + [duck_path]:
    if f.is_file():
        sha_lines.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}  ({f.stat().st_size:,} bytes)")
(V2 / "07_experiments_v2/raw_logs/dataset_v2_sha256.txt").write_text("\n".join(sha_lines) + "\n", encoding="utf-8")
print("  [OK] Worker updated & dataset_v2_sha256.txt refreshed.")

print("\n=== [4/4] Running Full 56-Execution Smoke Parity Audit (7 Modules x 2 Variants x 4 Engines) ===")
scales = {"M1": 20000, "M2": 1000000, "M3": 50000, "M4": 50000, "M5": 1000000, "M6": 20000, "M7": 200000}
for m, sc in scales.items():
    ref_rows, ref_sum = None, None
    for var in ["BASE", "OPT"]:
        parts = []
        for eng in ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]:
            res = subprocess.run([sys.executable, str(worker_py), eng, m, var, "WARM", str(sc)], capture_output=True, text=True)
            if res.returncode != 0:
                raise RuntimeError(f"Worker error on {eng} {m} {var}:\n{res.stderr}\n{res.stdout}")
            d = json.loads(res.stdout.strip().splitlines()[-1])
            if ref_rows is None:
                ref_rows, ref_sum = d["rows_out"], d["checksum"]
            assert d["rows_out"] == ref_rows and abs(d["checksum"] - ref_sum) <= 0.01, (
                f"Parity mismatch in {m} {var} {eng}: got ({d['rows_out']}, {d['checksum']}) vs ({ref_rows}, {ref_sum})"
            )
            extra = f"/{d['disk_mb']:.1f}MB" if m == "M7" else (f"/{d['egress_mb']:.1f}MB" if m == "M2" and var == "BASE" else "")
            parts.append(f"{eng}={d['elapsed_s']:.3f}s{extra}")
        print(f"  [PASS] {m}-{var:<4} (rows={ref_rows:>9,}, sum={ref_sum:>15,.2f}) -> " + " | ".join(parts))

print("\n[100% ZERO-BIAS PARITY VERIFIED] All 56 combinations (M1..M7 x BASE/OPT x 4 Engines) match exact rows & checksums!")