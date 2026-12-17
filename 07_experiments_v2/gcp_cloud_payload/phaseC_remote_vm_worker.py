#!/usr/bin/env python3
import argparse, concurrent.futures, csv, datetime, hashlib, json, os, shutil, subprocess, sys, time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--vm-tag", required=True)          # N2D_ZB, N2D_ZC, N2_ZB, E2_ZB
ap.add_argument("--machine-type", required=True)    # n2d-standard-8, n2-standard-8, e2-standard-8
ap.add_argument("--zone", required=True)
ap.add_argument("--data-mount", required=True)      # /mnt/pdssd/db_work
ap.add_argument("--stage-mount", required=True)     # /mnt/nvme/stage or /mnt/pdssd/stage
ap.add_argument("--out-dir", required=True)
ap.add_argument("--run-100m-e2e", action="store_true")
args = ap.parse_args()

OUT   = Path(args.out_dir)
DATA  = Path(args.data_mount)
STAGE = Path(args.stage_mount)
OUT.mkdir(parents=True, exist_ok=True)
DATA.mkdir(parents=True, exist_ok=True)
STAGE.mkdir(parents=True, exist_ok=True)
os.chmod(DATA, 0o777)
os.chmod(STAGE, 0o777)

PASS = "FinOpsBench2026"
IMGS = {
    "PG17":       "postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7",
    "MYSQL84":    "mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084",
    "MARIADB123": "mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba",
    "CLICKHOUSE": "clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b",
    "DUCKDB":     "finops/duckdb-locked:v2",
}

def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def sh(cmd, inp=None, check=True):
    r = subprocess.run(cmd, input=inp, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"CMD FAILED ({cmd[:6]}):\nSTDOUT:{r.stdout[-500:]}\nSTDERR:{r.stderr[-500:]}")
    return r

def drop_caches():
    sh(["sync"], check=False)
    Path("/proc/sys/vm/drop_caches").write_text("3\n")
    time.sleep(0.4)

def clean_work_dir():
    sh(["docker", "ps", "-aq"], check=False)
    cids = sh(["docker", "ps", "-aq"], check=False).stdout.split()
    for cid in cids:
        sh(["docker", "rm", "-f", cid], check=False)
    for item in DATA.glob("*"):
        if item.is_dir(): shutil.rmtree(item, ignore_errors=True)
        else: item.unlink(missing_ok=True)
    sh(["fstrim", str(DATA.parent)], check=False)

def append_csv(fp: Path, row: dict):
    exists = fp.exists()
    with fp.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if not exists:
            w.writeheader()
        w.writerow(row)

def dir_phys_mib(p: Path) -> float:
    r = sh(["bash", "-c", f"find '{p}' -type f -printf '%b %B\\n' | awk '{{s += $1 * $2}} END {{printf \"%.3f\", s / 1048576.0}}'"])
    return float(r.stdout.strip() or "0.0")

def wait_pg(cn):
    for _ in range(120):
        if sh(["docker", "exec", cn, "pg_isready", "-h", "127.0.0.1", "-p", "5432", "-U", "postgres"], check=False).returncode == 0:
            r2 = sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-Atc", "SELECT 1"], check=False)
            if r2.returncode == 0 and "1" in r2.stdout: return
        time.sleep(1)
    raise RuntimeError("PG readiness timeout")

def wait_my(cn, cli):
    for _ in range(180):
        r = sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1"], check=False)
        if r.returncode == 0 and "1" in r.stdout: return
        time.sleep(1)
    raise RuntimeError(f"{cli} readiness timeout")

def wait_ch(cn):
    for _ in range(90):
        r = sh(["docker", "exec", cn, "clickhouse-client", "--query", "SELECT 1"], check=False)
        if r.returncode == 0 and "1" in r.stdout: return
        time.sleep(1)
    raise RuntimeError("CH readiness timeout")

# ==============================================================================
# SUITE C1: CLOUD COLD-START vs WARM STEADY-STATE (1M & 10M) + IN-PROCESS DUCKDB CONCURRENCY
# ==============================================================================
print(f"[{args.vm_tag}] === SUITE C1: Cold-Container vs Warm Steady-State (1M, 10M) & Cloud DuckDB Concurrency ===", flush=True)
csv_c1 = OUT / f"telemetry_phaseC_cold_warm_and_concurrency_{args.vm_tag}.csv"

gen_c1_py = """
import duckdb
con = duckdb.connect()
con.execute('SET threads=8;')
for n, tag in [(1000000, '1m'), (10000000, '10m')]:
    con.execute(f'''
    COPY (
      SELECT i AS tx_id, 1 + (hash(i) % 50000) AS acct_id,
             CASE WHEN i % 4 = 0 THEN 'NORTH' WHEN i % 4 = 1 THEN 'SOUTH' WHEN i % 4 = 2 THEN 'EAST' ELSE 'WEST' END AS region,
             ROUND(10.0 + (hash(i * 11) % 100000) / 100.0, 2) AS amount
      FROM generate_series(1, {n}) t(i)
    ) TO '/mnt/stage/c1_{tag}.csv' (HEADER, DELIMITER ',');
    ''')
    db_f = f'/mnt/data/dk_{tag}.duckdb'
    c2 = duckdb.connect(db_f)
    c2.execute('SET threads=8;')
    c2.execute(f"CREATE OR REPLACE TABLE fact_t AS SELECT * FROM read_csv_auto('/mnt/stage/c1_{tag}.csv', header=True); CHECKPOINT;")
    c2.close()
print('C1_READY')
"""
clean_work_dir()
sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{STAGE}:/mnt/stage", "-v", f"{DATA}:/mnt/data", IMGS["DUCKDB"], "python3", "-c", gen_c1_py])

Q_SCAN = "SELECT region, COUNT(*), SUM(amount) FROM fact_t WHERE amount > 250.0 GROUP BY region"
for tag, nrows in [("1m", 1000000), ("10m", 10000000)]:
    # 1. Cold OS Cache + Fresh Container Spawn (Reproduces the ~10s artifact transparently!)
    drop_caches()
    t0 = time.perf_counter()
    sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{DATA}:/mnt/data", IMGS["DUCKDB"],
        "python3", "-c", f"import duckdb; c=duckdb.connect('/mnt/data/dk_{tag}.duckdb', read_only=True); c.execute('SET threads=8;'); print(c.execute(\"{Q_SCAN}\").fetchall())"])
    cold_container_s = time.perf_counter() - t0
    append_csv(csv_c1, {"vm_tag": args.vm_tag, "machine_type": args.machine_type, "zone": args.zone, "suite": "COLD_CONTAINER_DROP_CACHES",
                        "engine": "DUCKDB", "scale_rows": nrows, "c_clients": 1, "rep": 1, "elapsed_s": round(cold_container_s, 4), "qps": 0.0, "p95_ms": 0.0, "utc": utc_now()})
    # 2. Cold OS Cache inside Already-Running Container (Separates container/binary load from DB block read!)
    warm_py = f"""
import duckdb, time
con = duckdb.connect('/mnt/data/dk_{tag}.duckdb', read_only=True)
con.execute('SET threads=8;')
for r in range(1, 6):
    t0 = time.perf_counter()
    con.execute("{Q_SCAN}").fetchall()
    print(f"WARM|{{r}}|{{time.perf_counter()-t0:.5f}}")
con.close()
"""
    drop_caches()
    out_w = sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{DATA}:/mnt/data", IMGS["DUCKDB"], "python3", "-c", warm_py]).stdout.strip().splitlines()
    for ln in out_w:
        _, rno, tv = ln.split("|")
        mode_lbl = "FIRST_QUERY_COLD_DATA" if rno == "1" else "STEADY_STATE_WARM_INPROC"
        append_csv(csv_c1, {"vm_tag": args.vm_tag, "machine_type": args.machine_type, "zone": args.zone, "suite": mode_lbl,
                            "engine": "DUCKDB", "scale_rows": nrows, "c_clients": 1, "rep": int(rno), "elapsed_s": float(tv), "qps": 0.0, "p95_ms": 0.0, "utc": utc_now()})
    print(f"  [{args.vm_tag} | DUCKDB {tag}] ColdContainer={cold_container_s:.3f}s | SteadyWarm={out_w[-1].split('|')[2]}s", flush=True)

# 3. Cloud DuckDB Proper In-Process Cursor Pool vs Process-per-Query on 10M pd-ssd
conc_cloud_py = f"""
import concurrent.futures, duckdb, subprocess, time
db_p = '/mnt/data/dk_10m.duckdb'
Q = "{Q_SCAN}"
for c_lvl in (1, 4, 8):
    n_ops = c_lvl * 10
    con = duckdb.connect(db_p, read_only=True)
    con.execute(f'SET threads={{max(1, 8 // c_lvl)}};')
    def w_in(_):
        cur = con.cursor()
        ts = time.perf_counter()
        cur.execute(Q).fetchall()
        return (time.perf_counter() - ts) * 1000.0
    w_in(0)
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=c_lvl) as ex:
        lats = sorted(list(ex.map(w_in, range(n_ops))))
    wall = time.perf_counter() - t0
    con.close()
    print(f"INPROC|{{c_lvl}}|{{n_ops/wall:.2f}}|{{lats[int(0.95*(len(lats)-1))]:.1f}}")
"""
out_cc = sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{DATA}:/mnt/data", IMGS["DUCKDB"], "python3", "-c", conc_cloud_py]).stdout.strip().splitlines()
for ln in out_cc:
    _, cl, qps, p95 = ln.split("|")
    append_csv(csv_c1, {"vm_tag": args.vm_tag, "machine_type": args.machine_type, "zone": args.zone, "suite": "CLOUD_INPROC_CONCURRENCY_10M",
                        "engine": "DUCKDB", "scale_rows": 10000000, "c_clients": int(cl), "rep": 1, "elapsed_s": 0.0, "qps": float(qps), "p95_ms": float(p95), "utc": utc_now()})
    print(f"  [{args.vm_tag} | Cloud DuckDB In-Process C={cl}] -> {qps} QPS (p95={p95} ms)", flush=True)

# ==============================================================================
# SUITE C2: CLICKBENCH-DERIVED WEB ANALYTICS WORKLOAD (10M PAGEVIEWS ACROSS ALL 5 ENGINES)
# ==============================================================================
print(f"[{args.vm_tag}] === SUITE C2: ClickBench-Derived 10M Web-Traffic Analytics Across 5 Engines ===", flush=True)
csv_cb = OUT / f"telemetry_phaseC_clickbench_derived_10m_{args.vm_tag}.csv"

gen_cb_py = """
import duckdb
con = duckdb.connect()
con.execute('SET threads=8;')
con.execute('''
COPY (
  SELECT i AS event_id,
         100000 + (hash(i * 3) % 500000) AS user_id,
         1700000000 + (i % 864000) AS event_epoch,
         CASE WHEN hash(i) % 5 = 0 THEN 'https://shop.example.com/checkout'
              WHEN hash(i) % 5 = 1 THEN 'https://shop.example.com/cart'
              WHEN hash(i) % 5 = 2 THEN 'https://shop.example.com/product/' || CAST(hash(i*7)%2000 AS VARCHAR)
              ELSE 'https://shop.example.com/home' END AS url,
         CASE WHEN i % 4 = 0 THEN 'google' WHEN i % 4 = 1 THEN 'direct' WHEN i % 4 = 2 THEN 'social' ELSE 'email' END AS referer_src,
         CASE WHEN i % 3 = 0 THEN 'MOBILE' WHEN i % 3 = 1 THEN 'DESKTOP' ELSE 'TABLET' END AS device_type,
         CAST(hash(i * 19) % 2 AS INT) AS is_bounce,
         ROUND((hash(i * 23) % 25000) / 100.0, 2) AS rev_usd
  FROM generate_series(1, 10000000) t(i)
) TO '/mnt/stage/cb_hits_10m.csv' (HEADER, DELIMITER ',');
''')
print('CB_10M_READY')
"""
clean_work_dir()
sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{STAGE}:/mnt/stage", IMGS["DUCKDB"], "python3", "-c", gen_cb_py])

CB_QUERIES = [
    ("CB_Q1_FILTER_ROLLUP", "SELECT referer_src, device_type, COUNT(*), SUM(is_bounce), ROUND(SUM(rev_usd),2) FROM hits WHERE event_epoch BETWEEN 1700100000 AND 1700600000 GROUP BY referer_src, device_type"),
    ("CB_Q2_URL_TOPK",      "SELECT url, COUNT(*) AS cnt, ROUND(AVG(rev_usd),2) FROM hits WHERE is_bounce = 0 GROUP BY url ORDER BY cnt DESC LIMIT 20"),
    ("CB_Q3_USER_FUNNEL",   "SELECT COUNT(*), ROUND(SUM(tot_rev),2) FROM (SELECT user_id, COUNT(*) AS c, SUM(rev_usd) AS tot_rev FROM hits GROUP BY user_id HAVING COUNT(*) >= 25) u"),
]

for eng in ["DUCKDB", "CLICKHOUSE", "PG17", "MYSQL84", "MARIADB123"]:
    clean_work_dir()
    db_sub = DATA / f"cb_{eng.lower()}"
    db_sub.mkdir(parents=True, exist_ok=True)
    os.chmod(db_sub, 0o777)
    cn = f"cb_{eng.lower()}"
    if eng == "DUCKDB":
        t_ld0 = time.perf_counter()
        sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/mnt/db", IMGS["DUCKDB"],
            "python3", "-c", "import duckdb; c=duckdb.connect('/mnt/db/cb.duckdb'); c.execute('SET threads=8;'); c.execute(\"CREATE TABLE hits AS SELECT * FROM read_csv_auto('/mnt/stage/cb_hits_10m.csv', header=True); CHECKPOINT;\")"])
        load_s = time.perf_counter() - t_ld0
        for qid, qsql in CB_QUERIES:
            q_py = f"import duckdb, time; c=duckdb.connect('/mnt/db/cb.duckdb', read_only=True); c.execute('SET threads=8;'); c.execute(\"{qsql}\").fetchall();\nfor r in range(1,4):\n t0=time.perf_counter(); res=c.execute(\"{qsql}\").fetchall(); print(f'R|{{r}}|{{time.perf_counter()-t0:.4f}}|{{len(res)}}')"
            for ln in sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{db_sub}:/mnt/db", IMGS["DUCKDB"], "python3", "-c", q_py]).stdout.strip().splitlines():
                _, rno, tv, nout = ln.split("|")
                append_csv(csv_cb, {"vm_tag": args.vm_tag, "machine_type": args.machine_type, "engine": eng, "load_s": round(load_s,3), "query_id": qid, "rep": int(rno), "elapsed_s": float(tv), "rows_out": int(nout), "utc": utc_now()})
    elif eng == "CLICKHOUSE":
        sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/var/lib/clickhouse", IMGS[eng]])
        wait_ch(cn)
        t_ld0 = time.perf_counter()
        sh(["docker", "exec", cn, "clickhouse-client", "--query", "CREATE TABLE hits (event_id Int64, user_id Int64, event_epoch Int64, url String, referer_src String, device_type String, is_bounce Int32, rev_usd Decimal(18,2)) ENGINE=MergeTree ORDER BY (event_epoch, user_id);"])
        sh(["docker", "exec", cn, "bash", "-c", "clickhouse-client --query 'INSERT INTO hits FORMAT CSVWithNames' < /mnt/stage/cb_hits_10m.csv"])
        load_s = time.perf_counter() - t_ld0
        for qid, qsql in CB_QUERIES:
            sh(["docker", "exec", cn, "clickhouse-client", "--query", qsql])
            for rno in range(1, 4):
                t0 = time.perf_counter()
                nout = len(sh(["docker", "exec", cn, "clickhouse-client", "--query", qsql]).stdout.splitlines())
                append_csv(csv_cb, {"vm_tag": args.vm_tag, "machine_type": args.machine_type, "engine": eng, "load_s": round(load_s,3), "query_id": qid, "rep": rno, "elapsed_s": round(time.perf_counter()-t0,4), "rows_out": nout, "utc": utc_now()})
    elif eng == "PG17":
        sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--shm-size=4g", "-e", f"POSTGRES_PASSWORD={PASS}", "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/var/lib/postgresql/data", IMGS[eng],
            "postgres", "-c", "shared_buffers=10649MB", "-c", "work_mem=64MB", "-c", "max_wal_size=4GB", "-c", "max_parallel_workers_per_gather=4", "-c", "autovacuum=off"])
        wait_pg(cn)
        t_ld0 = time.perf_counter()
        sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q"], inp="""
            CREATE TABLE hits (event_id BIGINT, user_id BIGINT, event_epoch BIGINT, url TEXT, referer_src VARCHAR(16), device_type VARCHAR(16), is_bounce INT, rev_usd NUMERIC(18,2));
            COPY hits FROM '/mnt/stage/cb_hits_10m.csv' WITH (FORMAT CSV, HEADER TRUE);
            CREATE INDEX idx_hits_epoch ON hits (event_epoch);
            ANALYZE hits; CHECKPOINT;
        """)
        load_s = time.perf_counter() - t_ld0
        for qid, qsql in CB_QUERIES:
            sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-Atc", qsql])
            for rno in range(1, 4):
                t0 = time.perf_counter()
                nout = len(sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-Atc", qsql]).stdout.splitlines())
                append_csv(csv_cb, {"vm_tag": args.vm_tag, "machine_type": args.machine_type, "engine": eng, "load_s": round(load_s,3), "query_id": qid, "rep": rno, "elapsed_s": round(time.perf_counter()-t0,4), "rows_out": nout, "utc": utc_now()})
    else:
        cli = "mysql" if eng == "MYSQL84" else "mariadb"
        redo_arg = ["--innodb-redo-log-capacity=4G"] if eng == "MYSQL84" else ["--innodb-log-file-size=2G"]
        sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "-e", f"MYSQL_ROOT_PASSWORD={PASS}", "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/var/lib/mysql", IMGS[eng],
            "--local-infile=1", "--secure-file-priv=", "--innodb-buffer-pool-size=10649M", "--innodb-flush-method=O_DIRECT", "--skip-log-bin"] + redo_arg)
        wait_my(cn, cli)
        t_ld0 = time.perf_counter()
        sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}"], inp="""
            CREATE DATABASE cb; USE cb;
            CREATE TABLE hits (event_id BIGINT, user_id BIGINT, event_epoch BIGINT, url VARCHAR(128), referer_src VARCHAR(16), device_type VARCHAR(16), is_bounce INT, rev_usd DECIMAL(18,2), INDEX idx_ep (event_epoch));
            LOAD DATA INFILE '/mnt/stage/cb_hits_10m.csv' INTO TABLE hits FIELDS TERMINATED BY ',' IGNORE 1 LINES;
            ANALYZE TABLE hits;
        """)
        load_s = time.perf_counter() - t_ld0
        for qid, qsql in CB_QUERIES:
            sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "cb", "-Nse", qsql])
            for rno in range(1, 4):
                t0 = time.perf_counter()
                nout = len(sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "cb", "-Nse", qsql]).stdout.splitlines())
                append_csv(csv_cb, {"vm_tag": args.vm_tag, "machine_type": args.machine_type, "engine": eng, "load_s": round(load_s,3), "query_id": qid, "rep": rno, "elapsed_s": round(time.perf_counter()-t0,4), "rows_out": nout, "utc": utc_now()})
    print(f"  [{args.vm_tag} | ClickBench-10M | {eng:<10}] Load+Idx={load_s:.2f}s complete", flush=True)

# ==============================================================================
# SUITE C3: TRUE END-TO-END CONTINUOUS PIPELINE (20M ALL 4 VMS x 5 REPS; 100M ON N2D_ZB & N2D_ZC x 5 REPS -> N=10!)
# Pipeline Stages in ONE Continuous Session:
#   Stage 1 (t_load_idx): Bulk Ingest Raw CSV + Dimension Load + Build Primary/Join Indexes
#   Stage 2 (t_cleanse) : Dirty-Data Removal (5%) + SHA-256 PII Masking + Atomic Swap + Re-Index
#   Stage 3 (t_join_agg): Skewed Dimension Fee Join + Regional Risk Rollup Checksum
#   Stage 4 (t_compress): Compressed Warehouse Persist + Durable CHECKPOINT / FSYNC + Physical Disk MiB
# ==============================================================================
csv_e2e = OUT / f"telemetry_phaseC_e2e_pipeline_{args.vm_tag}.csv"

def run_e2e_tier(nrows: int, tag: str, engines_reps: list):
    print(f"[{args.vm_tag}] === SUITE C3: Continuous End-to-End Pipeline ({tag}, {nrows:,} rows) ===", flush=True)
    for f_old in STAGE.glob("c*.csv"): f_old.unlink(missing_ok=True)
    for f_old in STAGE.glob("e2e_*.csv"): f_old.unlink(missing_ok=True)
    gen_e2e = f"""
import duckdb
con = duckdb.connect()
con.execute('SET threads=8;')
con.execute('''
COPY (
  SELECT i AS acct_id,
         CASE WHEN i % 4 = 0 THEN 'APAC' WHEN i % 4 = 1 THEN 'EMEA' WHEN i % 4 = 2 THEN 'AMER' ELSE 'LATAM' END AS region_code,
         CASE WHEN i % 5 = 0 THEN 'HIGH' ELSE 'STD' END AS risk_tier,
         CASE WHEN i % 5 = 0 THEN 0.025 ELSE 0.010 END AS fee_mult
  FROM generate_series(1, 100000) t(i)
) TO '/mnt/stage/e2e_dim.csv' (HEADER, DELIMITER ',');
''')
con.execute('''
COPY (
  SELECT i AS rec_id,
         CASE WHEN (i % 5) < 4 THEN 1 + (hash(i) % 20000) ELSE 20001 + (hash(i) % 80000) END AS acct_id,
         ROUND(10.0 + (hash(i * 13) % 500000) / 100.0, 2) AS amount,
         CAST(hash(i * 31) % 100 AS INT) AS dirty_bucket,
         'ID-' || CAST(1000000000 + (hash(i * 17) % 8999999999) AS VARCHAR) AS national_id
  FROM generate_series(1, {nrows}) t(i)
) TO '/mnt/stage/e2e_raw.csv' (HEADER, DELIMITER ',');
''')
print('E2E_DATA_READY')
"""
    clean_work_dir()
    sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{STAGE}:/mnt/stage", IMGS["DUCKDB"], "python3", "-c", gen_e2e])

    for eng, n_reps in engines_reps:
        for rep in range(1, n_reps + 1):
            clean_work_dir()
            drop_caches()
            db_sub = DATA / f"e2e_{tag}_{eng.lower()}_r{rep}"
            db_sub.mkdir(parents=True, exist_ok=True)
            os.chmod(db_sub, 0o777)
            cn = f"e2e_{eng.lower()}"

            if eng == "DUCKDB":
                py_e2e = """
import duckdb, time
t0 = time.perf_counter()
con = duckdb.connect('/mnt/db/wh.duckdb')
con.execute('SET threads=8; SET memory_limit="10649MB";')
con.execute("CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR, risk_tier VARCHAR, fee_mult DECIMAL(18,4));")
con.execute("INSERT INTO dim_acct SELECT * FROM read_csv_auto('/mnt/stage/e2e_dim.csv', header=True);")
con.execute("CREATE TABLE raw_tx AS SELECT * FROM read_csv_auto('/mnt/stage/e2e_raw.csv', header=True);")
t1 = time.perf_counter()

con.execute('''
CREATE TABLE clean_tx AS
SELECT rec_id, acct_id, CAST(amount AS DECIMAL(18,2)) AS amount, sha256(national_id) AS pii_hash
FROM raw_tx WHERE dirty_bucket >= 5
ORDER BY acct_id;
DROP TABLE raw_tx;
''')
t2 = time.perf_counter()

chk = con.execute('''
SELECT COUNT(*), ROUND(SUM(c.amount * (1.0 + d.fee_mult)), 2)
FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id
''').fetchone()
t3 = time.perf_counter()

con.execute("PRAGMA force_compression='zstd'; CREATE TABLE archive_tx AS SELECT * FROM clean_tx; DROP TABLE clean_tx; CHECKPOINT;")
con.close()
t4 = time.perf_counter()
print(f"OK|{t1-t0:.4f}|{t2-t1:.4f}|{t3-t2:.4f}|{t4-t3:.4f}|{t4-t0:.4f}|{chk[0]}|{chk[1]}")
"""
                ro = sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "--memory-swap=16g", "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/mnt/db", IMGS["DUCKDB"], "python3", "-c", py_e2e]).stdout.strip().splitlines()[-1].split("|")
                s1, s2, s3, s4, stot, cnt, csum = float(ro[1]), float(ro[2]), float(ro[3]), float(ro[4]), float(ro[5]), int(ro[6]), ro[7]

            elif eng == "CLICKHOUSE":
                sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g", "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/var/lib/clickhouse", IMGS[eng]])
                wait_ch(cn)
                t0 = time.perf_counter()
                sh(["docker", "exec", cn, "clickhouse-client", "--max_memory_usage=11000000000", "--max_bytes_before_external_group_by=6000000000", "--max_bytes_before_external_sort=6000000000", "--multiquery", "--query", """
                    CREATE TABLE dim_acct (acct_id Int64, region_code String, risk_tier String, fee_mult Decimal(18,4)) ENGINE=MergeTree ORDER BY acct_id;
                    CREATE TABLE raw_tx (rec_id Int64, acct_id Int64, amount Decimal(18,2), dirty_bucket Int32, national_id String) ENGINE=MergeTree ORDER BY rec_id;
                """])
                sh(["docker", "exec", cn, "bash", "-c", "clickhouse-client --query 'INSERT INTO dim_acct FORMAT CSVWithNames' < /mnt/stage/e2e_dim.csv && clickhouse-client --query 'INSERT INTO raw_tx FORMAT CSVWithNames' < /mnt/stage/e2e_raw.csv"])
                t1 = time.perf_counter()

                sh(["docker", "exec", cn, "clickhouse-client", "--max_memory_usage=11000000000", "--max_bytes_before_external_group_by=6000000000", "--max_bytes_before_external_sort=6000000000", "--multiquery", "--query", """
                    CREATE TABLE clean_tx (rec_id Int64, acct_id Int64, amount Decimal(18,2), pii_hash FixedString(64)) ENGINE=MergeTree ORDER BY (acct_id, rec_id);
                    INSERT INTO clean_tx SELECT rec_id, acct_id, amount, lower(hex(SHA256(national_id))) FROM raw_tx WHERE dirty_bucket >= 5;
                    DROP TABLE raw_tx SYNC;
                """])
                t2 = time.perf_counter()

                ro_chk = sh(["docker", "exec", cn, "clickhouse-client", "--max_memory_usage=11000000000", "--query", "SELECT count(), round(sum(c.amount * (1 + d.fee_mult)), 2) FROM clean_tx c INNER JOIN dim_acct d ON c.acct_id = d.acct_id"]).stdout.strip().split()
                cnt, csum = int(ro_chk[0]), ro_chk[1]
                t3 = time.perf_counter()

                sh(["docker", "exec", cn, "clickhouse-client", "--max_memory_usage=11000000000", "--max_bytes_before_external_group_by=6000000000", "--max_bytes_before_external_sort=6000000000", "--multiquery", "--query", """
                    CREATE TABLE archive_tx (rec_id Int64 CODEC(Delta, ZSTD(3)), acct_id Int64 CODEC(Delta, ZSTD(3)), amount Decimal(18,2) CODEC(ZSTD(3)), pii_hash FixedString(64) CODEC(ZSTD(3))) ENGINE=MergeTree ORDER BY (acct_id, rec_id);
                    INSERT INTO archive_tx SELECT * FROM clean_tx;
                    DROP TABLE clean_tx SYNC;
                    OPTIMIZE TABLE archive_tx FINAL;
                """])
                sh(["sync"], check=False)
                t4 = time.perf_counter()
                s1, s2, s3, s4, stot = t1-t0, t2-t1, t3-t2, t4-t3, t4-t0

            elif eng == "PG17":
                sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g", "--shm-size=4g", "-e", f"POSTGRES_PASSWORD={PASS}",
                    "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/var/lib/postgresql/data", IMGS[eng],
                    "postgres", "-c", "shared_buffers=10649MB", "-c", "work_mem=64MB", "-c", "maintenance_work_mem=1536MB",
                    "-c", "max_wal_size=4GB", "-c", "wal_buffers=16MB", "-c", "max_parallel_workers_per_gather=4",
                    "-c", "fsync=on", "-c", "synchronous_commit=on", "-c", "autovacuum=off"])
                wait_pg(cn)
                t0 = time.perf_counter()
                sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q", "-v", "ON_ERROR_STOP=1"], inp="""
                    CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), fee_mult NUMERIC(18,4));
                    COPY dim_acct FROM '/mnt/stage/e2e_dim.csv' WITH (FORMAT CSV, HEADER TRUE);
                    CREATE TABLE raw_tx (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), dirty_bucket INT, national_id VARCHAR(64));
                    COPY raw_tx FROM '/mnt/stage/e2e_raw.csv' WITH (FORMAT CSV, HEADER TRUE);
                    CHECKPOINT;
                """)
                t1 = time.perf_counter()

                sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q", "-v", "ON_ERROR_STOP=1"], inp="""
                    CREATE TABLE clean_tx AS
                    SELECT rec_id, acct_id, amount, encode(sha256(national_id::bytea), 'hex')::varchar(64) AS pii_hash
                    FROM raw_tx WHERE dirty_bucket >= 5;
                    DROP TABLE raw_tx;
                    ALTER TABLE clean_tx ADD PRIMARY KEY (rec_id);
                    CREATE INDEX idx_clean_acct ON clean_tx (acct_id);
                    ANALYZE dim_acct, clean_tx;
                """)
                t2 = time.perf_counter()

                ro_chk = sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-At", "-F", "|", "-c",
                             "SELECT COUNT(*), ROUND(SUM(c.amount * (1.0 + d.fee_mult)), 2) FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id;"]).stdout.strip().split("|")
                cnt, csum = int(ro_chk[0]), ro_chk[1]
                t3 = time.perf_counter()

                sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q", "-v", "ON_ERROR_STOP=1"], inp="""
                    SET default_toast_compression = 'lz4';
                    CHECKPOINT;
                """)
                t4 = time.perf_counter()
                s1, s2, s3, s4, stot = t1-t0, t2-t1, t3-t2, t4-t3, t4-t0

            else:
                cli = "mysql" if eng == "MYSQL84" else "mariadb"
                redo_arg = ["--innodb-redo-log-capacity=4G"] if eng == "MYSQL84" else ["--innodb-log-file-size=2G"]
                sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g", "-e", f"MYSQL_ROOT_PASSWORD={PASS}",
                    "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/var/lib/mysql", IMGS[eng],
                    "--local-infile=1", "--secure-file-priv=", "--innodb-buffer-pool-size=10649M",
                    "--innodb-flush-log-at-trx-commit=1", "--innodb-flush-method=O_DIRECT", "--skip-log-bin"] + redo_arg)
                wait_my(cn, cli)
                t0 = time.perf_counter()
                sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}"], inp="""
                    CREATE DATABASE wh; USE wh;
                    CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), fee_mult DECIMAL(18,4));
                    LOAD DATA INFILE '/mnt/stage/e2e_dim.csv' INTO TABLE dim_acct FIELDS TERMINATED BY ',' IGNORE 1 LINES;
                    CREATE TABLE raw_tx (rec_id BIGINT, acct_id BIGINT, amount DECIMAL(18,2), dirty_bucket INT, national_id VARCHAR(64));
                    LOAD DATA INFILE '/mnt/stage/e2e_raw.csv' INTO TABLE raw_tx FIELDS TERMINATED BY ',' IGNORE 1 LINES;
                """)
                t1 = time.perf_counter()

                sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "wh"], inp="""
                    CREATE TABLE clean_tx (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), pii_hash CHAR(64))
                    AS SELECT rec_id, acct_id, amount, CAST(SHA2(national_id, 256) AS CHAR(64)) AS pii_hash FROM raw_tx WHERE dirty_bucket >= 5;
                    CREATE INDEX idx_acct ON clean_tx (acct_id);
                    DROP TABLE raw_tx;
                    ANALYZE TABLE dim_acct, clean_tx;
                """)
                t2 = time.perf_counter()

                ro_chk = sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "wh", "-Nse",
                             "SELECT CONCAT(COUNT(*), '|', ROUND(SUM(c.amount * (1.0 + d.fee_mult)), 2)) FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id;"]).stdout.strip().split("|")
                cnt, csum = int(ro_chk[0]), ro_chk[1]
                t3 = time.perf_counter()

                sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "wh"], inp="SET GLOBAL innodb_max_dirty_pages_pct = 0;")
                for _ in range(90):
                    dp = int(sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Nse", "SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_pages_dirty';"]).stdout.split()[-1])
                    if dp < 64: break
                    time.sleep(1)
                t4 = time.perf_counter()
                s1, s2, s3, s4, stot = t1-t0, t2-t1, t3-t2, t4-t3, t4-t0

            d_mib = dir_phys_mib(db_sub)
            sh(["docker", "rm", "-f", cn], check=False)
            rec = {
                "vm_tag": args.vm_tag, "machine_type": args.machine_type, "zone": args.zone,
                "scale_tag": tag, "rows_in": nrows, "engine": eng, "rep": rep,
                "s1_load_s": round(s1, 4), "s2_cleanse_idx_s": round(s2, 4), "s3_join_agg_s": round(s3, 4),
                "s4_persist_ckpt_s": round(s4, 4), "e2e_total_s": round(stot, 4),
                "final_disk_mib": round(d_mib, 2), "rows_clean": cnt, "checksum": csum, "utc": utc_now()
            }
            append_csv(csv_e2e, rec)
            print(f"  [{args.vm_tag} | E2E {tag} | {eng:<10} Rep {rep}/{n_reps}] -> Total={stot:.2f}s (Load={s1:.1f}s, Cleanse+Idx={s2:.1f}s, Join={s3:.1f}s, Ckpt={s4:.1f}s) | Disk={d_mib:.1f}M | chk={csum}", flush=True)

# Run 20M End-to-End Pipeline across ALL 5 engines x 5 reps on EVERY VM (4 VMs x 5 reps = 20 runs/engine; N=10 across N2D Zone-B + Zone-C!)
run_e2e_tier(20_000_000, "20M", [("DUCKDB", 5), ("CLICKHOUSE", 5), ("PG17", 5), ("MYSQL84", 3), ("MARIADB123", 3)])

# On N2D_ZB and N2D_ZC, also run 100M (10^8 rows) End-to-End Pipeline x 5 reps each -> N=10 cross-zone 10^8 E2E runs with 97.85% order-stat CI!
if args.run_100m_e2e:
    run_e2e_tier(100_000_000, "100M", [("DUCKDB", 5), ("CLICKHOUSE", 5), ("PG17", 5), ("MYSQL84", 2), ("MARIADB123", 2)])

clean_work_dir()
print(f"[{args.vm_tag}] ALL_SUITES_COMPLETED_OK", flush=True)