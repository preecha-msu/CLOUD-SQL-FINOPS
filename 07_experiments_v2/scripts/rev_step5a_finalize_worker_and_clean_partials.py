#!/usr/bin/env python3
r"""
Step 5A (Fixed Quote Delimiters):
  1. Archives the 2 incomplete partial 20M E2E files (E2_ZB=2 rows, N2_ZB=3 rows) flagged in Audit Item 1.1
     into 07_experiments_v2/raw_logs/_archived_partial_runs/ so the active corpus contains no aborted runs.
  2. Upgrades finops_unified_warm_benchmark_worker.py with:
       - Per-cell idempotent resume check (skips already-verified cells on restart)
       - WSL2 / Linux ext4 fstrim block reclamation inside teardown_active_engine() + free-GiB guard
       - Complete --mode cloud_vm handler (Warm 500K..50M, Warm TPC-H-derived SF=1, Uniform-65% vs Tuned 10M,
         Same-Scale 10M Concurrency, ClickBench-10M N=10/cell with /proc/cpuinfo, Live GCS Parquet archival/scan,
         and Tuned MariaDB/PG17 100M E2E + 100M Full-DDL M4 verification).
"""
import ast
import shutil
from pathlib import Path

V2    = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
OUT_C = V2 / "07_experiments_v2/raw_logs/gcp_phaseC_multivm_calibration"
ARCH  = V2 / "07_experiments_v2/raw_logs/_archived_partial_runs"
WP    = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"

# 1. Archive partial 2-row and 3-row E2/N2 E2E files from Phase C
ARCH.mkdir(parents=True, exist_ok=True)
for fn in ("telemetry_phaseC_e2e_pipeline_E2_ZB.csv", "telemetry_phaseC_e2e_pipeline_N2_ZB.csv"):
    src_f = OUT_C / fn
    if src_f.exists():
        shutil.move(str(src_f), str(ARCH / fn))
        print(f"[ARCHIVED PARTIAL CSV] Moved {fn} -> _archived_partial_runs/{fn}")
    else:
        print(f"[OK] {fn} already archived.")

# 2. Patch finops_unified_warm_benchmark_worker.py with fstrim, resume guard, and cloud_vm mode
txt = WP.read_text("utf-8")

# 2a. Add fstrim reclamation to teardown_active_engine()
old_td = (
    'def teardown_active_engine():\n'
    '    sh(["docker", "rm", "-f", CN_NAME], check=False)\n'
    '    for p_old in ("finops_pg17", "finops_mysql84", "finops_mariadb_plsql", "finops_clickhouse", "finops_duckdb"):\n'
    '        sh(["docker", "stop", p_old], check=False)\n'
    '    sh(["docker", "volume", "rm", "-f", VOL_NAME], check=False)'
)

new_td = (
    'def teardown_active_engine():\n'
    '    sh(["docker", "rm", "-f", CN_NAME], check=False)\n'
    '    for p_old in ("finops_pg17", "finops_mysql84", "finops_mariadb_plsql", "finops_clickhouse", "finops_duckdb"):\n'
    '        sh(["docker", "stop", p_old], check=False)\n'
    '    sh(["docker", "volume", "rm", "-f", VOL_NAME], check=False)\n'
    '    if os.name != "nt" and os.geteuid() == 0:\n'
    '        sh(["fstrim", "-av"], check=False)\n'
    '    else:\n'
    '        sh(["docker", "run", "--rm", "--privileged", IMGS["DUCKDB"], "sh", "-c", "fstrim -av 2>/dev/null || true"], check=False)'
)

if old_td in txt and "fstrim -av" not in txt:
    txt = txt.replace(old_td, new_td, 1)

# 2b. Consistent N=3 warm + 1 cold across tiers & resume guard
txt = txt.replace(
    'run_warm_tier_suite("LOC_WARM", cpu_mod, lake_root, warm_csv, 500_000, all_specs_500k, n_warm_reps=5)',
    'run_warm_tier_suite("LOC_WARM", cpu_mod, lake_root, warm_csv, 500_000, all_specs_500k, n_warm_reps=3)'
)

if "def load_completed_warm_cells(" not in txt:
    resume_helper = (
        'def load_completed_warm_cells(out_csv: Path, profile: str, tier_rows: int, n_warm_reps: int) -> set:\n'
        '    if not out_csv.exists():\n'
        '        return set()\n'
        '    counts = {}\n'
        '    with out_csv.open("r", encoding="utf-8", errors="replace") as f:\n'
        '        for r in csv.DictReader(f):\n'
        '            if r.get("profile") == profile and int(r.get("tier_rows", 0)) == tier_rows:\n'
        '                k = (r["engine"], r["spec"])\n'
        '                counts[k] = counts.get(k, 0) + 1\n'
        '    return {k for k, c in counts.items() if c >= (1 + n_warm_reps)}\n\n'
    )
    txt = txt.replace("def run_warm_tier_suite(", resume_helper + "def run_warm_tier_suite(", 1)
    txt = txt.replace(
        '    for eng in ENG_ORDER:\n        eng_specs = [sp for sp in specs if not (sp == "M3_PARQUET" and eng in ("PG17", "MYSQL84", "MARIADB123"))]',
        '    done_cells = load_completed_warm_cells(out_csv, profile, tier_rows, n_warm_reps)\n'
        '    free_gib = shutil.disk_usage(lake_root).free / (1024 ** 3)\n'
        '    print(f"  [DISK PREFLIGHT] Free space on {lake_root} = {free_gib:.2f} GiB | Already completed cells = {len(done_cells)}", flush=True)\n'
        '    for eng in ENG_ORDER:\n'
        '        eng_specs = [sp for sp in specs if not (sp == "M3_PARQUET" and eng in ("PG17", "MYSQL84", "MARIADB123")) and (eng, sp) not in done_cells]\n'
        '        if not eng_specs:\n'
        '            print(f"  [RESUME SKIP] {eng} @ {tier_rows:,} ({profile}) already verified.", flush=True)\n'
        '            continue',
        1
    )

# 2c. Cloud Phase 4 suites (no nested triple single-quotes!)
CLOUD_ADDON = r'''
# ==============================================================================
# PHASE 4 CLOUD SUITES: CLICKBENCH-10M (N=10/CELL + CPUINFO), GCS PARQUET & TUNED 100M
# ==============================================================================
def run_clickbench_10m_n10_suite(env_tag: str, machine_type: str, zone: str, cpu_model: str,
                                 lake_root: Path, out_csv: Path, n_reps: int = 10):
    print(f"\n=== [{env_tag} | CLICKBENCH-DERIVED 10M (N={n_reps} REPS/CELL) | CPU={cpu_model}] ===", flush=True)
    cb_dir = lake_root / "clickbench_10m"
    cb_dir.mkdir(parents=True, exist_ok=True)
    cb_file = cb_dir / "cb_hits_10m.csv"
    if not cb_file.exists() or cb_file.stat().st_size == 0:
        gen_cb = cb_dir / "_gen_cb10m.py"
        gen_lines = [
            "import duckdb",
            "con = duckdb.connect(':memory:')",
            "con.execute(\"SET threads=8; SET memory_limit='10GiB';\")",
            "sql = (",
            "  \"COPY (SELECT i AS event_id, 100000 + (hash(i * 3) % 500000) AS user_id, \"",
            "  \"1700000000 + (i % 864000) AS event_epoch, \"",
            "  \"CASE WHEN hash(i) % 5 = 0 THEN 'https://shop.example.com/checkout' \"",
            "  \"WHEN hash(i) % 5 = 1 THEN 'https://shop.example.com/cart' \"",
            "  \"WHEN hash(i) % 5 = 2 THEN 'https://shop.example.com/product/' || CAST(hash(i*7)%2000 AS VARCHAR) \"",
            "  \"ELSE 'https://shop.example.com/home' END AS url, \"",
            "  \"CASE WHEN i % 4 = 0 THEN 'google' WHEN i % 4 = 1 THEN 'direct' WHEN i % 4 = 2 THEN 'social' ELSE 'email' END AS referer_src, \"",
            "  \"CASE WHEN i % 3 = 0 THEN 'MOBILE' WHEN i % 3 = 1 THEN 'DESKTOP' ELSE 'TABLET' END AS device_type, \"",
            "  \"CAST(hash(i * 19) % 2 AS INT) AS is_bounce, ROUND((hash(i * 23) % 25000) / 100.0, 2) AS rev_usd \"",
            "  \"FROM generate_series(1, 10000000) t(i)) TO '/mnt/cb/cb_hits_10m.csv' (HEADER, DELIMITER ',');\"",
            ")",
            "con.execute(sql)",
        ]
        gen_cb.write_text("\n".join(gen_lines) + "\n", encoding="utf-8", newline="\n")
        sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g",
            "-v", f"{docker_mount_str(cb_dir)}:/mnt/cb", IMGS["DUCKDB"], "python3", "/mnt/cb/_gen_cb10m.py"])
        gen_cb.unlink(missing_ok=True)

    cb_qs = [
        ("CB_Q1_FILTER_ROLLUP", "SELECT COUNT(*), ROUND(SUM(s_rev),2) FROM (SELECT referer_src, device_type, COUNT(*) c, SUM(is_bounce) b, SUM(rev_usd) s_rev FROM hits WHERE event_epoch BETWEEN 1700100000 AND 1700500000 GROUP BY referer_src, device_type) t"),
        ("CB_Q2_URL_TOPK",      "SELECT COUNT(*), ROUND(SUM(avg_r),2) FROM (SELECT url, COUNT(*) AS cnt, ROUND(AVG(rev_usd),4) AS avg_r FROM hits WHERE is_bounce = 0 GROUP BY url ORDER BY cnt DESC, url ASC LIMIT 20) t"),
        ("CB_Q3_USER_FUNNEL",   "SELECT COUNT(*), ROUND(SUM(tot_rev),2) FROM (SELECT user_id, COUNT(*) AS c, SUM(rev_usd) AS tot_rev FROM hits GROUP BY user_id HAVING COUNT(*) >= 25) t"),
    ]

    for eng in ENG_ORDER:
        start_engine(eng, lake_root, profile="ENGINE_TUNED")
        try:
            t_ld = time.perf_counter()
            if eng == "PG17":
                with psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) as con:
                    con.execute("CREATE TABLE hits (event_id BIGINT, user_id BIGINT, event_epoch BIGINT, url TEXT, referer_src VARCHAR(16), device_type VARCHAR(16), is_bounce INT, rev_usd NUMERIC(18,2));")
                    con.execute("COPY hits FROM '/mnt/lake/clickbench_10m/cb_hits_10m.csv' WITH (FORMAT CSV, HEADER TRUE);")
                    con.execute("CREATE INDEX idx_hits_epoch ON hits (event_epoch); ALTER TABLE hits SET (parallel_workers = 4); ANALYZE hits; CHECKPOINT;")
                    load_s = time.perf_counter() - t_ld
                    con.execute("SET max_parallel_workers_per_gather = 4;")
                    for qid, qsql in cb_qs:
                        con.execute(qsql).fetchone()
                        ts = []
                        for rno in range(1, n_reps + 1):
                            t0 = time.perf_counter()
                            rc, rs = con.execute(qsql).fetchone()
                            el = time.perf_counter() - t0; ts.append(el)
                            append_csv(out_csv, {"vm_tag": env_tag, "machine_type": machine_type, "zone": zone, "cpu_model": cpu_model,
                                                 "engine": eng, "load_s": round(load_s, 4), "query_id": qid, "rep": rno,
                                                 "elapsed_s": round(el, 5), "rows_out": int(rc), "checksum": f"{dec2(rs):.2f}", "utc": utc_now()})
                        print(f"  [{env_tag} | CB10M | {eng:<10} | {qid}] med={statistics.median(ts):.4f}s | chk={dec2(rs):.2f}", flush=True)
            elif eng in ("MYSQL84", "MARIADB123"):
                cli = "mariadb" if eng == "MARIADB123" else "mysql"
                sh(["docker", "exec", "-i", CN_NAME, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops_bench"],
                   inp="CREATE TABLE hits (event_id BIGINT PRIMARY KEY, user_id BIGINT, event_epoch BIGINT, url VARCHAR(128), referer_src VARCHAR(16), device_type VARCHAR(16), is_bounce INT, rev_usd DECIMAL(18,2), INDEX idx_ep(event_epoch)) ENGINE=InnoDB; "
                       "LOAD DATA INFILE '/mnt/lake/clickbench_10m/cb_hits_10m.csv' INTO TABLE hits FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES; ANALYZE TABLE hits;")
                load_s = time.perf_counter() - t_ld
                with connect_mysql_host(eng) as con:
                    with con.cursor() as cur:
                        for qid, qsql in cb_qs:
                            cur.execute(qsql); cur.fetchall()
                            ts = []
                            for rno in range(1, n_reps + 1):
                                t0 = time.perf_counter()
                                cur.execute(qsql); rc, rs = cur.fetchone()
                                el = time.perf_counter() - t0; ts.append(el)
                                append_csv(out_csv, {"vm_tag": env_tag, "machine_type": machine_type, "zone": zone, "cpu_model": cpu_model,
                                                     "engine": eng, "load_s": round(load_s, 4), "query_id": qid, "rep": rno,
                                                     "elapsed_s": round(el, 5), "rows_out": int(rc), "checksum": f"{dec2(rs):.2f}", "utc": utc_now()})
                            print(f"  [{env_tag} | CB10M | {eng:<10} | {qid}] med={statistics.median(ts):.4f}s | chk={dec2(rs):.2f}", flush=True)
            elif eng == "CLICKHOUSE":
                ch_http("CREATE TABLE finops_bench.hits (event_id Int64, user_id Int64, event_epoch Int64, url String, referer_src LowCardinality(String), device_type LowCardinality(String), is_bounce Int32, rev_usd Decimal(18,2)) ENGINE=MergeTree ORDER BY (event_epoch, user_id)")
                ch_http("INSERT INTO finops_bench.hits SELECT * FROM file('lake/clickbench_10m/cb_hits_10m.csv','CSVWithNames','event_id Int64, user_id Int64, event_epoch Int64, url String, referer_src String, device_type String, is_bounce Int32, rev_usd Decimal(18,2)')")
                ch_http("OPTIMIZE TABLE finops_bench.hits FINAL")
                load_s = time.perf_counter() - t_ld
                for qid, qsql in cb_qs:
                    cq = qsql.replace("SELECT COUNT(*), ROUND(SUM(", "SELECT toString(count()), toString(round(sum(").replace("),2) FROM", "),2)) FROM").replace("FROM hits", "FROM finops_bench.hits") + " FORMAT TabSeparated"
                    ch_http(cq)
                    ts = []
                    for rno in range(1, n_reps + 1):
                        t0 = time.perf_counter()
                        rc_s, rs_s = ch_http(cq).strip().split("\t")
                        el = time.perf_counter() - t0; ts.append(el)
                        append_csv(out_csv, {"vm_tag": env_tag, "machine_type": machine_type, "zone": zone, "cpu_model": cpu_model,
                                             "engine": eng, "load_s": round(load_s, 4), "query_id": qid, "rep": rno,
                                             "elapsed_s": round(el, 5), "rows_out": int(rc_s), "checksum": f"{dec2(rs_s):.2f}", "utc": utc_now()})
                    print(f"  [{env_tag} | CB10M | {eng:<10} | {qid}] med={statistics.median(ts):.4f}s | chk={dec2(rs_s):.2f}", flush=True)
            elif eng == "DUCKDB":
                duck_rpc({
                    "op": "sql_exec",
                    "stmts": ["CREATE OR REPLACE TABLE hits AS SELECT event_id::BIGINT AS event_id, user_id::BIGINT AS user_id, event_epoch::BIGINT AS event_epoch, url::VARCHAR AS url, referer_src::VARCHAR AS referer_src, device_type::VARCHAR AS device_type, is_bounce::INT AS is_bounce, rev_usd::DECIMAL(18,2) AS rev_usd FROM read_csv('/mnt/lake/clickbench_10m/cb_hits_10m.csv', header=True);", "CHECKPOINT;"],
                    "fetch_sql": "SELECT COUNT(*), SUM(rev_usd) FROM hits"
                })
                load_s = time.perf_counter() - t_ld
                for qid, qsql in cb_qs:
                    duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": qsql})
                    ts = []
                    for rno in range(1, n_reps + 1):
                        t0 = time.perf_counter()
                        r = duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": qsql})
                        el = time.perf_counter() - t0; ts.append(el)
                        append_csv(out_csv, {"vm_tag": env_tag, "machine_type": machine_type, "zone": zone, "cpu_model": cpu_model,
                                             "engine": eng, "load_s": round(load_s, 4), "query_id": qid, "rep": rno,
                                             "elapsed_s": round(el, 5), "rows_out": r["c"], "checksum": f"{dec2(r['s']):.2f}", "utc": utc_now()})
                    print(f"  [{env_tag} | CB10M | {eng:<10} | {qid}] med={statistics.median(ts):.4f}s | chk={dec2(r['s']):.2f}", flush=True)
        finally:
            teardown_active_engine()
    write_sha256_sidecar(out_csv)

def run_gcs_parquet_retention_and_scan_suite(env_tag: str, zone: str, cpu_model: str,
                                             lake_root: Path, out_csv: Path, gcs_bucket: str):
    if not gcs_bucket:
        return
    sub, sdir, ev_j, ev_p, gt = ensure_tier_files(lake_root, 10_000_000)
    pq_file = sdir / "fact_10m_zstd.parquet"
    sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{docker_mount_str(sdir)}:/mnt/s",
        IMGS["DUCKDB"], "python3", "-c",
        "import duckdb; c=duckdb.connect(); c.execute(\"SET threads=8; COPY (SELECT * FROM read_csv('/mnt/s/fact_tx.csv', header=True)) TO '/mnt/s/fact_10m_zstd.parquet' (FORMAT PARQUET, COMPRESSION 'ZSTD');\")"])
    pq_mib = pq_file.stat().st_size / 1048576.0
    csv_mib = (sdir / "fact_tx.csv").stat().st_size / 1048576.0

    req_tok = urllib.request.Request(
        "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
        headers={"Metadata-Flavor": "Google"}
    )
    tok = json.loads(urllib.request.urlopen(req_tok, timeout=10).read().decode())["access_token"]
    obj_key = f"parquet_bench/{env_tag}_fact_10m_zstd.parquet"
    up_url = f"https://storage.googleapis.com/upload/storage/v1/b/{gcs_bucket}/o?uploadType=media&name={urllib.parse.quote(obj_key, safe='')}"

    t_up0 = time.perf_counter()
    raw_bytes = pq_file.read_bytes()
    req_up = urllib.request.Request(up_url, data=raw_bytes, method="POST",
                                    headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/octet-stream"})
    urllib.request.urlopen(req_up, timeout=300).read()
    t_upload_s = time.perf_counter() - t_up0

    dl_url = f"https://storage.googleapis.com/storage/v1/b/{gcs_bucket}/o/{urllib.parse.quote(obj_key, safe='')}?alt=media"
    dl_tmp = sdir / "_gcs_fetched.parquet"
    for rep in range(1, 6):
        dl_tmp.unlink(missing_ok=True)
        flush_os_page_cache()
        t0 = time.perf_counter()
        req_dl = urllib.request.Request(dl_url, headers={"Authorization": f"Bearer {tok}"})
        dl_bytes = urllib.request.urlopen(req_dl, timeout=300).read()
        dl_tmp.write_bytes(dl_bytes)
        t_fetch_s = time.perf_counter() - t0

        start_engine("DUCKDB", lake_root, profile="ENGINE_TUNED")
        try:
            t_q0 = time.perf_counter()
            r_gcs = duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": f"SELECT COUNT(*), SUM(amount) FROM read_parquet('/mnt/lake/{sub}/_gcs_fetched.parquet')"})
            t_q_fetched_s = time.perf_counter() - t_q0

            t_pd0 = time.perf_counter()
            r_pd = duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": f"SELECT COUNT(*), SUM(amount) FROM read_parquet('/mnt/lake/{sub}/fact_10m_zstd.parquet')"})
            t_q_local_pd_s = time.perf_counter() - t_pd0
        finally:
            teardown_active_engine()

        assert r_gcs["c"] == 10_000_000 and dec2(r_gcs["s"]) == dec2(gt["M7"]["checksum"])
        append_csv(out_csv, {
            "vm_tag": env_tag, "zone": zone, "cpu_model": cpu_model, "tier_rows": 10_000_000, "rep": rep,
            "raw_csv_mib": round(csv_mib, 2), "parquet_zstd_mib": round(pq_mib, 2),
            "gcs_upload_s": round(t_upload_s, 4), "gcs_fetch_s": round(t_fetch_s, 4),
            "duckdb_scan_after_fetch_s": round(t_q_fetched_s, 4),
            "gcs_total_cold_query_s": round(t_fetch_s + t_q_fetched_s, 4),
            "pd_parquet_direct_scan_s": round(t_q_local_pd_s, 4),
            "checksum": f"{dec2(r_pd['s']):.2f}", "utc": utc_now()
        })
        print(f"  [{env_tag} | GCS PARQUET Rep {rep}/5] Parquet={pq_mib:.1f} MiB | GCS_Fetch+Scan={t_fetch_s+t_q_fetched_s:.3f}s vs PD_Direct={t_q_local_pd_s:.3f}s", flush=True)
    dl_tmp.unlink(missing_ok=True)
    pq_file.unlink(missing_ok=True)
    write_sha256_sidecar(out_csv)

def run_tuned_mariadb_100m_e2e_fix(env_tag: str, zone: str, cpu_model: str, lake_root: Path, out_csv: Path):
    print(f"\n=== [{env_tag} | TUNED MARIADB 12.3.4 100M E2E RE-CALIBRATION] ===", flush=True)
    e2e_dir = lake_root / "e2e_100m_tuned"
    e2e_dir.mkdir(parents=True, exist_ok=True)
    gen_p = e2e_dir / "_gen100.py"
    gen100_lines = [
        "import duckdb",
        "con = duckdb.connect(':memory:')",
        "con.execute(\"SET threads=8; SET memory_limit='12GiB';\")",
        "con.execute(",
        "  \"COPY (SELECT i AS acct_id, \"",
        "  \"CASE WHEN i % 4 = 0 THEN 'APAC' WHEN i % 4 = 1 THEN 'EMEA' WHEN i % 4 = 2 THEN 'AMER' ELSE 'LATAM' END AS region_code, \"",
        "  \"CASE WHEN i % 5 = 0 THEN 'HIGH' ELSE 'STD' END AS risk_tier, \"",
        "  \"CASE WHEN i % 5 = 0 THEN 0.025 ELSE 0.010 END AS fee_mult \"",
        "  \"FROM generate_series(1, 100000) t(i)) TO '/mnt/e2e/dim100.csv' (HEADER, DELIMITER ',');\"",
        ")",
        "con.execute(",
        "  \"COPY (SELECT i AS rec_id, \"",
        "  \"CASE WHEN (i % 5) < 4 THEN 1 + (hash(i) % 20000) ELSE 20001 + (hash(i) % 80000) END AS acct_id, \"",
        "  \"ROUND(10.0 + (hash(i * 13) % 500000) / 100.0, 2) AS amount, \"",
        "  \"CAST(hash(i * 31) % 100 AS INT) AS dirty_bucket, \"",
        "  \"'ID-' || CAST(1000000000 + (hash(i * 17) % 8999999999) AS VARCHAR) AS national_id \"",
        "  \"FROM generate_series(1, 100000000) t(i)) TO '/mnt/e2e/raw100.csv' (HEADER, DELIMITER ',');\"",
        ")",
    ]
    gen_p.write_text("\n".join(gen100_lines) + "\n", encoding="utf-8", newline="\n")
    sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g",
        "-v", f"{docker_mount_str(e2e_dir)}:/mnt/e2e", IMGS["DUCKDB"], "python3", "/mnt/e2e/_gen100.py"])
    gen_p.unlink(missing_ok=True)

    for rep in (1, 2):
        flush_os_page_cache()
        start_engine("MARIADB123", lake_root, profile="ENGINE_TUNED")
        try:
            t0 = time.perf_counter()
            sh(["docker", "exec", "-i", CN_NAME, "mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops_bench"],
               inp="CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), fee_mult DECIMAL(18,4)) ENGINE=InnoDB; "
                   "LOAD DATA INFILE '/mnt/lake/e2e_100m_tuned/dim100.csv' INTO TABLE dim_acct FIELDS TERMINATED BY ',' IGNORE 1 LINES; "
                   "CREATE TABLE raw_tx (rec_id BIGINT, acct_id BIGINT, amount DECIMAL(18,2), dirty_bucket INT, national_id VARCHAR(64)) ENGINE=InnoDB; "
                   "LOAD DATA INFILE '/mnt/lake/e2e_100m_tuned/raw100.csv' INTO TABLE raw_tx FIELDS TERMINATED BY ',' IGNORE 1 LINES;")
            t1 = time.perf_counter()
            sh(["docker", "exec", "-i", CN_NAME, "mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops_bench"],
               inp="SET SESSION innodb_sort_buffer_size=67108864; SET SESSION sort_buffer_size=67108864; "
                   "CREATE TABLE clean_tx (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), pii_hash CHAR(64)) ENGINE=InnoDB "
                   "AS SELECT rec_id, acct_id, amount, CAST(SHA2(national_id, 256) AS CHAR(64)) AS pii_hash FROM raw_tx WHERE dirty_bucket >= 5 ORDER BY NULL; "
                   "DROP TABLE raw_tx; CREATE INDEX idx_acct ON clean_tx (acct_id); ANALYZE TABLE dim_acct, clean_tx;")
            t2 = time.perf_counter()
            ro = sh(["docker", "exec", CN_NAME, "mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops_bench", "-Nse",
                     "SELECT CONCAT(COUNT(*), '|', ROUND(SUM(c.amount * (1.0 + d.fee_mult)), 2)) FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id;"]).stdout.strip().split("|")
            cnt, csum = int(ro[0]), ro[1]
            t3 = time.perf_counter()
            sh(["docker", "exec", CN_NAME, "mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Nse", "SET GLOBAL innodb_max_dirty_pages_pct = 0;"])
            for _ in range(120):
                dp = int(sh(["docker", "exec", CN_NAME, "mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Nse", "SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_pages_dirty';"]).stdout.split()[-1])
                if dp < 64:
                    break
                time.sleep(1)
            t4 = time.perf_counter()
            assert csum == "241513588276.48", f"MariaDB 100M E2E checksum mismatch: {csum}"
            append_csv(out_csv, {
                "vm_tag": env_tag, "zone": zone, "cpu_model": cpu_model, "profile": "ENGINE_TUNED_4G_REDO_64M_SORT",
                "scale_rows": 100_000_000, "engine": "MARIADB123", "rep": rep,
                "s1_load_s": round(t1 - t0, 4), "s2_cleanse_idx_s": round(t2 - t1, 4),
                "s3_join_agg_s": round(t3 - t2, 4), "s4_persist_ckpt_s": round(t4 - t3, 4),
                "e2e_total_s": round(t4 - t0, 4), "rows_clean": cnt, "checksum": csum, "utc": utc_now()
            })
            print(f"  [{env_tag} | TUNED MARIADB 100M E2E Rep {rep}/2] Total={t4-t0:.2f}s (S1={t1-t0:.1f}s, S2={t2-t1:.1f}s, S3={t3-t2:.1f}s, S4={t4-t3:.1f}s) | chk={csum}", flush=True)
        finally:
            teardown_active_engine()
    shutil.rmtree(e2e_dir, ignore_errors=True)
    write_sha256_sidecar(out_csv)
'''

if "def run_clickbench_10m_n10_suite(" not in txt:
    txt = txt.replace("def main():", CLOUD_ADDON + "\ndef main():", 1)

if '--machine-type' not in txt:
    txt = txt.replace(
        '    ap.add_argument("--out-dir",',
        '    ap.add_argument("--machine-type", default="local-workstation")\n'
        '    ap.add_argument("--zone", default="local")\n'
        '    ap.add_argument("--cloud-role", default="full_calib")\n'
        '    ap.add_argument("--gcs-bucket", default="")\n'
        '    ap.add_argument("--out-dir",',
        1
    )

CLOUD_MAIN_HOOK = '''
    if args.mode == "cloud_vm":
        tag = args.env_tag
        cb_csv   = out_dir / f"telemetry_rev_cloud_clickbench10m_n10_{tag}.csv"
        warm_csv = out_dir / f"telemetry_rev_cloud_warm_daemon_{tag}.csv"
        tpch_csv = out_dir / f"telemetry_rev_cloud_warm_tpch_sf1_{tag}.csv"
        tune_csv = out_dir / f"telemetry_rev_cloud_uniform65_vs_tuned_{tag}.csv"
        conc_csv = out_dir / f"telemetry_rev_cloud_concurrency_10m_{tag}.csv"
        gcs_csv  = out_dir / f"telemetry_rev_cloud_gcs_parquet_10m_{tag}.csv"
        m4_csv   = out_dir / f"telemetry_rev_cloud_fullddl_m4_10m_100m_{tag}.csv"
        ma_csv   = out_dir / f"telemetry_rev_cloud_tuned_mariadb_100m_e2e_{tag}.csv"

        all_specs_500k = ["M1_BASE", "M1_OPT", "M2_BASE", "M2_OPT", "M3_BASE", "M3_OPT", "M3_PARQUET",
                          "M4_BASE", "M4_OPT", "M5_BASE", "M5_OPT", "M6_BASE", "M6_OPT", "M7_BASE", "M7_OPT"]
        ms_specs = ["M1_OPT", "M2_OPT", "M3_OPT", "M3_PARQUET", "M4_BASE", "M4_OPT",
                    "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]
        ms_50m   = ["M1_OPT", "M2_OPT", "M3_OPT", "M3_PARQUET", "M4_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]

        # Every cloud VM runs N=10 ClickBench-10M with CPU platform capture (Table 7B CI + multi-instance)
        run_clickbench_10m_n10_suite(tag, args.machine_type, args.zone, cpu_mod, lake_root, cb_csv, n_reps=10)
        shutil.rmtree(lake_root / "clickbench_10m", ignore_errors=True)

        if args.cloud_role in ("full_calib", "n2_calib"):
            run_warm_tier_suite(tag, cpu_mod, lake_root, warm_csv, 500_000, all_specs_500k, n_warm_reps=3)
            run_warm_tier_suite(tag, cpu_mod, lake_root, warm_csv, 1_000_000, ms_specs, n_warm_reps=3)
            run_warm_tier_suite(tag, cpu_mod, lake_root, warm_csv, 10_000_000, ms_specs, n_warm_reps=3)
            if args.gcs_bucket:
                run_gcs_parquet_retention_and_scan_suite(tag, args.zone, cpu_mod, lake_root, gcs_csv, args.gcs_bucket)
            tune_specs = ["M2_OPT", "M4_OPT", "M5_OPT", "M6_OPT"]
            run_warm_tier_suite(tag, cpu_mod, lake_root, tune_csv, 10_000_000, tune_specs, n_warm_reps=3, profile="UNIFORM_65PCT", maria_order_null=False)
            run_warm_tier_suite(tag, cpu_mod, lake_root, tune_csv, 10_000_000, tune_specs, n_warm_reps=3, profile="ENGINE_TUNED", maria_order_null=True)
            run_same_scale_10m_concurrency(tag, cpu_mod, lake_root, conc_csv)
            for fn in ("fact_tx.csv", "dirty_src.csv", "events.jsonl", "events.parquet"):
                (lake_root / "scale_10000000" / fn).unlink(missing_ok=True)
            run_warm_tpch_sf1_suite(tag, cpu_mod, lake_root, tpch_csv, n_warm_reps=3)
            shutil.rmtree(lake_root / "tpch_sf1", ignore_errors=True)
            run_warm_tier_suite(tag, cpu_mod, lake_root, warm_csv, 50_000_000, ms_50m, n_warm_reps=3, cleanup_csv_after=True)

        if args.cloud_role == "heavy_100m_fix":
            run_scalable_full_ddl_m4_ablation(tag, cpu_mod, lake_root, m4_csv, nrows=10_000_000, chunk_sz=100_000)
            run_scalable_full_ddl_m4_ablation(tag, cpu_mod, lake_root, m4_csv, nrows=100_000_000, chunk_sz=500_000)
            run_tuned_mariadb_100m_e2e_fix(tag, args.zone, cpu_mod, lake_root, ma_csv)

        print(f"[CLOUD_VM {tag} COMPLETED] All assigned suites & SHA-256 sidecars finished!", flush=True)
'''

if 'if args.mode == "cloud_vm":' not in txt:
    txt = txt.replace('if __name__ == "__main__":', CLOUD_MAIN_HOOK + '\nif __name__ == "__main__":', 1)

ast.parse(txt, filename=str(WP))
WP.write_text(txt, encoding="utf-8", newline="\n")
print("[WORKER FINALIZED & AST VERIFIED] Resume guard, WSL2 fstrim, and cloud_vm mode ready.")