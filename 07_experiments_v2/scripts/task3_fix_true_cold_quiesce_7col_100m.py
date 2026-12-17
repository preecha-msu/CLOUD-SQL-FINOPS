import csv, datetime, hashlib, subprocess, time
from pathlib import Path
import duckdb

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ONP_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
WDIR    = V2 / "07_experiments_v2/task3_outofcore_ablation_data"
OUT_CSV = ONP_DIR / "telemetry_onprem_quiesce_mariadb_100m_m2_5reps.csv"

imgs = subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True, check=True).stdout.splitlines()
IMG_MA = next((im for im in imgs if "mariadb" in im.lower() and "<none>" not in im), "mariadb:latest")
IMG_PG = next((im for im in imgs if "postgres" in im.lower() and "<none>" not in im), "postgres:17")

# 1. Generate exact 7-column 100M fact table matching step_c1_2_multiscale_5engines.py
f7_csv = WDIR / "fact7col_100m.csv"
if not f7_csv.exists():
    print("  Generating 7-column 100M fact CSV (~5.8 GiB, exceeds 10.4 GiB InnoDB B+Tree pages when indexed)...", flush=True)
    con = duckdb.connect()
    con.execute("PRAGMA threads=8; PRAGMA memory_limit='14GB';")
    con.execute(f"""
        COPY (
            SELECT i AS tx_id, 1 + (i % 50000) AS acct_id, 1 + (i % 8) AS region_id,
                   ROUND(10.0 + ((i * 37) % 90000)/100.0, 2) AS amount,
                   ROUND(0.001 + ((i * 13) % 50)/10000.0, 4) AS fee_rate,
                   DATE '2025-01-01' + CAST(i % 365 AS INTEGER) AS tx_date,
                   'SEG_' || CAST(1 + (i % 5) AS VARCHAR) AS seg_code
            FROM range(1, 100000001) t(i)
        ) TO '{f7_csv.as_posix()}' (FORMAT CSV, HEADER FALSE, DELIMITER ',');
    """)
    con.close()

cn = "quiesce_ma7col"
vol = "vol_quiesce_ma7col"
subprocess.run(["docker", "rm", "-f", cn], capture_output=True)
subprocess.run(["docker", "volume", "rm", "-f", vol], capture_output=True)
subprocess.run(["docker", "volume", "create", vol], check=True, capture_output=True)

def start_ma():
    subprocess.run(["docker", "run", "-d", "--name", cn, "--cpus=8", "--memory=16g", "--memory-swap=16g",
                    "-e", "MARIADB_ROOT_PASSWORD=finops", "-v", f"{vol}:/var/lib/mysql", "-v", f"{WDIR.as_posix()}:/bench_data:ro",
                    IMG_MA, "--secure-file-priv=", "--innodb-buffer-pool-size=10649M", "--innodb-log-file-size=2G",
                    "--innodb-flush-log-at-trx-commit=1"], check=True, capture_output=True)
    for _ in range(90):
        if subprocess.run(["docker", "exec", cn, "mariadb", "-uroot", "-pfinops", "-e", "SELECT 1"], capture_output=True).returncode == 0:
            return
        time.sleep(1)
    raise RuntimeError("MariaDB failed to start")

try:
    start_ma()
    print("  Loading 100M 7-column InnoDB table...", flush=True)
    init_sql = """
        CREATE DATABASE q100; USE q100;
        SET UNIQUE_CHECKS=0; SET FOREIGN_KEY_CHECKS=0;
        CREATE TABLE fact_tx (
            tx_id BIGINT PRIMARY KEY, acct_id INT, region_id TINYINT,
            amount DECIMAL(12,2), fee_rate DECIMAL(8,4), tx_date DATE, seg_code VARCHAR(12)
        );
        LOAD DATA INFILE '/bench_data/fact7col_100m.csv' INTO TABLE fact_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n';
        SET GLOBAL innodb_fast_shutdown=0;
    """
    subprocess.run(["docker", "exec", "-i", cn, "mariadb", "-uroot", "-pfinops"], input=init_sql, text=True, check=True)

    rows = []
    for rp in range(1, 6):
        # TRUE QUIESCE + COLD BUFFER BARRIER: Clean daemon stop with innodb_fast_shutdown=0 flushes 100% dirty pages & clears 10.4 GiB buffer pool!
        subprocess.run(["docker", "exec", cn, "mariadb", "-uroot", "-pfinops", "-e", "SET GLOBAL innodb_fast_shutdown=0;"], check=True)
        subprocess.run(["docker", "stop", "-t", "300", cn], check=True, capture_output=True)
        subprocess.run(["docker", "rm", "-f", cn], check=True, capture_output=True)
        subprocess.run(["docker", "run", "--rm", "--privileged", IMG_PG, "sh", "-c", "sync && echo 3 > /proc/sys/vm/drop_caches"], capture_output=True)
        start_ma()

        dp = int(subprocess.run(["docker", "exec", cn, "mariadb", "-uroot", "-pfinops", "-BN", "-e",
                                 "SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_pages_dirty';"], capture_output=True, text=True, check=True).stdout.strip().split("\t")[1])
        assert dp == 0, f"Expected 0 dirty pages after clean shutdown, got {dp}"

        sh_io = "awk '{for(i=1;i<=NF;i++){if($i~/^rbytes=/){split($i,a,\"=\");r+=a[2]}}} END{printf \"%.2f\", r/1048576.0}' /sys/fs/cgroup/io.stat"
        c0 = float(subprocess.run(["docker", "exec", cn, "sh", "-c", "awk '/usage_usec/{printf \"%.4f\",$2/1e6}' /sys/fs/cgroup/cpu.stat"], capture_output=True, text=True, check=True).stdout)
        br0 = float(subprocess.run(["docker", "exec", cn, "sh", "-c", sh_io], capture_output=True, text=True, check=True).stdout or 0)
        t0 = time.perf_counter()
        out = subprocess.run(["docker", "exec", cn, "mariadb", "-uroot", "-pfinops", "-D", "q100", "-BN", "-e",
                              "SELECT COUNT(*), ROUND(SUM(s), 2) FROM (SELECT region_id, SUM(amount*(1.0+fee_rate)) AS s FROM fact_tx WHERE region_id IN (1,2) GROUP BY region_id) t;"],
                             capture_output=True, text=True, check=True).stdout.strip().split("\t")
        el_cold = round(time.perf_counter() - t0, 3)
        c1 = float(subprocess.run(["docker", "exec", cn, "sh", "-c", "awk '/usage_usec/{printf \"%.4f\",$2/1e6}' /sys/fs/cgroup/cpu.stat"], capture_output=True, text=True, check=True).stdout)
        br1 = float(subprocess.run(["docker", "exec", cn, "sh", "-c", sh_io], capture_output=True, text=True, check=True).stdout or 0)

        rec = {
            "rep_no": rp, "engine": "MARIADB123", "spec": "M2_OPT_TRUE_COLD_QUIESCED_7COL_100M",
            "tier_rows": 100_000_000, "dirty_pages_at_start": dp, "rows_out": int(out[0]), "checksum": out[1],
            "elapsed_s": el_cold, "cgroup_cpu_s": round(max(0.0, c1-c0), 3), "blk_read_mib": round(max(0.0, br1-br0), 1),
            "captured_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        }
        rows.append(rec)
        print(f"  [TRUE COLD + 0-DIRTY QUIESCED Rep {rp}/5] dirty_pages={dp} | elapsed={el_cold:.3f}s | cpu={rec['cgroup_cpu_s']:.2f}s | blk_read={rec['blk_read_mib']:,.1f} MiB", flush=True)

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print("  [SHA-256]", hashlib.sha256(OUT_CSV.read_bytes()).hexdigest()[:16], f"({OUT_CSV.stat().st_size} B)")
finally:
    subprocess.run(["docker", "rm", "-f", cn], capture_output=True)
    subprocess.run(["docker", "volume", "rm", "-f", vol], capture_output=True)
    if f7_csv.exists(): f7_csv.unlink()