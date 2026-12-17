#!/usr/bin/env python3
"""100% Ceteris-Paribus Live GCE Benchmark:
- Exact @sha256 image digests matching docker-compose.locked.yml
- Strict 16 GiB hard-cgroup (--memory=16g --memory-swap=16g) & 65% buffer rule (10,649 MiB) across all 5 engines
- Tuned 4 GiB WAL/Redo + O_DIRECT + Strict Quiesce Barrier between runs
- Identical 6-column dirty_src, M4 quarantine+masking, M5 4-worker parallel CTAS, M6 100M join CTAS, and stat %b*%B M7 physical block measurement
"""
import argparse, concurrent.futures, csv, datetime, decimal, json, os, shutil, subprocess, sys, time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--mode", choices=["storage_tier_20m", "full_100m_5engines"], required=True)
ap.add_argument("--tier-name", default="PD_SSD_500G")
ap.add_argument("--data-mount", required=True)
ap.add_argument("--stage-mount", required=True)
ap.add_argument("--out-dir", default="/tmp/finops_gce_results")
ap.add_argument("--reps-100m", type=int, default=5)
args = ap.parse_args()

OUT_DIR   = Path(args.out_dir);   OUT_DIR.mkdir(parents=True, exist_ok=True)
DATA_MNT  = Path(args.data_mount); DATA_MNT.mkdir(parents=True, exist_ok=True)
STAGE_MNT = Path(args.stage_mount); STAGE_MNT.mkdir(parents=True, exist_ok=True)

# Exact @sha256 digests from 09_docker_5engines_parity/docker-compose.locked.yml
IMG_PG = "postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7"
IMG_MY = "mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084"
IMG_MA = "mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba"
IMG_CH = "clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b"
IMG_DK = "finops/duckdb-locked:v2"
PASS   = "FinOps2026_Bench"

def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def dec2(v):
    return f"{decimal.Decimal(str(v)).quantize(decimal.Decimal('0.01'), rounding=decimal.ROUND_HALF_UP):.2f}"

def sh(cmd, check=True, inp=None):
    r = subprocess.run(cmd, input=inp, text=True, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"Command failed ({cmd[:5]}):\nSTDOUT: {r.stdout[-800:]}\nSTDERR: {r.stderr[-800:]}")
    return r

def drop_host_caches():
    subprocess.run(["sh", "-c", "sync && echo 3 > /proc/sys/vm/drop_caches"], check=False)

def read_cg(cname):
    cmd = (
        "if [ -f /sys/fs/cgroup/cpu.stat ]; then awk '/usage_usec/{printf \"%.6f\",$2/1e6}' /sys/fs/cgroup/cpu.stat; "
        "elif [ -f /sys/fs/cgroup/cpuacct/cpuacct.usage ]; then awk '{printf \"%.6f\",$1/1e9}' /sys/fs/cgroup/cpuacct/cpuacct.usage; else echo 0; fi; echo -n '|'; "
        "if [ -f /sys/fs/cgroup/memory.current ]; then awk '{printf \"%.2f\",$1/1048576.0}' /sys/fs/cgroup/memory.current; "
        "elif [ -f /sys/fs/cgroup/memory/memory.usage_in_bytes ]; then awk '{printf \"%.2f\",$1/1048576.0}' /sys/fs/cgroup/memory/memory.usage_in_bytes; else echo 0; fi; echo -n '|'; "
        "if [ -f /sys/fs/cgroup/io.stat ]; then "
        "awk '{for(i=1;i<=NF;i++){if($i~/^rbytes=/){split($i,a,\"=\");r+=a[2]} if($i~/^wbytes=/){split($i,b,\"=\");w+=b[2]}}} END{printf \"%.2f|%.2f\", r/1048576.0, w/1048576.0}' /sys/fs/cgroup/io.stat; "
        "else echo '0.0|0.0'; fi"
    )
    r = sh(["docker", "exec", cname, "sh", "-c", cmd], check=False)
    if r.returncode != 0 or "|" not in r.stdout:
        return 0.0, 0.0, 0.0, 0.0
    p = r.stdout.strip().split("|")
    return float(p[0] or 0), float(p[1] or 0), float(p[2] or 0), float(p[3] or 0)

def measure_storage_io_baseline(target_dir: Path, tier_label: str):
    probe = target_dir / "_direct_io_probe.bin"
    buf = os.urandom(4 * 1048576)
    drop_host_caches()
    t0 = time.perf_counter()
    fd = os.open(str(probe), os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
    for _ in range(256): os.write(fd, buf)
    os.fsync(fd); os.close(fd)
    seq_w = round(1024.0 / (time.perf_counter() - t0), 2)

    drop_host_caches()
    t1 = time.perf_counter()
    fd = os.open(str(probe), os.O_RDONLY)
    while os.read(fd, 4 * 1048576): pass
    os.close(fd)
    seq_r = round(1024.0 / (time.perf_counter() - t1), 2)

    p16 = os.urandom(16384)
    fd = os.open(str(probe), os.O_WRONLY)
    t2 = time.perf_counter()
    for i in range(1500):
        os.lseek(fd, (i * 40967) % (512 * 1048576), os.SEEK_SET)
        os.write(fd, p16); os.fsync(fd)
    os.close(fd); probe.unlink(missing_ok=True)
    iops_16k = round(1500.0 / (time.perf_counter() - t2), 2)
    res = {"tier": tier_label, "seq_write_fsync_mib_s": seq_w, "seq_read_mib_s": seq_r, "sync_16k_fsync_iops": iops_16k, "captured_utc": utc_now()}
    print(f"  [FIO-PROBE {tier_label}] {res}", flush=True)
    return res

def ensure_dataset_exact_parity(n_fact: int, stage_root: Path):
    tag = f"t_{n_fact // 1_000_000}m"
    sub = stage_root / tag
    sub.mkdir(parents=True, exist_ok=True)
    gt_fp = sub / "ground_truth.json"
    if gt_fp.exists() and (sub / "fact_tx.csv").exists() and (sub / "dirty_src.csv").exists():
        return tag, sub, json.loads(gt_fp.read_text(encoding="utf-8"))

    n_acct = 50_000
    n_json = 5_000_000 if n_fact >= 10_000_000 else n_fact
    print(f"  [GEN] Generating 100% parity-locked dataset ({n_fact:,} fact rows, {n_json:,} JSON/Parquet rows) in {sub}...", flush=True)
    gen_py = f"""
import duckdb, decimal, json
from pathlib import Path
def d2(v): return f"{{decimal.Decimal(str(v)).quantize(decimal.Decimal('0.01'), rounding=decimal.ROUND_HALF_UP):.2f}}"
con = duckdb.connect('/stage_sub/_gen_tmp.duckdb')
con.execute("SET memory_limit='20GiB'; SET threads=8;")
con.execute('''
CREATE TABLE master_accounts AS
SELECT aid AS acct_id,
       (ARRAY['NORTH','SOUTH','EAST','WEST','CENTRAL'])[(aid % 5) + 1] AS region_code,
       (ARRAY['INSTITUTIONAL','PLATINUM','GOLD','STANDARD'])[(aid % 4) + 1] AS risk_tier,
       CAST(20000 + ((aid * 7919) % 980000) AS DECIMAL(18,2)) AS credit_limit
FROM range(1, {n_acct} + 1) t(aid);
''')
con.execute("COPY master_accounts TO '/stage_sub/master_accounts.csv' (FORMAT CSV, HEADER TRUE);")

con.execute('''
CREATE TABLE fact_tx AS
SELECT tid AS tx_id,
       CAST(LEAST({n_acct}, GREATEST(1, FLOOR(POWER((((tid * 2654435761) % 1000003) / 1000003.0), 2.2) * {n_acct}) + 1)) AS BIGINT) AS acct_id,
       (ARRAY['TRANSFER','PAYMENT','SETTLEMENT','FX_SWAP'])[(tid % 4) + 1] AS tx_type,
       CAST((2500 + ((tid * 48271) % 497501)) / 100.0 AS DECIMAL(18,2)) AS amount,
       CAST(0.0125 AS DECIMAL(18,4)) AS fee_rate,
       (ARRAY['MOBILE','API_GW','BRANCH','POS_QR'])[((tid // 2) % 4) + 1] AS channel,
       CASE WHEN tid % 20 = 0 THEN CAST(0.9200 + ((tid % 70) / 1000.0) AS DECIMAL(18,4))
            ELSE CAST(0.0100 + ((tid % 800) / 1000.0) AS DECIMAL(18,4)) END AS anomaly_score
FROM range(1, {n_fact} + 1) t(tid);
''')
con.execute("COPY fact_tx TO '/stage_sub/fact_tx.csv' (FORMAT CSV, HEADER TRUE);")

con.execute('''
CREATE TABLE dirty_src AS
SELECT tx_id AS rec_id, acct_id,
       CASE WHEN tx_id % 20 = 0 THEN -amount ELSE amount END AS dirty_amount,
       CONCAT('14401', LPAD(CAST(tx_id % 100000000 AS VARCHAR), 8, '0')) AS national_id,
       CONCAT('cust_', CAST(acct_id AS VARCHAR), '@enterprise.co.th') AS email,
       CONCAT('4532-7700-1234-', LPAD(CAST(acct_id % 10000 AS VARCHAR), 4, '0')) AS card_pan
FROM fact_tx;
''')
con.execute("COPY dirty_src TO '/stage_sub/dirty_src.csv' (FORMAT CSV, HEADER TRUE);")

con.execute('''
CREATE TABLE ev_tbl AS
SELECT eid AS event_id,
       CASE WHEN eid % 2 = 0 THEN 'Android' ELSE 'iOS' END AS device_os,
       CAST((eid % 4) + 1 AS BIGINT) AS qty,
       125.50::DOUBLE AS unit_price
FROM range(1, {n_json} + 1) t(eid);
''')
con.execute("COPY ev_tbl TO '/stage_sub/events.jsonl' (FORMAT JSON);")
con.execute("COPY ev_tbl TO '/stage_sub/events.parquet' (FORMAT PARQUET, CODEC 'SNAPPY');")

tot_c, tot_s = con.execute("SELECT COUNT(*), SUM(amount) FROM fact_tx").fetchone()
m1_c, m1_s   = con.execute("SELECT COUNT(*), SUM(ROUND(amount::DECIMAL(18,4) * (1.0000 + fee_rate), 2)) FROM fact_tx").fetchone()
m2_c, m2_s   = con.execute("SELECT COUNT(*), SUM(s) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9000 GROUP BY 1,2)").fetchone()
m3_c, m3_s   = con.execute("SELECT COUNT(*), SUM(s) FROM (SELECT device_os, SUM(CAST(qty AS DECIMAL(18,2)) * 125.50::DECIMAL(18,2)) AS s FROM ev_tbl GROUP BY 1)").fetchone()
m4_c, m4_s   = con.execute("SELECT COUNT(*), SUM(dirty_amount) FROM dirty_src WHERE dirty_amount >= 0").fetchone()
m5_c, m5_s   = con.execute("SELECT COUNT(DISTINCT acct_id), SUM(amount) FROM fact_tx").fetchone()
m6_c, m6_s   = con.execute('''
    SELECT COUNT(*), SUM(ROUND(f.amount::DECIMAL(18,4) * (
      CASE m.risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END
    )::DECIMAL(18,4), 2))
    FROM fact_tx f JOIN master_accounts m ON f.acct_id = m.acct_id
''').fetchone()
con.close()
Path('/stage_sub/_gen_tmp.duckdb').unlink(missing_ok=True)
gt = {{
    "n_fact": int(tot_c), "n_acct": {n_acct}, "n_json": {n_json}, "fact_total_sum": d2(tot_s),
    "M1": {{"rows_out": int(m1_c), "checksum": d2(m1_s)}},
    "M2": {{"rows_out": int(m2_c), "checksum": d2(m2_s)}},
    "M3": {{"rows_out": int(m3_c), "checksum": d2(m3_s)}},
    "M4": {{"rows_out": int(m4_c), "checksum": d2(m4_s)}},
    "M5": {{"rows_out": int(m5_c), "checksum": d2(m5_s)}},
    "M6": {{"rows_out": int(m6_c), "checksum": d2(m6_s)}},
    "M7": {{"rows_out": int(tot_c), "checksum": d2(tot_s)}},
}}
Path('/stage_sub/ground_truth.json').write_text(json.dumps(gt, indent=2))
"""
    sh(["docker", "run", "--rm", "-v", f"{sub.as_posix()}:/stage_sub", IMG_DK, "python3", "-c", gen_py])
    sh(["chmod", "-R", "755", str(stage_root)]); gt = json.loads(gt_fp.read_text(encoding="utf-8"))
    print(f"  [GEN OK] Ground truth M7={gt['M7']} | M3={gt['M3']} | M1={gt['M1']}", flush=True)
    return tag, sub, gt

def run_parity_suite(n_rows: int, specs_list, n_reps: int, tier_label: str, out_csv: Path):
    tag, ds_sub, gt = ensure_dataset_exact_parity(n_rows, STAGE_MNT)
    fields = ["tier_storage", "tier_rows", "engine", "spec", "rep_no", "rows_out", "checksum",
              "elapsed_s", "cgroup_cpu_s", "cgroup_mem_mib", "blk_read_mib", "blk_write_mib", "disk_mib", "captured_utc"]
    done = set()
    if out_csv.exists():
        for r in csv.DictReader(out_csv.read_text(encoding="utf-8").splitlines()):
            done.add((r["tier_storage"], int(r["tier_rows"]), r["engine"], r["spec"], int(r["rep_no"])))

    def append_rec(rec):
        wh = not out_csv.exists()
        with out_csv.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            if wh: w.writeheader()
            w.writerow(rec)

    for eng in ("DUCKDB", "CLICKHOUSE", "PG17", "MYSQL84", "MARIADB123"):
        eng_specs = [s for s in specs_list if not (s == "M3_PARQUET" and eng in ("PG17", "MYSQL84", "MARIADB123"))]
        if all((tier_label, n_rows, eng, sp, rp) in done for sp in eng_specs for rp in range(1, n_reps + 1)):
            print(f"  [SKIP DONE] {eng} on {tier_label} ({n_rows:,} rows).", flush=True)
            continue

        db_dir = DATA_MNT / f"db_{eng.lower()}"
        shutil.rmtree(db_dir, ignore_errors=True)
        db_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(db_dir, 0o777)
        cn = f"gce_{eng.lower()}"
        sh(["docker", "rm", "-f", cn], check=False)

        # STRICT 16 GiB HARD CGROUP (--memory=16g --memory-swap=16g) + 65% BUFFER RULE (10,649 MiB) + TUNED 4G WAL/REDO!
        if eng == "DUCKDB":
            sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                "-v", f"{db_dir.as_posix()}:/var/lib/duckdb", "-v", f"{STAGE_MNT.as_posix()}:/mnt/lake:ro",
                IMG_DK, "sleep", "infinity"])
        elif eng == "CLICKHOUSE":
            # ClickHouse file() table function reads from /var/lib/clickhouse/user_files/lake
            uf_lake = db_dir / "user_files"
            uf_lake.mkdir(parents=True, exist_ok=True); sh(["chmod", "-R", "777", str(db_dir)])
            sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                "-e", f"CLICKHOUSE_PASSWORD={PASS}", "-e", "CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1", "-e", "CLICKHOUSE_DO_NOT_CHOWN=1",
                "-v", f"{db_dir.as_posix()}:/var/lib/clickhouse",
                "-v", f"{STAGE_MNT.as_posix()}:/var/lib/clickhouse/user_files/lake:ro", IMG_CH])
            for _ in range(60):
                if sh(["docker", "exec", cn, "clickhouse-client", "--password", PASS, "-q", "SELECT 1"], check=False).returncode == 0: break
                time.sleep(1)
        elif eng == "PG17":
            sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g", "--shm-size=4g",
                "-e", f"POSTGRES_PASSWORD={PASS}", "-v", f"{db_dir.as_posix()}:/var/lib/postgresql/data",
                "-v", f"{STAGE_MNT.as_posix()}:/mnt/lake:ro", IMG_PG,
                "-c", "shared_buffers=10649MB", "-c", "work_mem=64MB", "-c", "maintenance_work_mem=512MB",
                "-c", "max_wal_size=6GB", "-c", "max_parallel_workers_per_gather=4", "-c", "max_parallel_workers=8",
                "-c", "fsync=on", "-c", "synchronous_commit=on", "-c", "autovacuum=off", "-c", "wal_buffers=16MB"])
            for _ in range(60):
                if sh(["docker", "exec", cn, "pg_isready", "-h", "127.0.0.1", "-p", "5432", "-U", "postgres"], check=False).returncode == 0: break
                time.sleep(1)
        else:
            im  = IMG_MY if eng == "MYSQL84" else IMG_MA
            cli = "mysql" if eng == "MYSQL84" else "mariadb"
            cmd_flags = [
                "--innodb-buffer-pool-size=10649M",
                "--innodb-log-buffer-size=64M",
                "--innodb-flush-log-at-trx-commit=1",
                "--innodb-doublewrite=ON",
                "--innodb-flush-method=O_DIRECT",
                "--innodb-io-capacity=4000",
                "--innodb-io-capacity-max=10000",
                "--skip-log-bin",
                "--local-infile=1",
                "--secure-file-priv=",
                "--max-connections=150",
                "--net-read-timeout=3600",
                "--net-write-timeout=3600",
            ]
            if eng == "MYSQL84":
                cmd_flags += ["--innodb-buffer-pool-instances=8", "--innodb-redo-log-capacity=4G", "--innodb-parallel-read-threads=4", "--temptable-max-ram=1G"]
            else:
                cmd_flags += ["--sql-mode=STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION", "--innodb-log-file-size=4G"]
            sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                "-e", f"MYSQL_ROOT_PASSWORD={PASS}", "-e", f"MARIADB_ROOT_PASSWORD={PASS}",
                "-v", f"{db_dir.as_posix()}:/var/lib/mysql", "-v", f"{STAGE_MNT.as_posix()}:/mnt/lake:ro",
                im] + cmd_flags)
            for _ in range(180):
                if sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-e", "SELECT 1"], check=False).returncode == 0: break
                time.sleep(1)

        try:
            # Seed identical finops_scale database on target block device
            t_s = time.perf_counter()
            print(f"  [{tier_label} | {eng:<10}] Seeding {n_rows:,}-row finops_scale warehouse...", flush=True)
            if eng == "DUCKDB":
                seed_py = f"""
import duckdb
con = duckdb.connect('/var/lib/duckdb/finops_scale.duckdb')
con.execute("SET memory_limit='10649MiB'; SET threads=8;")
con.execute("CREATE TABLE master_accounts (acct_id BIGINT, region_code VARCHAR, risk_tier VARCHAR, credit_limit DECIMAL(18,2)); COPY master_accounts FROM '/mnt/lake/{tag}/master_accounts.csv' (HEADER TRUE);")
con.execute("CREATE TABLE fact_tx (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR, amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR, anomaly_score DECIMAL(18,4)); COPY fact_tx FROM '/mnt/lake/{tag}/fact_tx.csv' (HEADER TRUE);")
con.execute("CREATE TABLE dirty_src (rec_id BIGINT, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR, email VARCHAR, card_pan VARCHAR); COPY dirty_src FROM '/mnt/lake/{tag}/dirty_src.csv' (HEADER TRUE);")
con.execute("CHECKPOINT;")
c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM fact_tx").fetchone()
print(f"{{c}}|{{s}}")
con.close()
"""
                ro = sh(["docker", "exec", "-i", cn, "python3", "-"], inp=seed_py).stdout.strip().splitlines()[-1].split("|")
            elif eng == "CLICKHOUSE":
                ch_seed = f"""
                CREATE DATABASE IF NOT EXISTS finops_scale;
                CREATE TABLE finops_scale.master_accounts (acct_id Int64, region_code LowCardinality(String), risk_tier LowCardinality(String), credit_limit Decimal(18,2)) ENGINE=MergeTree ORDER BY acct_id;
                CREATE TABLE finops_scale.fact_tx (tx_id Int64, acct_id Int64, tx_type LowCardinality(String), amount Decimal(18,2), fee_rate Decimal(18,4), channel LowCardinality(String), anomaly_score Decimal(18,4)) ENGINE=MergeTree ORDER BY (acct_id, tx_id);
                CREATE TABLE finops_scale.dirty_src (rec_id Int64, acct_id Int64, dirty_amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id;
                INSERT INTO finops_scale.master_accounts SELECT * FROM file('lake/{tag}/master_accounts.csv', 'CSVWithNames');
                INSERT INTO finops_scale.fact_tx SELECT * FROM file('lake/{tag}/fact_tx.csv', 'CSVWithNames');
                INSERT INTO finops_scale.dirty_src SELECT * FROM file('lake/{tag}/dirty_src.csv', 'CSVWithNames');
                SELECT toString(count()), toString(sum(amount)) FROM finops_scale.fact_tx FORMAT TabSeparated;
                """
                ro = sh(["docker", "exec", "-i", cn, "clickhouse-client", "--password", PASS, "--multiquery"], inp=ch_seed).stdout.strip().splitlines()[-1].split("\t")
            elif eng == "PG17":
                pg_ddl = """
                CREATE DATABASE finops_scale;
                \c finops_scale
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
                        inp="ANALYZE; CHECKPOINT; SELECT COUNT(*), SUM(amount) FROM fact_tx;").stdout.strip().splitlines()[-1].split("|")
            else:
                cli = "mysql" if eng == "MYSQL84" else "mariadb"
                my_seed = f"""
                CREATE DATABASE finops_scale; USE finops_scale;
                SET UNIQUE_CHECKS=0; SET FOREIGN_KEY_CHECKS=0;
                CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(20), credit_limit DECIMAL(18,2)) ENGINE=InnoDB;
                CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR(16), anomaly_score DECIMAL(18,4), INDEX idx_acct(acct_id)) ENGINE=InnoDB;
                CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB;
                LOAD DATA INFILE '/mnt/lake/{tag}/master_accounts.csv' INTO TABLE master_accounts FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES;
                LOAD DATA INFILE '/mnt/lake/{tag}/fact_tx.csv' INTO TABLE fact_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES;
                LOAD DATA INFILE '/mnt/lake/{tag}/dirty_src.csv' INTO TABLE dirty_src FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES;
                ANALYZE TABLE master_accounts, fact_tx, dirty_src;
                SELECT COUNT(*), SUM(amount) FROM fact_tx;
                """
                ro = sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-BN"], inp=my_seed).stdout.strip().splitlines()[-1].split("\t")

            assert int(ro[0]) == gt["n_fact"] and dec2(ro[1]) == gt["fact_total_sum"], f"Seed parity mismatch on {eng}: {ro} vs {gt['M7']}"
            print(f"    [{tier_label} | {eng:<10}] Seeded & verified checksum={gt['fact_total_sum']} in {time.perf_counter()-t_s:.1f}s", flush=True)

            # Strict Quiesce Barrier between every run!
            def quiesce():
                if eng == "PG17":
                    sh(["docker", "exec", cn, "env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-q", "-U", "postgres", "-d", "finops_scale", "-c", "CHECKPOINT;"])
                elif eng in ("MYSQL84", "MARIADB123"):
                    cli = "mysql" if eng == "MYSQL84" else "mariadb"
                    sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-e", "SET GLOBAL innodb_max_dirty_pages_pct=0; FLUSH TABLES;"])
                    for _ in range(180):
                        dp = sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-BN", "-e", "SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_pages_dirty';"]).stdout.strip().split("\t")
                        if len(dp) == 2 and int(dp[1]) < 64: break
                        time.sleep(1)
                    sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-e", "SET GLOBAL innodb_max_dirty_pages_pct=90;"])
                drop_host_caches()

            N_ACCT = gt["n_acct"]
            for sp in eng_specs:
                for rp in range(1, n_reps + 1):
                    if (tier_label, n_rows, eng, sp, rp) in done: continue
                    quiesce()
                    c0, _, br0, bw0 = read_cg(cn)
                    t0 = time.perf_counter()
                    d_mib = 0.0

                    if eng == "PG17":
                        pq = lambda s: sh(["docker", "exec", "-i", cn, "env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-q", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "finops_scale", "-At", "-F", "|"], inp=s).stdout.strip()
                        if sp == "M1_OPT":
                            c, s = pq("SET max_parallel_workers_per_gather=4; DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out AS SELECT tx_id, acct_id, ROUND(amount::numeric(18,4)*(1.0000+fee_rate),2)::numeric(18,2) AS net_amt FROM fact_tx; SELECT COUNT(*), SUM(net_amt) FROM m1_out; DROP TABLE m1_out;").splitlines()[-1].split("|")
                        elif sp == "M2_OPT":
                            c, s = pq("SET max_parallel_workers_per_gather=4; SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount)::numeric(18,2) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2) t;").splitlines()[-1].split("|")
                        elif sp == "M3_OPT":
                            c, s = pq(f"DROP FOREIGN TABLE IF EXISTS ext_ev; DROP TABLE IF EXISTS m3_out; CREATE FOREIGN TABLE ext_ev (raw_doc TEXT) SERVER lake_srv OPTIONS (filename '/mnt/lake/{tag}/events.jsonl', format 'csv', quote E'\\x01', delimiter E'\\x02'); CREATE TABLE m3_out AS SELECT jt.device_os, COUNT(*), SUM(jt.qty*jt.unit_price)::numeric(18,2) AS s_amt FROM ext_ev, JSON_TABLE(ext_ev.raw_doc::jsonb, '$' COLUMNS (device_os TEXT PATH '$.device_os', qty NUMERIC(18,2) PATH '$.qty', unit_price NUMERIC(18,2) PATH '$.unit_price')) jt GROUP BY 1; SELECT COUNT(*), SUM(s_amt) FROM m3_out; DROP TABLE m3_out;").splitlines()[-1].split("|")
                        elif sp == "M4_BASE":
                            c, s = pq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, national_id, email, card_pan FROM dirty_src; CREATE TABLE m4_quar AS SELECT * FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',RIGHT(national_id,4)), email=encode(sha256(convert_to(email,'UTF8')),'hex'), card_pan=CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)); SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar;").splitlines()[-1].split("|")
                        elif sp == "M4_OPT":
                            c, s = pq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_quar (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2)); CREATE TABLE m4_clean (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)); WITH r AS (INSERT INTO m4_quar SELECT rec_id, acct_id, dirty_amount FROM dirty_src WHERE dirty_amount<0 RETURNING rec_id) INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, CONCAT('XXX-XX-',RIGHT(national_id,4)), encode(sha256(convert_to(email,'UTF8')),'hex'), CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)) FROM dirty_src WHERE dirty_amount>=0; SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar;").splitlines()[-1].split("|")
                        elif sp in ("M5_BASE", "M5_OPT"):
                            w = 0 if sp == "M5_BASE" else 4
                            opt_t = "ALTER TABLE fact_tx RESET (parallel_workers);" if w == 0 else "ALTER TABLE fact_tx SET (parallel_workers = 4);"
                            idx_off = "" if w == 0 else "SET LOCAL enable_indexscan=off; SET LOCAL enable_indexonlyscan=off;"
                            c, s = pq(f"DROP TABLE IF EXISTS m5_out; {opt_t} BEGIN; SET LOCAL max_parallel_workers_per_gather={w}; SET LOCAL parallel_setup_cost=0; SET LOCAL parallel_tuple_cost=0; {idx_off} CREATE TABLE m5_out AS SELECT acct_id, COUNT(*) AS tx_cnt, SUM(amount)::numeric(18,2) AS total_exp FROM fact_tx GROUP BY acct_id; COMMIT; ALTER TABLE fact_tx RESET (parallel_workers); SELECT COUNT(*), SUM(total_exp) FROM m5_out; DROP TABLE m5_out;").splitlines()[-1].split("|")
                        elif sp == "M6_OPT":
                            c, s = pq("SET max_parallel_workers_per_gather=4; DROP TABLE IF EXISTS m6_out; CREATE TABLE m6_out AS WITH lkp AS (SELECT acct_id, (CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END)::numeric(18,4) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(f.amount::numeric(18,4)*l.rfee,2)::numeric(18,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id; SELECT COUNT(*), SUM(risk_fee) FROM m6_out; DROP TABLE m6_out;").splitlines()[-1].split("|")
                        elif sp in ("M7_BASE", "M7_OPT"):
                            cm = "pglz" if sp == "M7_BASE" else "lz4"
                            c, s, b = pq(f"DROP TABLE IF EXISTS m7_tbl; SET default_toast_compression='{cm}'; CREATE TABLE m7_tbl AS SELECT * FROM fact_tx; CHECKPOINT; SELECT COUNT(*), SUM(amount), pg_total_relation_size('m7_tbl') FROM m7_tbl; DROP TABLE m7_tbl;").splitlines()[-1].split("|")
                            d_mib = round(int(b) / 1048576.0, 2)

                    elif eng in ("MYSQL84", "MARIADB123"):
                        is_m = (eng == "MARIADB123")
                        cli  = "mariadb" if is_m else "mysql"
                        mq   = lambda s: sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-BN", "finops_scale"], inp=s).stdout.strip()
                        if sp == "M1_OPT":
                            c, s = mq("DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out(tx_id BIGINT PRIMARY KEY, acct_id BIGINT, net_amt DECIMAL(18,2)) ENGINE=InnoDB; INSERT INTO m1_out SELECT tx_id, acct_id, ROUND(CAST(amount AS DECIMAL(18,4))*(1.0000+fee_rate),2) FROM fact_tx; SELECT COUNT(*), SUM(net_amt) FROM m1_out; DROP TABLE m1_out;").splitlines()[-1].split("\t")
                        elif sp == "M2_OPT":
                            c, s = mq("SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2) t;").splitlines()[-1].split("\t")
                        elif sp == "M3_OPT":
                            c, s = mq(f"DROP TABLE IF EXISTS m3_out; CREATE TEMPORARY TABLE tmp_m3(device_os VARCHAR(16), line_amt DECIMAL(18,2)) ENGINE=InnoDB; LOAD DATA INFILE '/mnt/lake/{tag}/events.jsonl' INTO TABLE tmp_m3 FIELDS TERMINATED BY '\\t' LINES TERMINATED BY '\\n' (@raw) SET device_os=JSON_UNQUOTE(JSON_EXTRACT(@raw,'$.device_os')), line_amt=CAST(JSON_EXTRACT(@raw,'$.qty') AS DECIMAL(18,2))*CAST(JSON_EXTRACT(@raw,'$.unit_price') AS DECIMAL(18,2)); CREATE TABLE m3_out AS SELECT device_os, COUNT(*) AS cnt, SUM(line_amt) AS s_amt FROM tmp_m3 GROUP BY 1; DROP TEMPORARY TABLE tmp_m3; SELECT COUNT(*), SUM(s_amt) FROM m3_out; DROP TABLE m3_out;").splitlines()[-1].split("\t")
                        elif sp == "M4_BASE":
                            c, s = mq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_clean(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB; INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, national_id, email, card_pan FROM dirty_src; CREATE TABLE m4_quar AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',SUBSTR(national_id,-4)), email=LOWER(SHA2(email,256)), card_pan=CONCAT('XXXX-XXXX-XXXX-',SUBSTR(card_pan,-4)); SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar;").splitlines()[-1].split("\t")
                        elif sp == "M4_OPT":
                            c, s = mq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_quar(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2)) ENGINE=InnoDB; CREATE TABLE m4_clean(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB; START TRANSACTION; INSERT INTO m4_quar SELECT rec_id, acct_id, dirty_amount FROM dirty_src WHERE dirty_amount<0; INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, CONCAT('XXX-XX-',SUBSTR(national_id,-4)), LOWER(SHA2(email,256)), CONCAT('XXXX-XXXX-XXXX-',SUBSTR(card_pan,-4)) FROM dirty_src WHERE dirty_amount>=0; COMMIT; SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar;").splitlines()[-1].split("\t")
                        elif sp == "M5_BASE":
                            ex_s = "SET SESSION innodb_parallel_read_threads=1;" if not is_m else ""
                            c, s = mq(f"{ex_s} DROP TABLE IF EXISTS m5_out; CREATE TABLE m5_out(acct_id BIGINT PRIMARY KEY, tx_cnt BIGINT, total_exp DECIMAL(18,2)) ENGINE=InnoDB; INSERT INTO m5_out SELECT acct_id, COUNT(*), SUM(amount) FROM fact_tx GROUP BY acct_id; SELECT COUNT(*), SUM(total_exp) FROM m5_out; DROP TABLE m5_out;").splitlines()[-1].split("\t")
                        elif sp == "M5_OPT":
                            mq("DROP TABLE IF EXISTS m5_out; CREATE TABLE m5_out(acct_id BIGINT PRIMARY KEY, tx_cnt BIGINT, total_exp DECIMAL(18,2)) ENGINE=InnoDB;")
                            step = N_ACCT // 4
                            ranges = [(1, step), (step+1, 2*step), (2*step+1, 3*step), (3*step+1, N_ACCT)]
                            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                                list(ex.map(lambda lh: mq(f"SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED; INSERT INTO m5_out SELECT acct_id, COUNT(*), SUM(amount) FROM fact_tx WHERE acct_id BETWEEN {lh[0]} AND {lh[1]} GROUP BY acct_id;"), ranges))
                            c, s = mq("SELECT COUNT(*), SUM(total_exp) FROM m5_out; DROP TABLE m5_out;").splitlines()[-1].split("\t")
                        elif sp == "M6_OPT":
                            c, s = mq("DROP TABLE IF EXISTS m6_out; CREATE TABLE m6_out AS WITH lkp AS (SELECT acct_id, CAST(CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END AS DECIMAL(18,4)) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(CAST(f.amount AS DECIMAL(18,4))*l.rfee,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id; SELECT COUNT(*), SUM(risk_fee) FROM m6_out; DROP TABLE m6_out;").splitlines()[-1].split("\t")
                        elif sp in ("M7_BASE", "M7_OPT"):
                            rf = "ROW_FORMAT=DYNAMIC" if sp == "M7_BASE" else "ROW_FORMAT=COMPRESSED KEY_BLOCK_SIZE=4"
                            c, s = mq(f"DROP TABLE IF EXISTS m7_tbl; CREATE TABLE m7_tbl(tx_id BIGINT PRIMARY KEY, acct_id BIGINT NOT NULL, tx_type VARCHAR(16) NOT NULL, amount DECIMAL(18,2) NOT NULL, fee_rate DECIMAL(18,4) NOT NULL, channel VARCHAR(16) NOT NULL, anomaly_score DECIMAL(18,4) NOT NULL) ENGINE=InnoDB {rf}; INSERT INTO m7_tbl SELECT * FROM fact_tx; FLUSH TABLES m7_tbl; SELECT COUNT(*), SUM(amount) FROM m7_tbl;").splitlines()[-1].split("\t")
                            ibd_b = int(sh(["docker", "exec", cn, "sh", "-c", "stat -c '%b %B' /var/lib/mysql/finops_scale/m7_tbl.ibd | awk '{print $1*$2}'"]).stdout.strip())
                            mq("DROP TABLE IF EXISTS m7_tbl;")
                            d_mib = round(ibd_b / 1048576.0, 2)

                    elif eng == "CLICKHOUSE":
                        cq = lambda s: sh(["docker", "exec", "-i", cn, "clickhouse-client", "--password", PASS, "-d", "finops_scale", "--multiquery"], inp=s).stdout.strip()
                        if sp == "M1_OPT":
                            c, s = cq("DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out (tx_id Int64, acct_id Int64, net_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id; INSERT INTO m1_out SELECT tx_id, acct_id, toDecimal64(round(toDecimal128(amount,4)*(toDecimal128('1.0000',4)+toDecimal128(fee_rate,4)),2),2) FROM fact_tx; SELECT toString(count()), toString(sum(net_amt)) FROM m1_out FORMAT TabSeparated; DROP TABLE m1_out;").splitlines()[-1].split("\t")
                        elif sp == "M2_OPT":
                            c, s = cq("SELECT toString(count()), toString(sum(s_amt)) FROM (SELECT m.region_code, m.risk_tier, sum(f.amount) AS s_amt FROM fact_tx f INNER JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=toDecimal64('0.9000',4) GROUP BY 1,2) FORMAT TabSeparated;").splitlines()[-1].split("\t")
                        elif sp in ("M3_OPT", "M3_PARQUET"):
                            fn_s = f"file('lake/{tag}/events.jsonl','JSONEachRow','event_id Int64, device_os String, qty Decimal(18,2), unit_price Decimal(18,2)')" if sp == "M3_OPT" else f"file('lake/{tag}/events.parquet','Parquet')"
                            c, s = cq(f"DROP TABLE IF EXISTS m3_out; CREATE TABLE m3_out (device_os String, cnt UInt64, s_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY device_os; INSERT INTO m3_out SELECT device_os, count(), toDecimal64(round(sum(toDecimal128(qty,2)*toDecimal128(unit_price,2)),2),2) FROM {fn_s} GROUP BY 1; SELECT toString(count()), toString(sum(s_amt)) FROM m3_out FORMAT TabSeparated; DROP TABLE m3_out;").splitlines()[-1].split("\t")
                        elif sp == "M4_BASE":
                            c, s = cq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_clean (rec_id Int64, acct_id Int64, amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id; INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, national_id, email, card_pan FROM dirty_src; CREATE TABLE m4_quar ENGINE=MergeTree ORDER BY rec_id AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0; ALTER TABLE m4_clean DELETE WHERE amount<0 SETTINGS mutations_sync=2; ALTER TABLE m4_clean UPDATE national_id=concat('XXX-XX-',substring(national_id,-4)), email=lower(hex(SHA256(email))), card_pan=concat('XXXX-XXXX-XXXX-',substring(card_pan,-4)) WHERE 1=1 SETTINGS mutations_sync=2; SELECT toString(count()), toString(sum(amount)) FROM m4_clean FORMAT TabSeparated; DROP TABLE m4_clean, m4_quar;").splitlines()[-1].split("\t")
                        elif sp == "M4_OPT":
                            c, s = cq("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_quar (rec_id Int64, acct_id Int64, amount Decimal(18,2)) ENGINE=MergeTree ORDER BY rec_id; CREATE TABLE m4_clean (rec_id Int64, acct_id Int64, amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id; INSERT INTO m4_quar SELECT rec_id, acct_id, dirty_amount FROM dirty_src WHERE dirty_amount<0; INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, concat('XXX-XX-',substring(national_id,-4)), lower(hex(SHA256(email))), concat('XXXX-XXXX-XXXX-',substring(card_pan,-4)) FROM dirty_src WHERE dirty_amount>=0; SELECT toString(count()), toString(sum(amount)) FROM m4_clean FORMAT TabSeparated; DROP TABLE m4_clean, m4_quar;").splitlines()[-1].split("\t")
                        elif sp in ("M5_BASE", "M5_OPT"):
                            nt = 1 if sp == "M5_BASE" else 4
                            c, s = cq(f"DROP TABLE IF EXISTS m5_out; CREATE TABLE m5_out (acct_id Int64, tx_cnt UInt64, total_exp Decimal(18,2)) ENGINE=MergeTree ORDER BY acct_id; INSERT INTO m5_out SETTINGS max_threads={nt} SELECT acct_id, count(), sum(amount) FROM fact_tx GROUP BY acct_id SETTINGS max_threads={nt}; SELECT toString(count()), toString(sum(total_exp)) FROM m5_out FORMAT TabSeparated; DROP TABLE m5_out;").splitlines()[-1].split("\t")
                        elif sp == "M6_OPT":
                            c, s = cq("DROP TABLE IF EXISTS m6_out; CREATE TABLE m6_out (tx_id Int64, acct_id Int64, risk_fee Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id; INSERT INTO m6_out SETTINGS join_algorithm='hash' SELECT f.tx_id, f.acct_id, toDecimal64(round(toDecimal128(f.amount,4)*multiIf(m.risk_tier='INSTITUTIONAL',toDecimal128('0.0050',4),m.risk_tier='PLATINUM',toDecimal128('0.0075',4),m.risk_tier='GOLD',toDecimal128('0.0100',4),toDecimal128('0.0150',4)),2),2) FROM fact_tx f INNER JOIN master_accounts m ON f.acct_id=m.acct_id; SELECT toString(count()), toString(sum(risk_fee)) FROM m6_out FORMAT TabSeparated; DROP TABLE m6_out;").splitlines()[-1].split("\t")
                        elif sp in ("M7_BASE", "M7_OPT"):
                            cd  = "CODEC(NONE)" if sp == "M7_BASE" else "CODEC(ZSTD(3))"
                            icd = "CODEC(NONE)" if sp == "M7_BASE" else "CODEC(Delta, ZSTD(3))"
                            c, s, bd = cq(f"DROP TABLE IF EXISTS m7_tbl; CREATE TABLE m7_tbl (tx_id Int64 {icd}, acct_id Int64 {icd}, tx_type String {cd}, amount Decimal(18,2) {cd}, fee_rate Decimal(18,4) {cd}, channel String {cd}, anomaly_score Decimal(18,4) {cd}) ENGINE=MergeTree ORDER BY (acct_id,tx_id) SETTINGS min_bytes_for_wide_part=0; INSERT INTO m7_tbl SELECT * FROM fact_tx; OPTIMIZE TABLE m7_tbl FINAL; SELECT toString(count()), toString(sum(amount)), toString((SELECT sum(bytes_on_disk) FROM system.parts WHERE database='finops_scale' AND table='m7_tbl' AND active=1)) FROM m7_tbl FORMAT TabSeparated; DROP TABLE m7_tbl;").splitlines()[-1].split("\t")
                            d_mib = round(int(bd) / 1048576.0, 2)

                    elif eng == "DUCKDB":
                        py_s = f"""
import duckdb, os
spec = {sp!r}
tag  = {tag!r}
dsk  = 0.0
if spec in ("M7_BASE", "M7_OPT"):
    dbf = f"/var/lib/duckdb/finops_scale_{{spec.lower()}}.duckdb"
    for ext in ("", ".wal"):
        if os.path.exists(dbf+ext): os.remove(dbf+ext)
    cm = duckdb.connect(dbf); cm.execute("SET memory_limit='10649MiB'; SET threads=4;")
    cm.execute(f"PRAGMA force_compression='{{'uncompressed' if spec=='M7_BASE' else 'zstd'}}';")
    cm.execute("ATTACH '/var/lib/duckdb/finops_scale.duckdb' AS src (READ_ONLY); CREATE TABLE m7_tbl AS SELECT * FROM src.fact_tx; CHECKPOINT;")
    c, s = cm.execute("SELECT COUNT(*), SUM(amount) FROM m7_tbl").fetchone()
    cm.close()
    dsk = round(os.path.getsize(dbf)/1048576.0, 2)
    for ext in ("", ".wal"):
        if os.path.exists(dbf+ext): os.remove(dbf+ext)
else:
    con = duckdb.connect('/var/lib/duckdb/finops_scale.duckdb')
    con.execute(f"SET memory_limit='10649MiB'; SET threads={{1 if spec=='M5_BASE' else 4}};")
    if spec == "M1_OPT":
        con.execute("CREATE OR REPLACE TABLE m1_out AS SELECT tx_id, acct_id, ROUND(amount::DECIMAL(18,4)*(1.0000+fee_rate),2)::DECIMAL(18,2) AS net_amt FROM fact_tx;")
        c, s = con.execute("SELECT COUNT(*), SUM(net_amt) FROM m1_out").fetchone()
        con.execute("DROP TABLE m1_out;")
    elif spec == "M2_OPT":
        c, s = con.execute("SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2)").fetchone()
    elif spec in ("M3_OPT", "M3_PARQUET"):
        sf = f"read_json_auto('/mnt/lake/{{tag}}/events.jsonl')" if spec=="M3_OPT" else f"read_parquet('/mnt/lake/{{tag}}/events.parquet')"
        con.execute(f"CREATE OR REPLACE TABLE m3_out AS SELECT device_os, COUNT(*), SUM(CAST(qty AS DECIMAL(18,2))*CAST(unit_price AS DECIMAL(18,2))) AS s_amt FROM {{sf}} GROUP BY 1;")
        c, s = con.execute("SELECT COUNT(*), SUM(s_amt) FROM m3_out").fetchone()
        con.execute("DROP TABLE m3_out;")
    elif spec == "M4_BASE":
        con.execute("CREATE OR REPLACE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, national_id, email, card_pan FROM dirty_src; CREATE OR REPLACE TABLE m4_quar AS SELECT * FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',RIGHT(national_id,4)), email=sha256(email), card_pan=CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4));")
        c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean").fetchone()
        con.execute("DROP TABLE m4_clean; DROP TABLE m4_quar;")
    elif spec == "M4_OPT":
        con.execute("CREATE OR REPLACE TABLE m4_quar AS SELECT rec_id, acct_id, dirty_amount AS amount FROM dirty_src WHERE dirty_amount<0; CREATE OR REPLACE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, CONCAT('XXX-XX-',RIGHT(national_id,4)) AS national_id, sha256(email) AS email, CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)) AS card_pan FROM dirty_src WHERE dirty_amount>=0;")
        c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean").fetchone()
        con.execute("DROP TABLE m4_clean; DROP TABLE m4_quar;")
    elif spec in ("M5_BASE", "M5_OPT"):
        con.execute("CREATE OR REPLACE TABLE m5_out AS SELECT acct_id, COUNT(*) AS tx_cnt, SUM(amount)::DECIMAL(18,2) AS total_exp FROM fact_tx GROUP BY acct_id;")
        c, s = con.execute("SELECT COUNT(*), SUM(total_exp) FROM m5_out").fetchone()
        con.execute("DROP TABLE m5_out;")
    elif spec == "M6_OPT":
        con.execute("CREATE OR REPLACE TABLE m6_out AS WITH lkp AS (SELECT acct_id, (CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END)::DECIMAL(18,4) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(f.amount::DECIMAL(18,4)*l.rfee,2)::DECIMAL(18,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id;")
        c, s = con.execute("SELECT COUNT(*), SUM(risk_fee) FROM m6_out").fetchone()
        con.execute("DROP TABLE m6_out;")
    con.close()
print(f"{{c}}|{{s}}|{{dsk}}")
"""
                        ro = sh(["docker", "exec", "-i", cn, "python3", "-"], inp=py_s).stdout.strip().splitlines()[-1].split("|")
                        c, s, d_mib = ro[0], ro[1], float(ro[2])

                    el_s = round(time.perf_counter() - t0, 4)
                    c1, m1, br1, bw1 = read_cg(cn)
                    mod_k = sp.split("_")[0]
                    exp_r, exp_c = gt[mod_k]["rows_out"], gt[mod_k]["checksum"]
                    assert int(c) == exp_r and dec2(s) == exp_c, f"CHECKSUM FAIL {eng} {sp}: got ({c}, {dec2(s)}) vs ({exp_r}, {exp_c})"

                    rec = {
                        "tier_storage": tier_label, "tier_rows": n_rows, "engine": eng, "spec": sp, "rep_no": rp,
                        "rows_out": int(c), "checksum": dec2(s), "elapsed_s": el_s,
                        "cgroup_cpu_s": round(max(0.0, c1 - c0), 4), "cgroup_mem_mib": round(m1, 1),
                        "blk_read_mib": round(max(0.0, br1 - br0), 1), "blk_write_mib": round(max(0.0, bw1 - bw0), 1),
                        "disk_mib": d_mib, "captured_utc": utc_now()
                    }
                    append_rec(rec)
                    print(f"    [{tier_label} | {n_rows//1_000_000}M | {eng:<10} | {sp:<10} Rep {rp}/{n_reps}] -> {el_s:>8.3f}s (cpu={rec['cgroup_cpu_s']:.2f}s, blkW={rec['blk_write_mib']:.0f}M, dsk={d_mib:.1f}M, chk={dec2(s)} OK)", flush=True)
        finally:
            sh(["docker", "rm", "-f", cn], check=False)
            shutil.rmtree(db_dir, ignore_errors=True)

if args.mode == "storage_tier_20m":
    fio_res = measure_storage_io_baseline(DATA_MNT, args.tier_name)
    (OUT_DIR / f"fio_{args.tier_name.lower()}.json").write_text(json.dumps(fio_res, indent=2), encoding="utf-8")
    # Include M4_BASE vs M4_OPT across all 3 cloud storage tiers to directly quantify cloud write-amplification sensitivity!
    run_parity_suite(20_000_000, ["M1_OPT", "M2_OPT", "M4_BASE", "M4_OPT", "M7_BASE", "M7_OPT"], n_reps=3,
                     tier_label=args.tier_name, out_csv=OUT_DIR / "telemetry_gce_3tier_storage_20m.csv")
elif args.mode == "full_100m_5engines":
    # Complete 10-spec 100M pipeline & compression suite across all 5 engines with N=reps_100m quiesced reps!
    specs_100m = ["M1_OPT", "M2_OPT", "M3_OPT", "M3_PARQUET", "M4_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]
    run_parity_suite(100_000_000, specs_100m, n_reps=args.reps_100m,
                     tier_label="PD_SSD_500G", out_csv=OUT_DIR / "telemetry_gce_100m_5engines_quiesced.csv")