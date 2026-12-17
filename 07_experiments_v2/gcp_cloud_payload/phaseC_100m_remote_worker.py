#!/usr/bin/env python3
import argparse, csv, datetime, os, shutil, subprocess, time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--vm-tag", required=True)
ap.add_argument("--zone", required=True)
ap.add_argument("--out-dir", required=True)
args = ap.parse_args()

OUT   = Path(args.out_dir)
DATA  = Path("/mnt/pdssd/db100m")
STAGE = Path("/mnt/nvme/stage100m")
for d in (OUT, DATA, STAGE):
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o777)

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
    time.sleep(0.3)

def clean_db():
    for cid in sh(["docker", "ps", "-aq"], check=False).stdout.split():
        sh(["docker", "rm", "-f", cid], check=False)
    for item in DATA.glob("*"):
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)
        else:
            item.unlink(missing_ok=True)
    sh(["fstrim", "/mnt/pdssd"], check=False)

def dir_mib(p: Path) -> float:
    r = sh(["bash", "-c", f"find '{p}' -type f -printf '%b %B\n' | awk '{{s += $1 * $2}} END {{printf \"%.3f\", s / 1048576.0}}'"])
    return float(r.stdout.strip() or "0.0")

def append_row(fp: Path, row: dict):
    ex = fp.exists()
    with fp.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if not ex:
            w.writeheader()
        w.writerow(row)

def wait_pg(cn):
    for _ in range(120):
        if sh(["docker", "exec", cn, "pg_isready", "-h", "127.0.0.1", "-p", "5432", "-U", "postgres"], check=False).returncode == 0:
            if "1" in sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-Atc", "SELECT 1"], check=False).stdout:
                return
        time.sleep(1)
    raise RuntimeError("PG timeout")

def wait_my(cn, cli):
    for _ in range(180):
        if "1" in sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1"], check=False).stdout:
            return
        time.sleep(1)
    raise RuntimeError(f"{cli} timeout")

def wait_ch(cn):
    for _ in range(90):
        if "1" in sh(["docker", "exec", cn, "clickhouse-client", "--query", "SELECT 1"], check=False).stdout:
            return
        time.sleep(1)
    raise RuntimeError("CH timeout")

csv_out = OUT / f"telemetry_phaseC_e2e_100m_n10_{args.vm_tag}.csv"
print(f"[{args.vm_tag}] Generating 100,000,000-row deterministic CSVs on NVMe stage...", flush=True)

gen_lines = [
    "import duckdb",
    "con = duckdb.connect()",
    "con.execute('SET threads=8;')",
    "con.execute(\"COPY (SELECT i AS acct_id, CASE WHEN i%4=0 THEN 'APAC' WHEN i%4=1 THEN 'EMEA' WHEN i%4=2 THEN 'AMER' ELSE 'LATAM' END AS region_code, CASE WHEN i%5=0 THEN 'HIGH' ELSE 'STD' END AS risk_tier, CASE WHEN i%5=0 THEN 0.025 ELSE 0.010 END AS fee_mult FROM generate_series(1, 100000) t(i)) TO '/mnt/stage/dim100.csv' (HEADER, DELIMITER ',');\")",
    "con.execute(\"COPY (SELECT i AS rec_id, CASE WHEN (i%5)<4 THEN 1+(hash(i)%20000) ELSE 20001+(hash(i)%80000) END AS acct_id, ROUND(10.0+(hash(i*13)%500000)/100.0, 2) AS amount, CAST(hash(i*31)%100 AS INT) AS dirty_bucket, 'ID-'||CAST(1000000000+(hash(i*17)%8999999999) AS VARCHAR) AS national_id FROM generate_series(1, 100000000) t(i)) TO '/mnt/stage/raw100.csv' (HEADER, DELIMITER ',');\")",
    "print('GEN_100M_OK')",
]
clean_db()
sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{STAGE}:/mnt/stage", IMGS["DUCKDB"], "python3", "-c", "\n".join(gen_lines)])

plan = [("DUCKDB", 5), ("CLICKHOUSE", 5), ("PG17", 5), ("MYSQL84", 2), ("MARIADB123", 2)]
for eng, n_reps in plan:
    for rep in range(1, n_reps + 1):
        clean_db()
        drop_caches()
        db_sub = DATA / f"r_{eng.lower()}_{rep}"
        db_sub.mkdir(parents=True, exist_ok=True)
        os.chmod(db_sub, 0o777)
        cn = f"e100_{eng.lower()}"

        if eng == "DUCKDB":
            dk_lines = [
                "import duckdb, time",
                "t0 = time.perf_counter()",
                "con = duckdb.connect('/mnt/db/wh100.duckdb')",
                "con.execute('SET threads=8; SET memory_limit=\"10649MB\"; SET temp_directory=\"/mnt/db/tmp_spill\";')",
                "con.execute(\"CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR, risk_tier VARCHAR, fee_mult DECIMAL(18,4));\")",
                "con.execute(\"INSERT INTO dim_acct SELECT * FROM read_csv_auto('/mnt/stage/dim100.csv', header=True);\")",
                "con.execute(\"CREATE TABLE raw_tx AS SELECT * FROM read_csv_auto('/mnt/stage/raw100.csv', header=True);\")",
                "t1 = time.perf_counter()",
                "con.execute(\"CREATE TABLE clean_tx AS SELECT rec_id, acct_id, CAST(amount AS DECIMAL(18,2)) AS amount, sha256(national_id) AS pii_hash FROM raw_tx WHERE dirty_bucket >= 5 ORDER BY acct_id; DROP TABLE raw_tx;\")",
                "t2 = time.perf_counter()",
                "chk = con.execute(\"SELECT COUNT(*), ROUND(SUM(c.amount * (1.0 + d.fee_mult)), 2) FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id\").fetchone()",
                "t3 = time.perf_counter()",
                "con.execute(\"PRAGMA force_compression='zstd'; CREATE TABLE archive_tx AS SELECT * FROM clean_tx; DROP TABLE clean_tx; CHECKPOINT;\")",
                "con.close()",
                "t4 = time.perf_counter()",
                "print(f'OK|{t1-t0:.4f}|{t2-t1:.4f}|{t3-t2:.4f}|{t4-t3:.4f}|{t4-t0:.4f}|{chk[0]}|{chk[1]}')",
            ]
            ro = sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "--memory-swap=16g",
                     "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/mnt/db", IMGS["DUCKDB"], "python3", "-c", "\n".join(dk_lines)]).stdout.strip().splitlines()[-1].split("|")
            s1, s2, s3, s4, stot, cnt, csum = float(ro[1]), float(ro[2]), float(ro[3]), float(ro[4]), float(ro[5]), int(ro[6]), ro[7]

        elif eng == "CLICKHOUSE":
            sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/var/lib/clickhouse", IMGS[eng]])
            wait_ch(cn)
            t0 = time.perf_counter()
            sh(["docker", "exec", cn, "clickhouse-client", "--max_memory_usage=11000000000", "--multiquery", "--query",
                "CREATE TABLE dim_acct (acct_id Int64, region_code String, risk_tier String, fee_mult Decimal(18,4)) ENGINE=MergeTree ORDER BY acct_id; "
                "CREATE TABLE raw_tx (rec_id Int64, acct_id Int64, amount Decimal(18,2), dirty_bucket Int32, national_id String) ENGINE=MergeTree ORDER BY rec_id;"])
            sh(["docker", "exec", cn, "bash", "-c",
                "clickhouse-client --max_memory_usage=11000000000 --query 'INSERT INTO dim_acct FORMAT CSVWithNames' < /mnt/stage/dim100.csv && "
                "clickhouse-client --max_memory_usage=11000000000 --query 'INSERT INTO raw_tx FORMAT CSVWithNames' < /mnt/stage/raw100.csv"])
            t1 = time.perf_counter()
            sh(["docker", "exec", cn, "clickhouse-client", "--max_memory_usage=11000000000", "--max_bytes_before_external_group_by=6000000000",
                "--max_bytes_before_external_sort=6000000000", "--multiquery", "--query",
                "CREATE TABLE clean_tx (rec_id Int64, acct_id Int64, amount Decimal(18,2), pii_hash FixedString(64)) ENGINE=MergeTree ORDER BY (acct_id, rec_id); "
                "INSERT INTO clean_tx SELECT rec_id, acct_id, amount, lower(hex(SHA256(national_id))) FROM raw_tx WHERE dirty_bucket >= 5; "
                "DROP TABLE raw_tx SYNC;"])
            t2 = time.perf_counter()
            ro_chk = sh(["docker", "exec", cn, "clickhouse-client", "--max_memory_usage=11000000000", "--max_bytes_before_external_group_by=6000000000",
                         "--query", "SELECT count(), round(sum(c.amount * (1 + d.fee_mult)), 2) FROM clean_tx c INNER JOIN dim_acct d ON c.acct_id = d.acct_id"]).stdout.strip().split()
            cnt, csum = int(ro_chk[0]), ro_chk[1]
            t3 = time.perf_counter()
            sh(["docker", "exec", cn, "clickhouse-client", "--max_memory_usage=11000000000", "--max_bytes_before_external_sort=6000000000", "--multiquery", "--query",
                "CREATE TABLE archive_tx (rec_id Int64 CODEC(Delta, ZSTD(3)), acct_id Int64 CODEC(Delta, ZSTD(3)), amount Decimal(18,2) CODEC(ZSTD(3)), pii_hash FixedString(64) CODEC(ZSTD(3))) ENGINE=MergeTree ORDER BY (acct_id, rec_id); "
                "INSERT INTO archive_tx SELECT * FROM clean_tx; DROP TABLE clean_tx SYNC; OPTIMIZE TABLE archive_tx FINAL;"])
            sh(["sync"], check=False)
            t4 = time.perf_counter()
            s1, s2, s3, s4, stot = t1-t0, t2-t1, t3-t2, t4-t3, t4-t0

        elif eng == "PG17":
            sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g", "--shm-size=4g",
                "-e", f"POSTGRES_PASSWORD={PASS}", "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/var/lib/postgresql/data", IMGS[eng],
                "postgres", "-c", "shared_buffers=10649MB", "-c", "work_mem=64MB", "-c", "maintenance_work_mem=1536MB",
                "-c", "max_wal_size=4GB", "-c", "wal_buffers=16MB", "-c", "max_parallel_workers_per_gather=4",
                "-c", "fsync=on", "-c", "synchronous_commit=on", "-c", "autovacuum=off"])
            wait_pg(cn)
            t0 = time.perf_counter()
            sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q", "-v", "ON_ERROR_STOP=1"],
               inp="CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), fee_mult NUMERIC(18,4)); "
                   "COPY dim_acct FROM '/mnt/stage/dim100.csv' WITH (FORMAT CSV, HEADER TRUE); "
                   "CREATE TABLE raw_tx (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), dirty_bucket INT, national_id VARCHAR(64)); "
                   "COPY raw_tx FROM '/mnt/stage/raw100.csv' WITH (FORMAT CSV, HEADER TRUE); CHECKPOINT;")
            t1 = time.perf_counter()
            sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q", "-v", "ON_ERROR_STOP=1"],
               inp="CREATE TABLE clean_tx AS SELECT rec_id, acct_id, amount, encode(sha256(national_id::bytea), 'hex')::varchar(64) AS pii_hash FROM raw_tx WHERE dirty_bucket >= 5; "
                   "DROP TABLE raw_tx; ALTER TABLE clean_tx ADD PRIMARY KEY (rec_id); CREATE INDEX idx_clean_acct ON clean_tx (acct_id); ANALYZE dim_acct, clean_tx;")
            t2 = time.perf_counter()
            ro_chk = sh(["docker", "exec", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-At", "-F", "|", "-c",
                         "SELECT COUNT(*), ROUND(SUM(c.amount * (1.0 + d.fee_mult)), 2) FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id;"]).stdout.strip().split("|")
            cnt, csum = int(ro_chk[0]), ro_chk[1]
            t3 = time.perf_counter()
            sh(["docker", "exec", "-i", "-e", f"PGPASSWORD={PASS}", cn, "psql", "-h", "127.0.0.1", "-U", "postgres", "-q", "-v", "ON_ERROR_STOP=1"],
               inp="SET default_toast_compression = 'lz4'; CHECKPOINT;")
            t4 = time.perf_counter()
            s1, s2, s3, s4, stot = t1-t0, t2-t1, t3-t2, t4-t3, t4-t0

        else:
            cli = "mysql" if eng == "MYSQL84" else "mariadb"
            redo_arg = ["--innodb-redo-log-capacity=4G"] if eng == "MYSQL84" else ["--innodb-log-file-size=2G"]
            sh(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                "-e", f"MYSQL_ROOT_PASSWORD={PASS}", "-v", f"{STAGE}:/mnt/stage", "-v", f"{db_sub}:/var/lib/mysql", IMGS[eng],
                "--local-infile=1", "--secure-file-priv=", "--innodb-buffer-pool-size=10649M",
                "--innodb-flush-log-at-trx-commit=1", "--innodb-flush-method=O_DIRECT", "--skip-log-bin"] + redo_arg)
            wait_my(cn, cli)
            t0 = time.perf_counter()
            sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}"],
               inp="CREATE DATABASE wh; USE wh; "
                   "CREATE TABLE dim_acct (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), fee_mult DECIMAL(18,4)); "
                   "LOAD DATA INFILE '/mnt/stage/dim100.csv' INTO TABLE dim_acct FIELDS TERMINATED BY ',' IGNORE 1 LINES; "
                   "CREATE TABLE raw_tx (rec_id BIGINT, acct_id BIGINT, amount DECIMAL(18,2), dirty_bucket INT, national_id VARCHAR(64)); "
                   "LOAD DATA INFILE '/mnt/stage/raw100.csv' INTO TABLE raw_tx FIELDS TERMINATED BY ',' IGNORE 1 LINES;")
            t1 = time.perf_counter()
            sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "wh"],
               inp="CREATE TABLE clean_tx (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), pii_hash CHAR(64)) "
                   "AS SELECT rec_id, acct_id, amount, CAST(SHA2(national_id, 256) AS CHAR(64)) AS pii_hash FROM raw_tx WHERE dirty_bucket >= 5; "
                   "DROP TABLE raw_tx; CREATE INDEX idx_acct ON clean_tx (acct_id); ANALYZE TABLE dim_acct, clean_tx;")
            t2 = time.perf_counter()
            ro_chk = sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "wh", "-Nse",
                         "SELECT CONCAT(COUNT(*), '|', ROUND(SUM(c.amount * (1.0 + d.fee_mult)), 2)) FROM clean_tx c JOIN dim_acct d ON c.acct_id = d.acct_id;"]).stdout.strip().split("|")
            cnt, csum = int(ro_chk[0]), ro_chk[1]
            t3 = time.perf_counter()
            sh(["docker", "exec", "-i", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "wh"],
               inp="SET GLOBAL innodb_max_dirty_pages_pct = 0;")
            for _ in range(120):
                dp = int(sh(["docker", "exec", cn, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}",
                             "-Nse", "SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_pages_dirty';"]).stdout.split()[-1])
                if dp < 64:
                    break
                time.sleep(1)
            t4 = time.perf_counter()
            s1, s2, s3, s4, stot = t1-t0, t2-t1, t3-t2, t4-t3, t4-t0

        d_mib = dir_mib(db_sub)
        sh(["docker", "rm", "-f", cn], check=False)
        row = {
            "vm_tag": args.vm_tag, "zone": args.zone, "machine_type": "n2d-standard-8",
            "scale_rows": 100_000_000, "engine": eng, "rep": rep,
            "s1_load_s": round(s1, 4), "s2_cleanse_idx_s": round(s2, 4), "s3_join_agg_s": round(s3, 4),
            "s4_persist_ckpt_s": round(s4, 4), "e2e_total_s": round(stot, 4),
            "final_disk_mib": round(d_mib, 2), "rows_clean": cnt, "checksum": csum, "utc": utc_now()
        }
        append_row(csv_out, row)
        print(f"  [{args.vm_tag} | {eng:<10} Rep {rep}/{n_reps}] E2E={stot:.2f}s (S1={s1:.1f}s, S2={s2:.1f}s, S3={s3:.1f}s, S4={s4:.1f}s) | Disk={d_mib:.1f} MiB | chk={csum}", flush=True)

clean_db()
print(f"[{args.vm_tag}] 100M_N10_SUITE_DONE", flush=True)