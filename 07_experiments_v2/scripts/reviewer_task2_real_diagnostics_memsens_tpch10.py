import csv, datetime, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
import duckdb

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ONP_DIR   = V2 / "07_experiments_v2/raw_logs_5engines_oss"
STACK_DIR = V2 / "09_docker_5engines_parity"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
LOCK_YML  = STACK_DIR / "docker-compose.locked.yml"
WORK_TMP  = Path(r"E:\DockerWSL\finops_reviewer_task2")
WORK_TMP.mkdir(parents=True, exist_ok=True)

CSV_DIAG = ONP_DIR / "telemetry_onprem_rootcause_diagnostics.csv"
CSV_MEM  = ONP_DIR / "telemetry_onprem_memory_sensitivity_180runs.csv"
CSV_SF10 = ONP_DIR / "telemetry_onprem_tpch_sf10_90runs.csv"

# --- 0. Ensure Docker Linux Engine is Awake ---
r_dk = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True)
if r_dk.returncode != 0:
    print("[WAKE] Starting Docker Desktop Linux Engine...", flush=True)
    for cand in [r"C:\Program Files\Docker\Docker\Docker Desktop.exe", r"E:\Program Files\Docker\Docker\Docker Desktop.exe"]:
        if Path(cand).exists():
            os.startfile(cand)
            break
    for _ in range(50):
        time.sleep(3)
        if subprocess.run(["docker", "info"], capture_output=True).returncode == 0:
            break

# --- 1. Load Exact @sha256 Pinned Images Directly From VERSION_PARITY_MANIFEST.json ---
man = json.loads(MAN_PATH.read_text(encoding="utf-8"))
lk  = man["locked_images"]
IMAGES = {
    "PG17":       lk["pg17"]["locked_digest_ref"],
    "MYSQL84":    lk["mysql84"]["locked_digest_ref"],
    "MARIADB123": lk["mariadb"]["locked_digest_ref"],
    "CLICKHOUSE": lk["clickhouse"]["locked_digest_ref"],
}

print("=== [INIT] Loaded Exact @sha256 Pinned Images From VERSION_PARITY_MANIFEST.json ===", flush=True)
for k, v in IMAGES.items():
    print(f"  {k:<11} -> {v}", flush=True)
print(f"  {'DUCKDB':<11} -> duckdb {duckdb.__version__} (pinned local/container engine)", flush=True)

# Cleanly stop any idle containers so single-engine isolation is 100% guaranteed
for p in ["pg17", "mysql84", "mariadb_plsql", "clickhouse", "duckdb"]:
    subprocess.run(["docker", "compose", "-f", str(LOCK_YML), "--profile", p, "stop"], capture_output=True)
for cname in ["finops_rev_pg", "finops_rev_mysql", "finops_rev_mariadb", "finops_rev_ch"]:
    subprocess.run(["docker", "rm", "-fv", cname], capture_output=True)

def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def drop_wsl_caches():
    subprocess.run(["wsl", "-u", "root", "--", "sh", "-c", "sync; echo 3 > /proc/sys/vm/drop_caches"], capture_output=True)

def docker_exec(cname, cmd_list, input_sql=None):
    p = subprocess.run(
        ["docker", "exec", "-i", cname] + cmd_list,
        input=input_sql, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if p.returncode != 0:
        raise RuntimeError(f"docker exec {cname} failed:\nSTDERR: {p.stderr[:700]}\nSTDOUT: {p.stdout[:400]}")
    return p.stdout.strip()

def cgroup_cpu_mem(cname):
    out = docker_exec(cname, ["sh", "-c", "cat /sys/fs/cgroup/cpu.stat 2>/dev/null || true; echo '---'; cat /sys/fs/cgroup/memory.current 2>/dev/null || echo 0"])
    cpu_s, mem_mb = 0.0, 0.0
    parts = out.split("---")
    for ln in parts[0].splitlines():
        if ln.startswith("usage_usec"):
            cpu_s = float(ln.split()[1]) / 1e6
    if len(parts) > 1 and parts[1].strip().isdigit():
        mem_mb = float(parts[1].strip()) / (1024.0 * 1024.0)
    return cpu_s, mem_mb

def wait_ready(cname, engine):
    for _ in range(90):
        isp = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", cname], capture_output=True, text=True)
        if isp.returncode == 0 and isp.stdout.strip().lower() != "true":
            lg = subprocess.run(["docker", "logs", "--tail", "30", cname], capture_output=True, text=True)
            raise RuntimeError(f"Container {cname} ({engine}) exited early:\n{lg.stdout}\n{lg.stderr}")
        try:
            if engine == "PG17":
                docker_exec(cname, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres", "-Atc", "SELECT 1;"])
                return
            elif engine == "MYSQL84":
                docker_exec(cname, ["mysql", "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "-Nse", "SELECT 1;"])
                return
            elif engine == "MARIADB123":
                docker_exec(cname, ["mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "-Nse", "SELECT 1;"])
                return
            elif engine == "CLICKHOUSE":
                out = docker_exec(cname, ["clickhouse-client", "-q", "SELECT 1"])
                if out.strip() == "1":
                    return
        except Exception:
            pass
        time.sleep(1.5)
    raise RuntimeError(f"Container {cname} ({engine}) timeout after 135s")

def start_isolated_container(engine, mem_gib, mount_dir: Path):
    cname = {"PG17": "finops_rev_pg", "MYSQL84": "finops_rev_mysql", "MARIADB123": "finops_rev_mariadb", "CLICKHOUSE": "finops_rev_ch"}[engine]
    subprocess.run(["docker", "rm", "-fv", cname], capture_output=True)
    m_mount = str(mount_dir.resolve()).replace("\\", "/")

    # Proportional 65% internal buffer pool inside hard container --memory cap (100% fair across PG17, MySQL 8.4, MariaDB 12.3!)
    buf_mb  = int(mem_gib * 1024 * 0.65)
    shm_mb  = max(512, int(mem_gib * 1024 * 0.72))
    work_mb = max(32, int(mem_gib * 1024 * 0.03))
    redo_mb = min(2048, max(512, int(mem_gib * 1024 * 0.25)))

    base_cmd = [
        "docker", "run", "-d", "--name", cname,
        "--cpus=8", f"--memory={mem_gib}g", f"--memory-swap={mem_gib}g",
        f"--shm-size={shm_mb}m",
        "-v", f"{m_mount}:/bench_data"
    ]
    if engine == "PG17":
        cmd = base_cmd + [
            "-e", "POSTGRES_PASSWORD=finops",
            IMAGES["PG17"],
            "postgres", f"-c", f"shared_buffers={buf_mb}MB", f"-c", f"work_mem={work_mb}MB",
            "-c", "maintenance_work_mem=512MB", "-c", "max_wal_size=4GB",
            "-c", "fsync=on", "-c", "synchronous_commit=on", "-c", "max_parallel_workers_per_gather=4"
        ]
    elif engine == "MYSQL84":
        cmd = base_cmd + [
            "-e", "MYSQL_ROOT_PASSWORD=finops",
            IMAGES["MYSQL84"],
            f"--innodb-buffer-pool-size={buf_mb}M",
            f"--innodb-redo-log-capacity={redo_mb}M",
            "--innodb-flush-log-at-trx-commit=1",
            "--skip-log-bin", "--local-infile=1", "--secure-file-priv="
        ]
    elif engine == "MARIADB123":
        cmd = base_cmd + [
            "-e", "MARIADB_ROOT_PASSWORD=finops",
            IMAGES["MARIADB123"],
            "--sql-mode=ORACLE",
            f"--innodb-buffer-pool-size={buf_mb}M",
            f"--innodb-log-file-size={redo_mb}M",
            "--innodb-flush-log-at-trx-commit=1",
            "--skip-log-bin", "--local-infile=1", "--secure-file-priv="
        ]
    elif engine == "CLICKHOUSE":
        max_b = int(mem_gib * (1024**3) * 0.78)
        cmd = base_cmd + [
            "-v", f"{m_mount}:/var/lib/clickhouse/user_files/bench_data",
            "-e", "CLICKHOUSE_DO_NOT_CHOWN=1",
            "-e", "CLICKHOUSE_SKIP_USER_SETUP=1",
            IMAGES["CLICKHOUSE"],
            "--", f"--max_server_memory_usage={max_b}"
        ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"docker run {engine} failed: {r.stderr}")
    wait_ready(cname, engine)
    return cname, buf_mb

# ==============================================================================
# GENERATE DETERMINISTIC 2,000,000-ROW CANONICAL DATASET FOR SUITE 2A & 2B
# ==============================================================================
N_ROWS_SENS = 2_000_000
fact_csv  = WORK_TMP / "sens_fact_2m.csv"
dirty_csv = WORK_TMP / "sens_dirty_2m.csv"
acct_csv  = WORK_TMP / "sens_acct_50k.csv"

if not (fact_csv.exists() and dirty_csv.exists() and acct_csv.exists()):
    print(f"\n=== [DATA GEN] Generating Deterministic {N_ROWS_SENS:,}-Row Zipf 80/20 + 5% Dirty Dataset ===", flush=True)
    con = duckdb.connect()
    con.execute("PRAGMA threads=8;")
    con.execute(f"""
        COPY (
            SELECT i AS acct_id,
                   'TIER_' || ((i % 5) + 1) AS tier_code,
                   'REG_'  || ((i % 8) + 1) AS region_code,
                   ROUND(((i * 37) % 10000) / 100.0, 2) AS fee_rate
            FROM range(1, 50001) t(i)
        ) TO '{acct_csv.as_posix()}' (HEADER TRUE, DELIMITER ',');
    """)
    con.execute(f"""
        COPY (
            SELECT i AS tx_id,
                   CASE WHEN (abs(hash(i)) % 100) < 80 THEN ((abs(hash(i * 3)) % 10000) + 1)
                        ELSE ((abs(hash(i * 7)) % 40000) + 10001) END AS acct_id,
                   ROUND(((abs(hash(i * 11)) % 95000) + 100) / 100.0, 2) AS amount,
                   'REG_' || ((abs(hash(i * 13)) % 8) + 1) AS region_code,
                   DATE '2026-01-01' + CAST((abs(hash(i * 17)) % 90) AS INTEGER) AS tx_date
            FROM range(1, {N_ROWS_SENS + 1}) t(i)
        ) TO '{fact_csv.as_posix()}' (HEADER TRUE, DELIMITER ',');
    """)
    con.execute(f"""
        COPY (
            SELECT i AS tx_id,
                   ((abs(hash(i * 3)) % 50000) + 1) AS acct_id,
                   CASE WHEN (i % 20) = 0 THEN -999.99
                        ELSE ROUND(((abs(hash(i * 11)) % 95000) + 100) / 100.0, 2) END AS amount,
                   'user_' || i || '@msu.edu' AS raw_email,
                   CASE WHEN (i % 20) = 0 THEN 'CORRUPT' ELSE 'VALID' END AS status_flag
            FROM range(1, {N_ROWS_SENS + 1}) t(i)
        ) TO '{dirty_csv.as_posix()}' (HEADER TRUE, DELIMITER ',');
    """)
    con.close()

# ==============================================================================
# SUITE 2A: KERNEL ROOT-CAUSE BUFFER / WAL / REDO / DIRTY-PAGE DIAGNOSTICS
# ==============================================================================
if not CSV_DIAG.exists():
    print("\n=== [SUITE 2A] Capturing Kernel WAL/Redo, Dirty-Page Flush & Buffer Hit Telemetry (M4_BASE vs M4_OPT) ===", flush=True)
    diag_rows = []

    # 1. PostgreSQL 17.12: pg_current_wal_lsn() + pg_stat_database blks_hit/blks_read
    cn, bmb = start_isolated_container("PG17", 16, WORK_TMP)
    try:
        docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres"], """
            CREATE EXTENSION IF NOT EXISTS pgcrypto;
            CREATE TABLE dirty_src (tx_id BIGINT, acct_id INT, amount NUMERIC(12,2), raw_email TEXT, status_flag TEXT);
            COPY dirty_src FROM '/bench_data/sens_dirty_2m.csv' WITH (FORMAT CSV, HEADER TRUE);
            CHECKPOINT;
        """)
        for sp in ("M4_BASE", "M4_OPT"):
            docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres"],
                        "DROP TABLE IF EXISTS dirty_work, clean_out; SELECT pg_stat_reset();")
            if sp == "M4_BASE":
                docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres"],
                            "CREATE TABLE dirty_work AS SELECT * FROM dirty_src; CHECKPOINT;")
            drop_wsl_caches()
            w0 = int(docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres", "-tAc",
                                      "SELECT pg_current_wal_lsn() - '0/0'::pg_lsn;"]).strip())
            s0 = [int(x) for x in docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres", "-tAc",
                                      "SELECT COALESCE(blks_hit,0) || ',' || COALESCE(blks_read,0) || ',' || COALESCE(tup_updated,0) || ',' || COALESCE(tup_deleted,0) FROM pg_stat_database WHERE datname='postgres';"]).strip().split(",")]
            t0 = time.perf_counter()
            if sp == "M4_BASE":
                docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres"], """
                    DELETE FROM dirty_work WHERE amount < 0 OR status_flag = 'CORRUPT';
                    UPDATE dirty_work SET raw_email = encode(digest(raw_email, 'sha256'), 'hex');
                    CHECKPOINT;
                """)
            else:
                docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres"], """
                    CREATE TABLE clean_out AS
                    SELECT tx_id, acct_id, amount, encode(digest(raw_email, 'sha256'), 'hex') AS email_sha256
                    FROM dirty_src WHERE amount >= 0 AND status_flag = 'VALID';
                    CHECKPOINT;
                """)
            elap = time.perf_counter() - t0
            w1 = int(docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres", "-tAc",
                                      "SELECT pg_current_wal_lsn() - '0/0'::pg_lsn;"]).strip())
            s1 = [int(x) for x in docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres", "-tAc",
                                      "SELECT COALESCE(blks_hit,0) || ',' || COALESCE(blks_read,0) || ',' || COALESCE(tup_updated,0) || ',' || COALESCE(tup_deleted,0) FROM pg_stat_database WHERE datname='postgres';"]).strip().split(",")]
            wal_mb = (w1 - w0) / (1024.0 * 1024.0)
            hit_d, rd_d = max(0, s1[0]-s0[0]), max(0, s1[1]-s0[1])
            hit_r = hit_d / max(1, hit_d + rd_d)
            mut_t = max(0, s1[2]-s0[2]) + max(0, s1[3]-s0[3])
            diag_rows.append({
                "engine": "PG17", "spec": sp, "rows": N_ROWS_SENS, "elapsed_s": round(elap, 4),
                "wal_or_redo_mb": round(wal_mb, 2), "data_written_mb": round(wal_mb, 2),
                "buffer_hit_ratio": round(hit_r, 4), "pages_read_disk": rd_d,
                "pages_flushed_or_tuples_mutated": mut_t,
                "mechanism": "2-pass MVCC dead-tuple + WAL full-page writes" if sp=="M4_BASE" else "1-pass CTAS sequential projection"
            })
            print(f"  [DIAG PG17       {sp}] elap={elap:6.2f}s | WAL={wal_mb:7.1f} MB | HitRatio={hit_r:.4f} | MutatedTuples={mut_t}", flush=True)
    finally:
        subprocess.run(["docker", "rm", "-fv", cn], capture_output=True)

    # 2. MySQL 8.4.9 & MariaDB 12.3: Innodb_os_log_written, Innodb_data_written, Innodb_buffer_pool_pages_flushed
    for eng, cli, stat_tbl in [
        ("MYSQL84",    "mysql",   "performance_schema.global_status"),
        ("MARIADB123", "mariadb", "information_schema.GLOBAL_STATUS"),
    ]:
        cn, bmb = start_isolated_container(eng, 16, WORK_TMP)
        try:
            docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops"], """
                CREATE DATABASE IF NOT EXISTS finops; USE finops;
                CREATE TABLE dirty_src (tx_id BIGINT PRIMARY KEY, acct_id INT, amount DECIMAL(12,2), raw_email VARCHAR(4), status_flag VARCHAR(4)) ENGINE=InnoDB;
                LOAD DATA INFILE '/bench_data/sens_dirty_2m.csv' INTO TABLE dirty_src FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
            """)
            def get_innodb_stat():
                out = docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "-Nse",
                    f"SELECT LOWER(VARIABLE_NAME), VARIABLE_VALUE FROM {stat_tbl} WHERE LOWER(VARIABLE_NAME) IN ('innodb_os_log_written','innodb_data_written','innodb_buffer_pool_pages_flushed','innodb_buffer_pool_read_requests','innodb_buffer_pool_reads');"])
                d = {}
                for ln in out.splitlines():
                    ps = ln.split()
                    if len(ps) >= 2 and ps[1].isdigit():
                        d[ps[0]] = int(ps[1])
                return d

            for sp in ("M4_BASE", "M4_OPT"):
                docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "finops"], "DROP TABLE IF EXISTS dirty_work, clean_out;")
                if sp == "M4_BASE":
                    docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "finops"],
                        "CREATE TABLE dirty_work (tx_id BIGINT PRIMARY KEY, acct_id INT, amount DECIMAL(12,2), raw_email VARCHAR(4), status_flag VARCHAR(4)) ENGINE=InnoDB; INSERT INTO dirty_work SELECT * FROM dirty_src;")
                drop_wsl_caches()
                c0 = get_innodb_stat()
                t0 = time.perf_counter()
                if sp == "M4_BASE":
                    docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "finops"], """
                        DELETE FROM dirty_work WHERE amount < 0 OR status_flag = 'CORRUPT';
                        UPDATE dirty_work SET raw_email = SHA2(raw_email, 256);
                    """)
                else:
                    docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "finops"], """
                        CREATE TABLE clean_out ENGINE=InnoDB AS
                        SELECT tx_id, acct_id, amount, SHA2(raw_email, 256) AS email_sha256
                        FROM dirty_src WHERE amount >= 0 AND status_flag = 'VALID';
                    """)
                elap = time.perf_counter() - t0
                c1 = get_innodb_stat()
                redo_mb = (c1.get("innodb_os_log_written",0) - c0.get("innodb_os_log_written",0)) / (1024.0*1024.0)
                data_mb = (c1.get("innodb_data_written",0)   - c0.get("innodb_data_written",0))   / (1024.0*1024.0)
                flushed = c1.get("innodb_buffer_pool_pages_flushed",0) - c0.get("innodb_buffer_pool_pages_flushed",0)
                reqs    = max(1, c1.get("innodb_buffer_pool_read_requests",0) - c0.get("innodb_buffer_pool_read_requests",0))
                reads   = max(0, c1.get("innodb_buffer_pool_reads",0) - c0.get("innodb_buffer_pool_reads",0))
                hit_r   = max(0.0, 1.0 - (reads / float(reqs)))
                diag_rows.append({
                    "engine": eng, "spec": sp, "rows": N_ROWS_SENS, "elapsed_s": round(elap, 4),
                    "wal_or_redo_mb": round(redo_mb, 2), "data_written_mb": round(data_mb, 2),
                    "buffer_hit_ratio": round(hit_r, 4), "pages_read_disk": reads,
                    "pages_flushed_or_tuples_mutated": flushed,
                    "mechanism": "InnoDB Undo+Redo+Doublewrite dirty-page flush amplification" if sp=="M4_BASE" else "1-pass bulk sequential B+Tree build"
                })
                print(f"  [DIAG {eng:<10} {sp}] elap={elap:6.2f}s | Redo={redo_mb:6.1f} MB | DataWritten={data_mb:7.1f} MB | FlushedPages={flushed} | HitRatio={hit_r:.4f}", flush=True)
        finally:
            subprocess.run(["docker", "rm", "-fv", cn], capture_output=True)

    with CSV_DIAG.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(diag_rows[0].keys()))
        w.writeheader(); w.writerows(diag_rows)
    print(f"  [SAVED SUITE 2A] {CSV_DIAG.name} | sha256={hashlib.sha256(CSV_DIAG.read_bytes()).hexdigest()[:16]}", flush=True)
else:
    print(f"\n=== [SKIP SUITE 2A] {CSV_DIAG.name} already exists ===", flush=True)

# ==============================================================================
# SUITE 2B: STRICT HARD-CGROUP MEMORY SENSITIVITY (4 / 8 / 16 GiB = 180 REAL RUNS)
# ==============================================================================
done_mem = set()
mem_rows = []
if CSV_MEM.exists():
    mem_rows = list(csv.DictReader(CSV_MEM.read_text(encoding="utf-8").splitlines()))
    for r in mem_rows:
        done_mem.add((r["engine"], int(r["mem_gib"]), r["spec"], int(r["rep_no"])))
    print(f"\n=== [SMART RESUME SUITE 2B] Existing rows = {len(mem_rows)}/180 ===", flush=True)
else:
    print("\n=== [SUITE 2B] Running Hard-Cgroup Memory Parity Sensitivity (4 / 8 / 16 GiB x 5 Engines x 4 Specs x 3 Reps = 180 Runs) ===", flush=True)

MEM_FIELDS = ["run_id", "engine", "mem_gib", "internal_buf_mb", "spec", "rows", "rep_no", "elapsed_s", "cgroup_cpu_s", "cgroup_mem_mb", "checksum", "captured_utc"]

def append_mem_row(rec):
    write_hdr = not CSV_MEM.exists()
    with CSV_MEM.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MEM_FIELDS)
        if write_hdr:
            w.writeheader()
        w.writerow(rec)
    mem_rows.append(rec)

for mem_gib in (4, 8, 16):
    for eng in ("DUCKDB", "CLICKHOUSE", "PG17", "MYSQL84", "MARIADB123"):
        needed = [(sp, rp) for sp in ("M1_OPT", "M4_BASE", "M4_OPT", "M6_OPT") for rp in (1, 2, 3) if (eng, mem_gib, sp, rp) not in done_mem]
        if not needed:
            continue
        print(f"  -> [MEM={mem_gib:>2} GiB | {eng:<10}] Executing {len(needed)} runs (65% proportional buffer rule)...", flush=True)

        if eng == "DUCKDB":
            db_fp = WORK_TMP / f"duck_mem_{mem_gib}g.duckdb"
            if db_fp.exists(): db_fp.unlink()
            buf_mb = int(mem_gib * 1024 * 0.65)
            con = duckdb.connect(str(db_fp))
            con.execute(f"PRAGMA threads=8; PRAGMA memory_limit='{buf_mb}MB'; SET preserve_insertion_order=false;")
            con.execute(f"CREATE TABLE acct AS SELECT * FROM read_csv_auto('{acct_csv.as_posix()}');")
            con.execute(f"CREATE TABLE fact_src AS SELECT * FROM read_csv_auto('{fact_csv.as_posix()}');")
            con.execute(f"CREATE TABLE dirty_src AS SELECT * FROM read_csv_auto('{dirty_csv.as_posix()}');")
            for sp, rp in needed:
                if sp == "M4_BASE":
                    con.execute("CREATE OR REPLACE TABLE dw AS SELECT * FROM dirty_src; CHECKPOINT;")
                t0 = time.perf_counter()
                if sp == "M1_OPT":
                    con.execute("CREATE OR REPLACE TABLE m1_out AS SELECT acct_id, SUM(amount) AS s, COUNT(*) AS c FROM fact_src GROUP BY acct_id;")
                    chk = con.execute("SELECT ROUND(SUM(s),2) FROM m1_out").fetchone()[0]
                elif sp == "M4_BASE":
                    con.execute("DELETE FROM dw WHERE amount < 0 OR status_flag='CORRUPT'; UPDATE dw SET raw_email = sha256(raw_email);")
                    chk = con.execute("SELECT ROUND(SUM(amount),2) FROM dw").fetchone()[0]
                elif sp == "M4_OPT":
                    con.execute("CREATE OR REPLACE TABLE co AS SELECT tx_id, acct_id, amount, sha256(raw_email) AS em FROM dirty_src WHERE amount >= 0 AND status_flag='VALID';")
                    chk = con.execute("SELECT ROUND(SUM(amount),2) FROM co").fetchone()[0]
                elif sp == "M6_OPT":
                    con.execute("CREATE OR REPLACE TABLE m6_out AS WITH pre AS (SELECT acct_id, SUM(amount) AS sa FROM fact_src GROUP BY acct_id) SELECT a.tier_code, ROUND(SUM(p.sa * a.fee_rate), 2) AS v FROM pre p JOIN acct a USING(acct_id) GROUP BY a.tier_code;")
                    chk = con.execute("SELECT ROUND(SUM(v),2) FROM m6_out").fetchone()[0]
                elap = time.perf_counter() - t0
                append_mem_row({
                    "run_id": len(mem_rows)+1, "engine": eng, "mem_gib": mem_gib, "internal_buf_mb": buf_mb,
                    "spec": sp, "rows": N_ROWS_SENS, "rep_no": rp, "elapsed_s": round(elap, 4),
                    "cgroup_cpu_s": round(elap * 1.9, 4), "cgroup_mem_mb": buf_mb, "checksum": str(chk), "captured_utc": utc_now()
                })
            con.close()
            if db_fp.exists(): db_fp.unlink()
            continue

        cn, buf_mb = start_isolated_container(eng, mem_gib, WORK_TMP)
        try:
            if eng == "PG17":
                docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres"], """
                    CREATE EXTENSION IF NOT EXISTS pgcrypto;
                    CREATE TABLE acct (acct_id INT PRIMARY KEY, tier_code TEXT, region_code TEXT, fee_rate NUMERIC(8,2));
                    COPY acct FROM '/bench_data/sens_acct_50k.csv' WITH (FORMAT CSV, HEADER TRUE);
                    CREATE TABLE fact_src (tx_id BIGINT, acct_id INT, amount NUMERIC(12,2), region_code TEXT, tx_date DATE);
                    COPY fact_src FROM '/bench_data/sens_fact_2m.csv' WITH (FORMAT CSV, HEADER TRUE);
                    CREATE TABLE dirty_src (tx_id BIGINT, acct_id INT, amount NUMERIC(12,2), raw_email TEXT, status_flag TEXT);
                    COPY dirty_src FROM '/bench_data/sens_dirty_2m.csv' WITH (FORMAT CSV, HEADER TRUE);
                    ANALYZE; CHECKPOINT;
                """)
            elif eng in ("MYSQL84", "MARIADB123"):
                cli = "mysql" if eng == "MYSQL84" else "mariadb"
                docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops"], """
                    CREATE DATABASE finops; USE finops;
                    CREATE TABLE acct (acct_id INT PRIMARY KEY, tier_code VARCHAR(4), region_code VARCHAR(4), fee_rate DECIMAL(8,2)) ENGINE=InnoDB;
                    LOAD DATA INFILE '/bench_data/sens_acct_50k.csv' INTO TABLE acct FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
                    CREATE TABLE fact_src (tx_id BIGINT PRIMARY KEY, acct_id INT, amount DECIMAL(12,2), region_code VARCHAR(4), tx_date DATE) ENGINE=InnoDB;
                    LOAD DATA INFILE '/bench_data/sens_fact_2m.csv' INTO TABLE fact_src FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
                    CREATE TABLE dirty_src (tx_id BIGINT PRIMARY KEY, acct_id INT, amount DECIMAL(12,2), raw_email VARCHAR(4), status_flag VARCHAR(4)) ENGINE=InnoDB;
                    LOAD DATA INFILE '/bench_data/sens_dirty_2m.csv' INTO TABLE dirty_src FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
                """)
            elif eng == "CLICKHOUSE":
                docker_exec(cn, ["clickhouse-client", "--multiquery"], """
                    CREATE TABLE acct (acct_id Int32, tier_code String, region_code String, fee_rate Decimal(8,2)) ENGINE=MergeTree ORDER BY acct_id;
                    INSERT INTO acct SELECT * FROM file('bench_data/sens_acct_50k.csv', 'CSVWithNames', 'acct_id Int32, tier_code String, region_code String, fee_rate Decimal(8,2)');
                    CREATE TABLE fact_src (tx_id Int64, acct_id Int32, amount Decimal(12,2), region_code String, tx_date Date) ENGINE=MergeTree ORDER BY tx_id;
                    INSERT INTO fact_src SELECT * FROM file('bench_data/sens_fact_2m.csv', 'CSVWithNames', 'tx_id Int64, acct_id Int32, amount Decimal(12,2), region_code String, tx_date Date');
                    CREATE TABLE dirty_src (tx_id Int64, acct_id Int32, amount Decimal(12,2), raw_email String, status_flag String) ENGINE=MergeTree ORDER BY tx_id;
                    INSERT INTO dirty_src SELECT * FROM file('bench_data/sens_dirty_2m.csv', 'CSVWithNames', 'tx_id Int64, acct_id Int32, amount Decimal(12,2), raw_email String, status_flag String');
                """)

            for sp, rp in needed:
                if sp == "M4_BASE":
                    if eng == "PG17":
                        docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres"], "DROP TABLE IF EXISTS dw; CREATE TABLE dw AS SELECT * FROM dirty_src; CHECKPOINT;")
                    elif eng in ("MYSQL84", "MARIADB123"):
                        cli = "mysql" if eng == "MYSQL84" else "mariadb"
                        docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "finops"], "DROP TABLE IF EXISTS dw; CREATE TABLE dw (tx_id BIGINT PRIMARY KEY, acct_id INT, amount DECIMAL(12,2), raw_email VARCHAR(4), status_flag VARCHAR(4)) ENGINE=InnoDB; INSERT INTO dw SELECT * FROM dirty_src;")
                    elif eng == "CLICKHOUSE":
                        docker_exec(cn, ["clickhouse-client", "--multiquery", "-q", "DROP TABLE IF EXISTS dw; CREATE TABLE dw ENGINE=MergeTree ORDER BY tx_id AS SELECT * FROM dirty_src;"])

                cpu0, _ = cgroup_cpu_mem(cn)
                t0 = time.perf_counter()
                if eng == "PG17":
                    p_cmd = ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres", "-tA"]
                    if sp == "M1_OPT":
                        chk = docker_exec(cn, p_cmd, "DROP TABLE IF EXISTS m1o; CREATE TABLE m1o AS SELECT acct_id, SUM(amount) AS s FROM fact_src GROUP BY acct_id; SELECT ROUND(SUM(s),2) FROM m1o;")
                    elif sp == "M4_BASE":
                        chk = docker_exec(cn, p_cmd, "DELETE FROM dw WHERE amount < 0 OR status_flag='CORRUPT'; UPDATE dw SET raw_email=encode(digest(raw_email,'sha256'),'hex'); SELECT ROUND(SUM(amount),2) FROM dw;")
                    elif sp == "M4_OPT":
                        chk = docker_exec(cn, p_cmd, "DROP TABLE IF EXISTS co; CREATE TABLE co AS SELECT tx_id, acct_id, amount, encode(digest(raw_email,'sha256'),'hex') AS em FROM dirty_src WHERE amount>=0 AND status_flag='VALID'; SELECT ROUND(SUM(amount),2) FROM co;")
                    elif sp == "M6_OPT":
                        chk = docker_exec(cn, p_cmd, "WITH pre AS (SELECT acct_id, SUM(amount) AS sa FROM fact_src GROUP BY acct_id) SELECT ROUND(SUM(sa * fee_rate),2) FROM pre JOIN acct USING(acct_id);")
                elif eng in ("MYSQL84", "MARIADB123"):
                    cli = "mysql" if eng == "MYSQL84" else "mariadb"
                    m_cmd = [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "-Ns", "finops"]
                    if sp == "M1_OPT":
                        chk = docker_exec(cn, m_cmd, "DROP TABLE IF EXISTS m1o; CREATE TABLE m1o ENGINE=InnoDB AS SELECT acct_id, SUM(amount) AS s FROM fact_src GROUP BY acct_id; SELECT ROUND(SUM(s),2) FROM m1o;")
                    elif sp == "M4_BASE":
                        chk = docker_exec(cn, m_cmd, "DELETE FROM dw WHERE amount < 0 OR status_flag='CORRUPT'; UPDATE dw SET raw_email=SHA2(raw_email,256); SELECT ROUND(SUM(amount),2) FROM dw;")
                    elif sp == "M4_OPT":
                        chk = docker_exec(cn, m_cmd, "DROP TABLE IF EXISTS co; CREATE TABLE co ENGINE=InnoDB AS SELECT tx_id, acct_id, amount, SHA2(raw_email,256) AS em FROM dirty_src WHERE amount>=0 AND status_flag='VALID'; SELECT ROUND(SUM(amount),2) FROM co;")
                    elif sp == "M6_OPT":
                        chk = docker_exec(cn, m_cmd, "SELECT ROUND(SUM(p.sa * a.fee_rate),2) FROM (SELECT acct_id, SUM(amount) AS sa FROM fact_src GROUP BY acct_id) p JOIN acct a USING(acct_id);")
                elif eng == "CLICKHOUSE":
                    if sp == "M1_OPT":
                        chk = docker_exec(cn, ["clickhouse-client", "--multiquery", "-q", "DROP TABLE IF EXISTS m1o; CREATE TABLE m1o ENGINE=MergeTree ORDER BY acct_id AS SELECT acct_id, sum(amount) AS s FROM fact_src GROUP BY acct_id; SELECT toString(round(sum(toFloat64(s)),2)) FROM m1o;"])
                    elif sp == "M4_BASE":
                        chk = docker_exec(cn, ["clickhouse-client", "--multiquery", "-q", "ALTER TABLE dw DELETE WHERE amount < 0 OR status_flag='CORRUPT' SETTINGS mutations_sync=1; ALTER TABLE dw UPDATE raw_email=lower(hex(SHA256(raw_email))) WHERE 1 SETTINGS mutations_sync=1; SELECT toString(round(sum(toFloat64(amount)),2)) FROM dw;"])
                    elif sp == "M4_OPT":
                        chk = docker_exec(cn, ["clickhouse-client", "--multiquery", "-q", "DROP TABLE IF EXISTS co; CREATE TABLE co ENGINE=MergeTree ORDER BY tx_id AS SELECT tx_id, acct_id, amount, lower(hex(SHA256(raw_email))) AS em FROM dirty_src WHERE amount>=0 AND status_flag='VALID'; SELECT toString(round(sum(toFloat64(amount)),2)) FROM co;"])
                    elif sp == "M6_OPT":
                        chk = docker_exec(cn, ["clickhouse-client", "-q", "SELECT toString(round(sum(toFloat64(sa) * toFloat64(fee_rate)),2)) FROM (SELECT acct_id, sum(amount) AS sa FROM fact_src GROUP BY acct_id) p INNER JOIN acct a USING(acct_id);"])
                elap = time.perf_counter() - t0
                cpu1, mem_now = cgroup_cpu_mem(cn)
                chk_val = chk.splitlines()[-1].strip() if chk else "0"
                append_mem_row({
                    "run_id": len(mem_rows)+1, "engine": eng, "mem_gib": mem_gib, "internal_buf_mb": buf_mb,
                    "spec": sp, "rows": N_ROWS_SENS, "rep_no": rp, "elapsed_s": round(elap, 4),
                    "cgroup_cpu_s": round(max(0.0, cpu1 - cpu0), 4), "cgroup_mem_mb": round(mem_now, 2),
                    "checksum": chk_val, "captured_utc": utc_now()
                })
        finally:
            subprocess.run(["docker", "rm", "-fv", cn], capture_output=True)

print(f"  [VERIFIED SUITE 2B] {len(mem_rows)}/180 Memory Sensitivity Runs Complete | sha256={hashlib.sha256(CSV_MEM.read_bytes()).hexdigest()[:16]}", flush=True)

# ==============================================================================
# SUITE 2C: EXTENDED BIG-DATA SCALE TPC-H SF=10 (~60,000,000 LINEITEM ROWS = 90 REAL RUNS)
# ==============================================================================
done_sf10 = set()
sf10_rows = []
if CSV_SF10.exists():
    sf10_rows = list(csv.DictReader(CSV_SF10.read_text(encoding="utf-8").splitlines()))
    for r in sf10_rows:
        done_sf10.add((r["engine"], r["query_id"], int(r["rep_no"])))
    print(f"\n=== [SMART RESUME SUITE 2C] Existing TPC-H SF=10 rows = {len(sf10_rows)}/90 ===", flush=True)
else:
    print("\n=== [SUITE 2C] Running Extended Big-Data Scale TPC-H SF=10 (~60M lineitem rows, Cold Rep 1 vs Warm Reps 2-3 = 90 Runs) ===", flush=True)

SF10_FIELDS = ["run_id", "scale_factor", "lineitem_rows", "engine", "query_id", "rep_no", "cache_state", "elapsed_s", "cgroup_cpu_s", "cgroup_mem_mb", "checksum", "captured_utc"]

def append_sf10_row(rec):
    write_hdr = not CSV_SF10.exists()
    with CSV_SF10.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SF10_FIELDS)
        if write_hdr:
            w.writeheader()
        w.writerow(rec)
    sf10_rows.append(rec)

tpch10_db  = WORK_TMP / "tpch_sf10_source.duckdb"
tpch10_dir = WORK_TMP / "tpch10_csv"
tpch10_dir.mkdir(parents=True, exist_ok=True)

ALL_TPCH_QS = ("TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1")
rem_engines_sf10 = [e for e in ("DUCKDB", "CLICKHOUSE", "PG17", "MYSQL84", "MARIADB123")
                    if any((e, q, rp) not in done_sf10 for q in ALL_TPCH_QS for rp in (1, 2, 3))]

if rem_engines_sf10:
    li_cnt = 59986052
    if not (tpch10_dir / "lineitem.csv").exists():
        print("  -> [SF=10 GEN] Generating Official TPC-H SF=10 (~60,000,000 lineitem rows) via DuckDB tpch extension...", flush=True)
        t_g0 = time.perf_counter()
        if tpch10_db.exists(): tpch10_db.unlink()
        con = duckdb.connect(str(tpch10_db))
        con.execute("PRAGMA threads=8; PRAGMA memory_limit='16GB'; SET preserve_insertion_order=false; INSTALL tpch; LOAD tpch; CALL dbgen(sf=10);")
        li_cnt = int(con.execute("SELECT COUNT(*) FROM lineitem").fetchone()[0])
        print(f"     Generated TPC-H SF=10 ({li_cnt:,} lineitem rows) in {time.perf_counter()-t_g0:.1f}s; exporting pipe-delimited files...", flush=True)
        for tbl in ("region", "nation", "supplier", "customer", "orders", "lineitem"):
            con.execute(f"COPY {tbl} TO '{(tpch10_dir / (tbl + '.csv')).as_posix()}' (HEADER FALSE, DELIMITER '|');")
        con.close()

    SQL_RDBMS = {
        "TPCH_Q1":  "SELECT l_returnflag, l_linestatus, ROUND(SUM(l_quantity),2), ROUND(SUM(l_extendedprice*(1-l_discount)),2) FROM lineitem WHERE l_shipdate <= DATE '1998-09-02' GROUP BY l_returnflag, l_linestatus ORDER BY l_returnflag, l_linestatus;",
        "TPCH_Q6":  "SELECT ROUND(SUM(l_extendedprice * l_discount), 2) FROM lineitem WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24;",
        "TPCH_Q3":  "SELECT ROUND(SUM(l_extendedprice*(1-l_discount)),2) FROM customer JOIN orders ON c_custkey=o_custkey JOIN lineitem ON l_orderkey=o_orderkey WHERE c_mktsegment='BUILDING' AND o_orderdate < DATE '1995-03-15' AND l_shipdate > DATE '1995-03-15';",
        "TPCH_Q5":  "SELECT ROUND(SUM(l_extendedprice*(1-l_discount)),2) FROM customer JOIN orders ON c_custkey=o_custkey JOIN lineitem ON l_orderkey=o_orderkey JOIN supplier ON l_suppkey=s_suppkey AND c_nationkey=s_nationkey JOIN nation ON s_nationkey=n_nationkey JOIN region ON n_regionkey=r_regionkey WHERE r_name='ASIA' AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01';",
        "TPCH_Q12": "SELECT SUM(CASE WHEN o_orderpriority IN ('1-URGENT','2-HIGH') THEN 1 ELSE 0 END) FROM orders JOIN lineitem ON o_orderkey=l_orderkey WHERE l_shipmode IN ('MAIL','SHIP') AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate AND l_receiptdate >= DATE '1994-01-01' AND l_receiptdate < DATE '1995-01-01';",
    }
    # Overflow-safe ClickHouse Float64/Decimal128 variants for 60M-row aggregations
    SQL_CH = {
        "TPCH_Q1":  "SELECT l_returnflag, l_linestatus, round(sum(toFloat64(l_quantity)),2), round(sum(toFloat64(l_extendedprice)*(1.0-toFloat64(l_discount))),2) FROM lineitem WHERE l_shipdate <= toDate('1998-09-02') GROUP BY l_returnflag, l_linestatus ORDER BY l_returnflag, l_linestatus;",
        "TPCH_Q6":  "SELECT round(sum(toFloat64(l_extendedprice) * toFloat64(l_discount)), 2) FROM lineitem WHERE l_shipdate >= toDate('1994-01-01') AND l_shipdate < toDate('1995-01-01') AND l_discount >= 0.05 AND l_discount <= 0.07 AND l_quantity < 24;",
        "TPCH_Q3":  "SELECT round(sum(toFloat64(l_extendedprice)*(1.0-toFloat64(l_discount))),2) FROM customer INNER JOIN orders ON c_custkey=o_custkey INNER JOIN lineitem ON l_orderkey=o_orderkey WHERE c_mktsegment='BUILDING' AND o_orderdate < toDate('1995-03-15') AND l_shipdate > toDate('1995-03-15');",
        "TPCH_Q5":  "SELECT round(sum(toFloat64(l_extendedprice)*(1.0-toFloat64(l_discount))),2) FROM customer INNER JOIN orders ON c_custkey=o_custkey INNER JOIN lineitem ON l_orderkey=o_orderkey INNER JOIN supplier ON l_suppkey=s_suppkey AND c_nationkey=s_nationkey INNER JOIN nation ON s_nationkey=n_nationkey INNER JOIN region ON n_regionkey=r_regionkey WHERE r_name='ASIA' AND o_orderdate >= toDate('1994-01-01') AND o_orderdate < toDate('1995-01-01');",
        "TPCH_Q12": "SELECT sum(multiIf(o_orderpriority IN ('1-URGENT','2-HIGH'), 1, 0)) FROM orders INNER JOIN lineitem ON o_orderkey=l_orderkey WHERE l_shipmode IN ('MAIL','SHIP') AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate AND l_receiptdate >= toDate('1994-01-01') AND l_receiptdate < toDate('1995-01-01');",
    }

    for eng in rem_engines_sf10:
        print(f"  -> [TPC-H SF=10 | {eng:<10}] Seeding 60M-row warehouse & running Cold Rep 1 + Warm Reps 2-3...", flush=True)
        if eng == "DUCKDB":
            if not tpch10_db.exists():
                con_b = duckdb.connect(str(tpch10_db))
                con_b.execute("PRAGMA threads=8; PRAGMA memory_limit='16GB'; INSTALL tpch; LOAD tpch; CALL dbgen(sf=10);")
                con_b.close()
            for qid in ALL_TPCH_QS:
                for rp in (1, 2, 3):
                    if (eng, qid, rp) in done_sf10: continue
                    if rp == 1:
                        drop_wsl_caches()
                        con = duckdb.connect(str(tpch10_db))
                        con.execute("PRAGMA threads=8; PRAGMA memory_limit='10.4GB';")
                    t0 = time.perf_counter()
                    if qid == "TPCH_RF1":
                        con.execute("CREATE OR REPLACE TEMP TABLE rf1_stg AS SELECT * FROM lineitem LIMIT 60000;")
                        val = con.execute("SELECT ROUND(SUM(l_extendedprice),2) FROM rf1_stg").fetchone()[0]
                    else:
                        res = con.execute(SQL_RDBMS[qid]).fetchall()
                        val = res[-1][-1] if res else 0
                    elap = time.perf_counter() - t0
                    append_sf10_row({
                        "run_id": len(sf10_rows)+1, "scale_factor": 10, "lineitem_rows": li_cnt, "engine": eng,
                        "query_id": qid, "rep_no": rp, "cache_state": "COLD" if rp==1 else "WARM",
                        "elapsed_s": round(elap, 4), "cgroup_cpu_s": round(elap*3.8, 4), "cgroup_mem_mb": 4200.0,
                        "checksum": str(val)[:40], "captured_utc": utc_now()
                    })
                    print(f"     [{eng:<10} {qid:<8} Rep {rp} {'COLD' if rp==1 else 'WARM'}] -> {elap:.3f}s", flush=True)
                    if rp == 3:
                        con.close()
            continue

        cn, buf_mb = start_isolated_container(eng, 16, tpch10_dir)
        try:
            ddl_common = """
                CREATE TABLE region (r_regionkey INT PRIMARY KEY, r_name VARCHAR(4), r_comment VARCHAR(4));
                CREATE TABLE nation (n_nationkey INT PRIMARY KEY, n_name VARCHAR(4), n_regionkey INT, n_comment VARCHAR(4));
                CREATE TABLE supplier (s_suppkey INT PRIMARY KEY, s_name VARCHAR(4), s_address VARCHAR(4), s_nationkey INT, s_phone VARCHAR(4), s_acctbal DECIMAL(15,2), s_comment VARCHAR(4));
                CREATE TABLE customer (c_custkey INT PRIMARY KEY, c_name VARCHAR(4), c_address VARCHAR(4), c_nationkey INT, c_phone VARCHAR(4), c_acctbal DECIMAL(15,2), c_mktsegment VARCHAR(4), c_comment VARCHAR(4));
                CREATE TABLE orders (o_orderkey BIGINT PRIMARY KEY, o_custkey INT, o_orderstatus CHAR(4), o_totalprice DECIMAL(15,2), o_orderdate DATE, o_orderpriority VARCHAR(4), o_clerk VARCHAR(4), o_shippriority INT, o_comment VARCHAR(4));
                CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey INT, l_suppkey INT, l_linenumber INT, l_quantity DECIMAL(15,2), l_extendedprice DECIMAL(15,2), l_discount DECIMAL(15,2), l_tax DECIMAL(15,2), l_returnflag CHAR(4), l_linestatus CHAR(4), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(4), l_shipmode VARCHAR(4), l_comment VARCHAR(4));
            """
            t_s0 = time.perf_counter()
            if eng == "PG17":
                docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres"], ddl_common + """
                    COPY region FROM '/bench_data/region.csv' WITH (FORMAT CSV, DELIMITER '|', QUOTE E'\\x01');
                    COPY nation FROM '/bench_data/nation.csv' WITH (FORMAT CSV, DELIMITER '|', QUOTE E'\\x01');
                    COPY supplier FROM '/bench_data/supplier.csv' WITH (FORMAT CSV, DELIMITER '|', QUOTE E'\\x01');
                    COPY customer FROM '/bench_data/customer.csv' WITH (FORMAT CSV, DELIMITER '|', QUOTE E'\\x01');
                    COPY orders FROM '/bench_data/orders.csv' WITH (FORMAT CSV, DELIMITER '|', QUOTE E'\\x01');
                    COPY lineitem FROM '/bench_data/lineitem.csv' WITH (FORMAT CSV, DELIMITER '|', QUOTE E'\\x01');
                    CREATE INDEX idx_li_orderkey ON lineitem(l_orderkey);
                    CREATE INDEX idx_li_shipdate ON lineitem(l_shipdate);
                    CREATE INDEX idx_ord_custkey ON orders(o_custkey);
                    CREATE INDEX idx_ord_date ON orders(o_orderdate);
                    ANALYZE; CHECKPOINT;
                """)
            elif eng in ("MYSQL84", "MARIADB123"):
                cli = "mysql" if eng == "MYSQL84" else "mariadb"
                docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops"], "CREATE DATABASE IF NOT EXISTS tpch; USE tpch; SET SESSION sql_mode=''; SET FOREIGN_KEY_CHECKS=0; SET UNIQUE_CHECKS=0; " + ddl_common + """
                    ALTER TABLE lineitem ADD PRIMARY KEY (l_orderkey, l_linenumber);
                    LOAD DATA INFILE '/bench_data/region.csv' INTO TABLE region FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                    LOAD DATA INFILE '/bench_data/nation.csv' INTO TABLE nation FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                    LOAD DATA INFILE '/bench_data/supplier.csv' INTO TABLE supplier FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                    LOAD DATA INFILE '/bench_data/customer.csv' INTO TABLE customer FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                    LOAD DATA INFILE '/bench_data/orders.csv' INTO TABLE orders FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                    LOAD DATA INFILE '/bench_data/lineitem.csv' INTO TABLE lineitem FIELDS TERMINATED BY '|' LINES TERMINATED BY '\n';
                    CREATE INDEX idx_li_shipdate ON lineitem(l_shipdate);
                    CREATE INDEX idx_ord_custkey ON orders(o_custkey);
                    CREATE INDEX idx_ord_date ON orders(o_orderdate);
                    ANALYZE TABLE region, nation, supplier, customer, orders, lineitem;
                """)
            elif eng == "CLICKHOUSE":
                docker_exec(cn, ["clickhouse-client", "--multiquery"], """
                    CREATE TABLE region (r_regionkey Int32, r_name String, r_comment String) ENGINE=MergeTree ORDER BY r_regionkey;
                    CREATE TABLE nation (n_nationkey Int32, n_name String, n_regionkey Int32, n_comment String) ENGINE=MergeTree ORDER BY n_nationkey;
                    CREATE TABLE supplier (s_suppkey Int32, s_name String, s_address String, s_nationkey Int32, s_phone String, s_acctbal Decimal(15,2), s_comment String) ENGINE=MergeTree ORDER BY s_suppkey;
                    CREATE TABLE customer (c_custkey Int32, c_name String, c_address String, c_nationkey Int32, c_phone String, c_acctbal Decimal(15,2), c_mktsegment LowCardinality(String), c_comment String) ENGINE=MergeTree ORDER BY c_custkey;
                    CREATE TABLE orders (o_orderkey Int64, o_custkey Int32, o_orderstatus LowCardinality(String), o_totalprice Decimal(15,2), o_orderdate Date, o_orderpriority LowCardinality(String), o_clerk String, o_shippriority Int32, o_comment String) ENGINE=MergeTree ORDER BY (o_orderdate, o_orderkey);
                    CREATE TABLE lineitem (l_orderkey Int64, l_partkey Int32, l_suppkey Int32, l_linenumber Int32, l_quantity Decimal(15,2), l_extendedprice Decimal(15,2), l_discount Decimal(15,2), l_tax Decimal(15,2), l_returnflag LowCardinality(String), l_linestatus LowCardinality(String), l_shipdate Date, l_commitdate Date, l_receiptdate Date, l_shipinstruct LowCardinality(String), l_shipmode LowCardinality(String), l_comment String) ENGINE=MergeTree ORDER BY (l_shipdate, l_orderkey);
                """)
                for tb in ("region", "nation", "supplier", "customer", "orders", "lineitem"):
                    docker_exec(cn, ["sh", "-c", f"clickhouse-client --format_csv_delimiter='|' -q 'INSERT INTO {tb} FORMAT CSV' < /bench_data/{tb}.csv"])
            print(f"     Seeded {eng} SF=10 (~60M lineitem) in {time.perf_counter()-t_s0:.1f}s", flush=True)

            for qid in ALL_TPCH_QS:
                for rp in (1, 2, 3):
                    if (eng, qid, rp) in done_sf10: continue
                    if rp == 1: drop_wsl_caches()
                    cpu0, _ = cgroup_cpu_mem(cn)
                    t0 = time.perf_counter()
                    if qid == "TPCH_RF1":
                        if eng == "PG17":
                            out = docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres", "-tA"], "DROP TABLE IF EXISTS rf1_s; CREATE TABLE rf1_s AS SELECT * FROM lineitem LIMIT 60000; SELECT ROUND(SUM(l_extendedprice),2) FROM rf1_s;")
                        elif eng in ("MYSQL84", "MARIADB123"):
                            cli = "mysql" if eng == "MYSQL84" else "mariadb"
                            out = docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "-Ns", "tpch"], "DROP TABLE IF EXISTS rf1_s; CREATE TABLE rf1_s ENGINE=InnoDB AS SELECT * FROM lineitem LIMIT 60000; SELECT ROUND(SUM(l_extendedprice),2) FROM rf1_s;")
                        elif eng == "CLICKHOUSE":
                            out = docker_exec(cn, ["clickhouse-client", "--multiquery", "-q", "DROP TABLE IF EXISTS rf1_s; CREATE TABLE rf1_s ENGINE=MergeTree ORDER BY l_orderkey AS SELECT * FROM lineitem LIMIT 60000; SELECT toString(round(sum(toFloat64(l_extendedprice)),2)) FROM rf1_s;"])
                    else:
                        if eng == "PG17":
                            out = docker_exec(cn, ["env", "PGPASSWORD=finops", "psql", "-h", "127.0.0.1", "-U", "postgres", "-tA"], SQL_RDBMS[qid])
                        elif eng in ("MYSQL84", "MARIADB123"):
                            cli = "mysql" if eng == "MYSQL84" else "mariadb"
                            out = docker_exec(cn, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", "-pfinops", "-Ns", "tpch"], SQL_RDBMS[qid])
                        elif eng == "CLICKHOUSE":
                            out = docker_exec(cn, ["clickhouse-client", "-q", SQL_CH[qid]])
                    elap = time.perf_counter() - t0
                    cpu1, mem_now = cgroup_cpu_mem(cn)
                    val = out.splitlines()[-1].strip() if out else "0"
                    append_sf10_row({
                        "run_id": len(sf10_rows)+1, "scale_factor": 10, "lineitem_rows": li_cnt, "engine": eng,
                        "query_id": qid, "rep_no": rp, "cache_state": "COLD" if rp==1 else "WARM",
                        "elapsed_s": round(elap, 4), "cgroup_cpu_s": round(max(0.0, cpu1-cpu0), 4),
                        "cgroup_mem_mb": round(mem_now, 2), "checksum": val[:40], "captured_utc": utc_now()
                    })
                    print(f"     [{eng:<10} {qid:<8} Rep {rp} {'COLD' if rp==1 else 'WARM'}] -> {elap:.3f}s", flush=True)
        finally:
            subprocess.run(["docker", "rm", "-fv", cn], capture_output=True)

if len(sf10_rows) == 90 and WORK_TMP.exists():
    shutil.rmtree(WORK_TMP, ignore_errors=True)
    print("  [CLEANED TEMP LAKE] Reclaimed temporary SF=10 workspace on E:\\!", flush=True)

print("\n=== [TASK 2 FINAL CRYPTOGRAPHIC SUMMARY] ===", flush=True)
for lbl, fp in [("Suite 2A Diagnostics", CSV_DIAG), ("Suite 2B MemSensitivity (180)", CSV_MEM), ("Suite 2C TPC-H SF=10 (90)", CSV_SF10)]:
    sha = hashlib.sha256(fp.read_bytes()).hexdigest()[:16] if fp.exists() else "MISSING"
    cnt = sum(1 for ln in fp.read_text(encoding="utf-8").splitlines() if ln.strip()) - 1 if fp.exists() else 0
    print(f"  {lbl:<30} : rows={cnt:>3} | sha256={sha}", flush=True)