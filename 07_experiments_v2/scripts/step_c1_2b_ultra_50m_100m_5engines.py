import argparse, concurrent.futures, csv, datetime, hashlib, json, random, shutil, subprocess, sys, time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
RAW_OUT   = V2 / "07_experiments_v2/raw_logs_5engines_oss"
RAW_OUT.mkdir(parents=True, exist_ok=True)

COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
LAKE_ROOT = Path(r"E:\DockerWSL\finops_data_lake")
SCRIPT_C1 = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"
PASS      = "FinOps2026_Bench"

MAN         = json.loads(MAN_PATH.read_text(encoding="utf-8"))
PY_BASE_IMG = MAN["locked_images"]["py_base"]["locked_digest_ref"]
CSV_OUT     = RAW_OUT / "telemetry_onprem_multiscale_5engines.csv"

def dec2(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def free_gib(drv: str = "E:\\") -> float:
    return shutil.disk_usage(drv).free / (1024 ** 3)

def compose_cmd(args: list, check: bool = True):
    r = subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "-f", str(STACK_DIR / "docker-compose.internal.override.yml")] + args, cwd=str(STACK_DIR), capture_output=True, text=True)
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
            lg = subprocess.run(["docker", "logs", "--tail", "30", cname], capture_output=True, text=True)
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
    cpu_usec, mem_bytes, rbytes, wbytes = 0, 0, 0, 0
    for ln in (parts[0] if len(parts) > 0 else "").splitlines():
        t = ln.split()
        if len(t) >= 2 and t[0] == "usage_usec":
            cpu_usec = int(t[1]); break
    for ln in (parts[1] if len(parts) > 1 else "").splitlines():
        if ln.strip().isdigit():
            mem_bytes = int(ln.strip()); break
    for ln in (parts[2] if len(parts) > 2 else "").splitlines():
        for tok in ln.split():
            if tok.startswith("rbytes="): rbytes += int(tok.split("=", 1)[1])
            elif tok.startswith("wbytes="): wbytes += int(tok.split("=", 1)[1])
    return {"cpu_usec": cpu_usec, "mem_bytes": mem_bytes, "rbytes": rbytes, "wbytes": wbytes}

def ensure_ultra_dataset(n_fact: int, need_phase_a: bool, need_phase_b: bool) -> tuple:
    tag  = f"scale_{n_fact}"
    sdir = LAKE_ROOT / tag
    sdir.mkdir(parents=True, exist_ok=True)
    gt_path = sdir / "ground_truth.json"

    req_a = ["master_accounts.csv", "fact_tx.csv", "events.jsonl", "events.parquet"]
    req_b = ["dirty_src.csv"]
    have_a = all((sdir / fn).exists() and (sdir / fn).stat().st_size > 0 for fn in req_a)
    have_b = all((sdir / fn).exists() and (sdir / fn).stat().st_size > 0 for fn in req_b)

    if gt_path.exists() and ((not need_phase_a) or have_a) and ((not need_phase_b) or have_b):
        print(f"=== [ULTRA DATASET READY] {tag} ({n_fact:,} rows) verified on E:\\! ===", flush=True)
        return tag, json.loads(gt_path.read_text(encoding="utf-8"))

    n_acct = n_fact // 20                  # 2,500,000 (50M) | 5,000,000 (100M)
    n_json = min(n_fact // 20, 5_000_000)  # 2,500,000 (50M) | 5,000,000 (100M)
    print(f"=== [STREAM-GENERATING ULTRA DATASET] {tag}: fact={n_fact:,} | accts={n_acct:,} | json={n_json:,} | E:\\ Free={free_gib():.2f} GiB ===", flush=True)

    gen_py = sdir / "_gen_ultra_stream.py"
    gen_py.write_text(f"""import duckdb, json, math, os, shutil
from decimal import Decimal, ROUND_HALF_UP

def d2(v):
    return str(Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

N_FACT = {n_fact}
N_ACCT = {n_acct}
N_JSON = {n_json}
GAMMA  = math.log(0.20) / math.log(0.80)

tmp_db    = "/mnt/scale_rw/_gen_tmp.duckdb"
spill_dir = "/mnt/scale_rw/_gen_spill"
for p in (tmp_db, tmp_db + ".wal"):
    if os.path.exists(p): os.remove(p)
shutil.rmtree(spill_dir, ignore_errors=True)
os.makedirs(spill_dir, exist_ok=True)

con = duckdb.connect(tmp_db)
con.execute(f"SET memory_limit='16GiB'; SET threads=8; SET temp_directory='{{spill_dir}}';")

print("  -> [1/4] Generating master_accounts.csv ...", flush=True)
con.execute(f'''
CREATE TABLE master_accounts AS
SELECT
    aid AS acct_id,
    (ARRAY['TH-BKK','TH-KKN','SG-SIN','US-CENTRAL1','ASIA-SE1'])[(aid % 5) + 1] AS region_code,
    (ARRAY['INSTITUTIONAL','PLATINUM','GOLD','STANDARD'])[(aid % 4) + 1] AS risk_tier,
    CAST(20000 + ((aid * 7919) % 980000) AS DECIMAL(18,2)) AS credit_limit
FROM range(1, {{N_ACCT}} + 1) t(aid);
''')
con.execute("COPY master_accounts TO '/mnt/scale_rw/master_accounts.csv' (FORMAT CSV, HEADER TRUE);")

print("  -> [2/4] Generating fact_tx & exporting fact_tx.csv ...", flush=True)
con.execute(f'''
CREATE TABLE fact_tx AS
SELECT
    tid AS tx_id,
    CAST(LEAST({{N_ACCT}}, GREATEST(1, FLOOR(POWER((((tid * 2654435761) % 1000003) / 1000003.0), {{GAMMA}}) * {{N_ACCT}}) + 1)) AS BIGINT) AS acct_id,
    (ARRAY['TRANSFER','PAYMENT','SETTLEMENT','FX_SWAP'])[(tid % 4) + 1] AS tx_type,
    CAST((2500 + ((tid * 48271) % 497501)) / 100.0 AS DECIMAL(18,2)) AS amount,
    CAST(0.0125 AS DECIMAL(18,4)) AS fee_rate,
    (ARRAY['MOBILE','API_GW','BRANCH','POS_QR'])[((tid // 2) % 4) + 1] AS channel,
    CASE WHEN tid % 20 = 0
         THEN CAST(0.9200 + ((tid % 70) / 1000.0) AS DECIMAL(18,4))
         ELSE CAST(0.0100 + ((tid % 800) / 1000.0) AS DECIMAL(18,4))
    END AS anomaly_score
FROM range(1, {{N_FACT}} + 1) t(tid);
''')
con.execute("COPY fact_tx TO '/mnt/scale_rw/fact_tx.csv' (FORMAT CSV, HEADER TRUE);")

print("  -> [3/4] Streaming dirty_src.csv directly to disk & computing exact Decimal ground-truth checksums ...", flush=True)
con.execute('''
COPY (
    SELECT
        tx_id AS rec_id,
        acct_id,
        CASE WHEN tx_id % 20 = 0 THEN -amount ELSE amount END AS dirty_amount,
        CONCAT('14401', LPAD(CAST(tx_id % 100000000 AS VARCHAR), 8, '0')) AS national_id,
        CONCAT('cust_', CAST(acct_id AS VARCHAR), '@enterprise.co.th') AS email,
        CONCAT('4532-7700-1234-', LPAD(CAST(acct_id % 10000 AS VARCHAR), 4, '0')) AS card_pan
    FROM fact_tx
) TO '/mnt/scale_rw/dirty_src.csv' (FORMAT CSV, HEADER TRUE);
''')

tot_c, tot_s = con.execute("SELECT COUNT(*), SUM(amount) FROM fact_tx").fetchone()
m1_c, m1_s   = con.execute("SELECT COUNT(*), SUM(ROUND(amount::DECIMAL(18,4) * (1.0000 + fee_rate), 2)) FROM fact_tx").fetchone()
m2_c, m2_s   = con.execute("SELECT COUNT(*), SUM(s) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9000 GROUP BY 1,2)").fetchone()
m4_c, m4_s   = con.execute("SELECT COUNT(*), SUM(amount) FROM fact_tx WHERE tx_id % 20 != 0").fetchone()
m5_c, m5_s   = con.execute("SELECT COUNT(DISTINCT acct_id), SUM(amount) FROM fact_tx").fetchone()
m6_c, m6_s   = con.execute('''
    SELECT COUNT(*), SUM(ROUND(f.amount::DECIMAL(18,4) * (
      CASE m.risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END
    )::DECIMAL(18,4), 2))
    FROM fact_tx f JOIN master_accounts m ON f.acct_id = m.acct_id
''').fetchone()

con.close()
for p in (tmp_db, tmp_db + ".wal"):
    if os.path.exists(p): os.remove(p)
shutil.rmtree(spill_dir, ignore_errors=True)

print("  -> [4/4] Streaming events.jsonl & events.parquet ...", flush=True)
con2 = duckdb.connect(":memory:")
con2.execute("SET memory_limit='16GiB'; SET threads=8;")
con2.execute(f'''
CREATE TABLE ev_tbl AS
SELECT
    eid AS event_id,
    CASE WHEN eid % 2 = 0 THEN 'Android' ELSE 'iOS' END AS device_os,
    CAST((eid % 4) + 1 AS BIGINT) AS qty,
    125.50::DOUBLE AS unit_price
FROM range(1, {{N_JSON}} + 1) t(eid);
''')
con2.execute("COPY ev_tbl TO '/mnt/scale_rw/events.jsonl' (FORMAT JSON);")
con2.execute("COPY ev_tbl TO '/mnt/scale_rw/events.parquet' (FORMAT PARQUET, CODEC 'SNAPPY');")
m3_c, m3_s = con2.execute("SELECT COUNT(*), SUM(s) FROM (SELECT device_os, SUM(CAST(qty AS DECIMAL(18,2)) * 125.50::DECIMAL(18,2)) AS s FROM ev_tbl GROUP BY 1)").fetchone()
con2.close()

gt = {{
    "n_fact": int(tot_c), "n_acct": N_ACCT, "n_json": N_JSON,
    "fact_total_sum": d2(tot_s),
    "M1": {{"rows_out": int(m1_c), "checksum": d2(m1_s)}},
    "M2": {{"rows_out": int(m2_c), "checksum": d2(m2_s)}},
    "M3": {{"rows_out": int(m3_c), "checksum": d2(m3_s)}},
    "M4": {{"rows_out": int(m4_c), "checksum": d2(m4_s)}},
    "M5": {{"rows_out": int(m5_c), "checksum": d2(m5_s)}},
    "M6": {{"rows_out": int(m6_c), "checksum": d2(m6_s)}},
    "M7": {{"rows_out": int(tot_c), "checksum": d2(tot_s)}},
}}
with open("/mnt/scale_rw/ground_truth.json", "w", encoding="utf-8") as f:
    json.dump(gt, f, indent=2)
""", encoding="utf-8", newline="\n")

    t0 = time.perf_counter()
    r = subprocess.run(
        ["docker", "run", "--rm", "-v", f"E:/DockerWSL/finops_data_lake/{tag}:/mnt/scale_rw:rw", "finops/duckdb-locked:v2", "python3", "/mnt/scale_rw/_gen_ultra_stream.py"],
        text=True
    )
    if r.returncode != 0:
        raise RuntimeError(f"Ultra dataset generation failed for {tag} (rc={r.returncode})")
    gt = json.loads(gt_path.read_text(encoding="utf-8"))
    print(f"  [GENERATED {tag} in {time.perf_counter()-t0:.1f}s] fact_sum={gt['fact_total_sum']} | active_accts={gt['M5']['rows_out']:,} | E:\\ Free={free_gib():.2f} GiB", flush=True)
    return tag, gt

def seed_phase_a_fact(eng: str, tag: str, gt: dict):
    exp_r = gt["n_fact"]
    exp_s = dec2(gt["fact_total_sum"])
    if eng == "PG17":
        dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atq"],
              stdin_txt="DROP DATABASE IF EXISTS finops_scale WITH (FORCE);\nCREATE DATABASE finops_scale;\n")
        out = dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_scale", "-Atq", "-F", "|"], stdin_txt=f"""
        CREATE EXTENSION IF NOT EXISTS file_fdw;
        CREATE SERVER lake_srv FOREIGN DATA WRAPPER file_fdw;
        CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit NUMERIC(18,2));
        COPY master_accounts FROM '/mnt/lake/{tag}/master_accounts.csv' WITH (FORMAT CSV, HEADER TRUE);
        CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount NUMERIC(18,2), fee_rate NUMERIC(18,4), channel VARCHAR(16), anomaly_score NUMERIC(18,4));
        COPY fact_tx FROM '/mnt/lake/{tag}/fact_tx.csv' WITH (FORMAT CSV, HEADER TRUE);
        CREATE INDEX idx_pg_fact_acct ON fact_tx(acct_id);
        ANALYZE master_accounts; ANALYZE fact_tx; CHECKPOINT;
        SELECT COUNT(*), SUM(amount) FROM fact_tx;
        """).splitlines()[-1]
        c, s = out.split("|")

    elif eng in ("MYSQL84", "MARIADB123"):
        cname = "finops_mariadb_plsql" if eng == "MARIADB123" else "finops_mysql84"
        cli   = "mariadb" if eng == "MARIADB123" else "mysql"
        out = dexec(cname, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Ns"], stdin_txt=f"""
        SET SESSION wait_timeout=28800; SET SESSION net_read_timeout=14400; SET SESSION net_write_timeout=14400;
        DROP DATABASE IF EXISTS finops_scale;
        CREATE DATABASE finops_scale;
        USE finops_scale;
        CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit DECIMAL(18,2)) ENGINE=InnoDB;
        LOAD DATA INFILE '/mnt/lake/{tag}/master_accounts.csv' INTO TABLE master_accounts FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES;
        CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR(16), anomaly_score DECIMAL(18,4), INDEX idx_fact_acct(acct_id)) ENGINE=InnoDB;
        LOAD DATA INFILE '/mnt/lake/{tag}/fact_tx.csv' INTO TABLE fact_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES;
        ANALYZE TABLE master_accounts, fact_tx;
        SELECT COUNT(*), SUM(amount) FROM fact_tx;
        """).splitlines()[-1]
        c, s = out.split("\t")

    elif eng == "CLICKHOUSE":
        out = dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "--multiquery"], stdin_txt=f"""
        DROP DATABASE IF EXISTS finops_scale;
        CREATE DATABASE finops_scale;
        CREATE TABLE finops_scale.master_accounts (acct_id Int64, region_code LowCardinality(String), risk_tier LowCardinality(String), credit_limit Decimal(18,2)) ENGINE=MergeTree ORDER BY acct_id;
        INSERT INTO finops_scale.master_accounts SELECT * FROM file('lake/{tag}/master_accounts.csv', 'CSVWithNames', 'acct_id Int64, region_code String, risk_tier String, credit_limit Decimal(18,2)');
        CREATE TABLE finops_scale.fact_tx (tx_id Int64, acct_id Int64, tx_type LowCardinality(String), amount Decimal(18,2), fee_rate Decimal(18,4), channel LowCardinality(String), anomaly_score Decimal(18,4)) ENGINE=MergeTree ORDER BY (acct_id, tx_id);
        INSERT INTO finops_scale.fact_tx SELECT * FROM file('lake/{tag}/fact_tx.csv', 'CSVWithNames', 'tx_id Int64, acct_id Int64, tx_type String, amount Decimal(18,2), fee_rate Decimal(18,4), channel String, anomaly_score Decimal(18,4)');
        SELECT toString(count()), toString(sum(amount)) FROM finops_scale.fact_tx FORMAT TabSeparated;
        """).splitlines()[-1]
        c, s = out.split("\t")

    elif eng == "DUCKDB":
        out = dexec("finops_duckdb", ["python3", "-"], stdin_txt=f"""
import duckdb, os, shutil
dbf = '/var/lib/duckdb/finops_scale.duckdb'
spill = '/var/lib/duckdb/tmp_spill'
for ext in ('', '.wal'):
    if os.path.exists(dbf + ext): os.remove(dbf + ext)
shutil.rmtree(spill, ignore_errors=True); os.makedirs(spill, exist_ok=True)
con = duckdb.connect(dbf)
con.execute("SET memory_limit='16GiB'; SET threads=8; SET temp_directory='/var/lib/duckdb/tmp_spill';")
con.execute("CREATE TABLE master_accounts (acct_id BIGINT, region_code VARCHAR, risk_tier VARCHAR, credit_limit DECIMAL(18,2)); COPY master_accounts FROM '/mnt/lake/{tag}/master_accounts.csv' (HEADER TRUE);")
con.execute("CREATE TABLE fact_tx (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR, anomaly_score DECIMAL(18,4)); COPY fact_tx FROM '/mnt/lake/{tag}/fact_tx.csv' (HEADER TRUE);")
con.execute("CHECKPOINT;")
c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM fact_tx").fetchone()
print(f"{{c}}|{{s}}")
con.close()
""").splitlines()[-1]
        c, s = out.split("|")

    assert int(c) == exp_r and dec2(s) == exp_s, f"Phase-A seed parity fail {eng} {tag}: got ({c}, {s}) vs ({exp_r}, {exp_s})"

def seed_phase_b_dirty(eng: str, tag: str, gt: dict):
    exp_r    = gt["n_fact"]
    exp_m4_r = gt["M4"]["rows_out"]
    exp_m4_s = dec2(gt["M4"]["checksum"])
    if eng == "PG17":
        dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atq"],
              stdin_txt="DROP DATABASE IF EXISTS finops_scale WITH (FORCE);\nCREATE DATABASE finops_scale;\n")
        out = dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_scale", "-Atq", "-F", "|"], stdin_txt=f"""
        CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount NUMERIC(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24));
        COPY dirty_src FROM '/mnt/lake/{tag}/dirty_src.csv' WITH (FORMAT CSV, HEADER TRUE);
        ANALYZE dirty_src; CHECKPOINT;
        SELECT COUNT(*), COUNT(*) FILTER (WHERE dirty_amount >= 0), SUM(dirty_amount) FILTER (WHERE dirty_amount >= 0) FROM dirty_src;
        """).splitlines()[-1]
        tot_c, c_clean, s_clean = out.split("|")

    elif eng in ("MYSQL84", "MARIADB123"):
        cname = "finops_mariadb_plsql" if eng == "MARIADB123" else "finops_mysql84"
        cli   = "mariadb" if eng == "MARIADB123" else "mysql"
        out = dexec(cname, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Ns"], stdin_txt=f"""
        SET SESSION wait_timeout=28800; SET SESSION net_read_timeout=14400; SET SESSION net_write_timeout=14400;
        DROP DATABASE IF EXISTS finops_scale;
        CREATE DATABASE finops_scale;
        USE finops_scale;
        CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB;
        LOAD DATA INFILE '/mnt/lake/{tag}/dirty_src.csv' INTO TABLE dirty_src FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES;
        ANALYZE TABLE dirty_src;
        SELECT COUNT(*), SUM(CASE WHEN dirty_amount >= 0 THEN 1 ELSE 0 END), SUM(CASE WHEN dirty_amount >= 0 THEN dirty_amount ELSE 0 END) FROM dirty_src;
        """).splitlines()[-1]
        tot_c, c_clean, s_clean = out.split("\t")

    elif eng == "CLICKHOUSE":
        out = dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "--multiquery"], stdin_txt=f"""
        DROP DATABASE IF EXISTS finops_scale;
        CREATE DATABASE finops_scale;
        CREATE TABLE finops_scale.dirty_src (rec_id Int64, acct_id Int64, dirty_amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id;
        INSERT INTO finops_scale.dirty_src SELECT * FROM file('lake/{tag}/dirty_src.csv', 'CSVWithNames', 'rec_id Int64, acct_id Int64, dirty_amount Decimal(18,2), national_id String, email String, card_pan String');
        SELECT toString(count()), toString(countIf(dirty_amount >= 0)), toString(sumIf(dirty_amount, dirty_amount >= 0)) FROM finops_scale.dirty_src FORMAT TabSeparated;
        """).splitlines()[-1]
        tot_c, c_clean, s_clean = out.split("\t")

    elif eng == "DUCKDB":
        out = dexec("finops_duckdb", ["python3", "-"], stdin_txt=f"""
import duckdb, os, shutil
dbf = '/var/lib/duckdb/finops_scale.duckdb'
spill = '/var/lib/duckdb/tmp_spill'
for ext in ('', '.wal'):
    if os.path.exists(dbf + ext): os.remove(dbf + ext)
shutil.rmtree(spill, ignore_errors=True); os.makedirs(spill, exist_ok=True)
con = duckdb.connect(dbf)
con.execute("SET memory_limit='16GiB'; SET threads=8; SET temp_directory='/var/lib/duckdb/tmp_spill';")
con.execute("CREATE TABLE dirty_src (rec_id BIGINT, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR, email VARCHAR, card_pan VARCHAR); COPY dirty_src FROM '/mnt/lake/{tag}/dirty_src.csv' (HEADER TRUE);")
con.execute("CHECKPOINT;")
t_c, c_c, s_c = con.execute("SELECT COUNT(*), COUNT(*) FILTER (WHERE dirty_amount >= 0), SUM(dirty_amount) FILTER (WHERE dirty_amount >= 0) FROM dirty_src").fetchone()
print(f"{{t_c}}|{{c_c}}|{{s_c}}")
con.close()
""").splitlines()[-1]
        tot_c, c_clean, s_clean = out.split("|")

    assert int(tot_c) == exp_r and int(c_clean) == exp_m4_r and dec2(s_clean) == exp_m4_s, (
        f"Phase-B dirty_src parity fail {eng} {tag}: got ({tot_c}, {c_clean}, {s_clean})"
    )

def purge_scale_engine(eng: str):
    if eng == "PG17":
        dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atqc", "DROP DATABASE IF EXISTS finops_scale WITH (FORCE);"], check=False)
    elif eng == "MYSQL84":
        dexec("finops_mysql84", ["mysql", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "DROP DATABASE IF EXISTS finops_scale;"], check=False)
    elif eng == "MARIADB123":
        dexec("finops_mariadb_plsql", ["mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "DROP DATABASE IF EXISTS finops_scale;"], check=False)
    elif eng == "CLICKHOUSE":
        dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "-q", "DROP DATABASE IF EXISTS finops_scale;"], check=False)
    elif eng == "DUCKDB":
        dexec("finops_duckdb", ["sh", "-c", "rm -rf /var/lib/duckdb/finops_scale*.duckdb* /var/lib/duckdb/tmp_spill"], check=False)

def exec_ultra_spec(eng: str, spec: str, tag: str, gt: dict):
    N_ACCT = gt["n_acct"]
    if eng == "PG17":
        pq = lambda s: dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_scale", "-Atq", "-F", "|"], stdin_txt=s)
        if spec == "M1_OPT":
            c, s = pq("SET max_parallel_workers_per_gather=4; DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out AS SELECT tx_id, acct_id, ROUND(amount::numeric(18,4)*(1.0000+fee_rate),2)::numeric(18,2) AS net_amt FROM fact_tx; SELECT COUNT(*), SUM(net_amt) FROM m1_out; DROP TABLE m1_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0
        if spec == "M2_OPT":
            c, s = pq("SET max_parallel_workers_per_gather=4; SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount)::numeric(18,2) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2) t;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0
        if spec == "M3_OPT":
            c, s = pq(f"DROP FOREIGN TABLE IF EXISTS ext_ev; DROP TABLE IF EXISTS m3_out; CREATE FOREIGN TABLE ext_ev (raw_doc TEXT) SERVER lake_srv OPTIONS (filename '/mnt/lake/{tag}/events.jsonl', format 'csv', quote E'\\x01', delimiter E'\\x02'); CREATE TABLE m3_out AS SELECT jt.device_os, COUNT(*), SUM(jt.qty*jt.unit_price)::numeric(18,2) AS s_amt FROM ext_ev, JSON_TABLE(ext_ev.raw_doc::jsonb, '$' COLUMNS (device_os TEXT PATH '$.device_os', qty NUMERIC(18,2) PATH '$.qty', unit_price NUMERIC(18,2) PATH '$.unit_price')) jt GROUP BY 1; SELECT COUNT(*), SUM(s_amt) FROM m3_out; DROP TABLE m3_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0
        if spec == "M4_BASE":
            c, s = pq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, national_id, email, card_pan FROM dirty_src; CREATE TABLE m4_quar AS SELECT * FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',RIGHT(national_id,4)), email=encode(sha256(convert_to(email,'UTF8')),'hex'), card_pan=CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)); SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar; CHECKPOINT;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0
        if spec == "M4_OPT":
            c, s = pq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_quar (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2)); CREATE TABLE m4_clean (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)); WITH r AS (INSERT INTO m4_quar SELECT rec_id, acct_id, dirty_amount FROM dirty_src WHERE dirty_amount<0 RETURNING rec_id) INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, CONCAT('XXX-XX-',RIGHT(national_id,4)), encode(sha256(convert_to(email,'UTF8')),'hex'), CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)) FROM dirty_src WHERE dirty_amount>=0; SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar; CHECKPOINT;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0
        if spec in ("M5_BASE", "M5_OPT"):
            w = 0 if spec == "M5_BASE" else 4
            opt_t = "ALTER TABLE fact_tx RESET (parallel_workers);" if w == 0 else "ALTER TABLE fact_tx SET (parallel_workers = 4);"
            idx_off = "" if w == 0 else "SET LOCAL enable_indexscan=off; SET LOCAL enable_indexonlyscan=off;"
            c, s = pq(f"DROP TABLE IF EXISTS m5_out; {opt_t} BEGIN; SET LOCAL max_parallel_workers_per_gather={w}; SET LOCAL parallel_setup_cost=0; SET LOCAL parallel_tuple_cost=0; {idx_off} CREATE TABLE m5_out AS SELECT acct_id, COUNT(*) AS tx_cnt, SUM(amount)::numeric(18,2) AS total_exp FROM fact_tx GROUP BY acct_id; COMMIT; ALTER TABLE fact_tx RESET (parallel_workers); SELECT COUNT(*), SUM(total_exp) FROM m5_out; DROP TABLE m5_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0
        if spec == "M6_OPT":
            c, s = pq("SET max_parallel_workers_per_gather=4; DROP TABLE IF EXISTS m6_out; CREATE TABLE m6_out AS WITH lkp AS (SELECT acct_id, (CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END)::numeric(18,4) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(f.amount::numeric(18,4)*l.rfee,2)::numeric(18,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id; SELECT COUNT(*), SUM(risk_fee) FROM m6_out; DROP TABLE m6_out;").splitlines()[-1].split("|")
            return int(c), dec2(s), 0.0
        if spec in ("M7_BASE", "M7_OPT"):
            cm = "pglz" if spec == "M7_BASE" else "lz4"
            c, s, b = pq(f"DROP TABLE IF EXISTS m7_tbl; SET default_toast_compression='{cm}'; CREATE TABLE m7_tbl AS SELECT * FROM fact_tx; CHECKPOINT; SELECT COUNT(*), SUM(amount), pg_total_relation_size('m7_tbl') FROM m7_tbl; DROP TABLE m7_tbl;").splitlines()[-1].split("|")
            return int(c), dec2(s), int(b) / 1048576.0

    if eng in ("MYSQL84", "MARIADB123"):
        is_m  = (eng == "MARIADB123")
        cname = "finops_mariadb_plsql" if is_m else "finops_mysql84"
        cli   = "mariadb" if is_m else "mysql"
        t_pre = "SET SESSION wait_timeout=28800; SET SESSION interactive_timeout=28800; SET SESSION net_read_timeout=14400; SET SESSION net_write_timeout=14400;\n"
        mq = lambda s: dexec(cname, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Ns", "finops_scale"], stdin_txt=t_pre + s)
        if spec == "M1_OPT":
            c, s = mq("DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out(tx_id BIGINT PRIMARY KEY, acct_id BIGINT, net_amt DECIMAL(18,2)) ENGINE=InnoDB; INSERT INTO m1_out SELECT tx_id, acct_id, ROUND(CAST(amount AS DECIMAL(18,4))*(1.0000+fee_rate),2) FROM fact_tx; SELECT COUNT(*), SUM(net_amt) FROM m1_out; DROP TABLE m1_out;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M2_OPT":
            c, s = mq("SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2) t;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M3_OPT":
            c, s = mq(f"DROP TABLE IF EXISTS m3_out; CREATE TEMPORARY TABLE tmp_m3(device_os VARCHAR(16), line_amt DECIMAL(18,2)) ENGINE=InnoDB; LOAD DATA INFILE '/mnt/lake/{tag}/events.jsonl' INTO TABLE tmp_m3 FIELDS TERMINATED BY '\\t' LINES TERMINATED BY '\\n' (@raw) SET device_os=JSON_UNQUOTE(JSON_EXTRACT(@raw,'$.device_os')), line_amt=CAST(JSON_EXTRACT(@raw,'$.qty') AS DECIMAL(18,2))*CAST(JSON_EXTRACT(@raw,'$.unit_price') AS DECIMAL(18,2)); CREATE TABLE m3_out AS SELECT device_os, COUNT(*) AS cnt, SUM(line_amt) AS s_amt FROM tmp_m3 GROUP BY 1; DROP TEMPORARY TABLE tmp_m3; SELECT COUNT(*), SUM(s_amt) FROM m3_out; DROP TABLE m3_out;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M4_BASE":
            c, s = mq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_clean(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB; INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, national_id, email, card_pan FROM dirty_src; CREATE TABLE m4_quar AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',SUBSTR(national_id,-4)), email=LOWER(SHA2(email,256)), card_pan=CONCAT('XXXX-XXXX-XXXX-',SUBSTR(card_pan,-4)); SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar; FLUSH LOGS;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M4_OPT":
            c, s = mq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_quar(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2)) ENGINE=InnoDB; CREATE TABLE m4_clean(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB; START TRANSACTION; INSERT INTO m4_quar SELECT rec_id, acct_id, dirty_amount FROM dirty_src WHERE dirty_amount<0; INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, CONCAT('XXX-XX-',SUBSTR(national_id,-4)), LOWER(SHA2(email,256)), CONCAT('XXXX-XXXX-XXXX-',SUBSTR(card_pan,-4)) FROM dirty_src WHERE dirty_amount>=0; COMMIT; SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar; FLUSH LOGS;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M5_BASE":
            ex_s = "SET SESSION innodb_parallel_read_threads=1;" if not is_m else ""
            c, s = mq(f"{ex_s} DROP TABLE IF EXISTS m5_out; CREATE TABLE m5_out(acct_id BIGINT PRIMARY KEY, tx_cnt BIGINT, total_exp DECIMAL(18,2)) ENGINE=InnoDB; INSERT INTO m5_out SELECT acct_id, COUNT(*), SUM(amount) FROM fact_tx GROUP BY acct_id; SELECT COUNT(*), SUM(total_exp) FROM m5_out; DROP TABLE m5_out;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M5_OPT":
            mq("DROP TABLE IF EXISTS m5_out; CREATE TABLE m5_out(acct_id BIGINT PRIMARY KEY, tx_cnt BIGINT, total_exp DECIMAL(18,2)) ENGINE=InnoDB;")
            step = N_ACCT // 4
            ranges = [(1, step), (step+1, 2*step), (2*step+1, 3*step), (3*step+1, N_ACCT)]
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                futs = [ex.submit(lambda lh: mq(f"SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED; INSERT INTO m5_out SELECT acct_id, COUNT(*), SUM(amount) FROM fact_tx WHERE acct_id BETWEEN {lh[0]} AND {lh[1]} GROUP BY acct_id;"), r) for r in ranges]
                for f in futs: f.result()
            c, s = mq("SELECT COUNT(*), SUM(total_exp) FROM m5_out; DROP TABLE m5_out;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M6_OPT":
            c, s = mq("DROP TABLE IF EXISTS m6_out; CREATE TABLE m6_out AS WITH lkp AS (SELECT acct_id, CAST(CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END AS DECIMAL(18,4)) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(CAST(f.amount AS DECIMAL(18,4))*l.rfee,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id; SELECT COUNT(*), SUM(risk_fee) FROM m6_out; DROP TABLE m6_out;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec in ("M7_BASE", "M7_OPT"):
            rf = "ROW_FORMAT=DYNAMIC" if spec == "M7_BASE" else "ROW_FORMAT=COMPRESSED KEY_BLOCK_SIZE=4"
            c, s = mq(f"DROP TABLE IF EXISTS m7_tbl; CREATE TABLE m7_tbl(tx_id BIGINT PRIMARY KEY, acct_id BIGINT NOT NULL, tx_type VARCHAR(16) NOT NULL, amount DECIMAL(18,2) NOT NULL, fee_rate DECIMAL(18,4) NOT NULL, channel VARCHAR(16) NOT NULL, anomaly_score DECIMAL(18,4) NOT NULL) ENGINE=InnoDB {rf}; INSERT INTO m7_tbl SELECT * FROM fact_tx; FLUSH TABLES m7_tbl; SELECT COUNT(*), SUM(amount) FROM m7_tbl;").splitlines()[-1].split("\t")
            ibd_b = int(dexec(cname, ["sh", "-c", "stat -c '%b %B' /var/lib/mysql/finops_scale/m7_tbl.ibd | awk '{print $1*$2}'"]))
            mq("DROP TABLE IF EXISTS m7_tbl;")
            return int(c), dec2(s), ibd_b / 1048576.0

    if eng == "CLICKHOUSE":
        SPILL = "max_bytes_before_external_group_by=6442450944, max_bytes_before_external_sort=6442450944"
        cq = lambda s: dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "-d", "finops_scale", "--multiquery"], stdin_txt=s)
        if spec == "M1_OPT":
            c, s = cq("DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out (tx_id Int64, acct_id Int64, net_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id; INSERT INTO m1_out SELECT tx_id, acct_id, toDecimal64(round(toDecimal128(amount,4)*(toDecimal128('1.0000',4)+toDecimal128(fee_rate,4)),2),2) FROM fact_tx; SELECT toString(count()), toString(sum(net_amt)) FROM m1_out FORMAT TabSeparated; DROP TABLE m1_out;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M2_OPT":
            c, s = cq(f"SELECT toString(count()), toString(sum(s_amt)) FROM (SELECT m.region_code, m.risk_tier, sum(f.amount) AS s_amt FROM fact_tx f INNER JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=toDecimal64('0.9000',4) GROUP BY 1,2 SETTINGS {SPILL}) FORMAT TabSeparated;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec in ("M3_OPT", "M3_PARQUET"):
            fn_s = f"file('lake/{tag}/events.jsonl','JSONEachRow','event_id Int64, device_os String, qty Decimal(18,2), unit_price Decimal(18,2)')" if spec == "M3_OPT" else f"file('lake/{tag}/events.parquet','Parquet')"
            c, s = cq(f"DROP TABLE IF EXISTS m3_out; CREATE TABLE m3_out (device_os String, cnt UInt64, s_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY device_os; INSERT INTO m3_out SELECT device_os, count(), toDecimal64(round(sum(toDecimal128(qty,2)*toDecimal128(unit_price,2)),2),2) FROM {fn_s} GROUP BY 1; SELECT toString(count()), toString(sum(s_amt)) FROM m3_out FORMAT TabSeparated; DROP TABLE m3_out;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M4_BASE":
            c, s = cq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_clean (rec_id Int64, acct_id Int64, amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id; INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, national_id, email, card_pan FROM dirty_src; CREATE TABLE m4_quar ENGINE=MergeTree ORDER BY rec_id AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0; ALTER TABLE m4_clean DELETE WHERE amount<0 SETTINGS mutations_sync=2; ALTER TABLE m4_clean UPDATE national_id=concat('XXX-XX-',substring(national_id,-4)), email=lower(hex(SHA256(email))), card_pan=concat('XXXX-XXXX-XXXX-',substring(card_pan,-4)) WHERE 1=1 SETTINGS mutations_sync=2; SELECT toString(count()), toString(sum(amount)) FROM m4_clean FORMAT TabSeparated; DROP TABLE m4_clean, m4_quar;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M4_OPT":
            c, s = cq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_quar (rec_id Int64, acct_id Int64, amount Decimal(18,2)) ENGINE=MergeTree ORDER BY rec_id; CREATE TABLE m4_clean (rec_id Int64, acct_id Int64, amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id; INSERT INTO m4_quar SELECT rec_id, acct_id, dirty_amount FROM dirty_src WHERE dirty_amount<0; INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, concat('XXX-XX-',substring(national_id,-4)), lower(hex(SHA256(email))), concat('XXXX-XXXX-XXXX-',substring(card_pan,-4)) FROM dirty_src WHERE dirty_amount>=0; SELECT toString(count()), toString(sum(amount)) FROM m4_clean FORMAT TabSeparated; DROP TABLE m4_clean, m4_quar;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec in ("M5_BASE", "M5_OPT"):
            nt = 1 if spec == "M5_BASE" else 4
            c, s = cq(f"DROP TABLE IF EXISTS m5_out; CREATE TABLE m5_out (acct_id Int64, tx_cnt UInt64, total_exp Decimal(18,2)) ENGINE=MergeTree ORDER BY acct_id; INSERT INTO m5_out SETTINGS max_threads={nt}, {SPILL} SELECT acct_id, count(), sum(amount) FROM fact_tx GROUP BY acct_id SETTINGS max_threads={nt}, {SPILL}; SELECT toString(count()), toString(sum(total_exp)) FROM m5_out FORMAT TabSeparated; DROP TABLE m5_out;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec == "M6_OPT":
            c, s = cq(f"DROP TABLE IF EXISTS m6_out; CREATE TABLE m6_out (tx_id Int64, acct_id Int64, risk_fee Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id; INSERT INTO m6_out SETTINGS join_algorithm='hash', {SPILL} SELECT f.tx_id, f.acct_id, toDecimal64(round(toDecimal128(f.amount,4)*multiIf(m.risk_tier='INSTITUTIONAL',toDecimal128('0.0050',4),m.risk_tier='PLATINUM',toDecimal128('0.0075',4),m.risk_tier='GOLD',toDecimal128('0.0100',4),toDecimal128('0.0150',4)),2),2) FROM fact_tx f INNER JOIN master_accounts m ON f.acct_id=m.acct_id; SELECT toString(count()), toString(sum(risk_fee)) FROM m6_out FORMAT TabSeparated; DROP TABLE m6_out;").splitlines()[-1].split("\t")
            return int(c), dec2(s), 0.0
        if spec in ("M7_BASE", "M7_OPT"):
            cd  = "CODEC(NONE)" if spec == "M7_BASE" else "CODEC(ZSTD(3))"
            icd = "CODEC(NONE)" if spec == "M7_BASE" else "CODEC(Delta, ZSTD(3))"
            c, s, bd = cq(f"DROP TABLE IF EXISTS m7_tbl; CREATE TABLE m7_tbl (tx_id Int64 {icd}, acct_id Int64 {icd}, tx_type String {cd}, amount Decimal(18,2) {cd}, fee_rate Decimal(18,4) {cd}, channel String {cd}, anomaly_score Decimal(18,4) {cd}) ENGINE=MergeTree ORDER BY (acct_id,tx_id) SETTINGS min_bytes_for_wide_part=0; INSERT INTO m7_tbl SELECT * FROM fact_tx; OPTIMIZE TABLE m7_tbl FINAL; SELECT toString(count()), toString(sum(amount)), toString((SELECT sum(bytes_on_disk) FROM system.parts WHERE database='finops_scale' AND table='m7_tbl' AND active=1)) FROM m7_tbl FORMAT TabSeparated; DROP TABLE m7_tbl;").splitlines()[-1].split("\t")
            return int(c), dec2(s), int(bd) / 1048576.0

    if eng == "DUCKDB":
        py_s = f"""
import duckdb, json, os
spec = "{spec}"
tag  = "{tag}"
dsk  = 0.0
os.makedirs("/var/lib/duckdb/tmp_spill", exist_ok=True)
if spec in ("M7_BASE", "M7_OPT"):
    dbf = f"/var/lib/duckdb/finops_scale_{{spec.lower()}}.duckdb"
    for ext in ("", ".wal"):
        if os.path.exists(dbf+ext): os.remove(dbf+ext)
    cm = duckdb.connect(dbf)
    cm.execute("SET memory_limit='16GiB'; SET threads=4; SET preserve_insertion_order=false; SET temp_directory='/var/lib/duckdb/tmp_spill';")
    cm.execute(f"PRAGMA force_compression={{'uncompressed' if spec=='M7_BASE' else 'zstd'}};")
    cm.execute("ATTACH '/var/lib/duckdb/finops_scale.duckdb' AS src (READ_ONLY); CREATE TABLE m7_tbl AS SELECT * FROM src.fact_tx; CHECKPOINT;")
    c, s = cm.execute("SELECT COUNT(*), SUM(amount) FROM m7_tbl").fetchone()
    cm.close()
    dsk = os.path.getsize(dbf)/1048576.0
    for ext in ("", ".wal"):
        if os.path.exists(dbf+ext): os.remove(dbf+ext)
else:
    con = duckdb.connect('/var/lib/duckdb/finops_scale.duckdb')
    con.execute("SET memory_limit='16GiB'; SET threads=4; SET preserve_insertion_order=false; SET temp_directory='/var/lib/duckdb/tmp_spill';")
    if spec == "M1_OPT":
        con.execute("CREATE OR REPLACE TABLE m1_out AS SELECT tx_id, acct_id, ROUND(amount::DECIMAL(18,4)*(1.0000+fee_rate),2)::DECIMAL(18,2) AS net_amt FROM fact_tx;")
        c, s = con.execute("SELECT COUNT(*), SUM(net_amt) FROM m1_out").fetchone()
        con.execute("DROP TABLE m1_out; CHECKPOINT;")
    elif spec == "M2_OPT":
        c, s = con.execute("SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2)").fetchone()
    elif spec in ("M3_OPT", "M3_PARQUET"):
        sf = f"read_json_auto('/mnt/lake/{{tag}}/events.jsonl')" if spec=="M3_OPT" else f"read_parquet('/mnt/lake/{{tag}}/events.parquet')"
        con.execute(f"CREATE OR REPLACE TABLE m3_out AS SELECT device_os, COUNT(*), SUM(CAST(qty AS DECIMAL(18,2))*CAST(unit_price AS DECIMAL(18,2))) AS s_amt FROM {{sf}} GROUP BY 1;")
        c, s = con.execute("SELECT COUNT(*), SUM(s_amt) FROM m3_out").fetchone()
        con.execute("DROP TABLE m3_out; CHECKPOINT;")
    elif spec == "M4_BASE":
        con.execute("CREATE OR REPLACE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, national_id, email, card_pan FROM dirty_src; CHECKPOINT;")
        con.execute("CREATE OR REPLACE TABLE m4_quar AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; CHECKPOINT;")
        max_id = con.execute("SELECT COALESCE(MAX(rec_id), 0) FROM m4_clean").fetchone()[0]
        step_id = 20_000_000
        for lo_id in range(1, int(max_id) + 1, step_id):
            hi_id = lo_id + step_id - 1
            con.execute("UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',RIGHT(national_id,4)), email=sha256(email), card_pan=CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)) WHERE rec_id BETWEEN ? AND ?", [lo_id, hi_id])
            con.execute("CHECKPOINT;")
        c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean").fetchone()
        con.execute("DROP TABLE m4_clean; DROP TABLE m4_quar; CHECKPOINT;")
    elif spec == "M4_OPT":
        con.execute("CREATE OR REPLACE TABLE m4_quar AS SELECT rec_id, acct_id, dirty_amount AS amount FROM dirty_src WHERE dirty_amount<0; CREATE OR REPLACE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, CONCAT('XXX-XX-',RIGHT(national_id,4)), sha256(email), CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)) FROM dirty_src WHERE dirty_amount>=0;")
        c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean").fetchone()
        con.execute("DROP TABLE m4_clean; DROP TABLE m4_quar; CHECKPOINT;")
    elif spec in ("M5_BASE", "M5_OPT"):
        con.execute(f"SET threads={{1 if spec=='M5_BASE' else 4}}; CREATE OR REPLACE TABLE m5_out AS SELECT acct_id, COUNT(*), SUM(amount) AS total_exp FROM fact_tx GROUP BY acct_id;")
        c, s = con.execute("SELECT COUNT(*), SUM(total_exp) FROM m5_out").fetchone()
        con.execute("DROP TABLE m5_out; CHECKPOINT;")
    elif spec == "M6_OPT":
        con.execute("CREATE OR REPLACE TABLE m6_out AS WITH lkp AS (SELECT acct_id, (CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END)::DECIMAL(18,4) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(f.amount::DECIMAL(18,4)*l.rfee,2)::DECIMAL(18,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id;")
        c, s = con.execute("SELECT COUNT(*), SUM(risk_fee) FROM m6_out").fetchone()
        con.execute("DROP TABLE m6_out; CHECKPOINT;")
    con.close()
print(json.dumps({{"c": int(c), "s": str(s), "dsk": dsk}}))
"""
        obj = json.loads(dexec("finops_duckdb", ["python3", "-"], stdin_txt=py_s).splitlines()[-1])
        return obj["c"], dec2(obj["s"]), float(obj["dsk"])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scales", type=int, nargs="+", default=[50_000_000, 100_000_000])
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--chain-day2-core500k", action="store_true", help="Automatically run Core 500K Reps 6..10 once UTC date >= 2026-12-12T00:05Z")
    args = ap.parse_args()

    ENGINES = [
        ("CLICKHOUSE", "clickhouse",    "finops_clickhouse"),
        ("DUCKDB",     "duckdb",        "finops_duckdb"),
        ("PG17",       "pg17",          "finops_pg17"),
        ("MARIADB123", "mariadb_plsql", "finops_mariadb_plsql"),
        ("MYSQL84",    "mysql84",       "finops_mysql84"),
    ]
    PHASE_A_BASE = ["M1_OPT", "M2_OPT", "M3_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]
    PHASE_B_BASE = ["M4_BASE", "M4_OPT"]

    FIELDS = [
        "run_id", "env", "tier_rows", "rep_no", "engine", "spec",
        "rows_out", "checksum", "elapsed_s", "cgroup_cpu_s", "cgroup_mem_mb",
        "blk_read_mb", "blk_write_mb", "disk_mb", "captured_utc"
    ]

    done = set()
    next_id = 1
    if CSV_OUT.exists():
        with open(CSV_OUT, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done.add((int(r["tier_rows"]), int(r["rep_no"]), r["engine"], r["spec"]))
                next_id = max(next_id, int(r["run_id"]) + 1)
    print(f"=== [SMART RESUME] Existing multiscale rows in CSV = {len(done)} (Next run_id = #{next_id}) ===", flush=True)

    write_hdr = not CSV_OUT.exists()
    with open(CSV_OUT, "a", encoding="utf-8", newline="\n") as cf:
        wr = csv.DictWriter(cf, fieldnames=FIELDS)
        if write_hdr:
            wr.writeheader()

        for n_fact in args.scales:
            need_a, need_b = False, False
            for eng_name, _, _ in ENGINES:
                pa_sps = list(PHASE_A_BASE) + (["M3_PARQUET"] if eng_name in ("CLICKHOUSE", "DUCKDB") else [])
                for rep in range(1, args.reps + 1):
                    if any((n_fact, rep, eng_name, sp) not in done for sp in pa_sps):
                        need_a = True
                    if any((n_fact, rep, eng_name, sp) not in done for sp in PHASE_B_BASE):
                        need_b = True

            if not need_a and not need_b:
                print(f"=== [SKIP SCALE {n_fact:,}] All 156 runs already verified in CSV! ===", flush=True)
                continue

            tag, gt = ensure_ultra_dataset(n_fact, need_a, need_b)
            eng_perm = list(ENGINES)  # Fast-first deterministic order: CLICKHOUSE -> DUCKDB -> PG17 -> MARIADB123 -> MYSQL84

            for eng_name, prof, cname in eng_perm:
                pa_sps = list(PHASE_A_BASE) + (["M3_PARQUET"] if eng_name in ("CLICKHOUSE", "DUCKDB") else [])
                pend_a = [(rep, sp) for rep in range(1, args.reps + 1) for sp in pa_sps if (n_fact, rep, eng_name, sp) not in done]
                pend_b = [(rep, sp) for rep in range(1, args.reps + 1) for sp in PHASE_B_BASE if (n_fact, rep, eng_name, sp) not in done]

                if not pend_a and not pend_b:
                    print(f"  [SKIP] Scale {n_fact//1000000}M {eng_name} already completed.", flush=True)
                    continue

                # ---- PHASE A: fact_tx + master_accounts ----
                if pend_a:
                    print(f"\n======================================================================", flush=True)
                    print(f"=== [SCALE {n_fact//1000000}M | {eng_name} | PHASE A (fact_tx)] E:\\ Free={free_gib():.2f} GiB ===", flush=True)
                    print(f"======================================================================", flush=True)
                    stop_all()
                    compose_cmd(["--profile", prof, "up", "-d"])
                    wait_ready(prof, cname)
                    ts0 = time.perf_counter()
                    seed_phase_a_fact(eng_name, tag, gt)
                    print(f"  [PHASE-A SEEDED {eng_name} ({n_fact:,} rows) in {time.perf_counter()-ts0:.1f}s | E:\\ Free={free_gib():.2f} GiB]", flush=True)

                    for rep in range(1, args.reps + 1):
                        sp_perm = list(pa_sps)
                        random.Random(20268800 + rep * 37 + len(eng_name)).shuffle(sp_perm)
                        for sp in sp_perm:
                            if (n_fact, rep, eng_name, sp) in done:
                                continue
                            for att in range(1, 3):
                                try:
                                    wait_ready(prof, cname)
                                    flush_os_page_cache()
                                    s0 = read_cgroup_snapshot(cname)
                                    t0 = time.perf_counter()
                                    rc, rs, dsk = exec_ultra_spec(eng_name, sp, tag, gt)
                                    elap = time.perf_counter() - t0
                                    s1 = read_cgroup_snapshot(cname)
                                    break
                                except Exception as ex_u:
                                    if att == 2:
                                        raise
                                    print(f"    [AUTO-RECOVER] Transient reset on {eng_name} {sp} ({ex_u}); restarting container & retrying...", flush=True)
                                    stop_all()
                                    compose_cmd(["--profile", prof, "up", "-d"])
                                    wait_ready(prof, cname)

                            mk = sp.split("_")[0]
                            assert rc == int(gt[mk]["rows_out"]) and rs == dec2(gt[mk]["checksum"]), (
                                f"Parity fail {n_fact} {eng_name} {sp}: got ({rc}, {rs}) vs ({gt[mk]['rows_out']}, {gt[mk]['checksum']})"
                            )
                            cpu_s = max(0.0, (s1["cpu_usec"] - s0["cpu_usec"]) / 1e6)
                            row = {
                                "run_id": next_id, "env": "ONPREM_WSL2_EXT4", "tier_rows": n_fact,
                                "rep_no": rep, "engine": eng_name, "spec": sp,
                                "rows_out": rc, "checksum": f"{rs:.2f}", "elapsed_s": f"{elap:.4f}",
                                "cgroup_cpu_s": f"{cpu_s:.4f}", "cgroup_mem_mb": f"{s1['mem_bytes']/1048576.0:.2f}",
                                "blk_read_mb": f"{max(0.0,(s1['rbytes']-s0['rbytes'])/1048576.0):.2f}",
                                "blk_write_mb": f"{max(0.0,(s1['wbytes']-s0['wbytes'])/1048576.0):.2f}",
                                "disk_mb": f"{dsk:.3f}",
                                "captured_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            }
                            wr.writerow(row); cf.flush()
                            done.add((n_fact, rep, eng_name, sp))
                            d_tag = f" | disk={dsk:.1f}MB" if "M7" in sp else ""
                            print(f"  [Scale {n_fact//1000000}M | Rep {rep}/{args.reps} | #{next_id:03d}] {eng_name:<10} {sp:<11} -> {elap:8.4f}s (cpu={cpu_s:7.3f}s){d_tag}", flush=True)
                            next_id += 1

                    purge_scale_engine(eng_name)
                    stop_all()
                    reclaim_vhdx_blocks()
                    print(f"  [CLEANED PHASE-A {eng_name}] E:\\ Free = {free_gib():.2f} GiB", flush=True)

                # ---- PHASE B: dirty_src (M4_BASE & M4_OPT) ----
                if pend_b:
                    print(f"\n--- [SCALE {n_fact//1000000}M | {eng_name} | PHASE B (dirty_src M4)] E:\\ Free={free_gib():.2f} GiB ---", flush=True)
                    stop_all()
                    compose_cmd(["--profile", prof, "up", "-d"])
                    wait_ready(prof, cname)
                    ts0 = time.perf_counter()
                    seed_phase_b_dirty(eng_name, tag, gt)
                    print(f"  [PHASE-B SEEDED {eng_name} ({n_fact:,} dirty rows) in {time.perf_counter()-ts0:.1f}s | E:\\ Free={free_gib():.2f} GiB]", flush=True)

                    for rep in range(1, args.reps + 1):
                        sp_perm = list(PHASE_B_BASE)
                        random.Random(20268900 + rep * 41 + len(eng_name)).shuffle(sp_perm)
                        for sp in sp_perm:
                            if (n_fact, rep, eng_name, sp) in done:
                                continue
                            for att in range(1, 3):
                                try:
                                    wait_ready(prof, cname)
                                    flush_os_page_cache()
                                    s0 = read_cgroup_snapshot(cname)
                                    t0 = time.perf_counter()
                                    rc, rs, dsk = exec_ultra_spec(eng_name, sp, tag, gt)
                                    elap = time.perf_counter() - t0
                                    s1 = read_cgroup_snapshot(cname)
                                    break
                                except Exception as ex_u:
                                    if att == 2:
                                        raise
                                    print(f"    [AUTO-RECOVER] Transient reset on {eng_name} {sp} ({ex_u}); restarting container & retrying...", flush=True)
                                    stop_all()
                                    compose_cmd(["--profile", prof, "up", "-d"])
                                    wait_ready(prof, cname)

                            assert rc == int(gt["M4"]["rows_out"]) and rs == dec2(gt["M4"]["checksum"]), (
                                f"Parity fail {n_fact} {eng_name} {sp}: got ({rc}, {rs})"
                            )
                            cpu_s = max(0.0, (s1["cpu_usec"] - s0["cpu_usec"]) / 1e6)
                            row = {
                                "run_id": next_id, "env": "ONPREM_WSL2_EXT4", "tier_rows": n_fact,
                                "rep_no": rep, "engine": eng_name, "spec": sp,
                                "rows_out": rc, "checksum": f"{rs:.2f}", "elapsed_s": f"{elap:.4f}",
                                "cgroup_cpu_s": f"{cpu_s:.4f}", "cgroup_mem_mb": f"{s1['mem_bytes']/1048576.0:.2f}",
                                "blk_read_mb": f"{max(0.0,(s1['rbytes']-s0['rbytes'])/1048576.0):.2f}",
                                "blk_write_mb": f"{max(0.0,(s1['wbytes']-s0['wbytes'])/1048576.0):.2f}",
                                "disk_mb": "0.000",
                                "captured_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            }
                            wr.writerow(row); cf.flush()
                            done.add((n_fact, rep, eng_name, sp))
                            print(f"  [Scale {n_fact//1000000}M | Rep {rep}/{args.reps} | #{next_id:03d}] {eng_name:<10} {sp:<11} -> {elap:8.4f}s (cpu={cpu_s:7.3f}s)", flush=True)
                            next_id += 1

                    purge_scale_engine(eng_name)
                    stop_all()
                    reclaim_vhdx_blocks()
                    print(f"  [CLEANED PHASE-B {eng_name}] E:\\ Free = {free_gib():.2f} GiB", flush=True)

            # Reclaim raw CSVs of completed ultra tier before generating the next ultra tier
            for fn in ["master_accounts.csv", "fact_tx.csv", "dirty_src.csv", "events.jsonl", "events.parquet"]:
                (LAKE_ROOT / tag / fn).unlink(missing_ok=True)
            print(f"=== [TIER {n_fact:,} COMPLETE & RAW LAKE RECLAIMED] E:\\ Free = {free_gib():.2f} GiB ===", flush=True)

    sha = hashlib.sha256(CSV_OUT.read_bytes()).hexdigest()
    (RAW_OUT / "multiscale_sha256.txt").write_text(f"{sha}  {CSV_OUT.name}\n", encoding="utf-8", newline="\n")
    print(f"\n=== [ALL MULTI-SCALE TIERS (1M/10M/50M/100M) COMPLETE: {len(done)} TOTAL RUNS!] SHA-256 = {sha[:24]}... ===", flush=True)

    if args.chain_day2_core500k:
        target_dt = datetime.datetime(2026, 12, 12, 0, 5, 0, tzinfo=datetime.timezone.utc)
        while datetime.datetime.now(datetime.timezone.utc) < target_dt:
            rem = (target_dt - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
            print(f"  [WAITING {rem/60:.1f}m FOR UTC 2026-12-12T00:05Z BEFORE DAY-2 CORE 500K REPS 6..10]...", flush=True)
            time.sleep(min(180, max(10, int(rem))))
        print("\n=== [AUTO-CHAINING DAY-2 CORE 500K REPS 6..10 (2026-12-12 UTC)] ===", flush=True)
        subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "6", "--end-rep", "10"], check=True)

if __name__ == "__main__":
    main()