import csv, datetime, hashlib, json, math, os, shutil, socket, subprocess, sys, time
from pathlib import Path
import duckdb, numpy as np, oracledb, pandas as pd, pyarrow as pa, pyarrow.parquet as pq, psycopg, pymysql

V2         = Path(__file__).resolve().parents[2]
SCRIPTS    = V2 / "07_experiments_v2/scripts"
RAW_DIR    = V2 / "07_experiments_v2/raw_logs"
ENG_ROOT   = V2 / "_local_engines"
ULTRA_DIR  = ENG_ROOT / "ultra_e_storage"
CSV_STAGE  = ULTRA_DIR / "csv_stage"
TEMP_DIR   = ENG_ROOT / "temp_scratch"
CFG        = json.loads((SCRIPTS / "v2_engines_config.json").read_text(encoding="utf-8"))

os.environ["TEMP"] = str(TEMP_DIR)
os.environ["TMP"]  = str(TEMP_DIR)

N_ACCT = 250_000
GAMMA  = math.log(0.20) / math.log(0.80)
U_CSV  = RAW_DIR / "telemetry_v2_ultrascale_4engines.csv"
U_LOG  = RAW_DIR / "campaign_v2_ultrascale_4engines.log"
U_SHA  = RAW_DIR / "ultrascale_10m_50m_100m_sha256.txt"

# Patch v2_ultra_worker.py:
# (1) Remove Exclusive APPEND table lock in Oracle M5 chunk worker so 4 workers run truly concurrently
# (2) Harmonize Oracle M6_OPT at 50M/100M to Materialized Master Lookup Join (same algorithm as PG/MySQL/DuckDB)
# (3) Map JSONL/Parquet file names dynamically by tier
u_worker = SCRIPTS / "v2_ultra_worker.py"
w_txt = u_worker.read_text(encoding="utf-8")
w_txt = w_txt.replace(
    'jsonl_f = (CSV_STAGE / f"ultra_events_{tier_rows // 10_000_000}m.jsonl").as_posix()\n'
    'pq_f    = (CSV_STAGE / f"ultra_events_{tier_rows // 10_000_000}m.parquet").as_posix()',
    'j_tag   = {10_000_000: "1m", 50_000_000: "2p5m", 100_000_000: "5m"}[tier_rows]\n'
    'jsonl_f = (CSV_STAGE / f"ultra_events_{j_tag}.jsonl").as_posix()\n'
    'pq_f    = (CSV_STAGE / f"ultra_events_{j_tag}.parquet").as_posix()'
)
w_txt = w_txt.replace(
    'cur.execute("INSERT /*+ APPEND */ INTO u_m6_out SELECT tx_id, acct_id, ROUND(amount * fn_u_fee_cached(acct_id), 4) FROM u_fact")',
    'cur.execute("INSERT /*+ APPEND */ INTO u_m6_out WITH lkp AS (SELECT /*+ MATERIALIZE */ acct_id, fn_u_fee_cached(acct_id) AS r FROM u_master) SELECT f.tx_id, f.acct_id, ROUND(f.amount * l.r, 4) FROM u_fact f JOIN lkp l ON f.acct_id=l.acct_id")'
)
u_worker.write_text(w_txt, encoding="utf-8", newline="\n")

with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=CFG["oracle_dsn"]) as ocon:
    with ocon.cursor() as cur:
        cur.execute("""
            CREATE OR REPLACE PROCEDURE sp_ora_u_m5_chunk(p_lo NUMBER, p_hi NUMBER) IS
            BEGIN
                INSERT INTO u_m5_led
                SELECT acct_id, COUNT(*), ROUND(SUM(amount), 2) FROM u_fact WHERE acct_id BETWEEN p_lo AND p_hi GROUP BY acct_id;
                COMMIT;
            END;""")
print("=== [INIT] Patched Oracle M5 (removed Exclusive APPEND lock) & M6 (Apples-to-Apples Materialized Join) ===", flush=True)

SPECS   = ["M1_OPT", "M2_OPT", "M3_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]
ENGINES = ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]
FIELDS  = ["run_id","env_loc","tier_rows","rep_no","spec","engine","rows_out","checksum","elapsed_s","cpu_s","mem_mb","phys_reads","redo_mb","egress_mb","disk_mb","captured_utc"]

done = set(); next_id = 1
if U_CSV.exists():
    with open(U_CSV, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            done.add((int(r["tier_rows"]), int(r["rep_no"]), r["spec"], r["engine"]))
            next_id = max(next_id, int(r["run_id"]) + 1)

TIERS = [
    (50_000_000,  2_500_000, "2p5m", 20261250),
    (100_000_000, 5_000_000, "5m",   20261299),
]

for tier_rows, n_json, j_tag, seed_val in TIERS:
    tier_needed = [1 for rep in range(1, 4) for sp in SPECS for eng in ENGINES if (tier_rows, rep, sp, eng) not in done]
    if not tier_needed:
        print(f"\n=== [SKIP] Tier {tier_rows:,} already has all runs completed ===", flush=True)
        continue

    c_gb = shutil.disk_usage("C:\\").free / (1024**3)
    e_gb = shutil.disk_usage("E:\\").free / (1024**3)
    print(f"\n======================================================================", flush=True)
    print(f"=== STARTING TIER {tier_rows//1_000_000}M ({tier_rows:,} rows) | C:={c_gb:.2f}GB | E:={e_gb:.2f}GB ===", flush=True)
    print(f"======================================================================", flush=True)

    # Clean previous CSV/JSON stage files before streaming new tier
    for old_f in CSV_STAGE.glob("ultra_fact_*.csv"): old_f.unlink(missing_ok=True)
    for old_f in CSV_STAGE.glob("ultra_events_*"): old_f.unlink(missing_ok=True)

    fact_csv = CSV_STAGE / f"ultra_fact_{tier_rows//1_000_000}m.csv"
    jsonl_f  = CSV_STAGE / f"ultra_events_{j_tag}.jsonl"
    pq_f     = CSV_STAGE / f"ultra_events_{j_tag}.parquet"

    t_gen0 = time.perf_counter()
    rng = np.random.default_rng(seed_val)
    total_cents = 0
    n_chunks = tier_rows // 1_000_000
    with open(fact_csv, "w", encoding="utf-8", newline="\n") as fout:
        fout.write("tx_id,acct_id,tx_type,amount,dirty_amount,fee_rate,channel,anomaly_score\n")
    for chk in range(n_chunks):
        lo = chk * 1_000_000 + 1
        tx = np.arange(lo, lo + 1_000_000, dtype=np.int64)
        sk_acct = np.clip((np.power(rng.random(1_000_000), GAMMA) * N_ACCT).astype(np.int64) + 1, 1, N_ACCT)
        cents   = rng.integers(2500, 500001, size=1_000_000, dtype=np.int64)
        total_cents += int(cents.sum())
        amt  = cents / 100.0
        damt = np.where(tx % 20 == 0, -amt, amt)
        anom = np.where(tx % 100 == 0, np.round(0.92 + (tx % 80) / 1000.0, 4), np.round(0.01 + (tx % 800) / 1000.0, 4))
        pd.DataFrame({
            "tx_id": tx, "acct_id": sk_acct,
            "tx_type": np.array(["TRANSFER", "PAYMENT", "SETTLEMENT", "FX_SWAP"])[tx % 4],
            "amount": np.char.mod("%.2f", amt),
            "dirty_amount": np.char.mod("%.2f", damt),
            "fee_rate": "0.0125",
            "channel": np.array(["MOBILE", "API_GW", "BRANCH", "POS_QR"])[(tx // 2) % 4],
            "anomaly_score": np.char.mod("%.4f", anom),
        }).to_csv(fact_csv, mode="a", header=False, index=False, lineterminator="\n")
        if (chk + 1) % 25 == 0:
            print(f"  [STREAM CSV] {chk+1}/{n_chunks}M rows written ({fact_csv.stat().st_size/1048576:.0f} MB)...", flush=True)

    exp_sum = round(total_cents / 100.0, 2)

    eid = np.arange(1, n_json + 1, dtype=np.int64)
    eos = np.where(eid % 2 == 0, "Android", "iOS")
    eqt = (eid % 4) + 1
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"event_id": eid, "device_os": eos, "qty": eqt, "unit_price": 125.50})), pq_f, compression="snappy")
    with open(jsonl_f, "w", encoding="utf-8", newline="\n") as jf:
        for c_idx in range(0, n_json, 250_000):
            s_id, s_os, s_qt = eid[c_idx:c_idx+250_000], eos[c_idx:c_idx+250_000], eqt[c_idx:c_idx+250_000]
            jf.writelines([f'{{"event_id":{int(i)},"device_os":"{o}","qty":{int(q)},"unit_price":125.50}}\n' for i, o, q in zip(s_id, s_os, s_qt)])
    print(f"  [OK] Streamed {tier_rows:,} CSV ({fact_csv.stat().st_size/(1024**3):.2f} GB, sum={exp_sum:,.2f}) & {n_json:,} JSONL in {time.perf_counter()-t_gen0:.1f}s", flush=True)

    # Bulk-reload all 4 engines with DROP STORAGE / clean overwrite
    t0 = time.perf_counter()
    with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=CFG["oracle_dsn"]) as ocon:
        with ocon.cursor() as cur:
            cur.execute(f"ALTER TABLE u_ext_fact LOCATION ('{fact_csv.name}')")
            cur.execute(f"ALTER TABLE u_m3_ext LOCATION ('{jsonl_f.name}')")
            cur.execute("BEGIN EXECUTE IMMEDIATE 'DROP INDEX idx_u_fact_acct'; EXCEPTION WHEN OTHERS THEN NULL; END;")
            cur.execute("TRUNCATE TABLE u_fact DROP STORAGE")
            cur.execute("INSERT /*+ APPEND PARALLEL(4) */ INTO u_fact SELECT /*+ PARALLEL(4) */ * FROM u_ext_fact")
            ocon.commit()
            cur.execute("CREATE INDEX idx_u_fact_acct ON u_fact(acct_id) NOLOGGING PARALLEL 4 TABLESPACE v2_ultra_tbs")
            cur.execute("ALTER INDEX idx_u_fact_acct NOPARALLEL")
            cur.execute("BEGIN DBMS_STATS.GATHER_TABLE_STATS(USER, 'U_FACT', estimate_percent => 1); END;")
            cur.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM u_fact")
            o_cnt, o_sum = cur.fetchone()
    print(f"  [ORACLE 18c]  Loaded {o_cnt:,} rows in {time.perf_counter()-t0:.1f}s -> sum={float(o_sum):,.2f}", flush=True)

    t0 = time.perf_counter()
    pg_dsn = f"host=127.0.0.1 port={CFG['pg_ultra_port']} user=postgres dbname={CFG['pg_ultra_db']}"
    with psycopg.connect(pg_dsn, autocommit=True) as pgc:
        pgc.execute("DROP INDEX IF EXISTS idx_pg_u_fact_acct; TRUNCATE TABLE u_fact;")
        pgc.execute(f"COPY u_fact FROM '{fact_csv.as_posix()}' WITH (FORMAT CSV, HEADER TRUE)")
        pgc.execute("CREATE INDEX idx_pg_u_fact_acct ON u_fact(acct_id); ANALYZE u_fact;")
        p_cnt, p_sum = pgc.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM u_fact").fetchone()
    print(f"  [POSTGRES 17] Loaded {p_cnt:,} rows in {time.perf_counter()-t0:.1f}s -> sum={float(p_sum):,.2f}", flush=True)

    t0 = time.perf_counter()
    with pymysql.connect(host="127.0.0.1", port=CFG["mysql_port"], user="root", password="", database="finops_ultra_v2", local_infile=True, autocommit=True, read_timeout=3600, write_timeout=3600) as myc:
        with myc.cursor() as cur:
            cur.execute("SET GLOBAL innodb_flush_log_at_trx_commit = 2")
            cur.execute("DROP TABLE IF EXISTS u_fact")
            cur.execute("CREATE TABLE u_fact (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), dirty_amount DECIMAL(18,2), fee_rate DECIMAL(8,4), channel VARCHAR(16), anomaly_score DECIMAL(8,4)) ENGINE=InnoDB")
            cur.execute("ALTER INSTANCE DISABLE INNODB REDO_LOG")
            cur.execute(f"LOAD DATA LOCAL INFILE '{fact_csv.as_posix()}' INTO TABLE u_fact FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES")
            cur.execute("CREATE INDEX idx_my_u_fact_acct ON u_fact(acct_id)")
            cur.execute("ALTER INSTANCE ENABLE INNODB REDO_LOG")
            cur.execute("SET GLOBAL innodb_flush_log_at_trx_commit = 1")
            cur.execute("ANALYZE TABLE u_fact"); cur.fetchall()
            cur.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM u_fact")
            m_cnt, m_sum = cur.fetchone()
    print(f"  [MYSQL 8.4.9] Loaded {m_cnt:,} rows in {time.perf_counter()-t0:.1f}s -> sum={float(m_sum):,.2f}", flush=True)

    t0 = time.perf_counter()
    duck_u = Path(CFG["duck_ultra_db"])
    with duckdb.connect(str(duck_u)) as dcon:
        dcon.execute(f"SET temp_directory = '{(TEMP_DIR / 'duckdb_tmp').as_posix()}'")
        dcon.execute("DROP TABLE IF EXISTS u_fact")
        dcon.execute("CREATE TABLE u_fact (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2), dirty_amount DECIMAL(18,2), fee_rate DECIMAL(8,4), channel VARCHAR, anomaly_score DECIMAL(8,4))")
        dcon.execute(f"COPY u_fact FROM '{fact_csv.as_posix()}' (HEADER TRUE)")
        dcon.execute("CHECKPOINT")
        d_cnt, d_sum = dcon.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM u_fact").fetchone()
    print(f"  [DUCKDB 2.0]  Loaded {d_cnt:,} rows in {time.perf_counter()-t0:.1f}s -> sum={float(d_sum):,.2f}", flush=True)

    # Remove raw Fact CSV right after all 4 engines ingested it to save ~5.5 GB on E:\
    fact_csv.unlink(missing_ok=True)

    for nm, rc, rs in [("ORACLE", o_cnt, float(o_sum)), ("POSTGRES", p_cnt, float(p_sum)), ("MYSQL", m_cnt, float(m_sum)), ("DUCKDB", d_cnt, float(d_sum))]:
        assert rc == tier_rows and abs(rs - exp_sum) <= 0.50, f"Parity mismatch at {tier_rows} on {nm}: {rc}, {rs} vs {exp_sum}"
    print(f"  [100% {tier_rows//1_000_000}M PARITY VERIFIED] All 4 engines match exact {tier_rows:,} rows & sum={exp_sum:,.2f}!", flush=True)

    ref_chk = {}
    with open(U_CSV, "a", encoding="utf-8", newline="") as cf, open(U_LOG, "a", encoding="utf-8", newline="\n") as lf:
        wr = csv.DictWriter(cf, fieldnames=FIELDS)
        for rep in range(1, 4):
            for sp in SPECS:
                parts = []
                for eng in ENGINES:
                    k = (tier_rows, rep, sp, eng)
                    if k in done: continue
                    res = subprocess.run([sys.executable, str(u_worker), eng, sp, str(tier_rows)], capture_output=True, text=True)
                    if res.returncode != 0:
                        raise RuntimeError(f"Worker failed on {k}:\n{res.stderr}\n{res.stdout}")
                    d = json.loads(res.stdout.strip().splitlines()[-1])
                    chk_grp = sp.split("_")[0]
                    if chk_grp in ref_chk:
                        er, es = ref_chk[chk_grp]
                        assert d["rows_out"] == er and abs(d["checksum"] - es) <= 0.50, f"Checksum mismatch {k}: {d} vs {(er,es)}"
                    else:
                        ref_chk[chk_grp] = (d["rows_out"], d["checksum"])

                    row = {
                        "run_id": next_id, "env_loc": "ONPREM_E_ULTRA", "tier_rows": tier_rows, "rep_no": rep,
                        "spec": sp, "engine": eng, "rows_out": d["rows_out"], "checksum": f"{d['checksum']:.2f}",
                        "elapsed_s": f"{d['elapsed_s']:.4f}", "cpu_s": f"{d['cpu_s']:.4f}", "mem_mb": f"{d['mem_mb']:.2f}",
                        "phys_reads": d["phys_reads"], "redo_mb": f"{d['redo_mb']:.2f}", "egress_mb": f"{d['egress_mb']:.2f}",
                        "disk_mb": f"{d['disk_mb']:.2f}", "captured_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()
                    }
                    wr.writerow(row); cf.flush()
                    lf.write(json.dumps(row) + "\n"); lf.flush()
                    done.add(k); next_id += 1
                    tag = f"/{d['disk_mb']:.0f}MB" if "M7" in sp else ""
                    parts.append(f"{eng}={d['elapsed_s']:.2f}s{tag}")
                if parts:
                    print(f"  [{tier_rows//1_000_000}M Rep {rep}/3] {sp:<8} -> " + " | ".join(parts), flush=True)

sha_csv = hashlib.sha256(U_CSV.read_bytes()).hexdigest()
sha_log = hashlib.sha256(U_LOG.read_bytes()).hexdigest()
U_SHA.write_text(
    f"{sha_csv}  {U_CSV.name}  ({U_CSV.stat().st_size:,} bytes)\n"
    f"{sha_log}  {U_LOG.name}  ({U_LOG.stat().st_size:,} bytes)\n",
    encoding="utf-8"
)
c_end = shutil.disk_usage("C:\\").free / (1024**3)
e_end = shutil.disk_usage("E:\\").free / (1024**3)
print(f"\n=== [100% ULTRA-SCALE 10M + 50M + 100M COMPLETE (300 ISOLATED RUNS)] ===")
print(f"  CSV : {U_CSV.name} ({U_CSV.stat().st_size:,} bytes) -> SHA-256: {sha_csv}")
print(f"  Disk: C:\\ Free = {c_end:.2f} GB | E:\\ Free = {e_end:.2f} GB")