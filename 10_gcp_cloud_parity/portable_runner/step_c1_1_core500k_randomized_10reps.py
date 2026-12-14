import os
import argparse, concurrent.futures, csv, datetime, hashlib, json, math, os, random, ssl, subprocess, sys, time, urllib.parse, urllib.request
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

V2        = Path(os.environ.get("FINOPS_ROOT", "/mnt/pd_ssd/finops_workspace"))
STACK_DIR = Path(os.environ.get("FINOPS_STACK_DIR", str(V2 / "portable_runner")))
RAW_OUT   = V2 / "07_experiments_v2/raw_logs_5engines_oss"
RAW_OUT.mkdir(parents=True, exist_ok=True)

COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
LAKE_DIR  = Path(os.environ.get("FINOPS_LAKE_DIR", "/mnt/pd_ssd/finops_data_lake") + "/core_500k")
LAKE_DIR.mkdir(parents=True, exist_ok=True)
PASS      = "FinOps2026_Bench"

MAN         = json.loads(MAN_PATH.read_text(encoding="utf-8"))
PY_BASE_IMG = MAN["locked_images"]["py_base"]["locked_digest_ref"]

CSV_LOG   = RAW_OUT / "telemetry_onprem_core500k_5engines_720runs.csv"
GT_FILE   = LAKE_DIR / "ground_truth_500k.json"
SEED_FLAG = LAKE_DIR / "seeded_5engines_500k.ok"

def dec2(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def compose_cmd(args: list, check: bool = True):
    r = subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"docker compose {args} failed (rc={r.returncode}):\nSTDERR: {r.stderr}\nSTDOUT: {r.stdout}")
    return r

def stop_all():
    for p in ["pg17", "mysql84", "mariadb_plsql", "clickhouse", "duckdb"]:
        compose_cmd(["--profile", p, "stop"], check=False)

def flush_os_page_cache():
    subprocess.run(
        ["docker", "run", "--rm", "--privileged", PY_BASE_IMG, "sh", "-c", "sync && echo 3 > /proc/sys/vm/drop_caches"],
        check=True, capture_output=True
    )

def dexec(cname: str, cmd: list, stdin_txt: str = None, check: bool = True) -> str:
    r = subprocess.run(["docker", "exec", "-i", cname] + cmd, input=stdin_txt, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"Exec failed on {cname}: {cmd}\nSTDERR: {r.stderr}\nSTDOUT: {r.stdout}")
    return r.stdout.strip()

def wait_ready(prof: str, cname: str):
    for _ in range(90):
        isp = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", cname], capture_output=True, text=True)
        if isp.returncode == 0 and isp.stdout.strip().lower() != "true":
            logs = subprocess.run(["docker", "logs", "--tail", "25", cname], capture_output=True, text=True)
            raise RuntimeError(f"Container {cname} exited unexpectedly:\n{logs.stdout}\n{logs.stderr}")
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
    raise RuntimeError(f"Container {cname} not ready within 180s")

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

def ensure_500k_dataset_and_seed():
    if GT_FILE.exists() and SEED_FLAG.exists():
        print("=== [SEED CHECK] 500K Dataset & All 5 Engines Already Seeded & Verified. Skipping re-seed! ===", flush=True)
        return json.loads(GT_FILE.read_text(encoding="utf-8"))

    print("=== [STEP C1.1A] Generating Canonical 500,000-Row Core Dataset + 250,000 JSONL/Parquet ===", flush=True)
    N_FACT, N_ACCT, N_JSON = 500_000, 25_000, 250_000
    N_M1, N_M6 = 50_000, 100_000
    GAMMA = math.log(0.20) / math.log(0.80)

    REGIONS = ["TH-BKK", "TH-KKN", "SG-SIN", "US-CENTRAL1", "ASIA-SE1"]
    TIERS   = ["INSTITUTIONAL", "PLATINUM", "GOLD", "STANDARD"]
    TIER_FEE_MAP = {
        "INSTITUTIONAL": Decimal("0.0050"),
        "PLATINUM":      Decimal("0.0075"),
        "GOLD":          Decimal("0.0100"),
        "STANDARD":      Decimal("0.0150"),
    }

    acct_tier = {}
    with open(LAKE_DIR / "master_accounts.csv", "w", encoding="utf-8", newline="\n") as mf:
        w = csv.writer(mf, lineterminator="\n")
        w.writerow(["acct_id", "region_code", "risk_tier", "credit_limit"])
        for aid in range(1, N_ACCT + 1):
            tr = TIERS[aid % 4]
            acct_tier[aid] = tr
            w.writerow([aid, REGIONS[aid % 5], tr, f"{20000 + ((aid * 7919) % 980000):.2f}"])

    rng = np.random.default_rng(20260500)
    tx_ids = np.arange(1, N_FACT + 1, dtype=np.int64)
    accts  = np.clip((np.power(rng.random(N_FACT), GAMMA) * N_ACCT).astype(np.int64) + 1, 1, N_ACCT)
    cents  = rng.integers(2500, 500001, size=N_FACT, dtype=np.int64)

    CHANNELS = ["MOBILE", "API_GW", "BRANCH", "POS_QR"]
    TX_TYPES = ["TRANSFER", "PAYMENT", "SETTLEMENT", "FX_SWAP"]
    MULT_M1  = Decimal("1.0125")

    sum_fact_all = Decimal("0.00")
    sum_m1       = Decimal("0.00")
    sum_m2       = Decimal("0.00")
    sum_m4_clean = Decimal("0.00")
    cnt_m4_clean = 0
    cnt_m4_quar  = 0
    sum_m6       = Decimal("0.00")
    active_accts = set()
    m2_groups    = set()

    with open(LAKE_DIR / "fact_tx.csv", "w", encoding="utf-8", newline="\n") as ff, \
         open(LAKE_DIR / "dirty_src.csv", "w", encoding="utf-8", newline="\n") as df:
        wf = csv.writer(ff, lineterminator="\n")
        wd = csv.writer(df, lineterminator="\n")
        wf.writerow(["tx_id", "acct_id", "tx_type", "amount", "fee_rate", "channel", "anomaly_score"])
        wd.writerow(["rec_id", "acct_id", "dirty_amount", "national_id", "email", "card_pan"])

        for i in range(N_FACT):
            tid = int(tx_ids[i])
            aid = int(accts[i])
            active_accts.add(aid)
            amt_d = Decimal(int(cents[i])) / Decimal(100)
            if tid % 20 == 0:
                anom_s = f"{0.9200 + ((tid % 70) / 1000.0):.4f}"
                sum_m2 += amt_d
                m2_groups.add((REGIONS[aid % 5], acct_tier[aid]))
                damt_d = -amt_d
                cnt_m4_quar += 1
            else:
                anom_s = f"{0.0100 + ((tid % 800) / 1000.0):.4f}"
                damt_d = amt_d
                sum_m4_clean += amt_d
                cnt_m4_clean += 1

            wf.writerow([tid, aid, TX_TYPES[tid % 4], f"{amt_d:.2f}", "0.0125", CHANNELS[(tid // 2) % 4], anom_s])
            wd.writerow([tid, aid, f"{damt_d:.2f}", f"14401{tid % 100000000:08d}", f"cust_{aid}@enterprise.co.th", f"4532-7700-1234-{aid % 10000:04d}"])
            sum_fact_all += amt_d
            if tid <= N_M1:
                sum_m1 += (amt_d * MULT_M1).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if tid <= N_M6:
                sum_m6 += (amt_d * TIER_FEE_MAP[acct_tier[aid]]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    eid = np.arange(1, N_JSON + 1, dtype=np.int64)
    eos = np.where(eid % 2 == 0, "Android", "iOS")
    eqt = (eid % 4) + 1
    sum_m3 = Decimal(int(eqt.sum())) * Decimal("125.50")

    with open(LAKE_DIR / "events_250k.jsonl", "w", encoding="utf-8", newline="\n") as jf:
        jf.writelines([f'{{"event_id":{int(i)},"device_os":"{o}","qty":{int(q)},"unit_price":125.50}}\n' for i, o, q in zip(eid, eos, eqt)])
    pq.write_table(
        pa.Table.from_pandas(pd.DataFrame({"event_id": eid, "device_os": eos, "qty": eqt.astype(np.int64), "unit_price": np.full(N_JSON, 125.50)})),
        LAKE_DIR / "events_250k.parquet", compression="snappy"
    )

    gt = {
        "n_fact": N_FACT, "n_acct": N_ACCT, "n_json": N_JSON, "n_m1": N_M1, "n_m6": N_M6,
        "fact_total_sum": f"{sum_fact_all:.2f}",
        "M1": {"rows_out": N_M1, "checksum": f"{sum_m1:.2f}"},
        "M2": {"rows_out": len(m2_groups), "checksum": f"{sum_m2:.2f}"},
        "M3": {"rows_out": 2, "checksum": f"{sum_m3:.2f}"},
        "M4": {"rows_out": cnt_m4_clean, "checksum": f"{sum_m4_clean:.2f}", "quar_rows": cnt_m4_quar},
        "M5": {"rows_out": len(active_accts), "checksum": f"{sum_fact_all:.2f}"},
        "M6": {"rows_out": N_M6, "checksum": f"{sum_m6:.2f}"},
        "M7": {"rows_out": N_FACT, "checksum": f"{sum_fact_all:.2f}"},
    }
    GT_FILE.write_text(json.dumps(gt, indent=2), encoding="utf-8", newline="\n")
    print("  [OK] 500K Ground Truth:", json.dumps(gt), flush=True)

    print("=== [STEP C1.1B] Seeding 500K Base Tables Into All 5 Isolated Engines ===", flush=True)
    stop_all()

    # 1. PG17
    compose_cmd(["--profile", "pg17", "up", "-d"])
    wait_ready("pg17", "finops_pg17")
    dexec("finops_pg17", ["psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "finops_bench", "-At"], stdin_txt="""
    CREATE EXTENSION IF NOT EXISTS file_fdw;
    DROP SERVER IF EXISTS lake_srv CASCADE;
    CREATE SERVER lake_srv FOREIGN DATA WRAPPER file_fdw;
    DROP TABLE IF EXISTS master_accounts, fact_tx, dirty_src CASCADE;
    CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit NUMERIC(18,2));
    COPY master_accounts FROM '/mnt/lake/core_500k/master_accounts.csv' WITH (FORMAT CSV, HEADER TRUE);
    CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount NUMERIC(18,2), fee_rate NUMERIC(18,4), channel VARCHAR(16), anomaly_score NUMERIC(18,4));
    COPY fact_tx FROM '/mnt/lake/core_500k/fact_tx.csv' WITH (FORMAT CSV, HEADER TRUE);
    CREATE INDEX idx_pg_fact_acct ON fact_tx(acct_id);
    CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount NUMERIC(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24));
    COPY dirty_src FROM '/mnt/lake/core_500k/dirty_src.csv' WITH (FORMAT CSV, HEADER TRUE);
    ANALYZE master_accounts; ANALYZE fact_tx; ANALYZE dirty_src; CHECKPOINT;
    """)
    stop_all()

    # 2 & 3. MySQL 8.4 & MariaDB 12.3
    my_sql = """
    DROP TABLE IF EXISTS master_accounts, fact_tx, dirty_src;
    CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit DECIMAL(18,2)) ENGINE=InnoDB;
    LOAD DATA INFILE '/mnt/lake/core_500k/master_accounts.csv' INTO TABLE master_accounts FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
    CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR(16), anomaly_score DECIMAL(18,4), INDEX idx_fact_acct(acct_id)) ENGINE=InnoDB;
    LOAD DATA INFILE '/mnt/lake/core_500k/fact_tx.csv' INTO TABLE fact_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
    CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB;
    LOAD DATA INFILE '/mnt/lake/core_500k/dirty_src.csv' INTO TABLE dirty_src FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
    ANALYZE TABLE master_accounts, fact_tx, dirty_src;
    """
    for prof, cname, cli in [("mysql84", "finops_mysql84", "mysql"), ("mariadb_plsql", "finops_mariadb_plsql", "mariadb")]:
        compose_cmd(["--profile", prof, "up", "-d"])
        wait_ready(prof, cname)
        if prof == "mariadb_plsql":
            dexec(cname, [cli, "-uroot", f"-p{PASS}", "-Ns"], stdin_txt=f"GRANT ALL PRIVILEGES ON *.* TO 'root'@'%' IDENTIFIED BY '{PASS}' WITH GRANT OPTION; FLUSH PRIVILEGES;")
        dexec(cname, [cli, "-uroot", f"-p{PASS}", "-Ns", "finops_bench"], stdin_txt=my_sql)
        stop_all()

    # 4. ClickHouse
    compose_cmd(["--profile", "clickhouse", "up", "-d"])
    wait_ready("clickhouse", "finops_clickhouse")
    dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "--multiquery"], stdin_txt="""
    CREATE DATABASE IF NOT EXISTS finops_bench;
    DROP TABLE IF EXISTS finops_bench.master_accounts;
    CREATE TABLE finops_bench.master_accounts (acct_id Int64, region_code LowCardinality(String), risk_tier LowCardinality(String), credit_limit Decimal(18,2)) ENGINE=MergeTree ORDER BY acct_id;
    INSERT INTO finops_bench.master_accounts SELECT * FROM file('lake/core_500k/master_accounts.csv', 'CSVWithNames', 'acct_id Int64, region_code String, risk_tier String, credit_limit Decimal(18,2)');
    DROP TABLE IF EXISTS finops_bench.fact_tx;
    CREATE TABLE finops_bench.fact_tx (tx_id Int64, acct_id Int64, tx_type LowCardinality(String), amount Decimal(18,2), fee_rate Decimal(18,4), channel LowCardinality(String), anomaly_score Decimal(18,4)) ENGINE=MergeTree ORDER BY (acct_id, tx_id);
    INSERT INTO finops_bench.fact_tx SELECT * FROM file('lake/core_500k/fact_tx.csv', 'CSVWithNames', 'tx_id Int64, acct_id Int64, tx_type String, amount Decimal(18,2), fee_rate Decimal(18,4), channel String, anomaly_score Decimal(18,4)');
    DROP TABLE IF EXISTS finops_bench.dirty_src;
    CREATE TABLE finops_bench.dirty_src (rec_id Int64, acct_id Int64, dirty_amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id;
    INSERT INTO finops_bench.dirty_src SELECT * FROM file('lake/core_500k/dirty_src.csv', 'CSVWithNames', 'rec_id Int64, acct_id Int64, dirty_amount Decimal(18,2), national_id String, email String, card_pan String');
    OPTIMIZE TABLE finops_bench.master_accounts FINAL; OPTIMIZE TABLE finops_bench.fact_tx FINAL; OPTIMIZE TABLE finops_bench.dirty_src FINAL;
    """)
    stop_all()

    # 5. DuckDB
    compose_cmd(["--profile", "duckdb", "up", "-d"])
    wait_ready("duckdb", "finops_duckdb")
    dexec("finops_duckdb", ["python3", "-"], stdin_txt="""
import duckdb
con = duckdb.connect('/var/lib/duckdb/finops_core500k.duckdb')
con.execute("SET memory_limit='16GiB'; SET threads=8;")
con.execute("CREATE OR REPLACE TABLE master_accounts (acct_id BIGINT, region_code VARCHAR, risk_tier VARCHAR, credit_limit DECIMAL(18,2)); COPY master_accounts FROM '/mnt/lake/core_500k/master_accounts.csv' (HEADER TRUE);")
con.execute("CREATE OR REPLACE TABLE fact_tx (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR, anomaly_score DECIMAL(18,4)); COPY fact_tx FROM '/mnt/lake/core_500k/fact_tx.csv' (HEADER TRUE);")
con.execute("CREATE OR REPLACE TABLE dirty_src (rec_id BIGINT, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR, email VARCHAR, card_pan VARCHAR); COPY dirty_src FROM '/mnt/lake/core_500k/dirty_src.csv' (HEADER TRUE);")
con.execute("CHECKPOINT;")
con.close()
""")
    stop_all()
    SEED_FLAG.write_text(datetime.datetime.now(datetime.timezone.utc).isoformat(), encoding="utf-8")
    print("  [OK] All 5 Engines Seeded With 500K Rows!", flush=True)
    return gt

# Reuse verified B3.2 execution logic parameterized for core_500k paths & counts
def connect_pymysql_safe(port: int):
    import pymysql
    try:
        return pymysql.connect(host="127.0.0.1", port=port, user="root", password=PASS, database="finops_bench")
    except Exception:
        sctx = ssl.create_default_context(); sctx.check_hostname = False; sctx.verify_mode = ssl.CERT_NONE
        return pymysql.connect(host="127.0.0.1", port=port, user="root", password=PASS, database="finops_bench", ssl=sctx)

def exec_500k_workload(eng_name: str, spec: str, gt: dict):
    N_M1, N_M6, N_ACCT = gt["n_m1"], gt["n_m6"], gt["n_acct"]
    if eng_name == "PG17":
        pq = lambda s: dexec("finops_pg17", ["psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "finops_bench", "-At"], stdin_txt=s)
        if spec == "M1_BASE":
            c, s = pq(f"DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out (tx_id BIGINT, acct_id BIGINT, net_amt NUMERIC(18,2)); DO $$ DECLARE r RECORD; BEGIN FOR r IN SELECT tx_id, acct_id, amount, fee_rate FROM fact_tx WHERE tx_id <= {N_M1} ORDER BY tx_id LOOP INSERT INTO m1_out VALUES (r.tx_id, r.acct_id, ROUND(r.amount::numeric(18,4)*(1.0000+r.fee_rate),2)); END LOOP; END $$; SELECT COUNT(*)||'|'||SUM(net_amt) FROM m1_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M1_OPT":
            c, s = pq(f"DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out AS SELECT tx_id, acct_id, ROUND(amount::numeric(18,4)*(1.0000+fee_rate),2)::numeric(18,2) AS net_amt FROM fact_tx WHERE tx_id <= {N_M1}; SELECT COUNT(*)||'|'||SUM(net_amt) FROM m1_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M2_BASE":
            import psycopg
            with psycopg.connect(f"host=127.0.0.1 port=15432 user=postgres password={PASS} dbname=finops_bench") as con:
                m_map = {r[0]: (r[1], r[2]) for r in con.execute("SELECT acct_id, region_code, risk_tier FROM master_accounts").fetchall()}
                wb, grp = 0, {}
                for _, aid, tt, ch, amt, anom in con.execute("SELECT tx_id, acct_id, tx_type, channel, amount, anomaly_score FROM fact_tx"):
                    wb += 56 + len(tt) + len(ch)
                    if anom >= Decimal("0.9000"):
                        k = m_map[aid]; grp[k] = grp.get(k, Decimal("0.00")) + amt
            return len(grp), dec2(sum(grp.values())), wb / 1048576.0, 0.0
        if spec == "M2_OPT":
            c, s = pq("SELECT COUNT(*)||'|'||SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount)::numeric(18,2) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2) t;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.001, 0.0
        if spec == "M3_BASE":
            c, s = pq("DROP TABLE IF EXISTS m3_raw_stage, m3_out; CREATE TABLE m3_raw_stage (raw_doc TEXT); COPY m3_raw_stage FROM '/mnt/lake/core_500k/events_250k.jsonl' WITH (FORMAT CSV, QUOTE E'\\x01', DELIMITER E'\\x02'); CREATE TABLE m3_out AS SELECT jt.device_os, COUNT(*), SUM(jt.qty*jt.unit_price)::numeric(18,2) AS s_amt FROM m3_raw_stage, JSON_TABLE(m3_raw_stage.raw_doc::jsonb, '$' COLUMNS (device_os TEXT PATH '$.device_os', qty NUMERIC(18,2) PATH '$.qty', unit_price NUMERIC(18,2) PATH '$.unit_price')) jt GROUP BY 1; SELECT COUNT(*)||'|'||SUM(s_amt) FROM m3_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M3_OPT":
            c, s = pq("DROP FOREIGN TABLE IF EXISTS ext_ev; DROP TABLE IF EXISTS m3_out; CREATE FOREIGN TABLE ext_ev (raw_doc TEXT) SERVER lake_srv OPTIONS (filename '/mnt/lake/core_500k/events_250k.jsonl', format 'csv', quote E'\\x01', delimiter E'\\x02'); CREATE TABLE m3_out AS SELECT jt.device_os, COUNT(*), SUM(jt.qty*jt.unit_price)::numeric(18,2) AS s_amt FROM ext_ev, JSON_TABLE(ext_ev.raw_doc::jsonb, '$' COLUMNS (device_os TEXT PATH '$.device_os', qty NUMERIC(18,2) PATH '$.qty', unit_price NUMERIC(18,2) PATH '$.unit_price')) jt GROUP BY 1; SELECT COUNT(*)||'|'||SUM(s_amt) FROM m3_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M4_BASE":
            c, s = pq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, national_id, email, card_pan FROM dirty_src; CREATE TABLE m4_quar AS SELECT * FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',RIGHT(national_id,4)), email=encode(sha256(convert_to(email,'UTF8')),'hex'), card_pan=CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)); SELECT COUNT(*)||'|'||SUM(amount) FROM m4_clean;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M4_OPT":
            c, s = pq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_quar (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2)); CREATE TABLE m4_clean (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)); WITH r AS (INSERT INTO m4_quar SELECT rec_id, acct_id, dirty_amount FROM dirty_src WHERE dirty_amount<0 RETURNING rec_id) INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, CONCAT('XXX-XX-',RIGHT(national_id,4)), encode(sha256(convert_to(email,'UTF8')),'hex'), CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)) FROM dirty_src WHERE dirty_amount>=0; SELECT COUNT(*)||'|'||SUM(amount) FROM m4_clean;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec in ("M5_BASE", "M5_OPT"):
            w = 0 if spec == "M5_BASE" else 4
            opt_t = "ALTER TABLE fact_tx RESET (parallel_workers);" if w == 0 else "ALTER TABLE fact_tx SET (parallel_workers = 4);"
            idx_off = "" if w == 0 else "SET LOCAL enable_indexscan=off; SET LOCAL enable_indexonlyscan=off;"
            c, s = pq(f"DROP TABLE IF EXISTS m5_out; {opt_t} BEGIN; SET LOCAL max_parallel_workers_per_gather={w}; SET LOCAL min_parallel_table_scan_size='64kB'; SET LOCAL parallel_setup_cost=0; SET LOCAL parallel_tuple_cost=0; {idx_off} CREATE TABLE m5_out AS SELECT acct_id, COUNT(*) AS tx_cnt, SUM(amount)::numeric(18,2) AS total_exp FROM fact_tx GROUP BY acct_id; COMMIT; ALTER TABLE fact_tx RESET (parallel_workers); SELECT COUNT(*)||'|'||SUM(total_exp) FROM m5_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M6_BASE":
            c, s = pq(f"DROP TABLE IF EXISTS m6_out; CREATE OR REPLACE FUNCTION fn_pg_tf(p_aid BIGINT) RETURNS NUMERIC(18,4) LANGUAGE plpgsql AS $$ DECLARE vt VARCHAR(16); BEGIN SELECT risk_tier INTO vt FROM master_accounts WHERE acct_id=p_aid; RETURN CASE vt WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END; END $$; CREATE TABLE m6_out AS SELECT tx_id, acct_id, ROUND(amount::numeric(18,4)*fn_pg_tf(acct_id),2)::numeric(18,2) AS risk_fee FROM fact_tx WHERE tx_id <= {N_M6}; SELECT COUNT(*)||'|'||SUM(risk_fee) FROM m6_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M6_OPT":
            c, s = pq(f"DROP TABLE IF EXISTS m6_out; CREATE TABLE m6_out AS WITH lkp AS (SELECT acct_id, (CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END)::numeric(18,4) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(f.amount::numeric(18,4)*l.rfee,2)::numeric(18,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id WHERE f.tx_id <= {N_M6}; SELECT COUNT(*)||'|'||SUM(risk_fee) FROM m6_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec in ("M7_BASE", "M7_OPT"):
            cm = "pglz" if spec == "M7_BASE" else "lz4"
            c, s, b = pq(f"DROP TABLE IF EXISTS m7_tbl; SET default_toast_compression='{cm}'; CREATE TABLE m7_tbl AS SELECT * FROM fact_tx; VACUUM FULL m7_tbl; CHECKPOINT; SELECT COUNT(*)||'|'||SUM(amount)||'|'||pg_total_relation_size('m7_tbl') FROM m7_tbl;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, int(b) / 1048576.0

    if eng_name in ("MYSQL84", "MARIADB123"):
        is_m = (eng_name == "MARIADB123")
        cname = "finops_mariadb_plsql" if is_m else "finops_mysql84"
        cli   = "mariadb" if is_m else "mysql"
        port  = 13308 if is_m else 13306
        mq = lambda s: dexec(cname, [cli, "-uroot", f"-p{PASS}", "-Ns", "finops_bench"], stdin_txt=s)
        if spec == "M1_BASE":
            body = (
                f"CREATE OR REPLACE PROCEDURE sp_m1_b() AS CURSOR c_tx IS SELECT tx_id,acct_id,amount,fee_rate FROM fact_tx WHERE tx_id<={N_M1} ORDER BY tx_id; BEGIN FOR r IN c_tx LOOP INSERT INTO m1_out VALUES(r.tx_id,r.acct_id,ROUND(CAST(r.amount AS DECIMAL(18,4))*(1.0000+r.fee_rate),2)); END LOOP; END //"
                if is_m else
                f"CREATE PROCEDURE sp_m1_b() BEGIN DECLARE d INT DEFAULT 0; DECLARE vt,va BIGINT; DECLARE vam DECIMAL(18,2); DECLARE vf DECIMAL(18,4); DECLARE cur CURSOR FOR SELECT tx_id,acct_id,amount,fee_rate FROM fact_tx WHERE tx_id<={N_M1} ORDER BY tx_id; DECLARE CONTINUE HANDLER FOR NOT FOUND SET d=1; OPEN cur; lp: LOOP FETCH cur INTO vt,va,vam,vf; IF d=1 THEN LEAVE lp; END IF; INSERT INTO m1_out VALUES(vt,va,ROUND(CAST(vam AS DECIMAL(18,4))*(1.0000+vf),2)); END LOOP; CLOSE cur; END //"
            )
            c, s = mq(f"DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out(tx_id BIGINT PRIMARY KEY,acct_id BIGINT,net_amt DECIMAL(18,2)) ENGINE=InnoDB; DROP PROCEDURE IF EXISTS sp_m1_b;\nDELIMITER //\n{body}\nDELIMITER ;\nSTART TRANSACTION; CALL sp_m1_b(); COMMIT; SELECT CONCAT(COUNT(*),'|',SUM(net_amt)) FROM m1_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M1_OPT":
            c, s = mq(f"DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out(tx_id BIGINT PRIMARY KEY,acct_id BIGINT,net_amt DECIMAL(18,2)) ENGINE=InnoDB; INSERT INTO m1_out SELECT tx_id,acct_id,ROUND(CAST(amount AS DECIMAL(18,4))*(1.0000+fee_rate),2) FROM fact_tx WHERE tx_id<={N_M1}; SELECT CONCAT(COUNT(*),'|',SUM(net_amt)) FROM m1_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M2_BASE":
            with connect_pymysql_safe(port) as con:
                with con.cursor() as cur:
                    cur.execute("SELECT acct_id, region_code, risk_tier FROM master_accounts")
                    m_map = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
                    cur.execute("SELECT tx_id, acct_id, tx_type, channel, amount, anomaly_score FROM fact_tx")
                    wb, grp = 0, {}
                    for _, aid, tt, ch, amt, anom in cur:
                        wb += 56 + len(tt) + len(ch)
                        if anom >= Decimal("0.9000"):
                            k = m_map[aid]; grp[k] = grp.get(k, Decimal("0.00")) + amt
            return len(grp), dec2(sum(grp.values())), wb / 1048576.0, 0.0
        if spec == "M2_OPT":
            c, s = mq("SELECT CONCAT(COUNT(*),'|',SUM(s_amt)) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2) t;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.001, 0.0
        if spec == "M3_BASE":
            c, s = mq("DROP TABLE IF EXISTS m3_raw_stage, m3_out; CREATE TABLE m3_raw_stage(id BIGINT AUTO_INCREMENT PRIMARY KEY, raw_doc LONGTEXT) ENGINE=InnoDB; LOAD DATA INFILE '/mnt/lake/core_500k/events_250k.jsonl' INTO TABLE m3_raw_stage FIELDS TERMINATED BY '\\t' LINES TERMINATED BY '\\n' (raw_doc); CREATE TABLE m3_out AS SELECT jt.device_os, COUNT(*) AS cnt, SUM(jt.qty*jt.unit_price) AS s_amt FROM m3_raw_stage, JSON_TABLE(m3_raw_stage.raw_doc, '$' COLUMNS (device_os VARCHAR(16) PATH '$.device_os', qty DECIMAL(18,2) PATH '$.qty', unit_price DECIMAL(18,2) PATH '$.unit_price')) jt GROUP BY 1; SELECT CONCAT(COUNT(*),'|',SUM(s_amt)) FROM m3_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M3_OPT":
            c, s = mq("DROP TABLE IF EXISTS m3_out; SET SESSION max_heap_table_size=268435456; SET SESSION tmp_table_size=268435456; CREATE TEMPORARY TABLE tmp_m3(device_os VARCHAR(16), line_amt DECIMAL(18,2)) ENGINE=InnoDB; LOAD DATA INFILE '/mnt/lake/core_500k/events_250k.jsonl' INTO TABLE tmp_m3 FIELDS TERMINATED BY '\\t' LINES TERMINATED BY '\\n' (@raw) SET device_os=JSON_UNQUOTE(JSON_EXTRACT(@raw,'$.device_os')), line_amt=CAST(JSON_EXTRACT(@raw,'$.qty') AS DECIMAL(18,2))*CAST(JSON_EXTRACT(@raw,'$.unit_price') AS DECIMAL(18,2)); CREATE TABLE m3_out AS SELECT device_os, COUNT(*) AS cnt, SUM(line_amt) AS s_amt FROM tmp_m3 GROUP BY 1; DROP TEMPORARY TABLE tmp_m3; SELECT CONCAT(COUNT(*),'|',SUM(s_amt)) FROM m3_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M4_BASE":
            c, s = mq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_clean(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB; INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, national_id, email, card_pan FROM dirty_src; CREATE TABLE m4_quar AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',SUBSTR(national_id,-4)), email=LOWER(SHA2(email,256)), card_pan=CONCAT('XXXX-XXXX-XXXX-',SUBSTR(card_pan,-4)); SELECT CONCAT(COUNT(*),'|',SUM(amount)) FROM m4_clean;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M4_OPT":
            c, s = mq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_quar(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2)) ENGINE=InnoDB; CREATE TABLE m4_clean(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB; START TRANSACTION; INSERT INTO m4_quar SELECT rec_id, acct_id, dirty_amount FROM dirty_src WHERE dirty_amount<0; INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, CONCAT('XXX-XX-',SUBSTR(national_id,-4)), LOWER(SHA2(email,256)), CONCAT('XXXX-XXXX-XXXX-',SUBSTR(card_pan,-4)) FROM dirty_src WHERE dirty_amount>=0; COMMIT; SELECT CONCAT(COUNT(*),'|',SUM(amount)) FROM m4_clean;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M5_BASE":
            ex_s = "SET SESSION innodb_parallel_read_threads=1;" if not is_m else ""
            c, s = mq(f"{ex_s} DROP TABLE IF EXISTS m5_out; CREATE TABLE m5_out(acct_id BIGINT PRIMARY KEY, tx_cnt BIGINT, total_exp DECIMAL(18,2)) ENGINE=InnoDB; INSERT INTO m5_out SELECT acct_id, COUNT(*), SUM(amount) FROM fact_tx GROUP BY acct_id; SELECT CONCAT(COUNT(*),'|',SUM(total_exp)) FROM m5_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M5_OPT":
            mq("DROP TABLE IF EXISTS m5_out; CREATE TABLE m5_out(acct_id BIGINT PRIMARY KEY, tx_cnt BIGINT, total_exp DECIMAL(18,2)) ENGINE=InnoDB;")
            step = N_ACCT // 4
            ranges = [(1, step), (step+1, 2*step), (2*step+1, 3*step), (3*step+1, N_ACCT)]
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                list(ex.map(lambda lh: mq(f"SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED; INSERT INTO m5_out SELECT acct_id, COUNT(*), SUM(amount) FROM fact_tx WHERE acct_id BETWEEN {lh[0]} AND {lh[1]} GROUP BY acct_id;"), ranges))
            c, s = mq("SELECT CONCAT(COUNT(*),'|',SUM(total_exp)) FROM m5_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M6_BASE":
            fdef = (
                "CREATE OR REPLACE FUNCTION fn_tf(p_aid IN BIGINT) RETURN DECIMAL(18,4) AS vt VARCHAR(16); BEGIN SELECT risk_tier INTO vt FROM master_accounts WHERE acct_id=p_aid; IF vt='INSTITUTIONAL' THEN RETURN 0.0050; ELSIF vt='PLATINUM' THEN RETURN 0.0075; ELSIF vt='GOLD' THEN RETURN 0.0100; ELSE RETURN 0.0150; END IF; END //"
                if is_m else
                "CREATE FUNCTION fn_tf(p_aid BIGINT) RETURNS DECIMAL(18,4) READS SQL DATA BEGIN DECLARE vt VARCHAR(16); SELECT risk_tier INTO vt FROM master_accounts WHERE acct_id=p_aid; RETURN CASE vt WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END; END //"
            )
            c, s = mq(f"DROP TABLE IF EXISTS m6_out; DROP FUNCTION IF EXISTS fn_tf;\nDELIMITER //\n{fdef}\nDELIMITER ;\nCREATE TABLE m6_out AS SELECT tx_id, acct_id, ROUND(CAST(amount AS DECIMAL(18,4))*fn_tf(acct_id),2) AS risk_fee FROM fact_tx WHERE tx_id<={N_M6}; SELECT CONCAT(COUNT(*),'|',SUM(risk_fee)) FROM m6_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M6_OPT":
            c, s = mq(f"DROP TABLE IF EXISTS m6_out; CREATE TABLE m6_out AS WITH lkp AS (SELECT acct_id, CAST(CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END AS DECIMAL(18,4)) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(CAST(f.amount AS DECIMAL(18,4))*l.rfee,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id WHERE f.tx_id<={N_M6}; SELECT CONCAT(COUNT(*),'|',SUM(risk_fee)) FROM m6_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0, 0.0
        if spec in ("M7_BASE", "M7_OPT"):
            rf = "ROW_FORMAT=DYNAMIC" if spec == "M7_BASE" else "ROW_FORMAT=COMPRESSED KEY_BLOCK_SIZE=4"
            c, s = mq(f"DROP TABLE IF EXISTS m7_tbl; CREATE TABLE m7_tbl(tx_id BIGINT PRIMARY KEY, acct_id BIGINT NOT NULL, tx_type VARCHAR(16) NOT NULL, amount DECIMAL(18,2) NOT NULL, fee_rate DECIMAL(18,4) NOT NULL, channel VARCHAR(16) NOT NULL, anomaly_score DECIMAL(18,4) NOT NULL) ENGINE=InnoDB {rf}; INSERT INTO m7_tbl SELECT * FROM fact_tx; FLUSH TABLES m7_tbl; SELECT CONCAT(COUNT(*),'|',SUM(amount)) FROM m7_tbl;").splitlines()[-1].split("|")
            ibd_b = int(dexec(cname, ["sh", "-c", "stat -c '%b %B' /var/lib/mysql/finops_bench/m7_tbl.ibd | awk '{print $1*$2}'"]))
            return int(c), dec2(s), 0.0, ibd_b / 1048576.0

    if eng_name == "CLICKHOUSE":
        cq = lambda s: dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "--multiquery"], stdin_txt=s)
        if spec == "M1_BASE":
            cq("DROP TABLE IF EXISTS finops_bench.m1_out; CREATE TABLE finops_bench.m1_out (tx_id Int64, acct_id Int64, net_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id SETTINGS parts_to_delay_insert=5000, parts_to_throw_insert=10000;")
            bs = [f"INSERT INTO finops_bench.m1_out SETTINGS async_insert=0 SELECT tx_id, acct_id, toDecimal64(round(toDecimal128(amount,4)*(toDecimal128('1.0000',4)+toDecimal128(fee_rate,4)),2),2) FROM finops_bench.fact_tx WHERE tx_id BETWEEN {lo} AND {lo+249};" for lo in range(1, N_M1+1, 250)]
            cq("\n".join(bs))
            c, s = cq("SELECT toString(count()), toString(sum(net_amt)) FROM finops_bench.m1_out FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M1_OPT":
            c, s = cq(f"DROP TABLE IF EXISTS finops_bench.m1_out; CREATE TABLE finops_bench.m1_out (tx_id Int64, acct_id Int64, net_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id; INSERT INTO finops_bench.m1_out SELECT tx_id, acct_id, toDecimal64(round(toDecimal128(amount,4)*(toDecimal128('1.0000',4)+toDecimal128(fee_rate,4)),2),2) FROM finops_bench.fact_tx WHERE tx_id<={N_M1}; SELECT toString(count()), toString(sum(net_amt)) FROM finops_bench.m1_out FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M2_BASE":
            def ch_h(q):
                with urllib.request.urlopen(f"http://127.0.0.1:18123/?user=default&password={urllib.parse.quote(PASS)}&query={urllib.parse.quote(q)}", timeout=120) as r: return r.read()
            mr = ch_h("SELECT acct_id, region_code, risk_tier FROM finops_bench.master_accounts FORMAT TabSeparated")
            mm = {int(a): (rg, rt) for a, rg, rt in (ln.split("\t") for ln in mr.decode().splitlines())}
            fr = ch_h("SELECT tx_id, acct_id, tx_type, channel, amount, anomaly_score FROM finops_bench.fact_tx FORMAT TabSeparated")
            grp = {}
            for ln in fr.decode().splitlines():
                _, aid, _, _, amt, anom = ln.split("\t")
                if Decimal(anom) >= Decimal("0.9000"):
                    k = mm[int(aid)]; grp[k] = grp.get(k, Decimal("0.00")) + Decimal(amt)
            return len(grp), dec2(sum(grp.values())), (len(mr)+len(fr)) / 1048576.0, 0.0
        if spec == "M2_OPT":
            c, s = cq("SELECT toString(count()), toString(sum(s_amt)) FROM (SELECT m.region_code, m.risk_tier, sum(f.amount) AS s_amt FROM finops_bench.fact_tx f INNER JOIN finops_bench.master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=toDecimal64('0.9000',4) GROUP BY 1,2) FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.001, 0.0
        if spec == "M3_BASE":
            c, s = cq("DROP TABLE IF EXISTS finops_bench.m3_raw_stage, finops_bench.m3_out; CREATE TABLE finops_bench.m3_raw_stage (raw_doc String) ENGINE=MergeTree ORDER BY tuple(); INSERT INTO finops_bench.m3_raw_stage SELECT raw_doc FROM file('lake/core_500k/events_250k.jsonl','LineAsString','raw_doc String'); CREATE TABLE finops_bench.m3_out (device_os String, cnt UInt64, s_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY device_os; INSERT INTO finops_bench.m3_out SELECT JSONExtractString(raw_doc,'device_os'), count(), toDecimal64(round(sum(toDecimal128(JSONExtractInt(raw_doc,'qty'),2)*toDecimal128(JSONExtractFloat(raw_doc,'unit_price'),2)),2),2) FROM finops_bench.m3_raw_stage GROUP BY 1; SELECT toString(count()), toString(sum(s_amt)) FROM finops_bench.m3_out FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0, 0.0
        if spec in ("M3_OPT", "M3_PARQUET"):
            fn_s = "file('lake/core_500k/events_250k.jsonl','JSONEachRow','event_id Int64, device_os String, qty Decimal(18,2), unit_price Decimal(18,2)')" if spec == "M3_OPT" else "file('lake/core_500k/events_250k.parquet','Parquet')"
            c, s = cq(f"DROP TABLE IF EXISTS finops_bench.m3_out; CREATE TABLE finops_bench.m3_out (device_os String, cnt UInt64, s_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY device_os; INSERT INTO finops_bench.m3_out SELECT device_os, count(), toDecimal64(round(sum(toDecimal128(qty,2)*toDecimal128(unit_price,2)),2),2) FROM {fn_s} GROUP BY 1; SELECT toString(count()), toString(sum(s_amt)) FROM finops_bench.m3_out FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M4_BASE":
            c, s = cq("DROP TABLE IF EXISTS finops_bench.m4_clean, finops_bench.m4_quar; CREATE TABLE finops_bench.m4_clean (rec_id Int64, acct_id Int64, amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id; INSERT INTO finops_bench.m4_clean SELECT rec_id, acct_id, dirty_amount, national_id, email, card_pan FROM finops_bench.dirty_src; CREATE TABLE finops_bench.m4_quar ENGINE=MergeTree ORDER BY rec_id AS SELECT rec_id, acct_id, amount FROM finops_bench.m4_clean WHERE amount<0; ALTER TABLE finops_bench.m4_clean DELETE WHERE amount<0 SETTINGS mutations_sync=2; ALTER TABLE finops_bench.m4_clean UPDATE national_id=concat('XXX-XX-',substring(national_id,-4)), email=lower(hex(SHA256(email))), card_pan=concat('XXXX-XXXX-XXXX-',substring(card_pan,-4)) WHERE 1=1 SETTINGS mutations_sync=2; SELECT toString(count()), toString(sum(amount)) FROM finops_bench.m4_clean FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0, 0.0
        if spec == "M4_OPT":
            c, s = cq("DROP TABLE IF EXISTS finops_bench.m4_clean, finops_bench.m4_quar; CREATE TABLE finops_bench.m4_quar (rec_id Int64, acct_id Int64, amount Decimal(18,2)) ENGINE=MergeTree ORDER BY rec_id; CREATE TABLE finops_bench.m4_clean (rec_id Int64, acct_id Int64, amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id; INSERT INTO finops_bench.m4_quar SELECT rec_id, acct_id, dirty_amount FROM finops_bench.dirty_src WHERE dirty_amount<0; INSERT INTO finops_bench.m4_clean SELECT rec_id, acct_id, dirty_amount, concat('XXX-XX-',substring(national_id,-4)), lower(hex(SHA256(email))), concat('XXXX-XXXX-XXXX-',substring(card_pan,-4)) FROM finops_bench.dirty_src WHERE dirty_amount>=0; SELECT toString(count()), toString(sum(amount)) FROM finops_bench.m4_clean FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0, 0.0
        if spec in ("M5_BASE", "M5_OPT"):
            nt = 1 if spec == "M5_BASE" else 4
            c, s = cq(f"DROP TABLE IF EXISTS finops_bench.m5_out; CREATE TABLE finops_bench.m5_out (acct_id Int64, tx_cnt UInt64, total_exp Decimal(18,2)) ENGINE=MergeTree ORDER BY acct_id; INSERT INTO finops_bench.m5_out SETTINGS max_threads={nt} SELECT acct_id, count(), sum(amount) FROM finops_bench.fact_tx GROUP BY acct_id SETTINGS max_threads={nt}; SELECT toString(count()), toString(sum(total_exp)) FROM finops_bench.m5_out FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0, 0.0
        if spec in ("M6_BASE", "M6_OPT"):
            jset = "join_algorithm='partial_merge', max_threads=1" if spec == "M6_BASE" else "join_algorithm='hash'"
            c, s = cq(f"DROP TABLE IF EXISTS finops_bench.m6_out; CREATE TABLE finops_bench.m6_out (tx_id Int64, acct_id Int64, risk_fee Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id; INSERT INTO finops_bench.m6_out SETTINGS {jset} SELECT f.tx_id, f.acct_id, toDecimal64(round(toDecimal128(f.amount,4)*multiIf(m.risk_tier='INSTITUTIONAL',toDecimal128('0.0050',4),m.risk_tier='PLATINUM',toDecimal128('0.0075',4),m.risk_tier='GOLD',toDecimal128('0.0100',4),toDecimal128('0.0150',4)),2),2) FROM (SELECT * FROM finops_bench.fact_tx WHERE tx_id<={N_M6}) f INNER JOIN finops_bench.master_accounts m ON f.acct_id=m.acct_id; SELECT toString(count()), toString(sum(risk_fee)) FROM finops_bench.m6_out FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0, 0.0
        if spec in ("M7_BASE", "M7_OPT"):
            cd = "CODEC(NONE)" if spec == "M7_BASE" else "CODEC(ZSTD(3))"
            icd = "CODEC(NONE)" if spec == "M7_BASE" else "CODEC(Delta, ZSTD(3))"
            c, s, bd = cq(f"DROP TABLE IF EXISTS finops_bench.m7_tbl; CREATE TABLE finops_bench.m7_tbl (tx_id Int64 {icd}, acct_id Int64 {icd}, tx_type String {cd}, amount Decimal(18,2) {cd}, fee_rate Decimal(18,4) {cd}, channel String {cd}, anomaly_score Decimal(18,4) {cd}) ENGINE=MergeTree ORDER BY (acct_id,tx_id) SETTINGS min_bytes_for_wide_part=0; INSERT INTO finops_bench.m7_tbl SELECT * FROM finops_bench.fact_tx; OPTIMIZE TABLE finops_bench.m7_tbl FINAL; SELECT toString(count()), toString(sum(amount)), toString((SELECT sum(bytes_on_disk) FROM system.parts WHERE database='finops_bench' AND table='m7_tbl' AND active=1)) FROM finops_bench.m7_tbl FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0, int(bd) / 1048576.0

    if eng_name == "DUCKDB":
        py_s = f"""
import duckdb, json, os
from decimal import Decimal
spec = "{spec}"
con = duckdb.connect('/var/lib/duckdb/finops_core500k.duckdb')
con.execute("SET memory_limit='16GiB'; SET threads=8;")
egr, dsk = 0.0, 0.0
if spec == "M1_BASE":
    con.execute("CREATE OR REPLACE TABLE m1_out(tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(18,2));")
    rows = con.execute("SELECT tx_id, acct_id, amount, fee_rate FROM fact_tx WHERE tx_id<={N_M1} ORDER BY tx_id").fetchall()
    con.execute("BEGIN TRANSACTION;")
    for r in rows: con.execute("INSERT INTO m1_out VALUES (?,?,ROUND(?::DECIMAL(18,4)*(1.0000+?),2))", r)
    con.execute("COMMIT;")
    c, s = con.execute("SELECT COUNT(*), SUM(net_amt) FROM m1_out").fetchone()
elif spec == "M1_OPT":
    con.execute("CREATE OR REPLACE TABLE m1_out AS SELECT tx_id, acct_id, ROUND(amount::DECIMAL(18,4)*(1.0000+fee_rate),2)::DECIMAL(18,2) AS net_amt FROM fact_tx WHERE tx_id<={N_M1};")
    c, s = con.execute("SELECT COUNT(*), SUM(net_amt) FROM m1_out").fetchone()
elif spec == "M2_BASE":
    mm = {{r[0]:(r[1],r[2]) for r in con.execute("SELECT acct_id,region_code,risk_tier FROM master_accounts").fetchall()}}
    wb, grp = 0, {{}}
    for _, aid, tt, ch, amt, anom in con.execute("SELECT tx_id,acct_id,tx_type,channel,amount,anomaly_score FROM fact_tx").fetchall():
        wb += 56 + len(tt) + len(ch)
        if anom >= Decimal("0.9000"):
            k = mm[aid]; grp[k] = grp.get(k, Decimal("0.00")) + amt
    c, s, egr = len(grp), sum(grp.values()), wb/1048576.0
elif spec == "M2_OPT":
    c, s = con.execute("SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2)").fetchone()
    egr = 0.001
elif spec == "M3_BASE":
    con.execute("CREATE OR REPLACE TABLE m3_raw_stage AS SELECT raw_doc FROM read_csv('/mnt/lake/core_500k/events_250k.jsonl', columns={{'raw_doc':'VARCHAR'}}, delim=NULL, quote=NULL, escape=NULL, header=false);")
    con.execute("CREATE OR REPLACE TABLE m3_out AS SELECT json_extract_string(raw_doc,'$.device_os') AS device_os, COUNT(*), SUM(CAST(json_extract(raw_doc,'$.qty') AS DECIMAL(18,2))*CAST(json_extract(raw_doc,'$.unit_price') AS DECIMAL(18,2))) AS s_amt FROM m3_raw_stage GROUP BY 1;")
    c, s = con.execute("SELECT COUNT(*), SUM(s_amt) FROM m3_out").fetchone()
elif spec in ("M3_OPT", "M3_PARQUET"):
    sf = "read_json_auto('/mnt/lake/core_500k/events_250k.jsonl')" if spec=="M3_OPT" else "read_parquet('/mnt/lake/core_500k/events_250k.parquet')"
    con.execute(f"CREATE OR REPLACE TABLE m3_out AS SELECT device_os, COUNT(*), SUM(CAST(qty AS DECIMAL(18,2))*CAST(unit_price AS DECIMAL(18,2))) AS s_amt FROM {{sf}} GROUP BY 1;")
    c, s = con.execute("SELECT COUNT(*), SUM(s_amt) FROM m3_out").fetchone()
elif spec == "M4_BASE":
    con.execute("CREATE OR REPLACE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, national_id, email, card_pan FROM dirty_src; CREATE OR REPLACE TABLE m4_quar AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',RIGHT(national_id,4)), email=sha256(email), card_pan=CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4));")
    c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean").fetchone()
elif spec == "M4_OPT":
    con.execute("CREATE OR REPLACE TABLE m4_quar AS SELECT rec_id, acct_id, dirty_amount AS amount FROM dirty_src WHERE dirty_amount<0; CREATE OR REPLACE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, CONCAT('XXX-XX-',RIGHT(national_id,4)), sha256(email), CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)) FROM dirty_src WHERE dirty_amount>=0;")
    c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean").fetchone()
elif spec in ("M5_BASE", "M5_OPT"):
    con.execute(f"SET threads={{1 if spec=='M5_BASE' else 4}}; CREATE OR REPLACE TABLE m5_out AS SELECT acct_id, COUNT(*), SUM(amount) AS total_exp FROM fact_tx GROUP BY acct_id;")
    c, s = con.execute("SELECT COUNT(*), SUM(total_exp) FROM m5_out").fetchone()
elif spec == "M6_BASE":
    con.execute("SET threads=1; CREATE OR REPLACE TABLE m6_out AS SELECT f.tx_id, f.acct_id, ROUND(f.amount::DECIMAL(18,4)*(SELECT CASE m.risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END FROM master_accounts m WHERE m.acct_id=f.acct_id),2)::DECIMAL(18,2) AS risk_fee FROM fact_tx f WHERE f.tx_id<={N_M6};")
    c, s = con.execute("SELECT COUNT(*), SUM(risk_fee) FROM m6_out").fetchone()
elif spec == "M6_OPT":
    con.execute("CREATE OR REPLACE TABLE m6_out AS WITH lkp AS (SELECT acct_id, (CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END)::DECIMAL(18,4) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(f.amount::DECIMAL(18,4)*l.rfee,2)::DECIMAL(18,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id WHERE f.tx_id<={N_M6};")
    c, s = con.execute("SELECT COUNT(*), SUM(risk_fee) FROM m6_out").fetchone()
elif spec in ("M7_BASE", "M7_OPT"):
    con.close(); con = None
    dbf = f"/var/lib/duckdb/{{spec.lower()}}_500k.duckdb"
    for ext in ("", ".wal"):
        if os.path.exists(dbf+ext): os.remove(dbf+ext)
    cm = duckdb.connect(dbf); cm.execute("SET memory_limit='16GiB';")
    cm.execute(f"PRAGMA force_compression={{'uncompressed' if spec=='M7_BASE' else 'zstd'}};")
    cm.execute("ATTACH '/var/lib/duckdb/finops_core500k.duckdb' AS src (READ_ONLY); CREATE TABLE m7_tbl AS SELECT * FROM src.fact_tx; CHECKPOINT;")
    c, s = cm.execute("SELECT COUNT(*), SUM(amount) FROM m7_tbl").fetchone()
    cm.close(); dsk = os.path.getsize(dbf)/1048576.0
if con is not None: con.close()
print(json.dumps({{"c": int(c), "s": str(s), "egr": egr, "dsk": dsk}}))
"""
        obj = json.loads(dexec("finops_duckdb", ["python3", "-"], stdin_txt=py_s).splitlines()[-1])
        return obj["c"], dec2(obj["s"]), float(obj["egr"]), float(obj["dsk"])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-rep", type=int, default=1)
    ap.add_argument("--end-rep", type=int, default=5)
    args = ap.parse_args()

    gt = ensure_500k_dataset_and_seed()

    ENGINES = [
        ("PG17",       "pg17",          "finops_pg17"),
        ("MYSQL84",    "mysql84",       "finops_mysql84"),
        ("MARIADB123", "mariadb_plsql", "finops_mariadb_plsql"),
        ("CLICKHOUSE", "clickhouse",    "finops_clickhouse"),
        ("DUCKDB",     "duckdb",        "finops_duckdb"),
    ]
    BASE_SPECS = [
        "M1_BASE", "M1_OPT", "M2_BASE", "M2_OPT", "M3_BASE", "M3_OPT",
        "M4_BASE", "M4_OPT", "M5_BASE", "M5_OPT", "M6_BASE", "M6_OPT", "M7_BASE", "M7_OPT"
    ]
    FIELDS = [
        "run_id", "env", "tier_rows", "block_rep", "rand_seq_in_eng", "engine", "spec",
        "rows_out", "checksum", "elapsed_s", "cgroup_cpu_s", "cgroup_mem_mb",
        "blk_read_mb", "blk_write_mb", "egress_mb", "disk_mb", "captured_utc"
    ]

    done_keys = set()
    next_id = 1
    if CSV_LOG.exists():
        with open(CSV_LOG, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done_keys.add((int(r["block_rep"]), r["engine"], r["spec"]))
                next_id = max(next_id, int(r["run_id"]) + 1)

    write_hdr = not CSV_LOG.exists()
    with open(CSV_LOG, "a", encoding="utf-8", newline="\n") as cf:
        wr = csv.DictWriter(cf, fieldnames=FIELDS)
        if write_hdr:
            wr.writeheader()

        for rep in range(args.start_rep, args.end_rep + 1):
            rng_blk = random.Random(20261200 + rep)
            eng_perm = list(ENGINES)
            rng_blk.shuffle(eng_perm)
            print(f"\n======================================================================", flush=True)
            print(f"=== [RANDOMIZED BLOCK REP {rep}/10] Shuffled Engine Order: {[e[0] for e in eng_perm]} ===", flush=True)
            print(f"======================================================================", flush=True)

            for eng_name, prof, cname in eng_perm:
                sp_list = list(BASE_SPECS) + (["M3_PARQUET"] if eng_name in ("CLICKHOUSE", "DUCKDB") else [])
                rng_blk.shuffle(sp_list)
                pending = [sp for sp in sp_list if (rep, eng_name, sp) not in done_keys]
                if not pending:
                    print(f"  [SKIP] Rep {rep} {eng_name} already completed.", flush=True)
                    continue

                stop_all()
                compose_cmd(["--profile", prof, "up", "-d"])
                wait_ready(prof, cname)

                for seq_idx, sp in enumerate(sp_list, 1):
                    if (rep, eng_name, sp) in done_keys:
                        continue
                    for attempt in range(1, 3):
                        try:
                            wait_ready(prof, cname)
                            flush_os_page_cache()
                            s0 = read_cgroup_snapshot(cname)
                            t0 = time.perf_counter()
                            rc, rs, egr, dsk = exec_500k_workload(eng_name, sp, gt)
                            elap = time.perf_counter() - t0
                            s1 = read_cgroup_snapshot(cname)
                            break
                        except Exception as ex_run:
                            if attempt == 2:
                                raise
                            print(f"    [WARN] Transient daemon reset on {eng_name} {sp} ({ex_run}); restarting container cleanly & retrying...", flush=True)
                            stop_all()
                            compose_cmd(["--profile", prof, "up", "-d"])
                            wait_ready(prof, cname)

                    mk = sp.split("_")[0]
                    assert rc == int(gt[mk]["rows_out"]) and rs == dec2(gt[mk]["checksum"]), f"Parity fail {rep} {eng_name} {sp}: {rc},{rs}"

                    cpu_s = max(0.0, (s1["cpu_usec"] - s0["cpu_usec"]) / 1e6)
                    row = {
                        "run_id": next_id, "env": os.environ.get("FINOPS_ENV_TAG", "GCE_CLOUD_PDSSD"), "tier_rows": 500000,
                        "block_rep": rep, "rand_seq_in_eng": seq_idx, "engine": eng_name, "spec": sp,
                        "rows_out": rc, "checksum": f"{rs:.2f}", "elapsed_s": f"{elap:.4f}",
                        "cgroup_cpu_s": f"{cpu_s:.4f}", "cgroup_mem_mb": f"{s1['mem_bytes']/1048576.0:.2f}",
                        "blk_read_mb": f"{max(0.0,(s1['rbytes']-s0['rbytes'])/1048576.0):.2f}",
                        "blk_write_mb": f"{max(0.0,(s1['wbytes']-s0['wbytes'])/1048576.0):.2f}",
                        "egress_mb": f"{egr:.3f}", "disk_mb": f"{dsk:.3f}",
                        "captured_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()
                    }
                    wr.writerow(row); cf.flush()
                    done_keys.add((rep, eng_name, sp))
                    print(f"  [Rep {rep:02d} | #{next_id:03d}] {eng_name:<10} {sp:<11} -> {elap:7.4f}s (cpu={cpu_s:6.3f}s)", flush=True)
                    next_id += 1
                stop_all()

    sha = hashlib.sha256(CSV_LOG.read_bytes()).hexdigest()
    (RAW_OUT / "core500k_sha256.txt").write_text(f"{sha}  {CSV_LOG.name}\n", encoding="utf-8", newline="\n")
    print(f"\n=== [COMPLETED REPS {args.start_rep}..{args.end_rep}] Total Saved Rows = {len(done_keys)}/720 | SHA-256 = {sha[:24]}... ===", flush=True)

if __name__ == "__main__":
    main()