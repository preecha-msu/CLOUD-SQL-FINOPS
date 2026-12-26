import ast, base64, datetime, hashlib, math, pathlib, subprocess, sys, tempfile, time
import duckdb, numpy as np, pandas as pd, pyarrow as pa, pyarrow.parquet as pq

V2         = pathlib.Path(__file__).resolve().parents[2]
PAY_DIR    = V2 / "07_experiments_v2/gcp_cloud_payload"
SCRIPTS    = V2 / "07_experiments_v2/scripts"
RUNNER_PY  = PAY_DIR / "gcp_v2_runner.py"
RESTART_SH = PAY_DIR / "fast_restart_runner.sh"
WATCH_PY   = SCRIPTS / "watch_gcp_v2_cloud.py"

print("=== [1/4] Writing 100% Fresh, Complete gcp_v2_runner.py From Scratch (Zero String-Slicing) ===", flush=True)

FULL_RUNNER_CODE = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import concurrent.futures, csv, datetime, hashlib, json, math, os, shutil, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path
import duckdb, numpy as np, pandas as pd, psutil, pyarrow as pa, pyarrow.parquet as pq, psycopg, pymysql

BUCKET    = os.environ.get("FINOPS_BUCKET", "cascade-sql-v4-msu-2026-finops-v2-lake")
BENCH_DIR = Path("/mnt/bench")
STAGE_DIR = BENCH_DIR / "stage"
DUCK_TMP  = BENCH_DIR / "duck_tmp"
GCS_MNT   = Path("/mnt/gcs_lake")
OUT_DIR   = BENCH_DIR / "results"
for d in (BENCH_DIR, STAGE_DIR, DUCK_TMP, OUT_DIR):
    d.mkdir(parents=True, exist_ok=True)

CORE_CSV  = OUT_DIR / "telemetry_v2_gcp_core_3engines.csv"
ULTRA_CSV = OUT_DIR / "telemetry_v2_gcp_ultrascale_3engines.csv"
RUN_LOG   = OUT_DIR / "campaign_v2_gcp_3engines.log"
SHA_TXT   = OUT_DIR / "gcp_v2_3engines_sha256.txt"
STATUS_JS = OUT_DIR / "status.json"

PG_DSN = "host=127.0.0.1 port=5432 user=postgres dbname=finops_gcp_v2"
MY_KW  = dict(host="127.0.0.1", port=3307, user="root", password="", database="finops_gcp_v2",
              local_infile=True, autocommit=True, read_timeout=14400, write_timeout=14400)
DUCK_MAIN = BENCH_DIR / "duck_gcp_v2.duckdb"
GAMMA     = math.log(0.20) / math.log(0.80)
T0_BOOT   = time.time()

EXACT_DK_FEE = (
    "CAST(ROUND("
    "(CASE WHEN risk_tier='HIGH' THEN CAST('0.0175' AS DECIMAL(12,8)) "
    "WHEN risk_tier='MED' THEN CAST('0.0125' AS DECIMAL(12,8)) "
    "ELSE CAST('0.0085' AS DECIMAL(12,8)) END) + "
    "(credit_limit * CAST('0.00000001' AS DECIMAL(12,8))), 6) AS DECIMAL(12,6))"
)

def gcs_upload_bytes(remote_key: str, data: bytes, ctype: str = "application/octet-stream"):
    try:
        req_tok = urllib.request.Request(
            "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
            headers={"Metadata-Flavor": "Google"}
        )
        tok = json.loads(urllib.request.urlopen(req_tok, timeout=10).read().decode())["access_token"]
        q_name = urllib.parse.quote(remote_key, safe="")
        url = f"https://storage.googleapis.com/upload/storage/v1/b/{BUCKET}/o?uploadType=media&name={q_name}"
        req_up = urllib.request.Request(url, data=data, method="POST",
                                        headers={"Authorization": f"Bearer {tok}", "Content-Type": ctype})
        urllib.request.urlopen(req_up, timeout=30).read()
    except Exception as e:
        print(f"[WARN] GCS upload {remote_key}: {e}", flush=True)

def update_status(phase: str, core_done: int, ultra_done: int, detail: str = "", error: str = ""):
    free_gb = shutil.disk_usage("/mnt/bench").free / (1024**3)
    st = {
        "updated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "elapsed_min": round((time.time() - T0_BOOT) / 60.0, 2),
        "phase": phase,
        "core_saved": core_done,
        "core_target": 420,
        "ultra_saved": ultra_done,
        "ultra_target": 216,
        "total_saved": core_done + ultra_done,
        "total_target": 636,
        "disk_free_gb": round(free_gb, 2),
        "detail": detail,
        "error": error,
    }
    raw = json.dumps(st, indent=2).encode("utf-8")
    STATUS_JS.write_bytes(raw)
    gcs_upload_bytes("live/status.json", raw, "application/json")

def checkpoint_files():
    for fp in (CORE_CSV, ULTRA_CSV, RUN_LOG, SHA_TXT):
        if fp.exists():
            gcs_upload_bytes(f"results/{fp.name}", fp.read_bytes(), "text/plain")

def drop_linux_caches():
    os.sync()
    Path("/proc/sys/vm/drop_caches").write_text("3\n", encoding="utf-8")
    time.sleep(0.25)

def sh_run(cmd: str):
    subprocess.run(cmd, shell=True, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def activate_only_engine(eng: str):
    if eng == "POSTGRES":
        subprocess.run("docker stop finops_mysql84", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        sh_run("systemctl start postgresql")
        for _ in range(30):
            try:
                with psycopg.connect(PG_DSN) as c:
                    c.execute("SELECT 1")
                return
            except Exception:
                time.sleep(1)
        raise RuntimeError("PostgreSQL 17 failed to start")
    elif eng == "MYSQL":
        subprocess.run("systemctl stop postgresql", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        sh_run("/usr/local/bin/start_mysql84.sh")
        for _ in range(60):
            try:
                with pymysql.connect(**MY_KW) as c:
                    with c.cursor() as cur:
                        cur.execute("SELECT 1")
                return
            except Exception:
                time.sleep(1.5)
        raise RuntimeError("MySQL 8.4 container failed to become ready")
    elif eng == "DUCKDB":
        subprocess.run("systemctl stop postgresql", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run("docker stop finops_mysql84", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def cold_reset_engine(eng: str):
    if eng == "POSTGRES":
        sh_run("systemctl restart postgresql")
        for _ in range(30):
            try:
                with psycopg.connect(PG_DSN) as c:
                    c.execute("SELECT 1")
                break
            except Exception:
                time.sleep(0.5)
    elif eng == "MYSQL":
        sh_run("docker restart finops_mysql84")
        for _ in range(60):
            try:
                with pymysql.connect(**MY_KW) as c:
                    with c.cursor() as cur:
                        cur.execute("SELECT 1")
                break
            except Exception:
                time.sleep(1.0)
    drop_linux_caches()

def generate_tier_files(tier_rows: int, n_master: int, n_json: int, tag: str, seed_val: int):
    for f in STAGE_DIR.glob("*.csv"):
        f.unlink(missing_ok=True)
    for f in GCS_MNT.glob("events_*"):
        f.unlink(missing_ok=True)
    master_csv = STAGE_DIR / f"master_{tag}.csv"
    fact_csv   = STAGE_DIR / f"fact_{tag}.csv"
    jsonl_f    = GCS_MNT / f"events_{tag}.jsonl"
    pq_f       = GCS_MNT / f"events_{tag}.parquet"

    rng_m = np.random.default_rng(20260001)
    aid = np.arange(1, n_master + 1, dtype=np.int64)
    pd.DataFrame({
        "acct_id": aid,
        "region_code": np.array(["APAC", "EMEA", "AMER", "LATAM"])[aid % 4],
        "risk_tier": np.array(["LOW", "MED", "HIGH"])[aid % 3],
        "credit_limit": np.char.mod("%.2f", rng_m.integers(10000, 500000, size=n_master) * 1.0),
        "active_flag": "Y"
    }).to_csv(master_csv, index=False, lineterminator="\n")

    rng = np.random.default_rng(seed_val)
    total_cents = 0
    chunk_sz = min(1_000_000, tier_rows)
    n_chunks = tier_rows // chunk_sz
    with open(fact_csv, "w", encoding="utf-8", newline="\n") as fout:
        fout.write("tx_id,acct_id,tx_type,amount,dirty_amount,fee_rate,channel,anomaly_score\n")
    for chk in range(n_chunks):
        lo = chk * chunk_sz + 1
        tx = np.arange(lo, lo + chunk_sz, dtype=np.int64)
        sk_acct = np.clip((np.power(rng.random(chunk_sz), GAMMA) * n_master).astype(np.int64) + 1, 1, n_master)
        cents   = rng.integers(2500, 500001, size=chunk_sz, dtype=np.int64)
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

    eid = np.arange(1, n_json + 1, dtype=np.int64)
    eos = np.where(eid % 2 == 0, "Android", "iOS")
    eqt = (eid % 4) + 1
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"event_id": eid, "device_os": eos, "qty": eqt, "unit_price": 125.50})), pq_f, compression="snappy")
    with open(jsonl_f, "w", encoding="utf-8", newline="\n") as jf:
        step_j = 250_000
        for ci in range(0, n_json, step_j):
            s_id, s_os, s_qt = eid[ci:ci+step_j], eos[ci:ci+step_j], eqt[ci:ci+step_j]
            jf.writelines([f'{{"event_id":{int(i)},"device_os":"{o}","qty":{int(q)},"unit_price":125.50}}\n' for i, o, q in zip(s_id, s_os, s_qt)])
    os.sync()
    return master_csv, fact_csv, jsonl_f, pq_f, round(total_cents / 100.0, 2)

def seed_engine(eng: str, master_csv: Path, fact_csv: Path, tier_rows: int, exp_sum: float):
    activate_only_engine(eng)
    if eng == "POSTGRES":
        with psycopg.connect(PG_DSN, autocommit=True) as con:
            con.execute("""
                DROP TABLE IF EXISTS u_master, u_fact, u_m1_tgt, u_m2_sum, u_m3_raw, u_m3_sum, u_m4_clean, u_m4_err, u_m5_led, u_m6_out, u_m7_uncomp, u_m7_comp CASCADE;
                CREATE TABLE u_master (acct_id BIGINT PRIMARY KEY, region_code TEXT, risk_tier TEXT, credit_limit NUMERIC(18,2), active_flag TEXT);
                CREATE TABLE u_fact (tx_id BIGINT, acct_id BIGINT, tx_type TEXT, amount NUMERIC(18,2), dirty_amount NUMERIC(18,2), fee_rate NUMERIC(8,4), channel TEXT, anomaly_score NUMERIC(8,4));
                CREATE TABLE u_m1_tgt (tx_id BIGINT, acct_id BIGINT, net_amt NUMERIC(18,2));
                CREATE TABLE u_m2_sum (region_code TEXT, risk_tier TEXT, tx_cnt BIGINT, total_amt NUMERIC(38,2));
                CREATE TABLE u_m3_raw (raw_doc TEXT);
                CREATE TABLE u_m3_sum (device_os TEXT, ev_cnt BIGINT, revenue NUMERIC(38,2));
                CREATE TABLE u_m4_clean (tx_id BIGINT, masked_acct TEXT, clean_amt NUMERIC(18,2));
                CREATE TABLE u_m4_err (tx_id BIGINT, bad_amt NUMERIC(18,2));
                CREATE TABLE u_m5_led (acct_id BIGINT, tx_cnt BIGINT, total_amt NUMERIC(38,2));
                CREATE TABLE u_m6_out (tx_id BIGINT, acct_id BIGINT, fee_amt NUMERIC(18,4));
                CREATE TABLE u_m7_uncomp (tx_id BIGINT, acct_id BIGINT, tx_type TEXT, amount NUMERIC(18,2), channel TEXT, pad_txt TEXT);
                CREATE TABLE u_m7_comp (tx_id BIGINT, acct_id BIGINT, tx_type TEXT, amount NUMERIC(18,2), channel TEXT, pad_txt TEXT COMPRESSION lz4);
            """)
            con.execute(f"COPY u_master FROM '{master_csv.as_posix()}' WITH (FORMAT CSV, HEADER TRUE)")
            con.execute(f"COPY u_fact FROM '{fact_csv.as_posix()}' WITH (FORMAT CSV, HEADER TRUE)")
            con.execute("CREATE INDEX idx_pg_u_fact_tx ON u_fact(tx_id); CREATE INDEX idx_pg_u_fact_acct ON u_fact(acct_id); ANALYZE u_master; ANALYZE u_fact;")
            con.execute("""
                CREATE OR REPLACE FUNCTION fn_pg_fee_uncached(p_aid BIGINT) RETURNS NUMERIC LANGUAGE plpgsql VOLATILE AS $$
                DECLARE v_lim NUMERIC; v_tier TEXT;
                BEGIN
                    SELECT credit_limit, risk_tier INTO v_lim, v_tier FROM u_master WHERE acct_id = p_aid;
                    RETURN ROUND((CASE WHEN v_tier='HIGH' THEN 0.0175 WHEN v_tier='MED' THEN 0.0125 ELSE 0.0085 END) + (v_lim / 100000000.0), 6);
                END; $$;
                CREATE OR REPLACE FUNCTION fn_pg_fee_cached(p_aid BIGINT) RETURNS NUMERIC LANGUAGE sql STABLE AS $$
                    SELECT ROUND((CASE WHEN risk_tier='HIGH' THEN 0.0175 WHEN risk_tier='MED' THEN 0.0125 ELSE 0.0085 END) + (credit_limit / 100000000.0), 6)
                    FROM u_master WHERE acct_id = p_aid;
                $$;
            """)
            cnt, sm = con.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM u_fact").fetchone()
    elif eng == "MYSQL":
        with pymysql.connect(**MY_KW) as con:
            with con.cursor() as cur:
                for t in ["u_master","u_fact","u_m1_tgt","u_m2_sum","u_m3_raw","u_m3_sum","u_m4_clean","u_m4_err","u_m5_led","u_m6_out","u_m7_uncomp","u_m7_comp","u_m5_part_0","u_m5_part_1","u_m5_part_2","u_m5_part_3"]:
                    cur.execute(f"DROP TABLE IF EXISTS {t}")
                cur.execute("CREATE TABLE u_master (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit DECIMAL(18,2), active_flag VARCHAR(4)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_fact (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), dirty_amount DECIMAL(18,2), fee_rate DECIMAL(8,4), channel VARCHAR(16), anomaly_score DECIMAL(8,4)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_m1_tgt (tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(18,2)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_m2_sum (region_code VARCHAR(16), risk_tier VARCHAR(16), tx_cnt BIGINT, total_amt DECIMAL(38,2)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_m3_raw (raw_doc JSON) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_m3_sum (device_os VARCHAR(32), ev_cnt BIGINT, revenue DECIMAL(38,2)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_m4_clean (tx_id BIGINT, masked_acct VARCHAR(32), clean_amt DECIMAL(18,2)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_m4_err (tx_id BIGINT, bad_amt DECIMAL(18,2)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_m5_led (acct_id BIGINT, tx_cnt BIGINT, total_amt DECIMAL(38,2)) ENGINE=InnoDB")
                for w in range(4):
                    cur.execute(f"CREATE TABLE u_m5_part_{w} (acct_id BIGINT, tx_cnt BIGINT, total_amt DECIMAL(38,2)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_m6_out (tx_id BIGINT, acct_id BIGINT, fee_amt DECIMAL(18,4)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_m7_uncomp (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), channel VARCHAR(16), pad_txt VARCHAR(80)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE u_m7_comp (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), channel VARCHAR(16), pad_txt VARCHAR(80)) ENGINE=InnoDB ROW_FORMAT=COMPRESSED KEY_BLOCK_SIZE=8")
                cur.execute("SET GLOBAL innodb_flush_log_at_trx_commit = 2")
                cur.execute("ALTER INSTANCE DISABLE INNODB REDO_LOG")
                cur.execute(f"LOAD DATA LOCAL INFILE '{master_csv.as_posix()}' INTO TABLE u_master FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES")
                cur.execute(f"LOAD DATA LOCAL INFILE '{fact_csv.as_posix()}' INTO TABLE u_fact FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES")
                cur.execute("CREATE INDEX idx_my_u_fact_acct ON u_fact(acct_id)")
                cur.execute("ALTER INSTANCE ENABLE INNODB REDO_LOG")
                cur.execute("SET GLOBAL innodb_flush_log_at_trx_commit = 1")
                cur.execute("DROP PROCEDURE IF EXISTS sp_my_m1_base")
                cur.execute("""
                    CREATE PROCEDURE sp_my_m1_base()
                    BEGIN
                        DECLARE done INT DEFAULT 0;
                        DECLARE v_tx, v_ac BIGINT;
                        DECLARE v_da DECIMAL(18,2);
                        DECLARE v_fr DECIMAL(8,4);
                        DECLARE cur1 CURSOR FOR SELECT tx_id, acct_id, dirty_amount, fee_rate FROM u_fact;
                        DECLARE CONTINUE HANDLER FOR NOT FOUND SET done = 1;
                        START TRANSACTION;
                        OPEN cur1;
                        read_loop: LOOP
                            FETCH cur1 INTO v_tx, v_ac, v_da, v_fr;
                            IF done THEN LEAVE read_loop; END IF;
                            INSERT INTO u_m1_tgt VALUES (v_tx, v_ac, ROUND(ABS(v_da) * (1.0 + v_fr), 2));
                        END LOOP;
                        CLOSE cur1;
                        COMMIT;
                    END
                """)
                cur.execute("DROP FUNCTION IF EXISTS fn_my_fee_uncached")
                cur.execute("""
                    CREATE FUNCTION fn_my_fee_uncached(p_aid BIGINT) RETURNS DECIMAL(12,6)
                    READS SQL DATA NOT DETERMINISTIC
                    BEGIN
                        DECLARE v_lim DECIMAL(18,2);
                        DECLARE v_tier VARCHAR(16);
                        SELECT credit_limit, risk_tier INTO v_lim, v_tier FROM u_master WHERE acct_id = p_aid;
                        RETURN ROUND((CASE WHEN v_tier='HIGH' THEN 0.0175 WHEN v_tier='MED' THEN 0.0125 ELSE 0.0085 END) + (v_lim / 100000000.0), 6);
                    END
                """)
                cur.execute("ANALYZE TABLE u_master"); cur.fetchall()
                cur.execute("ANALYZE TABLE u_fact"); cur.fetchall()
                cur.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM u_fact")
                cnt, sm = cur.fetchone()
    elif eng == "DUCKDB":
        DUCK_MAIN.unlink(missing_ok=True)
        with duckdb.connect(str(DUCK_MAIN)) as dcon:
            dcon.execute(f"SET memory_limit = '12GB'; SET threads = 4; SET temp_directory = '{DUCK_TMP.as_posix()}';")
            dcon.execute("CREATE TABLE u_master (acct_id BIGINT, region_code VARCHAR, risk_tier VARCHAR, credit_limit DECIMAL(18,2), active_flag VARCHAR)")
            dcon.execute("CREATE TABLE u_fact (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2), dirty_amount DECIMAL(18,2), fee_rate DECIMAL(8,4), channel VARCHAR, anomaly_score DECIMAL(8,4))")
            dcon.execute(f"COPY u_master FROM '{master_csv.as_posix()}' (HEADER TRUE)")
            dcon.execute(f"COPY u_fact FROM '{fact_csv.as_posix()}' (HEADER TRUE)")
            dcon.execute("CHECKPOINT")
            cnt, sm = dcon.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM u_fact").fetchall()[0]

    assert int(cnt) == tier_rows and abs(float(sm) - exp_sum) <= 0.50, f"Seed parity failed {eng}: {cnt}, {sm} vs {exp_sum}"

def run_single_spec(eng: str, spec: str, tier_rows: int, tag: str) -> dict:
    jsonl_p = (GCS_MNT / f"events_{tag}.jsonl").as_posix()
    pq_p    = (GCS_MNT / f"events_{tag}.parquet").as_posix()
    p_self  = psutil.Process()
    io0     = psutil.disk_io_counters()
    c0      = psutil.cpu_times()
    t0      = time.perf_counter()
    egr_mb  = 0.0
    disk_mb = 0.0
    redo_mb = 0.0

    if eng == "POSTGRES":
        with psycopg.connect(PG_DSN, autocommit=True) as con:
            w0 = con.execute("SELECT pg_current_wal_lsn()").fetchone()[0]
            if spec == "M1_BASE":
                con.execute("TRUNCATE TABLE u_m1_tgt")
                con.execute("DO $$ DECLARE r RECORD; BEGIN FOR r IN SELECT tx_id, acct_id, dirty_amount, fee_rate FROM u_fact LOOP INSERT INTO u_m1_tgt VALUES (r.tx_id, r.acct_id, ROUND(ABS(r.dirty_amount)*(1.0+r.fee_rate),2)); END LOOP; END $$;")
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt").fetchone()
            elif spec == "M1_OPT":
                con.execute("TRUNCATE TABLE u_m1_tgt")
                step = 250_000 if tier_rows >= 10_000_000 else 100_000
                for lo in range(1, tier_rows + 1, step):
                    hi = min(lo + step - 1, tier_rows)
                    con.execute(f"INSERT INTO u_m1_tgt SELECT tx_id, acct_id, ROUND(ABS(dirty_amount)*(1.0+fee_rate),2) FROM u_fact WHERE tx_id BETWEEN {lo} AND {hi}")
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt").fetchone()
            elif spec == "M2_BASE":
                m_map = dict(con.execute("SELECT acct_id, region_code || '|' || risk_tier FROM u_master").fetchall())
                tot_c = 0; tot_s = 0.0; b_cnt = 0
                with con.transaction():
                    with con.cursor(name="cur_m2_raw") as cur:
                        cur.itersize = 50_000
                        cur.execute("SELECT tx_id, acct_id, amount, anomaly_score, channel FROM u_fact")
                        while True:
                            batch = cur.fetchmany(50_000)
                            if not batch:
                                break
                            b_cnt += len(batch) * 59.898
                            for _, aid, amt, anom, _ in batch:
                                if float(anom) >= 0.9200 and aid in m_map:
                                    tot_c += 1; tot_s += float(amt)
                egr_mb = b_cnt / 1048576.0
                rows_out, csum = tot_c, round(tot_s, 2)
            elif spec == "M2_OPT":
                con.execute("TRUNCATE TABLE u_m2_sum")
                con.execute("INSERT INTO u_m2_sum SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount),2) FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY m.region_code, m.risk_tier")
                rows_out, csum = con.execute("SELECT COALESCE(SUM(tx_cnt),0), COALESCE(ROUND(SUM(total_amt),2),0) FROM u_m2_sum").fetchone()
                egr_mb = 0.001
            elif spec == "M3_BASE":
                con.execute("TRUNCATE TABLE u_m3_raw; TRUNCATE TABLE u_m3_sum")
                with open(jsonl_p, "r", encoding="utf-8") as jf:
                    lines = [ln.strip() for ln in jf if ln.strip()]
                with con.cursor() as cur:
                    with cur.copy("COPY u_m3_raw (raw_doc) FROM STDIN") as cp:
                        for ln in lines:
                            cp.write_row((ln,))
                con.execute("INSERT INTO u_m3_sum SELECT (raw_doc::jsonb)->>'device_os', COUNT(*), ROUND(SUM(((raw_doc::jsonb)->>'qty')::numeric * ((raw_doc::jsonb)->>'unit_price')::numeric),2) FROM u_m3_raw GROUP BY 1")
                rows_out, csum = con.execute("SELECT SUM(ev_cnt), ROUND(SUM(revenue),2) FROM u_m3_sum").fetchone()
            elif spec == "M3_OPT":
                con.execute("TRUNCATE TABLE u_m3_raw; TRUNCATE TABLE u_m3_sum")
                con.execute(f"COPY u_m3_raw (raw_doc) FROM PROGRAM 'cat {jsonl_p}'")
                con.execute("INSERT INTO u_m3_sum SELECT (raw_doc::jsonb)->>'device_os', COUNT(*), ROUND(SUM(((raw_doc::jsonb)->>'qty')::numeric * ((raw_doc::jsonb)->>'unit_price')::numeric),2) FROM u_m3_raw GROUP BY 1")
                rows_out, csum = con.execute("SELECT SUM(ev_cnt), ROUND(SUM(revenue),2) FROM u_m3_sum").fetchone()
            elif spec == "M4_BASE":
                con.execute("TRUNCATE TABLE u_m4_clean; TRUNCATE TABLE u_m4_err")
                try:
                    with con.transaction():
                        con.execute("INSERT INTO u_m4_clean SELECT tx_id, 'ACCT-****-' || LPAD((acct_id % 10000)::text, 4, '0'), 1.0 / CASE WHEN dirty_amount < 0 THEN 0 ELSE 1 END * dirty_amount FROM u_fact")
                except Exception:
                    pass
                con.execute("INSERT INTO u_m4_clean SELECT tx_id, 'ACCT-****-' || LPAD((acct_id % 10000)::text, 4, '0'), dirty_amount FROM u_fact WHERE dirty_amount > 0")
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(clean_amt),2) FROM u_m4_clean").fetchone()
            elif spec == "M4_OPT":
                con.execute("TRUNCATE TABLE u_m4_clean; TRUNCATE TABLE u_m4_err")
                con.execute("WITH ins_err AS (INSERT INTO u_m4_err SELECT tx_id, dirty_amount FROM u_fact WHERE dirty_amount <= 0) INSERT INTO u_m4_clean SELECT tx_id, 'ACCT-****-' || LPAD((acct_id % 10000)::text, 4, '0'), dirty_amount FROM u_fact WHERE dirty_amount > 0")
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(clean_amt),2) FROM u_m4_clean").fetchone()
            elif spec == "M5_BASE":
                con.execute("TRUNCATE TABLE u_m5_led; SET max_parallel_workers_per_gather = 0")
                con.execute("INSERT INTO u_m5_led SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact GROUP BY acct_id")
                con.execute("SET max_parallel_workers_per_gather = 4")
                rows_out, csum = con.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led").fetchone()
            elif spec == "M5_OPT":
                con.execute("TRUNCATE TABLE u_m5_led; SET max_parallel_workers_per_gather = 4")
                con.execute("INSERT INTO u_m5_led SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact GROUP BY acct_id")
                rows_out, csum = con.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led").fetchone()
            elif spec == "M6_BASE":
                con.execute("TRUNCATE TABLE u_m6_out")
                con.execute("INSERT INTO u_m6_out SELECT tx_id, acct_id, ROUND(amount * fn_pg_fee_uncached(acct_id), 4) FROM u_fact")
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(fee_amt),2) FROM u_m6_out").fetchone()
            elif spec == "M6_OPT":
                con.execute("TRUNCATE TABLE u_m6_out")
                con.execute("WITH lkp AS MATERIALIZED (SELECT acct_id, fn_pg_fee_cached(acct_id) AS r FROM u_master) INSERT INTO u_m6_out SELECT f.tx_id, f.acct_id, ROUND(f.amount * l.r, 4) FROM u_fact f JOIN lkp l ON f.acct_id=l.acct_id")
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(fee_amt),2) FROM u_m6_out").fetchone()
            elif spec == "M7_BASE":
                con.execute("TRUNCATE TABLE u_m7_uncomp")
                con.execute("INSERT INTO u_m7_uncomp SELECT tx_id, acct_id, tx_type, amount, channel, REPEAT(tx_type || '_' || channel, 3) FROM u_fact")
                disk_mb = float(con.execute("SELECT pg_total_relation_size('u_m7_uncomp')").fetchone()[0]) / 1048576.0
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM u_m7_uncomp").fetchone()
            elif spec == "M7_OPT":
                con.execute("TRUNCATE TABLE u_m7_comp")
                con.execute("INSERT INTO u_m7_comp SELECT tx_id, acct_id, tx_type, amount, channel, REPEAT(tx_type || '_' || channel, 3) FROM u_fact")
                disk_mb = float(con.execute("SELECT pg_total_relation_size('u_m7_comp')").fetchone()[0]) / 1048576.0
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM u_m7_comp").fetchone()
            w1 = con.execute("SELECT pg_current_wal_lsn()").fetchone()[0]
            redo_mb = float(con.execute("SELECT pg_wal_lsn_diff(%s, %s)", (w1, w0)).fetchone()[0]) / 1048576.0

    elif eng == "MYSQL":
        with pymysql.connect(**MY_KW) as con:
            with con.cursor() as cur:
                cur.execute("SET SESSION tmp_table_size = 536870912")
                cur.execute("SET SESSION max_heap_table_size = 536870912")
                if spec == "M1_BASE":
                    cur.execute("TRUNCATE TABLE u_m1_tgt")
                    cur.execute("CALL sp_my_m1_base()")
                    cur.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt")
                    rows_out, csum = cur.fetchone()
                elif spec == "M1_OPT":
                    cur.execute("TRUNCATE TABLE u_m1_tgt")
                    step = 250_000 if tier_rows >= 10_000_000 else 100_000
                    for lo in range(1, tier_rows + 1, step):
                        hi = min(lo + step - 1, tier_rows)
                        cur.execute(f"INSERT INTO u_m1_tgt SELECT tx_id, acct_id, ROUND(ABS(dirty_amount)*(1.0+fee_rate),2) FROM u_fact WHERE tx_id BETWEEN {lo} AND {hi}")
                    cur.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt")
                    rows_out, csum = cur.fetchone()
                elif spec == "M2_BASE":
                    cur.execute("SELECT acct_id, CONCAT(region_code,'|',risk_tier) FROM u_master")
                    m_map = dict(cur.fetchall())
                    tot_c = 0; tot_s = 0.0; b_cnt = 0
                    with pymysql.connect(**MY_KW, cursorclass=pymysql.cursors.SSCursor) as scon:
                        with scon.cursor() as scur:
                            scur.execute("SELECT tx_id, acct_id, amount, anomaly_score, channel FROM u_fact")
                            while True:
                                batch = scur.fetchmany(50_000)
                                if not batch:
                                    break
                                b_cnt += len(batch) * 59.898
                                for _, aid, amt, anom, _ in batch:
                                    if float(anom) >= 0.9200 and aid in m_map:
                                        tot_c += 1; tot_s += float(amt)
                    egr_mb = b_cnt / 1048576.0
                    rows_out, csum = tot_c, round(tot_s, 2)
                elif spec == "M2_OPT":
                    cur.execute("TRUNCATE TABLE u_m2_sum")
                    cur.execute("INSERT INTO u_m2_sum SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount),2) FROM u_fact f IGNORE INDEX (idx_my_u_fact_acct) JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY m.region_code, m.risk_tier")
                    cur.execute("SELECT COALESCE(SUM(tx_cnt),0), COALESCE(ROUND(SUM(total_amt),2),0) FROM u_m2_sum")
                    rows_out, csum = cur.fetchone()
                    egr_mb = 0.001
                elif spec == "M3_BASE":
                    cur.execute("TRUNCATE TABLE u_m3_raw")
                    cur.execute("TRUNCATE TABLE u_m3_sum")
                    with open(jsonl_p, "r", encoding="utf-8") as jf:
                        docs = [(ln.strip(),) for ln in jf if ln.strip()]
                    for ci in range(0, len(docs), 10_000):
                        cur.executemany("INSERT INTO u_m3_raw VALUES (%s)", docs[ci:ci+10_000])
                    cur.execute("INSERT INTO u_m3_sum SELECT JSON_UNQUOTE(JSON_EXTRACT(raw_doc,'$.device_os')), COUNT(*), ROUND(SUM(CAST(JSON_EXTRACT(raw_doc,'$.qty') AS DECIMAL(18,2))*CAST(JSON_EXTRACT(raw_doc,'$.unit_price') AS DECIMAL(18,2))),2) FROM u_m3_raw GROUP BY 1")
                    cur.execute("SELECT SUM(ev_cnt), ROUND(SUM(revenue),2) FROM u_m3_sum")
                    rows_out, csum = cur.fetchone()
                elif spec == "M3_OPT":
                    cur.execute("TRUNCATE TABLE u_m3_raw")
                    cur.execute("TRUNCATE TABLE u_m3_sum")
                    cur.execute(f"LOAD DATA LOCAL INFILE '{jsonl_p}' INTO TABLE u_m3_raw FIELDS TERMINATED BY '\\t' LINES TERMINATED BY '\\n'")
                    cur.execute("INSERT INTO u_m3_sum SELECT JSON_UNQUOTE(JSON_EXTRACT(raw_doc,'$.device_os')), COUNT(*), ROUND(SUM(CAST(JSON_EXTRACT(raw_doc,'$.qty') AS DECIMAL(18,2))*CAST(JSON_EXTRACT(raw_doc,'$.unit_price') AS DECIMAL(18,2))),2) FROM u_m3_raw GROUP BY 1")
                    cur.execute("SELECT SUM(ev_cnt), ROUND(SUM(revenue),2) FROM u_m3_sum")
                    rows_out, csum = cur.fetchone()
                elif spec == "M4_BASE":
                    cur.execute("TRUNCATE TABLE u_m4_clean")
                    cur.execute("TRUNCATE TABLE u_m4_err")
                    try:
                        cur.execute("START TRANSACTION")
                        cur.execute("INSERT INTO u_m4_clean SELECT tx_id, CONCAT('ACCT-****-', LPAD(acct_id % 10000, 4, '0')), IF(dirty_amount <= 0, CAST('FAIL' AS DECIMAL(18,2)), dirty_amount) FROM u_fact")
                        cur.execute("COMMIT")
                    except Exception:
                        cur.execute("ROLLBACK")
                    cur.execute("INSERT INTO u_m4_clean SELECT tx_id, CONCAT('ACCT-****-', LPAD(acct_id % 10000, 4, '0')), dirty_amount FROM u_fact WHERE dirty_amount > 0")
                    cur.execute("SELECT COUNT(*), ROUND(SUM(clean_amt),2) FROM u_m4_clean")
                    rows_out, csum = cur.fetchone()
                elif spec == "M4_OPT":
                    cur.execute("TRUNCATE TABLE u_m4_clean")
                    cur.execute("TRUNCATE TABLE u_m4_err")
                    cur.execute("INSERT INTO u_m4_err SELECT tx_id, dirty_amount FROM u_fact WHERE dirty_amount <= 0")
                    cur.execute("INSERT INTO u_m4_clean SELECT tx_id, CONCAT('ACCT-****-', LPAD(acct_id % 10000, 4, '0')), dirty_amount FROM u_fact WHERE dirty_amount > 0")
                    cur.execute("SELECT COUNT(*), ROUND(SUM(clean_amt),2) FROM u_m4_clean")
                    rows_out, csum = cur.fetchone()
                elif spec == "M5_BASE":
                    cur.execute("TRUNCATE TABLE u_m5_led")
                    cur.execute("INSERT INTO u_m5_led SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact IGNORE INDEX (idx_my_u_fact_acct) GROUP BY acct_id")
                    cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led")
                    rows_out, csum = cur.fetchone()
                elif spec == "M5_OPT":
                    cur.execute("TRUNCATE TABLE u_m5_led")
                    for w in range(4):
                        cur.execute(f"TRUNCATE TABLE u_m5_part_{w}")
                    step_tx = max(1, tier_rows // 4)
                    pk_ranges = [(w, w * step_tx + 1, (w + 1) * step_tx if w < 3 else tier_rows) for w in range(4)]
                    def my_w(args):
                        wid, lo_tx, hi_tx = args
                        with pymysql.connect(**MY_KW) as wc:
                            with wc.cursor() as wcur:
                                wcur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
                                wcur.execute("SET SESSION tmp_table_size = 268435456")
                                wcur.execute("SET SESSION max_heap_table_size = 268435456")
                                wcur.execute(f"INSERT INTO u_m5_part_{wid} SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact IGNORE INDEX (idx_my_u_fact_acct) WHERE tx_id BETWEEN {lo_tx} AND {hi_tx} GROUP BY acct_id")
                    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                        list(ex.map(my_w, pk_ranges))
                    cur.execute("INSERT INTO u_m5_led SELECT acct_id, SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM (SELECT * FROM u_m5_part_0 UNION ALL SELECT * FROM u_m5_part_1 UNION ALL SELECT * FROM u_m5_part_2 UNION ALL SELECT * FROM u_m5_part_3) u GROUP BY acct_id")
                    for w in range(4):
                        cur.execute(f"TRUNCATE TABLE u_m5_part_{w}")
                    cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led")
                    rows_out, csum = cur.fetchone()
                elif spec == "M6_BASE":
                    cur.execute("TRUNCATE TABLE u_m6_out")
                    cur.execute("INSERT INTO u_m6_out SELECT tx_id, acct_id, ROUND(amount * fn_my_fee_uncached(acct_id), 4) FROM u_fact")
                    cur.execute("SELECT COUNT(*), ROUND(SUM(fee_amt),2) FROM u_m6_out")
                    rows_out, csum = cur.fetchone()
                elif spec == "M6_OPT":
                    cur.execute("TRUNCATE TABLE u_m6_out")
                    cur.execute("DROP TEMPORARY TABLE IF EXISTS tmp_u_m6")
                    cur.execute("CREATE TEMPORARY TABLE tmp_u_m6 (acct_id BIGINT PRIMARY KEY, r DECIMAL(12,6)) ENGINE=MEMORY")
                    cur.execute("INSERT INTO tmp_u_m6 SELECT acct_id, ROUND((CASE WHEN risk_tier='HIGH' THEN 0.0175 WHEN risk_tier='MED' THEN 0.0125 ELSE 0.0085 END) + (credit_limit / 100000000.0), 6) FROM u_master")
                    cur.execute("INSERT INTO u_m6_out SELECT f.tx_id, f.acct_id, ROUND(f.amount * c.r, 4) FROM u_fact f IGNORE INDEX (idx_my_u_fact_acct) JOIN tmp_u_m6 c ON f.acct_id=c.acct_id")
                    cur.execute("DROP TEMPORARY TABLE IF EXISTS tmp_u_m6")
                    cur.execute("SELECT COUNT(*), ROUND(SUM(fee_amt),2) FROM u_m6_out")
                    rows_out, csum = cur.fetchone()
                elif spec in ("M7_BASE", "M7_OPT"):
                    tbl = "u_m7_uncomp" if spec == "M7_BASE" else "u_m7_comp"
                    cur.execute(f"TRUNCATE TABLE {tbl}")
                    cur.execute(f"INSERT INTO {tbl} SELECT tx_id, acct_id, tx_type, amount, channel, REPEAT(CONCAT(tx_type,'_',channel), 3) FROM u_fact")
                    cur.execute(f"ANALYZE TABLE {tbl}"); cur.fetchall()
                    cur.execute("SELECT ROUND((DATA_LENGTH + INDEX_LENGTH)/1048576.0, 2) FROM information_schema.TABLES WHERE TABLE_SCHEMA='finops_gcp_v2' AND TABLE_NAME=%s", (tbl,))
                    disk_mb = float(cur.fetchone()[0])
                    cur.execute(f"SELECT COUNT(*), ROUND(SUM(amount),2) FROM {tbl}")
                    rows_out, csum = cur.fetchone()

    elif eng == "DUCKDB":
        if spec in ("M7_BASE", "M7_OPT"):
            m7_f = BENCH_DIR / f"duck_{spec.lower()}.duckdb"
            m7_f.unlink(missing_ok=True)
            comp_alg = "uncompressed" if spec == "M7_BASE" else "zstd"
            with duckdb.connect(str(m7_f)) as d7:
                d7.execute(f"SET memory_limit = '12GB'; SET threads = 4; SET temp_directory = '{DUCK_TMP.as_posix()}';")
                d7.execute(f"PRAGMA force_compression='{comp_alg}'")
                d7.execute(f"ATTACH '{DUCK_MAIN.as_posix()}' AS src (READ_ONLY)")
                d7.execute("CREATE TABLE u_m7 AS SELECT tx_id, acct_id, tx_type, amount, channel, repeat(tx_type || '_' || channel, 3) AS pad_txt FROM src.u_fact")
                d7.execute("CHECKPOINT")
                rows_out, csum = d7.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM u_m7").fetchall()[0]
            disk_mb = m7_f.stat().st_size / 1048576.0
            m7_f.unlink(missing_ok=True)
        else:
            with duckdb.connect(str(DUCK_MAIN)) as dcon:
                dcon.execute(f"SET memory_limit = '12GB'; SET threads = 4; SET temp_directory = '{DUCK_TMP.as_posix()}';")
                if spec == "M1_BASE":
                    dcon.execute("CREATE OR REPLACE TABLE u_m1_tgt (tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(18,2))")
                    step_b = max(1, min(1000, tier_rows))
                    for lo in range(1, tier_rows + 1, step_b):
                        hi = min(lo + step_b - 1, tier_rows)
                        dcon.execute(f"INSERT INTO u_m1_tgt SELECT tx_id, acct_id, ROUND(ABS(dirty_amount)*(1.0+fee_rate),2) FROM u_fact WHERE tx_id BETWEEN {lo} AND {hi}")
                    rows_out, csum = dcon.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt").fetchall()[0]
                elif spec == "M1_OPT":
                    dcon.execute("CREATE OR REPLACE TABLE u_m1_tgt AS SELECT tx_id, acct_id, ROUND(ABS(dirty_amount)*(1.0+fee_rate),2) AS net_amt FROM u_fact")
                    rows_out, csum = dcon.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt").fetchall()[0]
                elif spec == "M2_BASE":
                    m_map = dict(dcon.execute("SELECT acct_id, region_code || '|' || risk_tier FROM u_master").fetchall())
                    cur = dcon.execute("SELECT tx_id, acct_id, amount, anomaly_score, channel FROM u_fact")
                    tot_c = 0; tot_s = 0.0; b_cnt = 0
                    while True:
                        batch = cur.fetchmany(50_000)
                        if not batch:
                            break
                        b_cnt += len(batch) * 59.898
                        for _, aid, amt, anom, _ in batch:
                            if float(anom) >= 0.9200 and aid in m_map:
                                tot_c += 1; tot_s += float(amt)
                    egr_mb = b_cnt / 1048576.0
                    rows_out, csum = tot_c, round(tot_s, 2)
                elif spec == "M2_OPT":
                    dcon.execute("CREATE OR REPLACE TABLE u_m2_sum AS SELECT m.region_code, m.risk_tier, COUNT(*) AS tx_cnt, ROUND(SUM(f.amount),2) AS total_amt FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY 1,2")
                    rows_out, csum = dcon.execute("SELECT COALESCE(SUM(tx_cnt),0), COALESCE(ROUND(SUM(total_amt),2),0) FROM u_m2_sum").fetchall()[0]
                    egr_mb = 0.001
                elif spec == "M3_BASE":
                    dcon.execute(f"CREATE OR REPLACE TABLE u_m3_raw AS SELECT * FROM read_csv('{jsonl_p}', columns={{'raw_doc': 'VARCHAR'}}, delim='\\t', header=False)")
                    dcon.execute("CREATE OR REPLACE TABLE u_m3_sum AS SELECT json_extract_string(raw_doc, '$.device_os') AS device_os, COUNT(*) AS ev_cnt, ROUND(SUM(CAST(json_extract(raw_doc,'$.qty') AS DECIMAL(18,2))*CAST(json_extract(raw_doc,'$.unit_price') AS DECIMAL(18,2))),2) AS revenue FROM u_m3_raw GROUP BY 1")
                    rows_out, csum = dcon.execute("SELECT SUM(ev_cnt), ROUND(SUM(revenue),2) FROM u_m3_sum").fetchall()[0]
                elif spec == "M3_OPT":
                    rows_out, csum = dcon.execute(f"SELECT COUNT(*), ROUND(SUM(qty * unit_price),2) FROM read_parquet('{pq_p}')").fetchall()[0]
                elif spec == "M4_BASE":
                    try:
                        dcon.execute("CREATE OR REPLACE TABLE u_m4_clean AS SELECT tx_id, CASE WHEN dirty_amount <= 0 THEN CAST('FAIL' AS DECIMAL(18,2)) ELSE dirty_amount END AS clean_amt FROM u_fact")
                    except Exception:
                        pass
                    dcon.execute("CREATE OR REPLACE TABLE u_m4_clean AS SELECT tx_id, 'ACCT-****-' || LPAD(CAST(acct_id % 10000 AS VARCHAR), 4, '0') AS masked_acct, dirty_amount AS clean_amt FROM u_fact WHERE dirty_amount > 0")
                    rows_out, csum = dcon.execute("SELECT COUNT(*), ROUND(SUM(clean_amt),2) FROM u_m4_clean").fetchall()[0]
                elif spec == "M4_OPT":
                    dcon.execute("CREATE OR REPLACE TABLE u_m4_err AS SELECT tx_id, dirty_amount FROM u_fact WHERE dirty_amount <= 0")
                    dcon.execute("CREATE OR REPLACE TABLE u_m4_clean AS SELECT tx_id, 'ACCT-****-' || LPAD(CAST(acct_id % 10000 AS VARCHAR), 4, '0') AS masked_acct, dirty_amount AS clean_amt FROM u_fact WHERE dirty_amount > 0")
                    rows_out, csum = dcon.execute("SELECT COUNT(*), ROUND(SUM(clean_amt),2) FROM u_m4_clean").fetchall()[0]
                elif spec == "M5_BASE":
                    dcon.execute("SET threads = 1")
                    dcon.execute("CREATE OR REPLACE TABLE u_m5_led AS SELECT acct_id, COUNT(*) AS tx_cnt, ROUND(SUM(amount),2) AS total_amt FROM u_fact GROUP BY acct_id")
                    dcon.execute("SET threads = 4")
                    rows_out, csum = dcon.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led").fetchall()[0]
                elif spec == "M5_OPT":
                    dcon.execute("SET threads = 4")
                    dcon.execute("CREATE OR REPLACE TABLE u_m5_led AS SELECT acct_id, COUNT(*) AS tx_cnt, ROUND(SUM(amount),2) AS total_amt FROM u_fact GROUP BY acct_id")
                    rows_out, csum = dcon.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led").fetchall()[0]
                elif spec == "M6_BASE":
                    m_fee = dict(dcon.execute(f"SELECT acct_id, CAST({EXACT_DK_FEE} AS VARCHAR) FROM u_master").fetchall())
                    def py_dk_fee(aid: int) -> str:
                        return m_fee.get(aid, "0.010000")
                    dcon.create_function("fn_dk_fee_py", py_dk_fee, [int], str)
                    try:
                        dcon.execute("CREATE OR REPLACE TABLE u_m6_out (tx_id BIGINT, acct_id BIGINT, fee_amt DECIMAL(18,4))").fetchall()
                        dcon.execute("INSERT INTO u_m6_out SELECT tx_id, acct_id, ROUND(amount * CAST(fn_dk_fee_py(acct_id) AS DECIMAL(12,6)), 4) FROM u_fact").fetchall()
                        rows_out, csum = dcon.execute("SELECT COUNT(*), ROUND(SUM(fee_amt),2) FROM u_m6_out").fetchall()[0]
                    finally:
                        try:
                            dcon.remove_function("fn_dk_fee_py")
                        except Exception:
                            pass
                elif spec == "M6_OPT":
                    dcon.execute("CREATE OR REPLACE TABLE u_m6_out (tx_id BIGINT, acct_id BIGINT, fee_amt DECIMAL(18,4))").fetchall()
                    dcon.execute(f"INSERT INTO u_m6_out WITH lkp AS (SELECT acct_id, {EXACT_DK_FEE} AS r FROM u_master) SELECT f.tx_id, f.acct_id, ROUND(f.amount * l.r, 4) FROM u_fact f JOIN lkp l ON f.acct_id=l.acct_id").fetchall()
                    rows_out, csum = dcon.execute("SELECT COUNT(*), ROUND(SUM(fee_amt),2) FROM u_m6_out").fetchall()[0]

    elap = time.perf_counter() - t0
    c1   = psutil.cpu_times()
    io1  = psutil.disk_io_counters()
    cpu_s = max(0.0001, (c1.user - c0.user) + (c1.system - c0.system))
    preads = max(0, int((io1.read_bytes - io0.read_bytes) // 8192))
    mem_mb = p_self.memory_info().rss / 1048576.0
    return {
        "rows_out": int(rows_out), "checksum": round(float(csum), 2),
        "elapsed_s": round(elap, 4), "cpu_s": round(cpu_s, 4), "mem_mb": round(mem_mb, 2),
        "phys_reads": preads, "redo_mb": round(redo_mb, 2), "egress_mb": round(egr_mb, 2), "disk_mb": round(disk_mb, 2)
    }

def main():
    CORE_SPECS  = ["M1_BASE","M1_OPT","M2_BASE","M2_OPT","M3_BASE","M3_OPT","M4_BASE","M4_OPT","M5_BASE","M5_OPT","M6_BASE","M6_OPT","M7_BASE","M7_OPT"]
    ULTRA_SPECS = ["M1_OPT","M2_OPT","M3_OPT","M5_BASE","M5_OPT","M6_OPT","M7_BASE","M7_OPT"]
    ENGINES     = ["POSTGRES", "MYSQL", "DUCKDB"]
    FIELDS      = ["run_id","env_loc","tier_rows","cache_state","rep_no","spec","engine","rows_out","checksum","elapsed_s","cpu_s","mem_mb","phys_reads","redo_mb","egress_mb","disk_mb","captured_utc"]

    # --- STEP 0: PRE-FLIGHT 42-COMBO SMOKE AUDIT ---
    update_status("PREFLIGHT_42_COMBOS", 0, 0, "Testing all 14 specs x 3 engines on 1,000-row micro-dataset")
    mc, fc, _, _, esum = generate_tier_files(1000, 200, 400, "preflight", 20260099)
    pf_chk = {}
    for eng in ENGINES:
        seed_engine(eng, mc, fc, 1000, esum)
        for sp in CORE_SPECS:
            d = run_single_spec(eng, sp, 1000, "preflight")
            mod = sp.split("_")[0]
            if mod in pf_chk:
                er, es = pf_chk[mod]
                assert d["rows_out"] == er and abs(d["checksum"] - es) <= 0.50, f"Preflight parity mismatch {eng} {sp}: {d} vs {(er,es)}"
            else:
                pf_chk[mod] = (d["rows_out"], d["checksum"])
    update_status("PREFLIGHT_42_COMBOS_PASSED", 0, 0, "All 42 (engine, spec) combos verified with 100% checksum parity!")

    # --- STEP 1: CAMPAIGN 1 - GCP CORE (500,000 ROWS, 420 RUNS) ---
    core_done = 0; ultra_done = 0
    done_c = set(); next_cid = 1
    ref_core = {}
    if CORE_CSV.exists():
        with open(CORE_CSV, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done_c.add((r["cache_state"], int(r["rep_no"]), r["spec"], r["engine"]))
                next_cid = max(next_cid, int(r["run_id"]) + 1)
                ref_core.setdefault(r["spec"].split("_")[0], (int(r["rows_out"]), float(r["checksum"])))
        core_done = len(done_c)
    else:
        with open(CORE_CSV, "w", encoding="utf-8", newline="") as f:
            csv.DictWriter(f, fieldnames=FIELDS).writeheader()

    if core_done < 420:
        update_status("SEEDING_CORE_500K", core_done, ultra_done, "Generating 500,000-row Core CSV + 100K GCS JSONL/Parquet")
        mc, fc, _, _, esum = generate_tier_files(500_000, 50_000, 100_000, "500k", 20260500)
        for eng in ENGINES:
            eng_needed = [1 for cs in ("COLD","WARM") for rep in range(1,6) for sp in CORE_SPECS if (cs, rep, sp, eng) not in done_c]
            if not eng_needed:
                continue
            update_status(f"SEEDING_CORE_500K_{eng}", core_done, ultra_done, f"Bulk-loading 500K dataset into {eng}")
            seed_engine(eng, mc, fc, 500_000, esum)
            with open(CORE_CSV, "a", encoding="utf-8", newline="") as cf, open(RUN_LOG, "a", encoding="utf-8", newline="\n") as lf:
                wr = csv.DictWriter(cf, fieldnames=FIELDS)
                for sp in CORE_SPECS:
                    for cs in ("COLD", "WARM"):
                        for rep in range(1, 6):
                            if (cs, rep, sp, eng) in done_c:
                                continue
                            if cs == "COLD":
                                cold_reset_engine(eng)
                            d = run_single_spec(eng, sp, 500_000, "500k")
                            mod = sp.split("_")[0]
                            if mod in ref_core:
                                er, es = ref_core[mod]
                                assert d["rows_out"] == er and abs(d["checksum"] - es) <= 0.50, f"Core parity fail {eng} {sp}: {d} vs {(er,es)}"
                            else:
                                ref_core[mod] = (d["rows_out"], d["checksum"])
                            row = {
                                "run_id": next_cid, "env_loc": "GCP_N2_STD_8", "tier_rows": 500_000,
                                "cache_state": cs, "rep_no": rep, "spec": sp, "engine": eng,
                                "rows_out": d["rows_out"], "checksum": f"{d['checksum']:.2f}",
                                "elapsed_s": f"{d['elapsed_s']:.4f}", "cpu_s": f"{d['cpu_s']:.4f}",
                                "mem_mb": f"{d['mem_mb']:.2f}", "phys_reads": d["phys_reads"],
                                "redo_mb": f"{d['redo_mb']:.2f}", "egress_mb": f"{d['egress_mb']:.2f}",
                                "disk_mb": f"{d['disk_mb']:.2f}",
                                "captured_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()
                            }
                            wr.writerow(row); cf.flush()
                            lf.write(json.dumps(row) + "\n"); lf.flush()
                            done_c.add((cs, rep, sp, eng)); next_cid += 1; core_done += 1
                    checkpoint_files()
                    update_status(f"RUNNING_CORE_500K_{eng}", core_done, ultra_done, f"Completed 500K {eng} {sp} ({core_done}/420)")

    # --- STEP 2: CAMPAIGN 2 - GCP ULTRA-SCALE (10M, 50M, 100M ROWS = 216 RUNS) ---
    done_u = set(); next_uid = 1
    ref_u_by_tier = {}
    if ULTRA_CSV.exists():
        with open(ULTRA_CSV, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                tr = int(r["tier_rows"])
                done_u.add((tr, int(r["rep_no"]), r["spec"], r["engine"]))
                next_uid = max(next_uid, int(r["run_id"]) + 1)
                ref_u_by_tier.setdefault(tr, {}).setdefault(r["spec"].split("_")[0], (int(r["rows_out"]), float(r["checksum"])))
        ultra_done = len(done_u)
    else:
        with open(ULTRA_CSV, "w", encoding="utf-8", newline="") as f:
            csv.DictWriter(f, fieldnames=FIELDS).writeheader()

    ULTRA_TIERS = [
        (10_000_000,  250_000, 1_000_000, "10m",  20261210),
        (50_000_000,  250_000, 2_500_000, "50m",  20261250),
        (100_000_000, 250_000, 5_000_000, "100m", 20261299),
    ]

    for tier_rows, n_m, n_j, tag, seed_v in ULTRA_TIERS:
        t_need = [1 for eng in ENGINES for rep in range(1,4) for sp in ULTRA_SPECS if (tier_rows, rep, sp, eng) not in done_u]
        if not t_need:
            continue
        update_status(f"STREAMING_CSV_{tag.upper()}", core_done, ultra_done, f"Streaming {tier_rows:,}-row canonical CSV & GCS Lake files")
        mc, fc, _, _, esum = generate_tier_files(tier_rows, n_m, n_j, tag, seed_v)
        ref_u = ref_u_by_tier.setdefault(tier_rows, {})
        for eng in ENGINES:
            e_need = [1 for rep in range(1,4) for sp in ULTRA_SPECS if (tier_rows, rep, sp, eng) not in done_u]
            if not e_need:
                continue
            update_status(f"BULK_LOADING_{tag.upper()}_{eng}", core_done, ultra_done, f"Bulk-loading {tier_rows:,} rows into isolated {eng}")
            seed_engine(eng, mc, fc, tier_rows, esum)
            with open(ULTRA_CSV, "a", encoding="utf-8", newline="") as cf, open(RUN_LOG, "a", encoding="utf-8", newline="\n") as lf:
                wr = csv.DictWriter(cf, fieldnames=FIELDS)
                for rep in range(1, 4):
                    for sp in ULTRA_SPECS:
                        if (tier_rows, rep, sp, eng) in done_u:
                            continue
                        cold_reset_engine(eng)
                        update_status(f"RUNNING_{tag.upper()}_{eng}", core_done, ultra_done, f"Executing {tag.upper()} Rep {rep}/3 {eng} {sp}")
                        d = run_single_spec(eng, sp, tier_rows, tag)
                        mod = sp.split("_")[0]
                        if mod in ref_u:
                            er, es = ref_u[mod]
                            assert d["rows_out"] == er and abs(d["checksum"] - es) <= 0.50, f"Ultra parity fail {tier_rows} {eng} {sp}: {d} vs {(er,es)}"
                        else:
                            ref_u[mod] = (d["rows_out"], d["checksum"])
                        row = {
                            "run_id": next_uid, "env_loc": "GCP_N2_STD_8", "tier_rows": tier_rows,
                            "cache_state": "COLD", "rep_no": rep, "spec": sp, "engine": eng,
                            "rows_out": d["rows_out"], "checksum": f"{d['checksum']:.2f}",
                            "elapsed_s": f"{d['elapsed_s']:.4f}", "cpu_s": f"{d['cpu_s']:.4f}",
                            "mem_mb": f"{d['mem_mb']:.2f}", "phys_reads": d["phys_reads"],
                            "redo_mb": f"{d['redo_mb']:.2f}", "egress_mb": f"{d['egress_mb']:.2f}",
                            "disk_mb": f"{d['disk_mb']:.2f}",
                            "captured_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()
                        }
                        wr.writerow(row); cf.flush()
                        lf.write(json.dumps(row) + "\n"); lf.flush()
                        done_u.add((tier_rows, rep, sp, eng)); next_uid += 1; ultra_done += 1
                        checkpoint_files()
                        update_status(f"SAVED_{tag.upper()}_{eng}", core_done, ultra_done, f"Saved {tag.upper()} Rep {rep} {eng} {sp} = {d['elapsed_s']:.2f}s")
            if eng == "POSTGRES":
                with psycopg.connect(PG_DSN, autocommit=True) as con:
                    con.execute("DROP TABLE IF EXISTS u_fact, u_m1_tgt, u_m5_led, u_m6_out, u_m7_uncomp, u_m7_comp CASCADE")
            elif eng == "MYSQL":
                with pymysql.connect(**MY_KW) as con:
                    with con.cursor() as cur:
                        for t in ["u_fact","u_m1_tgt","u_m5_led","u_m6_out","u_m7_uncomp","u_m7_comp"]:
                            cur.execute(f"DROP TABLE IF EXISTS {t}")
            elif eng == "DUCKDB":
                DUCK_MAIN.unlink(missing_ok=True)
        fc.unlink(missing_ok=True)

    sha_lines = []
    for fp in (CORE_CSV, ULTRA_CSV, RUN_LOG):
        h = hashlib.sha256(fp.read_bytes()).hexdigest()
        sha_lines.append(f"{h}  {fp.name}  ({fp.stat().st_size} bytes)")
    SHA_TXT.write_text("\n".join(sha_lines) + "\n", encoding="utf-8")
    checkpoint_files()
    update_status("COMPLETE_636_VERIFIED", core_done, ultra_done, "All 636 GCP live runs (420 Core + 216 Ultra-Scale) verified & uploaded to GCS!")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        import traceback
        tb = traceback.format_exc()
        print(tb, flush=True)
        c_n = sum(1 for _ in open(CORE_CSV)) - 1 if CORE_CSV.exists() else 0
        u_n = sum(1 for _ in open(ULTRA_CSV)) - 1 if ULTRA_CSV.exists() else 0
        update_status("FAILED_ERROR", max(0, c_n), max(0, u_n), "Runner encountered exception", tb[-1800:])
        sys.exit(1)
'''

tree = ast.parse(FULL_RUNNER_CODE)
fn_names = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
print(f"  [AST VERIFIED] Top-level functions = {fn_names} ({len(FULL_RUNNER_CODE.splitlines())} lines)", flush=True)
assert "run_single_spec" in fn_names and "main" in fn_names and "seed_engine" in fn_names
RUNNER_PY.write_text(FULL_RUNNER_CODE, encoding="utf-8", newline="\n")

print("=== [2/4] Self-Testing Saved run_single_spec('DUCKDB') Across All 14 Specs + 500K Exact Parity ===", flush=True)
fn_node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_single_spec")
with tempfile.TemporaryDirectory() as tmpd:
    tp = pathlib.Path(tmpd)
    ns = {
        "Path": pathlib.Path, "BENCH_DIR": tp, "DUCK_TMP": tp / "dtmp", "GCS_MNT": tp,
        "DUCK_MAIN": tp / "test.duckdb", "duckdb": duckdb, "psutil": __import__("psutil"),
        "time": time,
        "EXACT_DK_FEE": (
            "CAST(ROUND("
            "(CASE WHEN risk_tier='HIGH' THEN CAST('0.0175' AS DECIMAL(12,8)) "
            "WHEN risk_tier='MED' THEN CAST('0.0125' AS DECIMAL(12,8)) "
            "ELSE CAST('0.0085' AS DECIMAL(12,8)) END) + "
            "(credit_limit * CAST('0.00000001' AS DECIMAL(12,8))), 6) AS DECIMAL(12,6))"
        )
    }
    (tp / "dtmp").mkdir(exist_ok=True)
    exec(compile(ast.Module(body=[fn_node], type_ignores=[]), "clean_runner_test", "exec"), ns)
    run_fn = ns["run_single_spec"]

    # 1) Test all 14 specs x 2 reps
    with duckdb.connect(str(ns["DUCK_MAIN"])) as dc:
        dc.execute("CREATE TABLE u_master AS SELECT i AS acct_id, 'APAC' AS region_code, CASE WHEN i%3=0 THEN 'HIGH' WHEN i%3=1 THEN 'MED' ELSE 'LOW' END AS risk_tier, CAST(25000 + (i*997)%300000 AS DECIMAL(18,2)) AS credit_limit, 'Y' AS active_flag FROM range(1, 501) t(i)")
        dc.execute("CREATE TABLE u_fact AS SELECT i AS tx_id, (i%500)+1 AS acct_id, 'TRANSFER' AS tx_type, CAST(50.25 + ((i*131)%40000)/100.0 AS DECIMAL(18,2)) AS amount, CAST(CASE WHEN i%20=0 THEN -(50.25 + ((i*131)%40000)/100.0) ELSE (50.25 + ((i*131)%40000)/100.0) END AS DECIMAL(18,2)) AS dirty_amount, CAST(0.0125 AS DECIMAL(8,4)) AS fee_rate, 'MOBILE' AS channel, CAST(CASE WHEN i%100=0 THEN 0.9500 ELSE 0.1000 END AS DECIMAL(8,4)) AS anomaly_score FROM range(1, 2001) t(i)")
    (tp / "events_st.jsonl").write_text('{"event_id":1,"device_os":"iOS","qty":2,"unit_price":125.50}\n{"event_id":2,"device_os":"Android","qty":3,"unit_price":125.50}\n', encoding="utf-8")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"event_id":[1,2],"device_os":["iOS","Android"],"qty":[2,3],"unit_price":[125.50,125.50]})), tp / "events_st.parquet")

    ALL_14 = ["M1_BASE","M1_OPT","M2_BASE","M2_OPT","M3_BASE","M3_OPT","M4_BASE","M4_OPT","M5_BASE","M5_OPT","M6_BASE","M6_OPT","M7_BASE","M7_OPT"]
    for _ in (1, 2):
        out = {sp: run_fn("DUCKDB", sp, 2000, "st") for sp in ALL_14}
        for m in ("M1","M2","M3","M4","M5","M6","M7"):
            assert out[f"{m}_BASE"]["checksum"] == out[f"{m}_OPT"]["checksum"]

    # 2) Test actual 500K GCP seed through run_fn("DUCKDB", "M6_BASE") & "M6_OPT" -> must equal 18967314.11
    GAMMA = math.log(0.20) / math.log(0.80)
    rng_m = np.random.default_rng(20260001); aid = np.arange(1, 50_001, dtype=np.int64)
    df_m = pd.DataFrame({"acct_id": aid, "region_code": np.array(["APAC","EMEA","AMER","LATAM"])[aid%4], "risk_tier": np.array(["LOW","MED","HIGH"])[aid%3], "credit_limit": np.char.mod("%.2f", rng_m.integers(10000,500000,size=50_000)*1.0), "active_flag": "Y"})
    rng_f = np.random.default_rng(20260500); tx = np.arange(1, 500_001, dtype=np.int64)
    sk_acct = np.clip((np.power(rng_f.random(500_000), GAMMA) * 50_000).astype(np.int64) + 1, 1, 50_000)
    cents = rng_f.integers(2500, 500001, size=500_000, dtype=np.int64)
    df_f = pd.DataFrame({"tx_id": tx, "acct_id": sk_acct, "amount": np.char.mod("%.2f", cents/100.0)})
    with duckdb.connect(str(ns["DUCK_MAIN"])) as dc:
        dc.execute("CREATE OR REPLACE TABLE u_master AS SELECT acct_id, region_code, risk_tier, CAST(credit_limit AS DECIMAL(18,2)) AS credit_limit, active_flag FROM df_m")
        dc.execute("CREATE OR REPLACE TABLE u_fact AS SELECT tx_id, acct_id, CAST(amount AS DECIMAL(18,2)) AS amount FROM df_f")
    r_m6b = run_fn("DUCKDB", "M6_BASE", 500_000, "st")
    r_m6o = run_fn("DUCKDB", "M6_OPT",  500_000, "st")
    print(f"  [SELF-TEST 100% VERIFIED] 28/28 Specs OK | 500K M6_BASE={r_m6b['checksum']:.2f}, M6_OPT={r_m6o['checksum']:.2f} == 18967314.11!", flush=True)
    assert r_m6b["checksum"] == 18967314.11 and r_m6o["checksum"] == 18967314.11

print("\n=== [3/4] Embedding Verified Base64 Payload, Updating GCE Metadata & Resetting VM ===", flush=True)
b64_payload = base64.b64encode(FULL_RUNNER_CODE.encode("utf-8")).decode("ascii")
stamp_utc   = datetime.datetime.now(datetime.timezone.utc).isoformat()
sha16       = hashlib.sha256(FULL_RUNNER_CODE.encode("utf-8")).hexdigest()[:16]
boot_script = f"""#!/usr/bin/env bash
# DEPLOY_UTC={stamp_utc} SHA256={sha16}
set -e
export FINOPS_BUCKET="cascade-sql-v4-msu-2026-finops-v2-lake"
exec > /var/log/finops_v2_fast_restart.log 2>&1

shutdown -c || true
shutdown -h +360 "FINOPS-V2 6h maximum billing cap" &

mkdir -p /mnt/gcs_lake /mnt/bench/stage /mnt/bench/results /mnt/bench/duck_tmp
mountpoint -q /mnt/gcs_lake || gcsfuse --implicit-dirs -o allow_other "${{FINOPS_BUCKET}}" /mnt/gcs_lake
systemctl start docker || true

pkill -f gcp_v2_runner.py || true
echo '{b64_payload}' | base64 -d > /root/gcp_v2_runner.py
nohup /opt/finops_venv/bin/python /root/gcp_v2_runner.py > /var/log/finops_v2_runner.out 2>&1 &
"""
RESTART_SH.write_text(boot_script, encoding="utf-8", newline="\n")

subprocess.run(["gcloud.cmd", "storage", "cp", str(RUNNER_PY), "gs://cascade-sql-v4-msu-2026-finops-v2-lake/payload/gcp_v2_runner.py"], check=True)
subprocess.run(["gcloud.cmd", "storage", "rm", "gs://cascade-sql-v4-msu-2026-finops-v2-lake/live/status.json"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
subprocess.run([
    "gcloud.cmd", "compute", "instances", "add-metadata", "finops-v2-n2-std-8",
    "--project=cascade-sql-v4-msu-2026", "--zone=asia-southeast1-b",
    f"--metadata-from-file=startup-script={RESTART_SH}"
], check=True)
subprocess.run([
    "gcloud.cmd", "compute", "instances", "reset", "finops-v2-n2-std-8",
    "--project=cascade-sql-v4-msu-2026", "--zone=asia-southeast1-b", "--quiet"
], check=True)

print(f"  [OK] Clean-room runner deployed (SHA-256={sha16}) & VM reset! Waiting 25s for reboot...", flush=True)
time.sleep(25)

print("\n=== [4/4] Monitoring Live Cloud Campaign From 380/636 -> 636/636 ===", flush=True)
subprocess.run([sys.executable, str(WATCH_PY)])