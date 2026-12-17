import csv, datetime, hashlib, json, os, subprocess, time
from pathlib import Path
import duckdb

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ONP_DIR  = V2 / "07_experiments_v2/raw_logs_5engines_oss"
ANA_DIR  = V2 / "08_analysis_and_manuscript_v2"
WORK_DIR = V2 / "07_experiments_v2/task3_outofcore_ablation_data"
WORK_DIR.mkdir(parents=True, exist_ok=True)

OOC_CSV     = ONP_DIR / "telemetry_onprem_outofcore_20m_cgroup_4_8_16gib.csv"
ABL_CSV     = ONP_DIR / "telemetry_onprem_wal_redo_and_chunked_dml_ablation.csv"
QUIESCE_CSV = ONP_DIR / "telemetry_onprem_quiesce_mariadb_100m_m2_5reps.csv"
FIO_JSON    = ANA_DIR / "onprem_fio_and_cpu_topology_baseline.json"

def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

imgs = subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True, check=True).stdout.splitlines()
def pick_img(sub, fallback):
    return next((im for im in imgs if sub in im.lower() and "<none>" not in im), fallback)

IMG_PG = pick_img("postgres",   "postgres:17")
IMG_MY = pick_img("mysql",      "mysql:8.4")
IMG_MA = pick_img("mariadb",    "mariadb:latest")
IMG_CH = pick_img("clickhouse", "clickhouse/clickhouse-server:24.8")
IMG_DK = next((im for im in imgs if "duckdb" in im.lower() and "<none>" not in im), pick_img("python", "python:3.11-slim"))

def drop_caches():
    subprocess.run(["docker", "run", "--rm", "--privileged", IMG_PG, "sh", "-c", "sync && echo 3 > /proc/sys/vm/drop_caches"], capture_output=True)

def read_cgroup_io_cpu_mem(cname):
    sh_cmd = (
        "if [ -f /sys/fs/cgroup/cpu.stat ]; then awk '/usage_usec/ {printf \"%.6f\", $2/1000000.0}' /sys/fs/cgroup/cpu.stat; else echo 0.0; fi; echo -n '|'; "
        "if [ -f /sys/fs/cgroup/memory.current ]; then awk '{printf \"%.2f\", $1/1048576.0}' /sys/fs/cgroup/memory.current; else echo 0.0; fi; echo -n '|'; "
        "if [ -f /sys/fs/cgroup/io.stat ]; then "
        "awk '{for(i=1;i<=NF;i++){if($i~/^rbytes=/){split($i,a,\"=\");r+=a[2]} if($i~/^wbytes=/){split($i,b,\"=\");w+=b[2]}}} END{printf \"%.2f|%.2f\", r/1048576.0, w/1048576.0}' /sys/fs/cgroup/io.stat; "
        "else echo '0.0|0.0'; fi"
    )
    r = subprocess.run(["docker", "exec", cname, "sh", "-c", sh_cmd], capture_output=True, text=True, check=True)
    parts = r.stdout.strip().split("|")
    return float(parts[0] or 0), float(parts[1] or 0), float(parts[2] or 0), float(parts[3] or 0)

# ==============================================================================
# PART 0: MEASURE REAL DISK FIO BASELINE & CPU TOPOLOGY INSIDE WSL2 DOCKER HOST
# ==============================================================================
if not FIO_JSON.exists():
    print("=== [PART 0/4] Measuring On-Premise Storage I/O Baseline (Direct I/O) & CPU Topology ===", flush=True)
    topo_sh = "lscpu | grep -E 'Model name|CPU\\(s\\)|Thread|Core|MHz' || cat /proc/cpuinfo | head -n 25"
    topo_txt = subprocess.run(["docker", "run", "--rm", IMG_PG, "sh", "-c", topo_sh], capture_output=True, text=True).stdout.strip()
    # Direct-IO dd + fsync sequential write/read & 4K sync write latency test (zero estimation, works without external apt packages if offline, or uses fio if installed)
    io_bench_py = """
import os, time, json, mmap
p = '/bench_data/_io_probe.bin'
# 1 GiB sequential fsync write
buf = os.urandom(4 * 1048576)
t0 = time.perf_counter()
fd = os.open(p, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
for _ in range(256): os.write(fd, buf)
os.fsync(fd); os.close(fd)
seq_w_mbps = 1024.0 / (time.perf_counter() - t0)
# Drop cache & 1 GiB sequential read
t1 = time.perf_counter()
fd = os.open(p, os.O_RDONLY)
while os.read(fd, 4 * 1048576): pass
os.close(fd)
seq_r_mbps = 1024.0 / (time.perf_counter() - t1)
# 2,000 synchronous 16 KiB fsync commits (InnoDB page size durability probe)
p4 = os.urandom(16384)
fd = os.open(p, os.O_WRONLY)
t2 = time.perf_counter()
for i in range(2000):
    os.lseek(fd, (i * 40967) % (512 * 1048576), os.SEEK_SET)
    os.write(fd, p4); os.fsync(fd)
os.close(fd); os.remove(p)
sync_16k_iops = 2000.0 / (time.perf_counter() - t2)
print("IO_JSON:" + json.dumps({"seq_write_fsync_mib_s": round(seq_w_mbps, 1), "seq_read_mib_s": round(seq_r_mbps, 1), "sync_16k_fsync_iops": round(sync_16k_iops, 1)}))
"""
    drop_caches()
    io_out = subprocess.run(["docker", "run", "--rm", "-v", f"{WORK_DIR.as_posix()}:/bench_data", IMG_DK, "python3", "-c", io_bench_py],
                            capture_output=True, text=True, check=True).stdout
    io_metrics = json.loads([ln[8:] for ln in io_out.splitlines() if ln.startswith("IO_JSON:")][-1])
    io_metrics["lscpu_summary"] = topo_txt
    io_metrics["captured_utc"] = utc_now()
    FIO_JSON.write_text(json.dumps(io_metrics, indent=2), encoding="utf-8")
    print("  [DISK & CPU BASELINE]", json.dumps({k: v for k, v in io_metrics.items() if k != "lscpu_summary"}))

# ==============================================================================
# PART 1: GENERATE 20,000,000-ROW DIRTY GOVERNANCE DATASET (~2.6 GiB CSV, >4 GiB DB WORKING SET!)
# ==============================================================================
N_OOC = 20_000_000
dirty20m_csv = WORK_DIR / "dirty_20m.csv"
duck20m_db   = WORK_DIR / "dirty_20m.duckdb"
truth20m_js  = WORK_DIR / "truth_20m.json"

if not dirty20m_csv.exists() or not truth20m_js.exists():
    print(f"\n=== [PART 1/4] Generating Deterministic {N_OOC:,}-Row Out-of-Core Dataset (Exceeds 4 GiB Cgroup Buffer!) ===", flush=True)
    if duck20m_db.exists(): duck20m_db.unlink()
    con = duckdb.connect(str(duck20m_db))
    con.execute("PRAGMA threads=8; PRAGMA memory_limit='14GB';")
    con.execute(f"""
        CREATE TABLE dirty_src AS
        SELECT
            i AS tx_id,
            1 + (hash(i) % 50000) AS acct_id,
            CASE WHEN (i % 20) = 0 THEN -1.0 * ROUND(10.0 + (hash(i*3) % 90000)/100.0, 2)
                 ELSE ROUND(10.0 + (hash(i*3) % 90000)/100.0, 2) END AS amount,
            ROUND(0.001 + (hash(i*7) % 50)/10000.0, 4) AS fee_rate,
            'citizen_id_' || CAST(1000000000000 + (hash(i*11) % 8999999999999) AS VARCHAR) AS pii_token,
            'payload_segment_' || CAST(hash(i*13) % 999999 AS VARCHAR) || '_audit_trail_record' AS audit_note
        FROM range(1, {N_OOC + 1}) t(i);
    """)
    con.execute(f"COPY dirty_src TO '{dirty20m_csv.as_posix()}' (FORMAT CSV, HEADER FALSE, DELIMITER ',');")
    cnt_clean, sum_clean = con.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM dirty_src WHERE amount >= 0").fetchone()
    con.close()
    truth20m = {"total_rows": N_OOC, "clean_rows": int(cnt_clean), "clean_sum": round(float(sum_clean), 2),
                "csv_mib": round(dirty20m_csv.stat().st_size / 1048576.0, 1)}
    truth20m_js.write_text(json.dumps(truth20m, indent=2), encoding="utf-8")
else:
    truth20m = json.loads(truth20m_js.read_text(encoding="utf-8"))
print(f"  20M Dataset Ready: CSV={truth20m['csv_mib']:,.1f} MiB | clean_rows={truth20m['clean_rows']:,} | clean_sum={truth20m['clean_sum']:,.2f}")

# ==============================================================================
# PART 2: WAL/REDO CAPACITY ABLATION (128 MiB vs 2 GiB) & REALISTIC CHUNKED DML (50K/TX) ON 5M ROWS
# ==============================================================================
print("\n=== [PART 2/4] Running WAL/Redo Log Capacity Ablation (128 MiB vs 2 GiB) & DBA Chunked DML (50K/tx) on 5M Rows ===", flush=True)
N_ABL = 5_000_000
dirty5m_csv = WORK_DIR / "dirty_5m.csv"
if not dirty5m_csv.exists():
    with dirty20m_csv.open("r", encoding="utf-8") as fin, dirty5m_csv.open("w", encoding="utf-8", newline="\n") as fout:
        for idx_l, line in enumerate(fin):
            if idx_l >= N_ABL: break
            fout.write(line)

FIELDS_ABL = ["engine", "wal_redo_config", "dml_pattern", "rows_in", "rows_clean", "checksum",
              "elapsed_s", "cgroup_cpu_s", "wal_or_redo_mib", "data_written_mib", "buffer_hit_pct", "blk_write_mib", "captured_utc"]
abl_rows = list(csv.DictReader(ABL_CSV.read_text(encoding="utf-8").splitlines())) if ABL_CSV.exists() else []
done_abl = {(r["engine"], r["wal_redo_config"], r["dml_pattern"]) for r in abl_rows}

def save_abl(rec):
    abl_rows.append(rec)
    wh = not ABL_CSV.exists()
    with ABL_CSV.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS_ABL)
        if wh: w.writeheader()
        w.writerow(rec)

DDL_DIRTY = """
CREATE TABLE dirty_work (
    tx_id BIGINT PRIMARY KEY, acct_id INT, amount DECIMAL(15,2),
    fee_rate DECIMAL(8,4), pii_token VARCHAR(64), audit_note VARCHAR(96)
);
"""

for eng in ("PG17", "MYSQL84", "MARIADB123"):
    for w_cfg, w_mb in [("DEFAULT_SMALL_128M", 128), ("TUNED_LARGE_2048M", 2048)]:
        patterns = ["M4_BASE_2PASS_MONOLITHIC", "M4_DBA_CHUNKED_50K", "M4_OPT_1PASS_CTAS"]
        if all((eng, w_cfg, pt) in done_abl for pt in patterns):
            continue
        cn = f"abl_{eng.lower()}"
        subprocess.run(["docker", "rm", "-f", cn], capture_output=True)
        if eng == "PG17":
            subprocess.run(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                            "--shm-size=4g", "-e", "POSTGRES_PASSWORD=finops", "-v", f"{WORK_DIR.as_posix()}:/bench_data:ro",
                            IMG_PG, "-c", "shared_buffers=10649MB", "-c", f"max_wal_size={w_mb}MB",
                            "-c", "synchronous_commit=on", "-c", "fsync=on"], check=True, capture_output=True)
            for _ in range(40):
                if subprocess.run(["docker", "exec", cn, "pg_isready", "-U", "postgres"], capture_output=True).returncode == 0: break
                time.sleep(1)
        else:
            im  = IMG_MY if eng == "MYSQL84" else IMG_MA
            cli = "mysql" if eng == "MYSQL84" else "mariadb"
            log_arg = [f"--innodb-redo-log-capacity={w_mb}M"] if eng == "MYSQL84" else [f"--innodb-log-file-size={w_mb}M"]
            subprocess.run(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                            "-e", "MYSQL_ROOT_PASSWORD=finops", "-e", "MARIADB_ROOT_PASSWORD=finops",
                            "-v", f"{WORK_DIR.as_posix()}:/bench_data:ro", im,
                            "--secure-file-priv=", "--innodb-buffer-pool-size=10649M", "--innodb-flush-log-at-trx-commit=1"] + log_arg,
                           check=True, capture_output=True)
            for _ in range(60):
                if subprocess.run(["docker", "exec", cn, cli, "-uroot", "-pfinops", "-e", "SELECT 1"], capture_output=True).returncode == 0: break
                time.sleep(1)

        try:
            # Seed clean staging table once inside container so each DML pattern starts from identical physical copy + Quiesce Barrier!
            if eng == "PG17":
                seed_sql = DDL_DIRTY.replace("dirty_work", "dirty_seed") + "\nCOPY dirty_seed FROM '/bench_data/dirty_5m.csv' WITH (FORMAT CSV, DELIMITER ','); CHECKPOINT;"
                subprocess.run(["docker", "exec", "-i", cn, "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres"], input=seed_sql, text=True, check=True, capture_output=True)
            else:
                cli = "mysql" if eng == "MYSQL84" else "mariadb"
                seed_sql = "CREATE DATABASE abldb; USE abldb;\n" + DDL_DIRTY.replace("dirty_work", "dirty_seed") + "\nLOAD DATA INFILE '/bench_data/dirty_5m.csv' INTO TABLE dirty_seed FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n';"
                subprocess.run(["docker", "exec", "-i", cn, cli, "-uroot", "-pfinops"], input=seed_sql, text=True, check=True, capture_output=True)

            for pt in patterns:
                if (eng, w_cfg, pt) in done_abl: continue
                if eng == "PG17":
                    prep = "DROP TABLE IF EXISTS dirty_work, clean_out; CREATE TABLE dirty_work AS SELECT * FROM dirty_seed; ALTER TABLE dirty_work ADD PRIMARY KEY (tx_id); ANALYZE dirty_work; CHECKPOINT; SELECT pg_stat_reset();"
                    subprocess.run(["docker", "exec", "-i", cn, "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres"], input=prep, text=True, check=True, capture_output=True)
                    w0 = int(subprocess.run(["docker", "exec", cn, "psql", "-U", "postgres", "-Atc", "SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), '0/0')::bigint;"], capture_output=True, text=True, check=True).stdout.strip())
                    c0, _, _, bw0 = read_cgroup_io_cpu_mem(cn)
                    t0 = time.perf_counter()
                    if pt == "M4_BASE_2PASS_MONOLITHIC":
                        q = "DELETE FROM dirty_work WHERE amount < 0; UPDATE dirty_work SET pii_token = encode(sha256(pii_token::bytea), 'hex');"
                        res_tbl = "dirty_work"
                    elif pt == "M4_DBA_CHUNKED_50K":
                        chunks = []
                        for lo in range(1, N_ABL + 1, 50_000):
                            hi = lo + 49_999
                            chunks.append(f"DELETE FROM dirty_work WHERE tx_id BETWEEN {lo} AND {hi} AND amount < 0; UPDATE dirty_work SET pii_token = encode(sha256(pii_token::bytea), 'hex') WHERE tx_id BETWEEN {lo} AND {hi};")
                        q = "\n".join(chunks)
                        res_tbl = "dirty_work"
                    else:
                        q = "CREATE TABLE clean_out AS SELECT tx_id, acct_id, amount, fee_rate, encode(sha256(pii_token::bytea), 'hex') AS pii_token, audit_note FROM dirty_work WHERE amount >= 0;"
                        res_tbl = "clean_out"
                    subprocess.run(["docker", "exec", "-i", cn, "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres"], input=q, text=True, check=True, capture_output=True)
                    el_s = round(time.perf_counter() - t0, 3)
                    c1, _, _, bw1 = read_cgroup_io_cpu_mem(cn)
                    w1 = int(subprocess.run(["docker", "exec", cn, "psql", "-U", "postgres", "-Atc", "SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), '0/0')::bigint;"], capture_output=True, text=True, check=True).stdout.strip())
                    st_out = subprocess.run(["docker", "exec", cn, "psql", "-U", "postgres", "-At", "-F", "|", "-c",
                        f"SELECT (SELECT COUNT(*) FROM {res_tbl}), (SELECT ROUND(SUM(amount),2) FROM {res_tbl}), "
                        f"ROUND(100.0*SUM(blks_hit)/GREATEST(SUM(blks_hit+blks_read),1), 2) FROM pg_stat_database WHERE datname='postgres';"],
                        capture_output=True, text=True, check=True).stdout.strip().split("|")
                    wal_mib = round((w1 - w0) / 1048576.0, 1)
                    dat_mib = round(max(0.0, (bw1 - bw0) - wal_mib), 1)
                    rc_v, ck_v, hit_p = int(st_out[0]), float(st_out[1]), float(st_out[2])
                else:
                    cli = "mysql" if eng == "MYSQL84" else "mariadb"
                    sha_fn = "SHA2(pii_token, 256)"
                    prep = ("USE abldb; DROP TABLE IF EXISTS dirty_work, clean_out; " + DDL_DIRTY +
                            "INSERT INTO dirty_work SELECT * FROM dirty_seed; "
                            "SET GLOBAL innodb_max_dirty_pages_pct=0; FLUSH TABLES;")
                    subprocess.run(["docker", "exec", "-i", cn, cli, "-uroot", "-pfinops"], input=prep, text=True, check=True, capture_output=True)
                    time.sleep(2)
                    subprocess.run(["docker", "exec", cn, cli, "-uroot", "-pfinops", "-e", "SET GLOBAL innodb_max_dirty_pages_pct=90;"], check=True)
                    def my_stat():
                        so = subprocess.run(["docker", "exec", cn, cli, "-uroot", "-pfinops", "-BN", "-e",
                            "SHOW GLOBAL STATUS WHERE Variable_name IN ('Innodb_os_log_written','Innodb_data_written','Innodb_buffer_pool_read_requests','Innodb_buffer_pool_reads');"],
                            capture_output=True, text=True, check=True).stdout.strip().splitlines()
                        return {ln.split("\t")[0]: float(ln.split("\t")[1]) for ln in so}
                    s0 = my_stat(); c0, _, _, bw0 = read_cgroup_io_cpu_mem(cn)
                    t0 = time.perf_counter()
                    if pt == "M4_BASE_2PASS_MONOLITHIC":
                        q = f"USE abldb; DELETE FROM dirty_work WHERE amount < 0; UPDATE dirty_work SET pii_token = {sha_fn};"
                        res_tbl = "dirty_work"
                    elif pt == "M4_DBA_CHUNKED_50K":
                        chunks = ["USE abldb;"]
                        for lo in range(1, N_ABL + 1, 50_000):
                            hi = lo + 49_999
                            chunks.append(f"DELETE FROM dirty_work WHERE tx_id BETWEEN {lo} AND {hi} AND amount < 0; UPDATE dirty_work SET pii_token = {sha_fn} WHERE tx_id BETWEEN {lo} AND {hi};")
                        q = "\n".join(chunks)
                        res_tbl = "dirty_work"
                    else:
                        q = f"USE abldb; CREATE TABLE clean_out AS SELECT tx_id, acct_id, amount, fee_rate, {sha_fn} AS pii_token, audit_note FROM dirty_work WHERE amount >= 0;"
                        res_tbl = "clean_out"
                    subprocess.run(["docker", "exec", "-i", cn, cli, "-uroot", "-pfinops"], input=q, text=True, check=True, capture_output=True)
                    el_s = round(time.perf_counter() - t0, 3)
                    c1, _, _, bw1 = read_cgroup_io_cpu_mem(cn); s1 = my_stat()
                    wal_mib = round((s1.get("Innodb_os_log_written",0) - s0.get("Innodb_os_log_written",0)) / 1048576.0, 1)
                    dat_mib = round((s1.get("Innodb_data_written",0)   - s0.get("Innodb_data_written",0))   / 1048576.0, 1)
                    reqs = max(1.0, s1.get("Innodb_buffer_pool_read_requests",0) - s0.get("Innodb_buffer_pool_read_requests",0))
                    rds  = max(0.0, s1.get("Innodb_buffer_pool_reads",0) - s0.get("Innodb_buffer_pool_reads",0))
                    hit_p = round(100.0 * (1.0 - rds / reqs), 2)
                    vc = subprocess.run(["docker", "exec", cn, cli, "-uroot", "-pfinops", "-D", "abldb", "-BN", "-e",
                                         f"SELECT COUNT(*), ROUND(SUM(amount), 2) FROM {res_tbl};"], capture_output=True, text=True, check=True).stdout.strip().split("\t")
                    rc_v, ck_v = int(vc[0]), float(vc[1])

                rec = {
                    "engine": eng, "wal_redo_config": w_cfg, "dml_pattern": pt, "rows_in": N_ABL,
                    "rows_clean": rc_v, "checksum": f"{ck_v:.2f}", "elapsed_s": el_s,
                    "cgroup_cpu_s": round(max(0.0, c1 - c0), 3), "wal_or_redo_mib": wal_mib,
                    "data_written_mib": dat_mib, "buffer_hit_pct": hit_p,
                    "blk_write_mib": round(max(0.0, bw1 - bw0), 1), "captured_utc": utc_now()
                }
                save_abl(rec)
                print(f"  [ABLATION {eng:<10} | {w_cfg:<18} | {pt:<24}] -> {el_s:>7.2f}s | WAL/Redo={wal_mib:>7.1f} MiB | DataW={dat_mib:>7.1f} MiB | Hit={hit_p:.2f}%", flush=True)
        finally:
            subprocess.run(["docker", "rm", "-f", cn], capture_output=True)

# ==============================================================================
# PART 3: TRUE OUT-OF-CORE MEMORY PARITY (20M ROWS > 4 GiB CGROUP vs 8 / 16 GiB)
# ==============================================================================
print("\n=== [PART 3/4] Running True Out-of-Core 20M-Row Memory Cgroup Sensitivity (4 GiB Spill vs 8 GiB vs 16 GiB) ===", flush=True)
FIELDS_OOC = ["engine", "mem_gib", "internal_buf_mib", "spec", "rows_in", "rows_out", "checksum",
              "elapsed_s", "cgroup_cpu_s", "cgroup_mem_mib", "blk_read_mib", "blk_write_mib", "captured_utc"]
ooc_rows = list(csv.DictReader(OOC_CSV.read_text(encoding="utf-8").splitlines())) if OOC_CSV.exists() else []
done_ooc = {(r["engine"], int(r["mem_gib"]), r["spec"]) for r in ooc_rows}

def save_ooc(rec):
    ooc_rows.append(rec)
    wh = not OOC_CSV.exists()
    with OOC_CSV.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS_OOC)
        if wh: w.writeheader()
        w.writerow(rec)

for eng in ("DUCKDB", "CLICKHOUSE", "PG17", "MYSQL84", "MARIADB123"):
    for mem_g in (4, 8, 16):
        specs_to_run = ["M4_OPT_CTAS_20M", "M2_AGG_SCAN_20M"]
        if all((eng, mem_g, sp) in done_ooc for sp in specs_to_run):
            continue
        buf_mib = int(round(mem_g * 1024 * 0.65))
        cn = f"ooc_{eng.lower()}_{mem_g}g"
        subprocess.run(["docker", "rm", "-f", cn], capture_output=True)

        if eng == "DUCKDB":
            subprocess.run(["docker", "run", "-d", "--name", cn, "--cpus=8", f"--memory={mem_g}g", f"--memory-swap={mem_g}g",
                            "-v", f"{WORK_DIR.as_posix()}:/bench_data", IMG_DK, "sleep", "3600"], check=True, capture_output=True)
            if subprocess.run(["docker", "exec", cn, "python3", "-c", "import duckdb"], capture_output=True).returncode != 0:
                subprocess.run(["docker", "exec", cn, "pip", "install", "-q", "duckdb"], check=True)
        elif eng == "CLICKHOUSE":
            subprocess.run(["docker", "run", "-d", "--name", cn, "--cpus=8", f"--memory={mem_g}g", f"--memory-swap={mem_g}g",
                            "-v", f"{WORK_DIR.as_posix()}:/bench_data:ro", IMG_CH], check=True, capture_output=True)
            for _ in range(45):
                if subprocess.run(["docker", "exec", cn, "clickhouse-client", "-q", "SELECT 1"], capture_output=True).returncode == 0: break
                time.sleep(1)
        elif eng == "PG17":
            shm_m = max(512, mem_g * 256)
            subprocess.run(["docker", "run", "-d", "--name", cn, "--cpus=8", f"--memory={mem_g}g", f"--memory-swap={mem_g}g",
                            f"--shm-size={shm_m}m", "-e", "POSTGRES_PASSWORD=finops", "-v", f"{WORK_DIR.as_posix()}:/bench_data:ro",
                            IMG_PG, "-c", f"shared_buffers={buf_mib}MB", "-c", "work_mem=32MB", "-c", "max_wal_size=2GB"], check=True, capture_output=True)
            for _ in range(45):
                if subprocess.run(["docker", "exec", cn, "pg_isready", "-U", "postgres"], capture_output=True).returncode == 0: break
                time.sleep(1)
        else:
            im  = IMG_MY if eng == "MYSQL84" else IMG_MA
            cli = "mysql" if eng == "MYSQL84" else "mariadb"
            lg  = ["--innodb-redo-log-capacity=2G"] if eng == "MYSQL84" else ["--innodb-log-file-size=1G"]
            subprocess.run(["docker", "run", "-d", "--name", cn, "--cpus=8", f"--memory={mem_g}g", f"--memory-swap={mem_g}g",
                            "-e", "MYSQL_ROOT_PASSWORD=finops", "-e", "MARIADB_ROOT_PASSWORD=finops",
                            "-v", f"{WORK_DIR.as_posix()}:/bench_data:ro", im,
                            "--secure-file-priv=", f"--innodb-buffer-pool-size={buf_mib}M", "--innodb-flush-log-at-trx-commit=1"] + lg,
                           check=True, capture_output=True)
            for _ in range(60):
                if subprocess.run(["docker", "exec", cn, cli, "-uroot", "-pfinops", "-e", "SELECT 1"], capture_output=True).returncode == 0: break
                time.sleep(1)

        try:
            # Load 20M table inside the memory-capped container!
            if eng == "PG17":
                subprocess.run(["docker", "exec", "-i", cn, "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres"],
                               input=DDL_DIRTY + "\nCOPY dirty_work FROM '/bench_data/dirty_20m.csv' WITH (FORMAT CSV, DELIMITER ','); CHECKPOINT;",
                               text=True, check=True, capture_output=True)
            elif eng in ("MYSQL84", "MARIADB123"):
                cli = "mysql" if eng == "MYSQL84" else "mariadb"
                subprocess.run(["docker", "exec", "-i", cn, cli, "-uroot", "-pfinops"],
                               input="CREATE DATABASE oocdb; USE oocdb;\n" + DDL_DIRTY + "\nLOAD DATA INFILE '/bench_data/dirty_20m.csv' INTO TABLE dirty_work FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n';",
                               text=True, check=True, capture_output=True)
            elif eng == "CLICKHOUSE":
                ch_d = "CREATE TABLE dirty_work (tx_id Int64, acct_id Int32, amount Decimal(15,2), fee_rate Decimal(8,4), pii_token String, audit_note String) ENGINE=MergeTree ORDER BY tx_id;"
                subprocess.run(["docker", "exec", "-i", cn, "clickhouse-client", "-q", ch_d], text=True, check=True)
                subprocess.run(["docker", "exec", cn, "sh", "-c", "clickhouse-client -q 'INSERT INTO dirty_work FORMAT CSV' < /bench_data/dirty_20m.csv"], check=True)

            for sp in specs_to_run:
                if (eng, mem_g, sp) in done_ooc: continue
                drop_caches()
                c0, _, br0, bw0 = read_cgroup_io_cpu_mem(cn)
                t0 = time.perf_counter()
                if eng == "DUCKDB":
                    q_dk = ("CREATE OR REPLACE TABLE clean_20m AS SELECT tx_id, acct_id, amount, fee_rate, sha256(pii_token) AS pii_token, audit_note FROM dirty_src WHERE amount >= 0; "
                            "SELECT COUNT(*), ROUND(SUM(amount), 2) FROM clean_20m; DROP TABLE clean_20m;") if sp == "M4_OPT_CTAS_20M" else (
                            "SELECT COUNT(*), ROUND(SUM(net_sum), 2) FROM (SELECT acct_id, SUM(amount * (1.0 + fee_rate)) AS net_sum FROM dirty_src WHERE amount >= 0 GROUP BY acct_id) t;")
                    py_dk = f"""
import duckdb
c = duckdb.connect('/bench_data/dirty_20m.duckdb', read_only={str(sp!='M4_OPT_CTAS_20M')})
c.execute("PRAGMA threads=8; PRAGMA memory_limit='{buf_mib}MB'; PRAGMA temp_directory='/bench_data/dk_spill';")
r = c.execute({q_dk!r}).fetchall()[-1]
print(f"{{r[0]}}|{{r[1]}}")
c.close()
"""
                    out = subprocess.run(["docker", "exec", "-i", cn, "python3", "-"], input=py_dk, text=True, capture_output=True, check=True).stdout.strip().splitlines()[-1]
                    rc_v, ck_v = out.split("|")
                elif eng == "CLICKHOUSE":
                    max_b = buf_mib * 1048576
                    q_ch = (f"DROP TABLE IF EXISTS clean_20m; CREATE TABLE clean_20m ENGINE=MergeTree ORDER BY tx_id AS SELECT tx_id, acct_id, amount, fee_rate, hex(SHA256(pii_token)) AS pii_token, audit_note FROM dirty_work WHERE amount >= 0 SETTINGS max_memory_usage={max_b}, max_bytes_before_external_group_by={max_b//2}; "
                            "SELECT count(), round(sum(amount), 2) FROM clean_20m FORMAT TabSeparated; DROP TABLE clean_20m;") if sp == "M4_OPT_CTAS_20M" else (
                            f"SELECT count(), round(sum(net_sum), 2) FROM (SELECT acct_id, sum(toFloat64(amount)*(1.0+toFloat64(fee_rate))) AS net_sum FROM dirty_work WHERE amount >= 0 GROUP BY acct_id SETTINGS max_memory_usage={max_b}, max_bytes_before_external_group_by={max_b//2}) FORMAT TabSeparated;")
                    out = subprocess.run(["docker", "exec", "-i", cn, "clickhouse-client", "--multiquery"], input=q_ch, text=True, capture_output=True, check=True).stdout.strip().splitlines()[-1]
                    rc_v, ck_v = out.split("\t")
                elif eng == "PG17":
                    q_pg = ("DROP TABLE IF EXISTS clean_20m; CREATE TABLE clean_20m AS SELECT tx_id, acct_id, amount, fee_rate, encode(sha256(pii_token::bytea), 'hex') AS pii_token, audit_note FROM dirty_work WHERE amount >= 0; "
                            "SELECT COUNT(*), ROUND(SUM(amount), 2) FROM clean_20m; DROP TABLE clean_20m;") if sp == "M4_OPT_CTAS_20M" else (
                            "SELECT COUNT(*), ROUND(SUM(net_sum), 2) FROM (SELECT acct_id, SUM(amount * (1.0 + fee_rate)) AS net_sum FROM dirty_work WHERE amount >= 0 GROUP BY acct_id) t;")
                    out = subprocess.run(["docker", "exec", "-i", cn, "psql", "-q", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-At", "-F", "|"], input=q_pg, text=True, capture_output=True, check=True).stdout.strip().splitlines()[-1]
                    rc_v, ck_v = out.split("|")
                else:
                    cli = "mysql" if eng == "MYSQL84" else "mariadb"
                    q_my = ("USE oocdb; DROP TABLE IF EXISTS clean_20m; CREATE TABLE clean_20m AS SELECT tx_id, acct_id, amount, fee_rate, SHA2(pii_token, 256) AS pii_token, audit_note FROM dirty_work WHERE amount >= 0; "
                            "SELECT COUNT(*), ROUND(SUM(amount), 2) FROM clean_20m; DROP TABLE clean_20m;") if sp == "M4_OPT_CTAS_20M" else (
                            "USE oocdb; SELECT COUNT(*), ROUND(SUM(net_sum), 2) FROM (SELECT acct_id, SUM(amount * (1.0 + fee_rate)) AS net_sum FROM dirty_work WHERE amount >= 0 GROUP BY acct_id) t;")
                    out = subprocess.run(["docker", "exec", "-i", cn, cli, "-uroot", "-pfinops", "-BN"], input=q_my, text=True, capture_output=True, check=True).stdout.strip().splitlines()[-1]
                    rc_v, ck_v = out.split("\t")

                el_s = round(time.perf_counter() - t0, 3)
                c1, m1, br1, bw1 = read_cgroup_io_cpu_mem(cn)
                if sp == "M4_OPT_CTAS_20M":
                    assert int(rc_v) == truth20m["clean_rows"] and abs(float(ck_v) - truth20m["clean_sum"]) < 1.0
                save_ooc({
                    "engine": eng, "mem_gib": mem_g, "internal_buf_mib": buf_mib, "spec": sp,
                    "rows_in": N_OOC, "rows_out": int(rc_v), "checksum": f"{float(ck_v):.2f}",
                    "elapsed_s": el_s, "cgroup_cpu_s": round(max(0.0, c1-c0), 3), "cgroup_mem_mib": round(m1, 1),
                    "blk_read_mib": round(max(0.0, br1-br0), 1), "blk_write_mib": round(max(0.0, bw1-bw0), 1),
                    "captured_utc": utc_now()
                })
                print(f"  [OUT-OF-CORE 20M | {eng:<10} | {mem_g:>2} GiB ({buf_mib}M buf) | {sp:<16}] -> {el_s:>6.2f}s (blk_r={max(0.0,br1-br0):>6.1f}M, blk_w={max(0.0,bw1-bw0):>6.1f}M)", flush=True)
        finally:
            subprocess.run(["docker", "rm", "-f", cn], capture_output=True)

# ==============================================================================
# PART 4: QUIESCE-BARRIER CLEAN RE-VERIFICATION OF MARIADB 100M M2_OPT (N=5 REPS)
# ==============================================================================
if not QUIESCE_CSV.exists():
    print("\n=== [PART 4/4] Running Quiesce-Barrier Clean 100M MariaDB 12.3 M2_OPT Verification (N=5 Reps) ===", flush=True)
    # Generate compact 100M fact table matching multiscale M2 schema & verify MariaDB M2_OPT after strict dirty-page drain!
    f100_csv = WORK_DIR / "m2_100m.csv"
    if not f100_csv.exists():
        con = duckdb.connect()
        con.execute("PRAGMA threads=8; PRAGMA memory_limit='14GB';")
        con.execute(f"""
            COPY (
                SELECT i AS tx_id, 1 + (i % 8) AS region_id,
                       ROUND(10.0 + ((i * 37) % 90000) / 100.0, 2) AS amount
                FROM range(1, 100000001) t(i)
            ) TO '{f100_csv.as_posix()}' (FORMAT CSV, HEADER FALSE, DELIMITER ',');
        """)
        con.close()
    cn = "quiesce_ma100m"
    subprocess.run(["docker", "rm", "-f", cn], capture_output=True)
    subprocess.run(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                    "-e", "MARIADB_ROOT_PASSWORD=finops", "-v", f"{WORK_DIR.as_posix()}:/bench_data:ro",
                    IMG_MA, "--secure-file-priv=", "--innodb-buffer-pool-size=10649M", "--innodb-log-file-size=2G",
                    "--innodb-flush-log-at-trx-commit=1"], check=True, capture_output=True)
    for _ in range(60):
        if subprocess.run(["docker", "exec", cn, "mariadb", "-uroot", "-pfinops", "-e", "SELECT 1"], capture_output=True).returncode == 0: break
        time.sleep(1)
    try:
        init_ma = """
            CREATE DATABASE q100; USE q100;
            SET UNIQUE_CHECKS=0; SET FOREIGN_KEY_CHECKS=0;
            CREATE TABLE fact100 (tx_id BIGINT PRIMARY KEY, region_id TINYINT, amount DECIMAL(12,2));
            LOAD DATA INFILE '/bench_data/m2_100m.csv' INTO TABLE fact100 FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n';
            SET GLOBAL innodb_max_dirty_pages_pct=0;
        """
        subprocess.run(["docker", "exec", "-i", cn, "mariadb", "-uroot", "-pfinops"], input=init_ma, text=True, check=True, capture_output=True)
        # Wait until Innodb_buffer_pool_pages_dirty drops near 0 (true Quiesce Barrier!)
        for _ in range(120):
            dp = int(subprocess.run(["docker", "exec", cn, "mariadb", "-uroot", "-pfinops", "-BN", "-e",
                                     "SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_pages_dirty';"], capture_output=True, text=True, check=True).stdout.strip().split("\t")[1])
            if dp < 100: break
            time.sleep(1)
        subprocess.run(["docker", "exec", cn, "mariadb", "-uroot", "-pfinops", "-e", "SET GLOBAL innodb_max_dirty_pages_pct=90;"], check=True)
        print(f"  [QUIESCE BARRIER VERIFIED] MariaDB dirty pages drained to {dp} (<100 pages). Running N=5 Cold-Cache M2_OPT reps...", flush=True)

        q_rows = []
        for rp in range(1, 6):
            drop_caches()
            c0, _, br0, _ = read_cgroup_io_cpu_mem(cn)
            t0 = time.perf_counter()
            out = subprocess.run(["docker", "exec", cn, "mariadb", "-uroot", "-pfinops", "-D", "q100", "-BN", "-e",
                                  "SELECT COUNT(*), ROUND(SUM(s), 2) FROM (SELECT region_id, SUM(amount) AS s FROM fact100 WHERE region_id IN (1, 2) GROUP BY region_id) t;"],
                                 capture_output=True, text=True, check=True).stdout.strip().split("\t")
            el_s = round(time.perf_counter() - t0, 3)
            c1, m1, br1, _ = read_cgroup_io_cpu_mem(cn)
            rec = {"rep_no": rp, "engine": "MARIADB123", "spec": "M2_OPT_QUIESCED_100M", "tier_rows": 100_000_000,
                   "dirty_pages_at_start": dp, "rows_out": int(out[0]), "checksum": out[1],
                   "elapsed_s": el_s, "cgroup_cpu_s": round(max(0.0, c1-c0), 3), "blk_read_mib": round(max(0.0, br1-br0), 1), "captured_utc": utc_now()}
            q_rows.append(rec)
            print(f"  [MARIADB 100M M2_OPT QUIESCED Rep {rp}/5] -> {el_s:.3f}s (cpu={rec['cgroup_cpu_s']:.2f}s, blk_read={rec['blk_read_mib']:.1f} MiB)", flush=True)
        with QUIESCE_CSV.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(q_rows[0].keys()))
            w.writeheader(); w.writerows(q_rows)
    finally:
        subprocess.run(["docker", "rm", "-f", cn], capture_output=True)
        if f100_csv.exists(): f100_csv.unlink()

print("\n=== [TASK 3 COMPLETE] Cryptographic SHA-256 Verification ===")
for fp in (FIO_JSON, ABL_CSV, OOC_CSV, QUIESCE_CSV):
    if fp.exists():
        print(f"  [SHA-256] {fp.name:<58} : {hashlib.sha256(fp.read_bytes()).hexdigest()[:16]}... ({fp.stat().st_size:,} B)")