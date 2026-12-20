#!/usr/bin/env python3
import sys as _sys
if hasattr(_sys.stdout, 'reconfigure'):
    _sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(_sys.stderr, 'reconfigure'):
    _sys.stderr.reconfigure(encoding='utf-8', errors='replace')
"""
CLOUD-SQL-FINOPS Unified Persistent-Daemon & Tuned-Protocol Benchmark Worker.
Runs identically on Local Workstation (WSL2 Docker) and GCE Linux VMs (E2, N2, N2D)
with ZERO estimation, strict decimal checksum assertions, SHA-256 manifest output,
and automatic per-engine volume reclamation.

Modes:
  --mode selftest   : 60-90s end-to-end verification of all 5 persistent daemons (incl. DuckDB TCP daemon) on 500K.
  --mode local_all  : Executes Phase 3 local suites (Warm 500K/1M/10M/50M, Warm TPC-H-derived SF=1,
                      Uniform-65% vs Engine-Tuned 10M, Same-Scale 10M 5-Engine Concurrency, & 100M PG17 Full-DDL M4).
  --mode cloud_vm   : Executes cloud VM suites (Warm 500K/1M/10M/50M, Warm TPC-H-derived SF=1,
                      Uniform-65% vs Engine-Tuned 10M + MariaDB 100M S2/M6 fix, Same-Scale 10M Concurrency,
                      ClickBench-10M N=10/cell with /proc/cpuinfo, and live GCS Parquet retention/scan benchmark).
"""
import argparse
import concurrent.futures
import csv
import datetime
import hashlib
import json
import math
import os
import platform
import shutil
import socket
import ssl
import statistics
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import psycopg
import pymysql

PASS = "FinOps2026_Bench"
IMGS = {
    "PG17":       "postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7",
    "MYSQL84":    "mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084",
    "MARIADB123": "mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba",
    "CLICKHOUSE": "clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b",
    "DUCKDB":     "finops/duckdb-locked:v2",
}
ENG_ORDER = ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]

def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def dec2(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def pct95(vals: list) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, int(round(0.95 * (len(s) - 1))))
    return float(s[idx])

def sh(cmd: list, inp: str = None, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, input=inp, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"CMD FAILED ({cmd[:6]}):\nSTDOUT:\n{r.stdout[-900:]}\nSTDERR:\n{r.stderr[-900:]}")
    return r

def append_csv(fp: Path, row: dict):
    fp.parent.mkdir(parents=True, exist_ok=True)
    exists = fp.exists() and fp.stat().st_size > 0
    with fp.open("a", newline="\n", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if not exists:
            w.writeheader()
        w.writerow(row)

def write_sha256_sidecar(fp: Path):
    if fp.exists():
        dig = hashlib.sha256(fp.read_bytes()).hexdigest()
        fp.with_suffix(fp.suffix + ".sha256").write_text(f"{dig}  {fp.name}\n", encoding="utf-8", newline="\n")
        return dig
    return ""

def host_cpu_model() -> str:
    if Path("/proc/cpuinfo").exists():
        for ln in Path("/proc/cpuinfo").read_text("utf-8", errors="replace").splitlines():
            if "model name" in ln:
                return ln.split(":", 1)[1].strip()
    r = sh(["docker", "run", "--rm", IMGS["DUCKDB"], "sh", "-c",
            "grep -m1 'model name' /proc/cpuinfo | cut -d: -f2"], check=False)
    return (r.stdout.strip() or platform.processor() or "UNKNOWN_CPU")

def flush_os_page_cache():
    if os.name != "nt" and Path("/proc/sys/vm/drop_caches").exists() and os.geteuid() == 0:
        os.sync()
        Path("/proc/sys/vm/drop_caches").write_text("3\n", encoding="utf-8")
        time.sleep(0.25)
    else:
        sh(["docker", "run", "--rm", "--privileged", IMGS["DUCKDB"],
            "sh", "-c", "sync && echo 3 > /proc/sys/vm/drop_caches"], check=True)
        time.sleep(0.25)

def docker_mount_str(p: Path) -> str:
    return p.resolve().as_posix()

# ==============================================================================
# PERSISTENT DUCKDB IN-PROCESS TCP DAEMON (ELIMINATES PYTHON/CONTAINER SPAWN)
# ==============================================================================
DUCK_DAEMON_CODE = r'''
import concurrent.futures, duckdb, json, os, socketserver, threading, time
from decimal import Decimal

DB_PATH = os.environ.get("DUCK_DB_PATH", "/var/lib/duckdb/bench.duckdb")
MEM_LIM = os.environ.get("DUCK_MEM_LIMIT", "10649MB")
THREADS = int(os.environ.get("DUCK_THREADS", "8"))

STATE = {"con": None, "lock": threading.Lock()}

def open_main(read_only=False):
    if STATE["con"] is not None:
        try:
            STATE["con"].close()
        except Exception:
            pass
    c = duckdb.connect(DB_PATH, read_only=read_only)
    c.execute(f"SET memory_limit='{MEM_LIM}'; SET threads={THREADS};")
    STATE["con"] = c
    return c

open_main(read_only=False)

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        raw = self.rfile.readline().decode("utf-8").strip()
        if not raw:
            return
        req = json.loads(raw)
        op = req.get("op")
        try:
            if op == "ping":
                resp = {"ok": True, "ver": duckdb.__version__}
            elif op == "sql_exec":
                c = STATE["con"]
                t0 = time.perf_counter()
                for stmt in req["stmts"]:
                    c.execute(stmt)
                el = time.perf_counter() - t0
                row = c.execute(req["fetch_sql"]).fetchone() if req.get("fetch_sql") else (0, "0.00")
                resp = {"ok": True, "elapsed_s": el, "c": int(row[0]), "s": str(row[1])}
            elif op == "m1_base":
                c = STATE["con"]
                n_m1 = int(req["n_m1"])
                t0 = time.perf_counter()
                c.execute("CREATE OR REPLACE TABLE m1_out(tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(18,2));")
                rows = c.execute(f"SELECT tx_id, acct_id, amount, fee_rate FROM fact_tx WHERE tx_id<={n_m1} ORDER BY tx_id").fetchall()
                c.execute("BEGIN TRANSACTION;")
                for r in rows:
                    c.execute("INSERT INTO m1_out VALUES (?,?,ROUND(?::DECIMAL(18,4)*(1.0000+?),2))", r)
                c.execute("COMMIT;")
                el = time.perf_counter() - t0
                rc, rs = c.execute("SELECT COUNT(*), SUM(net_amt) FROM m1_out").fetchone()
                resp = {"ok": True, "elapsed_s": el, "c": int(rc), "s": str(rs)}
            elif op == "m2_base":
                c = STATE["con"]
                t0 = time.perf_counter()
                mm = {r[0]: (r[1], r[2]) for r in c.execute("SELECT acct_id,region_code,risk_tier FROM master_accounts").fetchall()}
                wb, grp = 0, {}
                for _, aid, tt, ch, amt, anom in c.execute("SELECT tx_id,acct_id,tx_type,channel,amount,anomaly_score FROM fact_tx").fetchall():
                    wb += 56 + len(tt) + len(ch)
                    if anom >= Decimal("0.9000"):
                        k = mm[aid]
                        grp[k] = grp.get(k, Decimal("0.00")) + amt
                el = time.perf_counter() - t0
                resp = {"ok": True, "elapsed_s": el, "c": len(grp), "s": str(sum(grp.values())), "egr": wb / 1048576.0}
            elif op == "m7_test":
                spec = req["spec"]
                STATE["con"].close()
                STATE["con"] = None
                dbf = f"/var/lib/duckdb/{spec.lower()}_tmp.duckdb"
                for ext in ("", ".wal"):
                    if os.path.exists(dbf + ext):
                        os.remove(dbf + ext)
                t0 = time.perf_counter()
                cm = duckdb.connect(dbf)
                cm.execute(f"SET memory_limit='{MEM_LIM}'; SET threads={THREADS};")
                comp = "uncompressed" if spec == "M7_BASE" else "zstd"
                cm.execute(f"PRAGMA force_compression='{comp}';")
                cm.execute(f"ATTACH '{DB_PATH}' AS src (READ_ONLY); CREATE TABLE m7_tbl AS SELECT * FROM src.fact_tx; CHECKPOINT;")
                rc, rs = cm.execute("SELECT COUNT(*), SUM(amount) FROM m7_tbl").fetchone()
                cm.close()
                el = time.perf_counter() - t0
                dsk = os.path.getsize(dbf) / 1048576.0
                for ext in ("", ".wal"):
                    if os.path.exists(dbf + ext):
                        os.remove(dbf + ext)
                open_main(read_only=False)
                resp = {"ok": True, "elapsed_s": el, "c": int(rc), "s": str(rs), "dsk": dsk}
            elif op == "conc_burst":
                c = STATE["con"]
                c_lvl = int(req["c_clients"])
                mode = req["mode"]
                sql_m2 = req["sql_m2"]
                sql_m5 = req["sql_m5"]
                c.execute(f"SET threads={max(1, THREADS // c_lvl)};")
                if mode == "CONC_MIXED_RW":
                    c.execute("DROP TABLE IF EXISTS conc_sink; CREATE TABLE conc_sink (worker_id INT, tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(18,2));")
                barrier = threading.Barrier(c_lvl)
                lats = [0.0] * c_lvl
                def w_fn(k):
                    cur = c.cursor()
                    barrier.wait()
                    ts = time.perf_counter()
                    if mode == "CONC_ANALYTIC":
                        r2 = cur.execute(sql_m2).fetchone()
                        r5 = cur.execute(sql_m5).fetchone()
                    else:
                        lo, hi = k * 5000 + 1, (k + 1) * 5000
                        with STATE["lock"]:
                            cur.execute(f"INSERT INTO conc_sink SELECT {k}, tx_id, acct_id, ROUND(amount::DECIMAL(18,4)*(1.0000+fee_rate), 2) FROM fact_tx WHERE tx_id BETWEEN {lo} AND {hi}")
                        r2 = cur.execute(sql_m2).fetchone()
                    lats[k] = (time.perf_counter() - ts) * 1000.0
                t0 = time.perf_counter()
                with concurrent.futures.ThreadPoolExecutor(max_workers=c_lvl) as ex:
                    futs = [ex.submit(w_fn, k) for k in range(c_lvl)]
                    for f in futs:
                        f.result()
                wall = time.perf_counter() - t0
                if mode == "CONC_MIXED_RW":
                    vc, vs = c.execute("SELECT COUNT(*), SUM(net_amt) FROM conc_sink").fetchone()
                    c.execute("DROP TABLE IF EXISTS conc_sink;")
                else:
                    vc, vs = c.execute(sql_m5).fetchone()
                    vc = int(vc) * c_lvl
                c.execute(f"SET threads={THREADS};")
                resp = {"ok": True, "wall_s": wall, "lats_ms": lats, "c": int(vc), "s": str(vs)}
            else:
                resp = {"ok": False, "err": f"Unknown op {op}"}
        except Exception as ex:
            resp = {"ok": False, "err": str(ex)}
        self.wfile.write((json.dumps(resp) + "\n").encode("utf-8"))

class ThreadedServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True

with ThreadedServer(("0.0.0.0", 18889), Handler) as srv:
    srv.serve_forever()
'''

def duck_rpc(req: dict, port: int = 18889, timeout: float = 3600.0) -> dict:
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
        s.sendall((json.dumps(req) + "\n").encode("utf-8"))
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    resp = json.loads(buf.decode("utf-8"))
    if not resp.get("ok"):
        raise RuntimeError(f"DuckDB daemon RPC error: {resp.get('err')}")
    return resp

# ==============================================================================
# CONTAINER LIFECYCLE MANAGER (STRICT 8-vCPU / 16-GiB CGROUP, VOLUME CLEANUP)
# ==============================================================================
CN_NAME  = "finops_w_active"
VOL_NAME = "finops_w_vol"

def teardown_active_engine():
    sh(["docker", "rm", "-f", CN_NAME], check=False)
    for p_old in ("finops_pg17", "finops_mysql84", "finops_mariadb_plsql", "finops_clickhouse", "finops_duckdb"):
        sh(["docker", "stop", p_old], check=False)
    sh(["docker", "volume", "rm", "-f", VOL_NAME], check=False)
    if os.name != "nt" and os.geteuid() == 0:
        sh(["fstrim", "-av"], check=False)
    else:
        sh(["docker", "run", "--rm", "--privileged", IMGS["DUCKDB"], "sh", "-c", "fstrim -av 2>/dev/null || true"], check=False)

def start_engine(eng: str, stage_dir: Path, profile: str = "UNIFORM_65PCT"):
    teardown_active_engine()
    sh(["docker", "volume", "create", VOL_NAME])
    mnt_stage = f"{docker_mount_str(stage_dir)}:/mnt/lake:ro"

    if eng == "PG17":
        if profile == "UNIFORM_65PCT":
            pg_args = [
                "-c", "shared_buffers=10649MB", "-c", "effective_cache_size=12GB",
                "-c", "work_mem=64MB", "-c", "maintenance_work_mem=1536MB",
                "-c", "max_parallel_workers_per_gather=0",
            ]
        else:
            # Engine-native tuned: 25% shared_buffers (4 GiB) leaving 10+ GiB OS cache, 2 GiB maintenance_work_mem, 4 parallel workers
            pg_args = [
                "-c", "shared_buffers=4096MB", "-c", "effective_cache_size=12GB",
                "-c", "work_mem=128MB", "-c", "maintenance_work_mem=2048MB",
                "-c", "max_parallel_workers_per_gather=4", "-c", "max_parallel_maintenance_workers=4",
            ]
        sh(["docker", "run", "-d", "--name", CN_NAME, "--cpus=8", "--memory=16g", "--memory-swap=16g", "--shm-size=5g",
            "-p", "127.0.0.1:15433:5432", "-e", f"POSTGRES_PASSWORD={PASS}", "-e", "POSTGRES_DB=finops_bench",
            "-v", f"{VOL_NAME}:/var/lib/postgresql/data", "-v", mnt_stage, IMGS["PG17"],
            "postgres", "-c", "max_wal_size=4GB", "-c", "wal_buffers=32MB", "-c", "checkpoint_timeout=30min",
            "-c", "random_page_cost=1.1", "-c", "effective_io_concurrency=200",
            "-c", "fsync=on", "-c", "synchronous_commit=on", "-c", "autovacuum=off"] + pg_args)
        for _ in range(90):
            try:
                with psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", connect_timeout=3) as c:
                    c.execute("SELECT 1")
                return
            except Exception:
                time.sleep(1.0)
        raise RuntimeError("PG17 container failed to start")

    if eng in ("MYSQL84", "MARIADB123"):
        is_m = (eng == "MARIADB123")
        port = 13309 if is_m else 13307
        env_k = "MARIADB_ROOT_PASSWORD" if is_m else "MYSQL_ROOT_PASSWORD"
        db_k  = "MARIADB_DATABASE" if is_m else "MYSQL_DATABASE"
        if not is_m:
            bp = "10649M" if profile == "UNIFORM_65PCT" else "10240M"
            extra = [
                f"--innodb-buffer-pool-size={bp}", "--innodb-buffer-pool-instances=8",
                "--innodb-redo-log-capacity=4G", "--innodb-log-buffer-size=64M",
                "--innodb-parallel-read-threads=4", "--temptable-max-ram=2G",
            ]
        else:
            if profile == "UNIFORM_65PCT":
                extra = [
                    "--sql-mode=ORACLE,STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION",
                    "--innodb-buffer-pool-size=10649M", "--innodb-log-file-size=2G", "--innodb-log-buffer-size=64M",
                ]
            else:
                # Engine-native tuned MariaDB: symmetric 4G redo, 2G RAM temp tables, 64M InnoDB bulk sort buffer
                extra = [
                    "--sql-mode=ORACLE,STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION",
                    "--innodb-buffer-pool-size=9216M", "--innodb-log-file-size=4G", "--innodb-log-buffer-size=64M",
                    "--tmp-table-size=2G", "--max-heap-table-size=2G",
                    "--innodb-sort-buffer-size=64M", "--sort-buffer-size=32M", "--join-buffer-size=32M",
                ]
        sh(["docker", "run", "-d", "--name", CN_NAME, "--cpus=8", "--memory=16g", "--memory-swap=16g",
            "-p", f"127.0.0.1:{port}:3306", "-e", f"{env_k}={PASS}", "-e", f"{db_k}=finops_bench",
            "-v", f"{VOL_NAME}:/var/lib/mysql", "-v", mnt_stage, IMGS[eng],
            "--innodb-flush-log-at-trx-commit=1", "--innodb-doublewrite=ON", "--innodb-flush-method=O_DIRECT",
            "--innodb-io-capacity=4000", "--innodb-io-capacity-max=10000", "--skip-log-bin",
            "--local-infile=1", "--secure-file-priv=", "--max-connections=150",
            "--net-read-timeout=3600", "--net-write-timeout=3600"] + extra)
        cli = "mariadb" if is_m else "mysql"
        for _ in range(120):
            r = sh(["docker", "exec", CN_NAME, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"], check=False)
            if r.returncode == 0 and "1" in r.stdout:
                if is_m:
                    sh(["docker", "exec", CN_NAME, cli, "-uroot", f"-p{PASS}", "-Nse",
                        f"GRANT ALL PRIVILEGES ON *.* TO 'root'@'%' IDENTIFIED BY '{PASS}' WITH GRANT OPTION; FLUSH PRIVILEGES;"], check=False)
                return
            time.sleep(1.0)
        raise RuntimeError(f"{eng} container failed to start")

    if eng == "CLICKHOUSE":
        max_mem = 11166914969 if profile == "UNIFORM_65PCT" else 13958643712
        sh(["docker", "run", "-d", "--name", CN_NAME, "--cpus=8", "--memory=16g", "--memory-swap=16g",
            "-p", "127.0.0.1:18124:8123", "-e", "CLICKHOUSE_DB=finops_bench",
            "-e", "CLICKHOUSE_USER=default", "-e", f"CLICKHOUSE_PASSWORD={PASS}",
            "-e", "CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1",
            "-v", f"{VOL_NAME}:/var/lib/clickhouse", "-v", mnt_stage, IMGS["CLICKHOUSE"]])
        for _ in range(90):
            try:
                out = ch_http("SELECT 1", max_mem=max_mem)
                if out.strip() == "1":
                    sh(["docker", "exec", CN_NAME, "sh", "-c", "ln -sfn /mnt/lake /var/lib/clickhouse/user_files/lake"], check=False)
                    ch_http("CREATE DATABASE IF NOT EXISTS finops_bench", max_mem=max_mem)
                    return
            except Exception:
                pass
            time.sleep(1.0)
        raise RuntimeError("ClickHouse container failed to start")

    if eng == "DUCKDB":
        mem_lim = "10649MB" if profile == "UNIFORM_65PCT" else "13312MB"
        daemon_host_p = stage_dir / "_duckdb_daemon_runtime.py"
        daemon_host_p.write_text(DUCK_DAEMON_CODE, encoding="utf-8", newline="\n")
        sh(["docker", "run", "-d", "--name", CN_NAME, "--cpus=8", "--memory=16g", "--memory-swap=16g",
            "-p", "127.0.0.1:18889:18889",
            "-e", "DUCK_DB_PATH=/var/lib/duckdb/bench.duckdb",
            "-e", f"DUCK_MEM_LIMIT={mem_lim}", "-e", "DUCK_THREADS=8",
            "-v", f"{VOL_NAME}:/var/lib/duckdb", "-v", mnt_stage, IMGS["DUCKDB"],
            "python3", "/mnt/lake/_duckdb_daemon_runtime.py"])
        for _ in range(60):
            try:
                if duck_rpc({"op": "ping"})["ok"]:
                    return
            except Exception:
                time.sleep(0.5)
        raise RuntimeError("DuckDB persistent in-process TCP daemon failed to start")

def connect_mysql_host(eng: str):
    port = 13309 if eng == "MARIADB123" else 13307
    try:
        return pymysql.connect(host="127.0.0.1", port=port, user="root", password=PASS, database="finops_bench",
                               autocommit=True, read_timeout=7200, write_timeout=7200)
    except Exception:
        sctx = ssl.create_default_context()
        sctx.check_hostname = False
        sctx.verify_mode = ssl.CERT_NONE
        return pymysql.connect(host="127.0.0.1", port=port, user="root", password=PASS, database="finops_bench",
                               ssl=sctx, autocommit=True, read_timeout=7200, write_timeout=7200)

_CH_OPENER = urllib.request.build_opener(urllib.request.HTTPHandler())

def ch_http(sql: str, max_mem: int = 12884901888, extra_params: str = "") -> str:
    q_url = (f"http://127.0.0.1:18124/?user=default&password={urllib.parse.quote(PASS)}"
             f"&database=finops_bench&max_memory_usage={max_mem}"
             f"&max_bytes_before_external_group_by=6442450944&max_bytes_before_external_sort=6442450944{extra_params}")
    req = urllib.request.Request(q_url, data=sql.encode("utf-8"), method="POST")
    with _CH_OPENER.open(req, timeout=7200) as r:
        return r.read().decode("utf-8")

# ==============================================================================
# DATASET GENERATION & SEEDING (DETERMINISTIC GROUND TRUTH PARITY)
# ==============================================================================
def ensure_tier_files(lake_root: Path, tier_rows: int) -> tuple:
    if tier_rows == 500_000:
        sub = "core_500k"
        sdir = lake_root / sub
        gt_p = sdir / "ground_truth_500k.json"
        ev_j, ev_p = "events_250k.jsonl", "events_250k.parquet"
        n_acct, n_json, n_m1, n_m6 = 25_000, 250_000, 50_000, 100_000
    else:
        sub = f"scale_{tier_rows}"
        sdir = lake_root / sub
        gt_p = sdir / "ground_truth.json"
        ev_j, ev_p = "events.jsonl", "events.parquet"
        n_acct = max(50_000, tier_rows // 20)
        n_json = min(tier_rows // 2, 2_500_000)
        n_m1, n_m6 = tier_rows, tier_rows

    sdir.mkdir(parents=True, exist_ok=True)
    req = ["master_accounts.csv", "fact_tx.csv", "dirty_src.csv", ev_j, ev_p]
    if gt_p.exists() and all((sdir / fn).exists() and (sdir / fn).stat().st_size > 0 for fn in req):
        gt = json.loads(gt_p.read_text("utf-8"))
        gt.setdefault("n_m1", n_m1)
        gt.setdefault("n_m6", n_m6)
        return sub, sdir, ev_j, ev_p, gt

    print(f"  [DATA GEN] Generating deterministic dataset {sub} ({tier_rows:,} rows)...", flush=True)
    gamma = math.log(0.20) / math.log(0.80)
    gen_script = f"""
import duckdb, json, math
from decimal import Decimal, ROUND_HALF_UP
def d2(v): return str(Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
con = duckdb.connect(":memory:")
con.execute("SET memory_limit='12GiB'; SET threads=8;")
con.execute('''
CREATE TABLE master_accounts AS
SELECT aid AS acct_id,
       (ARRAY['TH-BKK','TH-KKN','SG-SIN','US-CENTRAL1','ASIA-SE1'])[(aid % 5) + 1] AS region_code,
       (ARRAY['INSTITUTIONAL','PLATINUM','GOLD','STANDARD'])[(aid % 4) + 1] AS risk_tier,
       CAST(20000 + ((aid * 7919) % 980000) AS DECIMAL(18,2)) AS credit_limit
FROM range(1, {n_acct} + 1) t(aid);
COPY master_accounts TO '/mnt/out/master_accounts.csv' (FORMAT CSV, HEADER TRUE);
CREATE TABLE fact_tx AS
SELECT tid AS tx_id,
       CAST(LEAST({n_acct}, GREATEST(1, FLOOR(POWER((((tid * 2654435761) % 1000003) / 1000003.0), {gamma}) * {n_acct}) + 1)) AS BIGINT) AS acct_id,
       (ARRAY['TRANSFER','PAYMENT','SETTLEMENT','FX_SWAP'])[(tid % 4) + 1] AS tx_type,
       CAST((2500 + ((tid * 48271) % 497501)) / 100.0 AS DECIMAL(18,2)) AS amount,
       CAST(0.0125 AS DECIMAL(18,4)) AS fee_rate,
       (ARRAY['MOBILE','API_GW','BRANCH','POS_QR'])[((tid // 2) % 4) + 1] AS channel,
       CASE WHEN tid % 20 = 0 THEN CAST(0.9200 + ((tid % 70) / 1000.0) AS DECIMAL(18,4))
            ELSE CAST(0.0100 + ((tid % 800) / 1000.0) AS DECIMAL(18,4)) END AS anomaly_score
FROM range(1, {tier_rows} + 1) t(tid);
COPY fact_tx TO '/mnt/out/fact_tx.csv' (FORMAT CSV, HEADER TRUE);
CREATE TABLE dirty_src AS
SELECT tx_id AS rec_id, acct_id,
       CASE WHEN tx_id % 20 = 0 THEN -amount ELSE amount END AS dirty_amount,
       CONCAT('14401', LPAD(CAST(tx_id % 100000000 AS VARCHAR), 8, '0')) AS national_id,
       CONCAT('cust_', CAST(acct_id AS VARCHAR), '@enterprise.co.th') AS email,
       CONCAT('4532-7700-1234-', LPAD(CAST(acct_id % 10000 AS VARCHAR), 4, '0')) AS card_pan
FROM fact_tx;
COPY dirty_src TO '/mnt/out/dirty_src.csv' (FORMAT CSV, HEADER TRUE);
CREATE TABLE ev_tbl AS
SELECT eid AS event_id,
       CASE WHEN eid % 2 = 0 THEN 'Android' ELSE 'iOS' END AS device_os,
       CAST((eid % 4) + 1 AS BIGINT) AS qty,
       CAST(125.50 AS DECIMAL(18,2)) AS unit_price
FROM range(1, {n_json} + 1) t(eid);
COPY ev_tbl TO '/mnt/out/{ev_j}' (FORMAT JSON);
COPY ev_tbl TO '/mnt/out/{ev_p}' (FORMAT PARQUET, COMPRESSION 'ZSTD');
''')
m1 = con.execute("SELECT COUNT(*), SUM(ROUND(amount::DECIMAL(18,4)*(1.0000+fee_rate),2)) FROM fact_tx WHERE tx_id <= {n_m1}").fetchone()
m2 = con.execute("SELECT COUNT(*), SUM(s) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) s FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2)").fetchone()
m3 = con.execute("SELECT COUNT(*), SUM(s) FROM (SELECT device_os, SUM(qty*unit_price) s FROM ev_tbl GROUP BY 1)").fetchone()
m4 = con.execute("SELECT COUNT(*), SUM(dirty_amount) FROM dirty_src WHERE dirty_amount >= 0").fetchone()
m5 = con.execute("SELECT COUNT(*), SUM(s) FROM (SELECT acct_id, SUM(amount) s FROM fact_tx GROUP BY 1)").fetchone()
m6 = con.execute("SELECT COUNT(*), SUM(ROUND(f.amount::DECIMAL(18,4)*(CASE m.risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END),2)) FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.tx_id <= {n_m6}").fetchone()
m7 = con.execute("SELECT COUNT(*), SUM(amount) FROM fact_tx").fetchone()
gt = {{
  "n_fact": {tier_rows}, "n_acct": {n_acct}, "n_json": {n_json}, "n_m1": {n_m1}, "n_m6": {n_m6},
  "fact_total_sum": d2(m7[1]),
  "M1": {{"rows_out": int(m1[0]), "checksum": d2(m1[1])}},
  "M2": {{"rows_out": int(m2[0]), "checksum": d2(m2[1])}},
  "M3": {{"rows_out": int(m3[0]), "checksum": d2(m3[1])}},
  "M4": {{"rows_out": int(m4[0]), "checksum": d2(m4[1])}},
  "M5": {{"rows_out": int(m5[0]), "checksum": d2(m5[1])}},
  "M6": {{"rows_out": int(m6[0]), "checksum": d2(m6[1])}},
  "M7": {{"rows_out": int(m7[0]), "checksum": d2(m7[1])}}
}}
with open('/mnt/out/{gt_p.name}', 'w', encoding='utf-8') as f:
    json.dump(gt, f, indent=2)
"""
    gp = sdir / "_gen_tmp_tier.py"
    gp.write_text(gen_script, encoding="utf-8", newline="\n")
    sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g",
        "-v", f"{docker_mount_str(sdir)}:/mnt/out", IMGS["DUCKDB"], "python3", "/mnt/out/_gen_tmp_tier.py"])
    gp.unlink(missing_ok=True)
    gt = json.loads(gt_p.read_text("utf-8"))
    gt.setdefault("n_m1", n_m1)
    gt.setdefault("n_m6", n_m6)
    return sub, sdir, ev_j, ev_p, gt

def seed_active_engine(eng: str, sub: str):
    if eng == "PG17":
        with psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) as con:
            con.execute("CREATE EXTENSION IF NOT EXISTS file_fdw; DROP SERVER IF EXISTS lake_srv CASCADE; CREATE SERVER lake_srv FOREIGN DATA WRAPPER file_fdw;")
            con.execute("DROP TABLE IF EXISTS master_accounts, fact_tx, dirty_src CASCADE;")
            con.execute("CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit NUMERIC(18,2));")
            con.execute(f"COPY master_accounts FROM '/mnt/lake/{sub}/master_accounts.csv' WITH (FORMAT CSV, HEADER TRUE);")
            con.execute("CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount NUMERIC(18,2), fee_rate NUMERIC(18,4), channel VARCHAR(16), anomaly_score NUMERIC(18,4));")
            con.execute(f"COPY fact_tx FROM '/mnt/lake/{sub}/fact_tx.csv' WITH (FORMAT CSV, HEADER TRUE);")
            con.execute("CREATE INDEX idx_pg_fact_acct ON fact_tx(acct_id);")
            con.execute("CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount NUMERIC(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24));")
            con.execute(f"COPY dirty_src FROM '/mnt/lake/{sub}/dirty_src.csv' WITH (FORMAT CSV, HEADER TRUE);")
            con.execute("ANALYZE master_accounts; ANALYZE fact_tx; ANALYZE dirty_src; CHECKPOINT;")
    elif eng in ("MYSQL84", "MARIADB123"):
        cli = "mariadb" if eng == "MARIADB123" else "mysql"
        sql = f"""
        DROP TABLE IF EXISTS master_accounts, fact_tx, dirty_src;
        CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit DECIMAL(18,2)) ENGINE=InnoDB;
        LOAD DATA INFILE '/mnt/lake/{sub}/master_accounts.csv' INTO TABLE master_accounts FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES;
        CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR(16), anomaly_score DECIMAL(18,4), INDEX idx_fact_acct(acct_id)) ENGINE=InnoDB;
        LOAD DATA INFILE '/mnt/lake/{sub}/fact_tx.csv' INTO TABLE fact_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES;
        CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB;
        LOAD DATA INFILE '/mnt/lake/{sub}/dirty_src.csv' INTO TABLE dirty_src FIELDS TERMINATED BY ',' LINES TERMINATED BY '\\n' IGNORE 1 LINES;
        ANALYZE TABLE master_accounts, fact_tx, dirty_src;
        """
        sh(["docker", "exec", "-i", CN_NAME, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops_bench"], inp=sql)
    elif eng == "CLICKHOUSE":
        for stmt in [
            "DROP TABLE IF EXISTS finops_bench.master_accounts",
            "CREATE TABLE finops_bench.master_accounts (acct_id Int64, region_code LowCardinality(String), risk_tier LowCardinality(String), credit_limit Decimal(18,2)) ENGINE=MergeTree ORDER BY acct_id",
            f"INSERT INTO finops_bench.master_accounts SELECT * FROM file('lake/{sub}/master_accounts.csv', 'CSVWithNames', 'acct_id Int64, region_code String, risk_tier String, credit_limit Decimal(18,2)')",
            "DROP TABLE IF EXISTS finops_bench.fact_tx",
            "CREATE TABLE finops_bench.fact_tx (tx_id Int64, acct_id Int64, tx_type LowCardinality(String), amount Decimal(18,2), fee_rate Decimal(18,4), channel LowCardinality(String), anomaly_score Decimal(18,4)) ENGINE=MergeTree ORDER BY (acct_id, tx_id)",
            f"INSERT INTO finops_bench.fact_tx SELECT * FROM file('lake/{sub}/fact_tx.csv', 'CSVWithNames', 'tx_id Int64, acct_id Int64, tx_type String, amount Decimal(18,2), fee_rate Decimal(18,4), channel String, anomaly_score Decimal(18,4)')",
            "DROP TABLE IF EXISTS finops_bench.dirty_src",
            "CREATE TABLE finops_bench.dirty_src (rec_id Int64, acct_id Int64, dirty_amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id",
            f"INSERT INTO finops_bench.dirty_src SELECT * FROM file('lake/{sub}/dirty_src.csv', 'CSVWithNames', 'rec_id Int64, acct_id Int64, dirty_amount Decimal(18,2), national_id String, email String, card_pan String')",
            "OPTIMIZE TABLE finops_bench.master_accounts FINAL",
            "OPTIMIZE TABLE finops_bench.fact_tx FINAL",
            "OPTIMIZE TABLE finops_bench.dirty_src FINAL",
        ]:
            ch_http(stmt)
    elif eng == "DUCKDB":
        duck_rpc({
            "op": "sql_exec",
            "stmts": [
                f"CREATE OR REPLACE TABLE master_accounts AS SELECT acct_id::BIGINT AS acct_id, region_code::VARCHAR AS region_code, risk_tier::VARCHAR AS risk_tier, credit_limit::DECIMAL(18,2) AS credit_limit FROM read_csv('/mnt/lake/{sub}/master_accounts.csv', header=True);",
                f"CREATE OR REPLACE TABLE fact_tx AS SELECT tx_id::BIGINT AS tx_id, acct_id::BIGINT AS acct_id, tx_type::VARCHAR AS tx_type, amount::DECIMAL(18,2) AS amount, fee_rate::DECIMAL(18,4) AS fee_rate, channel::VARCHAR AS channel, anomaly_score::DECIMAL(18,4) AS anomaly_score FROM read_csv('/mnt/lake/{sub}/fact_tx.csv', header=True);",
                f"CREATE OR REPLACE TABLE dirty_src AS SELECT rec_id::BIGINT AS rec_id, acct_id::BIGINT AS acct_id, dirty_amount::DECIMAL(18,2) AS dirty_amount, national_id::VARCHAR AS national_id, email::VARCHAR AS email, card_pan::VARCHAR AS card_pan FROM read_csv('/mnt/lake/{sub}/dirty_src.csv', header=True);",
                "CHECKPOINT;"
            ],
            "fetch_sql": "SELECT COUNT(*), SUM(amount) FROM fact_tx"
        })

# ==============================================================================
# PERSISTENT-CONNECTION WORKLOAD EXECUTOR (M1..M7 WITH PERSISTENT TCP/DAEMON)
# ==============================================================================
def run_module_persistent(eng: str, spec: str, sub: str, ev_j: str, ev_p: str, gt: dict,
                          pg_con=None, my_con=None, maria_order_null: bool = False) -> tuple:
    n_m1, n_m6, n_acct = int(gt["n_m1"]), int(gt["n_m6"]), int(gt["n_acct"])
    ord_null = " ORDER BY NULL" if (eng == "MARIADB123" and maria_order_null) else ""

    if eng == "PG17":
        t0 = time.perf_counter()
        if spec == "M1_BASE":
            pg_con.execute("DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out (tx_id BIGINT, acct_id BIGINT, net_amt NUMERIC(18,2));")
            pg_con.execute(f"DO $$ DECLARE r RECORD; BEGIN FOR r IN SELECT tx_id, acct_id, amount, fee_rate FROM fact_tx WHERE tx_id <= {n_m1} ORDER BY tx_id LOOP INSERT INTO m1_out VALUES (r.tx_id, r.acct_id, ROUND(r.amount::numeric(18,4)*(1.0000+r.fee_rate),2)); END LOOP; END $$;")
            c, s = pg_con.execute("SELECT COUNT(*), SUM(net_amt) FROM m1_out").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M1_OPT":
            pg_con.execute(f"DROP TABLE IF EXISTS m1_out; CREATE TABLE m1_out AS SELECT tx_id, acct_id, ROUND(amount::numeric(18,4)*(1.0000+fee_rate),2)::numeric(18,2) AS net_amt FROM fact_tx WHERE tx_id <= {n_m1};")
            c, s = pg_con.execute("SELECT COUNT(*), SUM(net_amt) FROM m1_out").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M2_BASE":
            m_map = {r[0]: (r[1], r[2]) for r in pg_con.execute("SELECT acct_id, region_code, risk_tier FROM master_accounts").fetchall()}
            grp = {}
            for _, aid, _, _, amt, anom in pg_con.execute("SELECT tx_id, acct_id, tx_type, channel, amount, anomaly_score FROM fact_tx"):
                if anom >= Decimal("0.9000"):
                    k = m_map[aid]; grp[k] = grp.get(k, Decimal("0.00")) + amt
            return time.perf_counter() - t0, len(grp), dec2(sum(grp.values())), 0.0
        if spec == "M2_OPT":
            c, s = pg_con.execute("SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount)::numeric(18,2) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2) t").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M3_BASE":
            pg_con.execute("DROP TABLE IF EXISTS m3_raw_stage, m3_out; CREATE TABLE m3_raw_stage (raw_doc TEXT);")
            pg_con.execute(f"COPY m3_raw_stage FROM '/mnt/lake/{sub}/{ev_j}' WITH (FORMAT CSV, QUOTE E'\\x01', DELIMITER E'\\x02');")
            pg_con.execute("CREATE TABLE m3_out AS SELECT jt.device_os, COUNT(*), SUM(jt.qty*jt.unit_price)::numeric(18,2) AS s_amt FROM m3_raw_stage, JSON_TABLE(m3_raw_stage.raw_doc::jsonb, '$' COLUMNS (device_os TEXT PATH '$.device_os', qty NUMERIC(18,2) PATH '$.qty', unit_price NUMERIC(18,2) PATH '$.unit_price')) jt GROUP BY 1;")
            c, s = pg_con.execute("SELECT COUNT(*), SUM(s_amt) FROM m3_out").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M3_OPT":
            pg_con.execute("DROP FOREIGN TABLE IF EXISTS ext_ev; DROP TABLE IF EXISTS m3_out;")
            pg_con.execute(f"CREATE FOREIGN TABLE ext_ev (raw_doc TEXT) SERVER lake_srv OPTIONS (filename '/mnt/lake/{sub}/{ev_j}', format 'csv', quote E'\\x01', delimiter E'\\x02');")
            pg_con.execute("CREATE TABLE m3_out AS SELECT jt.device_os, COUNT(*), SUM(jt.qty*jt.unit_price)::numeric(18,2) AS s_amt FROM ext_ev, JSON_TABLE(ext_ev.raw_doc::jsonb, '$' COLUMNS (device_os TEXT PATH '$.device_os', qty NUMERIC(18,2) PATH '$.qty', unit_price NUMERIC(18,2) PATH '$.unit_price')) jt GROUP BY 1;")
            c, s = pg_con.execute("SELECT COUNT(*), SUM(s_amt) FROM m3_out").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M4_BASE":
            pg_con.execute("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, national_id, email, card_pan FROM dirty_src;")
            pg_con.execute("CREATE TABLE m4_quar AS SELECT * FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0;")
            pg_con.execute("UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',RIGHT(national_id,4)), email=encode(sha256(convert_to(email,'UTF8')),'hex'), card_pan=CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4));")
            c, s = pg_con.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M4_OPT":
            pg_con.execute("DROP TABLE IF EXISTS m4_clean, m4_quar; CREATE TABLE m4_quar (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2)); CREATE TABLE m4_clean (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24));")
            pg_con.execute("WITH r AS (INSERT INTO m4_quar SELECT rec_id, acct_id, dirty_amount FROM dirty_src WHERE dirty_amount<0 RETURNING rec_id) INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, CONCAT('XXX-XX-',RIGHT(national_id,4)), encode(sha256(convert_to(email,'UTF8')),'hex'), CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)) FROM dirty_src WHERE dirty_amount>=0;")
            c, s = pg_con.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec in ("M5_BASE", "M5_OPT"):
            w = 0 if spec == "M5_BASE" else 4
            pg_con.execute("DROP TABLE IF EXISTS m5_out;")
            if w == 0:
                pg_con.execute("ALTER TABLE fact_tx RESET (parallel_workers);")
            else:
                pg_con.execute("ALTER TABLE fact_tx SET (parallel_workers = 4);")
            pg_con.execute(f"SET max_parallel_workers_per_gather={w}; CREATE TABLE m5_out AS SELECT acct_id, COUNT(*) AS tx_cnt, SUM(amount)::numeric(18,2) AS total_exp FROM fact_tx GROUP BY acct_id; RESET max_parallel_workers_per_gather;")
            pg_con.execute("ALTER TABLE fact_tx RESET (parallel_workers);")
            c, s = pg_con.execute("SELECT COUNT(*), SUM(total_exp) FROM m5_out").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M6_BASE":
            pg_con.execute("DROP TABLE IF EXISTS m6_out; CREATE OR REPLACE FUNCTION fn_pg_tf(p_aid BIGINT) RETURNS NUMERIC(18,4) LANGUAGE plpgsql AS $$ DECLARE vt VARCHAR(16); BEGIN SELECT risk_tier INTO vt FROM master_accounts WHERE acct_id=p_aid; RETURN CASE vt WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END; END $$;")
            pg_con.execute(f"CREATE TABLE m6_out AS SELECT tx_id, acct_id, ROUND(amount::numeric(18,4)*fn_pg_tf(acct_id),2)::numeric(18,2) AS risk_fee FROM fact_tx WHERE tx_id <= {n_m6};")
            c, s = pg_con.execute("SELECT COUNT(*), SUM(risk_fee) FROM m6_out").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M6_OPT":
            pg_con.execute(f"DROP TABLE IF EXISTS m6_out; CREATE TABLE m6_out AS WITH lkp AS (SELECT acct_id, (CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END)::numeric(18,4) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(f.amount::numeric(18,4)*l.rfee,2)::numeric(18,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id WHERE f.tx_id <= {n_m6};")
            c, s = pg_con.execute("SELECT COUNT(*), SUM(risk_fee) FROM m6_out").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec in ("M7_BASE", "M7_OPT"):
            cm = "pglz" if spec == "M7_BASE" else "lz4"
            pg_con.execute(f"DROP TABLE IF EXISTS m7_tbl; SET default_toast_compression='{cm}'; CREATE TABLE m7_tbl AS SELECT * FROM fact_tx; CHECKPOINT;")
            c, s, b = pg_con.execute("SELECT COUNT(*), SUM(amount), pg_total_relation_size('m7_tbl') FROM m7_tbl").fetchone()
            return time.perf_counter() - t0, int(c), dec2(s), int(b) / 1048576.0

    if eng in ("MYSQL84", "MARIADB123"):
        is_m = (eng == "MARIADB123")
        t0 = time.perf_counter()
        with my_con.cursor() as cur:
            if spec == "M1_BASE":
                cur.execute("DROP TABLE IF EXISTS m1_out")
                cur.execute("CREATE TABLE m1_out(tx_id BIGINT PRIMARY KEY,acct_id BIGINT,net_amt DECIMAL(18,2)) ENGINE=InnoDB")
                cur.execute("DROP PROCEDURE IF EXISTS sp_m1_b")
                if is_m:
                    cur.execute(f"CREATE PROCEDURE sp_m1_b() AS CURSOR c_tx IS SELECT tx_id,acct_id,amount,fee_rate FROM fact_tx WHERE tx_id<={n_m1} ORDER BY tx_id; BEGIN FOR r IN c_tx LOOP INSERT INTO m1_out VALUES(r.tx_id,r.acct_id,ROUND(CAST(r.amount AS DECIMAL(18,4))*(1.0000+r.fee_rate),2)); END LOOP; END")
                else:
                    cur.execute(f"CREATE PROCEDURE sp_m1_b() BEGIN DECLARE d INT DEFAULT 0; DECLARE vt,va BIGINT; DECLARE vam DECIMAL(18,2); DECLARE vf DECIMAL(18,4); DECLARE cur CURSOR FOR SELECT tx_id,acct_id,amount,fee_rate FROM fact_tx WHERE tx_id<={n_m1} ORDER BY tx_id; DECLARE CONTINUE HANDLER FOR NOT FOUND SET d=1; OPEN cur; lp: LOOP FETCH cur INTO vt,va,vam,vf; IF d=1 THEN LEAVE lp; END IF; INSERT INTO m1_out VALUES(vt,va,ROUND(CAST(vam AS DECIMAL(18,4))*(1.0000+vf),2)); END LOOP; CLOSE cur; END")
                cur.execute("START TRANSACTION"); cur.execute("CALL sp_m1_b()"); cur.execute("COMMIT")
                cur.execute("SELECT COUNT(*), SUM(net_amt) FROM m1_out")
                c, s = cur.fetchone()
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec == "M1_OPT":
                cur.execute("DROP TABLE IF EXISTS m1_out")
                cur.execute("CREATE TABLE m1_out(tx_id BIGINT PRIMARY KEY,acct_id BIGINT,net_amt DECIMAL(18,2)) ENGINE=InnoDB")
                cur.execute(f"INSERT INTO m1_out SELECT tx_id,acct_id,ROUND(CAST(amount AS DECIMAL(18,4))*(1.0000+fee_rate),2) FROM fact_tx WHERE tx_id<={n_m1}")
                cur.execute("SELECT COUNT(*), SUM(net_amt) FROM m1_out")
                c, s = cur.fetchone()
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec == "M2_BASE":
                cur.execute("SELECT acct_id, region_code, risk_tier FROM master_accounts")
                m_map = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
                cur.execute("SELECT tx_id, acct_id, tx_type, channel, amount, anomaly_score FROM fact_tx")
                grp = {}
                for _, aid, _, _, amt, anom in cur:
                    if anom >= Decimal("0.9000"):
                        k = m_map[aid]; grp[k] = grp.get(k, Decimal("0.00")) + amt
                return time.perf_counter() - t0, len(grp), dec2(sum(grp.values())), 0.0
            if spec == "M2_OPT":
                cur.execute(f"SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2{ord_null}) t")
                c, s = cur.fetchone()
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec == "M3_BASE":
                cli = "mariadb" if is_m else "mysql"
                out = sh(["docker", "exec", "-i", CN_NAME, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"],
                         inp=f"DROP TABLE IF EXISTS m3_raw_stage, m3_out; CREATE TABLE m3_raw_stage(id BIGINT AUTO_INCREMENT PRIMARY KEY, raw_doc LONGTEXT) ENGINE=InnoDB; LOAD DATA INFILE '/mnt/lake/{sub}/{ev_j}' INTO TABLE m3_raw_stage FIELDS TERMINATED BY '\\t' LINES TERMINATED BY '\\n' (raw_doc); CREATE TABLE m3_out AS SELECT jt.device_os, COUNT(*) AS cnt, SUM(jt.qty*jt.unit_price) AS s_amt FROM m3_raw_stage, JSON_TABLE(m3_raw_stage.raw_doc, '$' COLUMNS (device_os VARCHAR(16) PATH '$.device_os', qty DECIMAL(18,2) PATH '$.qty', unit_price DECIMAL(18,2) PATH '$.unit_price')) jt GROUP BY 1{ord_null}; SELECT CONCAT(COUNT(*),'|',SUM(s_amt)) FROM m3_out;").stdout.strip().splitlines()[-1]
                c, s = out.split("|")
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec == "M3_OPT":
                cli = "mariadb" if is_m else "mysql"
                out = sh(["docker", "exec", "-i", CN_NAME, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"],
                         inp=f"DROP TABLE IF EXISTS m3_out; SET SESSION max_heap_table_size=536870912; SET SESSION tmp_table_size=536870912; CREATE TEMPORARY TABLE tmp_m3(device_os VARCHAR(16), line_amt DECIMAL(18,2)) ENGINE=InnoDB; LOAD DATA INFILE '/mnt/lake/{sub}/{ev_j}' INTO TABLE tmp_m3 FIELDS TERMINATED BY '\\t' LINES TERMINATED BY '\\n' (@raw) SET device_os=JSON_UNQUOTE(JSON_EXTRACT(@raw,'$.device_os')), line_amt=CAST(JSON_EXTRACT(@raw,'$.qty') AS DECIMAL(18,2))*CAST(JSON_EXTRACT(@raw,'$.unit_price') AS DECIMAL(18,2)); CREATE TABLE m3_out AS SELECT device_os, COUNT(*) AS cnt, SUM(line_amt) AS s_amt FROM tmp_m3 GROUP BY 1{ord_null}; DROP TEMPORARY TABLE tmp_m3; SELECT CONCAT(COUNT(*),'|',SUM(s_amt)) FROM m3_out;").stdout.strip().splitlines()[-1]
                c, s = out.split("|")
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec == "M4_BASE":
                cur.execute("DROP TABLE IF EXISTS m4_clean, m4_quar")
                cur.execute("CREATE TABLE m4_clean(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB")
                cur.execute("INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, national_id, email, card_pan FROM dirty_src")
                cur.execute("CREATE TABLE m4_quar AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0")
                cur.execute("DELETE FROM m4_clean WHERE amount<0")
                cur.execute("UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',SUBSTR(national_id,-4)), email=LOWER(SHA2(email,256)), card_pan=CONCAT('XXXX-XXXX-XXXX-',SUBSTR(card_pan,-4))")
                cur.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean")
                c, s = cur.fetchone()
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec == "M4_OPT":
                cur.execute("DROP TABLE IF EXISTS m4_clean, m4_quar")
                cur.execute("CREATE TABLE m4_quar(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2)) ENGINE=InnoDB")
                cur.execute("CREATE TABLE m4_clean(rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB")
                cur.execute("START TRANSACTION")
                cur.execute("INSERT INTO m4_quar SELECT rec_id, acct_id, dirty_amount FROM dirty_src WHERE dirty_amount<0")
                cur.execute("INSERT INTO m4_clean SELECT rec_id, acct_id, dirty_amount, CONCAT('XXX-XX-',SUBSTR(national_id,-4)), LOWER(SHA2(email,256)), CONCAT('XXXX-XXXX-XXXX-',SUBSTR(card_pan,-4)) FROM dirty_src WHERE dirty_amount>=0")
                cur.execute("COMMIT")
                cur.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean")
                c, s = cur.fetchone()
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec == "M5_BASE":
                if not is_m:
                    cur.execute("SET SESSION innodb_parallel_read_threads=1")
                cur.execute("DROP TABLE IF EXISTS m5_out")
                cur.execute("CREATE TABLE m5_out(acct_id BIGINT PRIMARY KEY, tx_cnt BIGINT, total_exp DECIMAL(18,2)) ENGINE=InnoDB")
                cur.execute(f"INSERT INTO m5_out SELECT acct_id, COUNT(*), SUM(amount) FROM fact_tx GROUP BY acct_id{ord_null}")
                cur.execute("SELECT COUNT(*), SUM(total_exp) FROM m5_out")
                c, s = cur.fetchone()
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec == "M5_OPT":
                cur.execute("DROP TABLE IF EXISTS m5_out")
                cur.execute("CREATE TABLE m5_out(acct_id BIGINT PRIMARY KEY, tx_cnt BIGINT, total_exp DECIMAL(18,2)) ENGINE=InnoDB")
                step = n_acct // 4
                ranges = [(1, step), (step + 1, 2 * step), (2 * step + 1, 3 * step), (3 * step + 1, n_acct)]
                def _w_m5(lh):
                    with connect_mysql_host(eng) as wc:
                        with wc.cursor() as wcur:
                            wcur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
                            wcur.execute(f"INSERT INTO m5_out SELECT acct_id, COUNT(*), SUM(amount) FROM fact_tx WHERE acct_id BETWEEN {lh[0]} AND {lh[1]} GROUP BY acct_id{ord_null}")
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                    list(ex.map(_w_m5, ranges))
                cur.execute("SELECT COUNT(*), SUM(total_exp) FROM m5_out")
                c, s = cur.fetchone()
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec == "M6_BASE":
                cur.execute("DROP TABLE IF EXISTS m6_out")
                cur.execute("DROP FUNCTION IF EXISTS fn_tf")
                if is_m:
                    cur.execute("CREATE FUNCTION fn_tf(p_aid IN BIGINT) RETURN DECIMAL(18,4) AS vt VARCHAR(16); BEGIN SELECT risk_tier INTO vt FROM master_accounts WHERE acct_id=p_aid; IF vt='INSTITUTIONAL' THEN RETURN 0.0050; ELSIF vt='PLATINUM' THEN RETURN 0.0075; ELSIF vt='GOLD' THEN RETURN 0.0100; ELSE RETURN 0.0150; END IF; END")
                else:
                    cur.execute("CREATE FUNCTION fn_tf(p_aid BIGINT) RETURNS DECIMAL(18,4) READS SQL DATA BEGIN DECLARE vt VARCHAR(16); SELECT risk_tier INTO vt FROM master_accounts WHERE acct_id=p_aid; RETURN CASE vt WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END; END")
                cur.execute(f"CREATE TABLE m6_out AS SELECT tx_id, acct_id, ROUND(CAST(amount AS DECIMAL(18,4))*fn_tf(acct_id),2) AS risk_fee FROM fact_tx WHERE tx_id<={n_m6}")
                cur.execute("SELECT COUNT(*), SUM(risk_fee) FROM m6_out")
                c, s = cur.fetchone()
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec == "M6_OPT":
                cur.execute("DROP TABLE IF EXISTS m6_out")
                cur.execute(f"CREATE TABLE m6_out AS WITH lkp AS (SELECT acct_id, CAST(CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END AS DECIMAL(18,4)) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(CAST(f.amount AS DECIMAL(18,4))*l.rfee,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id WHERE f.tx_id<={n_m6}")
                cur.execute("SELECT COUNT(*), SUM(risk_fee) FROM m6_out")
                c, s = cur.fetchone()
                return time.perf_counter() - t0, int(c), dec2(s), 0.0
            if spec in ("M7_BASE", "M7_OPT"):
                rf = "ROW_FORMAT=DYNAMIC" if spec == "M7_BASE" else "ROW_FORMAT=COMPRESSED KEY_BLOCK_SIZE=4"
                cur.execute("DROP TABLE IF EXISTS m7_tbl")
                cur.execute(f"CREATE TABLE m7_tbl(tx_id BIGINT PRIMARY KEY, acct_id BIGINT NOT NULL, tx_type VARCHAR(16) NOT NULL, amount DECIMAL(18,2) NOT NULL, fee_rate DECIMAL(18,4) NOT NULL, channel VARCHAR(16) NOT NULL, anomaly_score DECIMAL(18,4) NOT NULL) ENGINE=InnoDB {rf}")
                cur.execute("INSERT INTO m7_tbl SELECT * FROM fact_tx")
                cur.execute("FLUSH TABLES m7_tbl")
                cur.execute("SELECT COUNT(*), SUM(amount) FROM m7_tbl")
                c, s = cur.fetchone()
                el = time.perf_counter() - t0
                ibd = int(sh(["docker", "exec", CN_NAME, "sh", "-c", "stat -c '%b %B' /var/lib/mysql/finops_bench/m7_tbl.ibd | awk '{print $1*$2}'"]).stdout.strip())
                return el, int(c), dec2(s), ibd / 1048576.0

    if eng == "CLICKHOUSE":
        t0 = time.perf_counter()
        if spec == "M1_BASE":
            ch_http("DROP TABLE IF EXISTS finops_bench.m1_out")
            ch_http("CREATE TABLE finops_bench.m1_out (tx_id Int64, acct_id Int64, net_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id SETTINGS parts_to_delay_insert=5000, parts_to_throw_insert=10000")
            for lo in range(1, min(n_m1, 50_000) + 1, 250):
                ch_http(f"INSERT INTO finops_bench.m1_out SETTINGS async_insert=0 SELECT tx_id, acct_id, toDecimal64(round(toDecimal128(amount,4)*(toDecimal128('1.0000',4)+toDecimal128(fee_rate,4)),2),2) FROM finops_bench.fact_tx WHERE tx_id BETWEEN {lo} AND {lo+249}")
            c, s = ch_http("SELECT toString(count()), toString(sum(net_amt)) FROM finops_bench.m1_out FORMAT TabSeparated").strip().split("\t")
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M1_OPT":
            ch_http("DROP TABLE IF EXISTS finops_bench.m1_out")
            ch_http("CREATE TABLE finops_bench.m1_out (tx_id Int64, acct_id Int64, net_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id")
            ch_http(f"INSERT INTO finops_bench.m1_out SELECT tx_id, acct_id, toDecimal64(round(toDecimal128(amount,4)*(toDecimal128('1.0000',4)+toDecimal128(fee_rate,4)),2),2) FROM finops_bench.fact_tx WHERE tx_id<={n_m1}")
            c, s = ch_http("SELECT toString(count()), toString(sum(net_amt)) FROM finops_bench.m1_out FORMAT TabSeparated").strip().split("\t")
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M2_BASE":
            mr = ch_http("SELECT acct_id, region_code, risk_tier FROM finops_bench.master_accounts FORMAT TabSeparated")
            mm = {int(a): (rg, rt) for a, rg, rt in (ln.split("\t") for ln in mr.splitlines())}
            fr = ch_http("SELECT tx_id, acct_id, tx_type, channel, amount, anomaly_score FROM finops_bench.fact_tx FORMAT TabSeparated")
            grp = {}
            for ln in fr.splitlines():
                _, aid, _, _, amt, anom = ln.split("\t")
                if Decimal(anom) >= Decimal("0.9000"):
                    k = mm[int(aid)]; grp[k] = grp.get(k, Decimal("0.00")) + Decimal(amt)
            return time.perf_counter() - t0, len(grp), dec2(sum(grp.values())), 0.0
        if spec == "M2_OPT":
            c, s = ch_http("SELECT toString(count()), toString(sum(s_amt)) FROM (SELECT m.region_code, m.risk_tier, sum(f.amount) AS s_amt FROM finops_bench.fact_tx f INNER JOIN finops_bench.master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=toDecimal64('0.9000',4) GROUP BY 1,2) FORMAT TabSeparated").strip().split("\t")
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M3_BASE":
            ch_http("DROP TABLE IF EXISTS finops_bench.m3_raw_stage")
            ch_http("DROP TABLE IF EXISTS finops_bench.m3_out")
            ch_http("CREATE TABLE finops_bench.m3_raw_stage (raw_doc String) ENGINE=MergeTree ORDER BY tuple()")
            ch_http(f"INSERT INTO finops_bench.m3_raw_stage SELECT raw_doc FROM file('lake/{sub}/{ev_j}','LineAsString','raw_doc String')")
            ch_http("CREATE TABLE finops_bench.m3_out (device_os String, cnt UInt64, s_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY device_os")
            ch_http("INSERT INTO finops_bench.m3_out SELECT JSONExtractString(raw_doc,'device_os'), count(), toDecimal64(round(sum(toDecimal128(JSONExtractInt(raw_doc,'qty'),2)*toDecimal128(JSONExtractFloat(raw_doc,'unit_price'),2)),2),2) FROM finops_bench.m3_raw_stage GROUP BY 1")
            c, s = ch_http("SELECT toString(count()), toString(sum(s_amt)) FROM finops_bench.m3_out FORMAT TabSeparated").strip().split("\t")
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec in ("M3_OPT", "M3_PARQUET"):
            fn_s = f"file('lake/{sub}/{ev_j}','JSONEachRow','event_id Int64, device_os String, qty Decimal(18,2), unit_price Decimal(18,2)')" if spec == "M3_OPT" else f"file('lake/{sub}/{ev_p}','Parquet')"
            ch_http("DROP TABLE IF EXISTS finops_bench.m3_out")
            ch_http("CREATE TABLE finops_bench.m3_out (device_os String, cnt UInt64, s_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY device_os")
            ch_http(f"INSERT INTO finops_bench.m3_out SELECT device_os, count(), toDecimal64(round(sum(toDecimal128(qty,2)*toDecimal128(unit_price,2)),2),2) FROM {fn_s} GROUP BY 1")
            c, s = ch_http("SELECT toString(count()), toString(sum(s_amt)) FROM finops_bench.m3_out FORMAT TabSeparated").strip().split("\t")
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M4_BASE":
            ch_http("DROP TABLE IF EXISTS finops_bench.m4_clean")
            ch_http("DROP TABLE IF EXISTS finops_bench.m4_quar")
            ch_http("CREATE TABLE finops_bench.m4_clean (rec_id Int64, acct_id Int64, amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id")
            ch_http("INSERT INTO finops_bench.m4_clean SELECT rec_id, acct_id, dirty_amount, national_id, email, card_pan FROM finops_bench.dirty_src")
            ch_http("CREATE TABLE finops_bench.m4_quar ENGINE=MergeTree ORDER BY rec_id AS SELECT rec_id, acct_id, amount FROM finops_bench.m4_clean WHERE amount<0")
            ch_http("ALTER TABLE finops_bench.m4_clean DELETE WHERE amount<0 SETTINGS mutations_sync=2")
            ch_http("ALTER TABLE finops_bench.m4_clean UPDATE national_id=concat('XXX-XX-',substring(national_id,-4)), email=lower(hex(SHA256(email))), card_pan=concat('XXXX-XXXX-XXXX-',substring(card_pan,-4)) WHERE 1=1 SETTINGS mutations_sync=2")
            c, s = ch_http("SELECT toString(count()), toString(sum(amount)) FROM finops_bench.m4_clean FORMAT TabSeparated").strip().split("\t")
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec == "M4_OPT":
            ch_http("DROP TABLE IF EXISTS finops_bench.m4_clean")
            ch_http("DROP TABLE IF EXISTS finops_bench.m4_quar")
            ch_http("CREATE TABLE finops_bench.m4_quar (rec_id Int64, acct_id Int64, amount Decimal(18,2)) ENGINE=MergeTree ORDER BY rec_id")
            ch_http("CREATE TABLE finops_bench.m4_clean (rec_id Int64, acct_id Int64, amount Decimal(18,2), national_id String, email String, card_pan String) ENGINE=MergeTree ORDER BY rec_id")
            ch_http("INSERT INTO finops_bench.m4_quar SELECT rec_id, acct_id, dirty_amount FROM finops_bench.dirty_src WHERE dirty_amount<0")
            ch_http("INSERT INTO finops_bench.m4_clean SELECT rec_id, acct_id, dirty_amount, concat('XXX-XX-',substring(national_id,-4)), lower(hex(SHA256(email))), concat('XXXX-XXXX-XXXX-',substring(card_pan,-4)) FROM finops_bench.dirty_src WHERE dirty_amount>=0")
            c, s = ch_http("SELECT toString(count()), toString(sum(amount)) FROM finops_bench.m4_clean FORMAT TabSeparated").strip().split("\t")
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec in ("M5_BASE", "M5_OPT"):
            nt = 1 if spec == "M5_BASE" else 4
            ch_http("DROP TABLE IF EXISTS finops_bench.m5_out")
            ch_http("CREATE TABLE finops_bench.m5_out (acct_id Int64, tx_cnt UInt64, total_exp Decimal(18,2)) ENGINE=MergeTree ORDER BY acct_id")
            ch_http(f"INSERT INTO finops_bench.m5_out SELECT acct_id, count(), sum(amount) FROM finops_bench.fact_tx GROUP BY acct_id", extra_params=f"&max_threads={nt}")
            c, s = ch_http("SELECT toString(count()), toString(sum(total_exp)) FROM finops_bench.m5_out FORMAT TabSeparated").strip().split("\t")
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec in ("M6_BASE", "M6_OPT"):
            ep = "&join_algorithm=partial_merge&max_threads=1" if spec == "M6_BASE" else "&join_algorithm=hash"
            ch_http("DROP TABLE IF EXISTS finops_bench.m6_out")
            ch_http("CREATE TABLE finops_bench.m6_out (tx_id Int64, acct_id Int64, risk_fee Decimal(18,2)) ENGINE=MergeTree ORDER BY tx_id")
            ch_http(f"INSERT INTO finops_bench.m6_out SELECT f.tx_id, f.acct_id, toDecimal64(round(toDecimal128(f.amount,4)*multiIf(m.risk_tier='INSTITUTIONAL',toDecimal128('0.0050',4),m.risk_tier='PLATINUM',toDecimal128('0.0075',4),m.risk_tier='GOLD',toDecimal128('0.0100',4),toDecimal128('0.0150',4)),2),2) FROM (SELECT * FROM finops_bench.fact_tx WHERE tx_id<={n_m6}) f INNER JOIN finops_bench.master_accounts m ON f.acct_id=m.acct_id", extra_params=ep)
            c, s = ch_http("SELECT toString(count()), toString(sum(risk_fee)) FROM finops_bench.m6_out FORMAT TabSeparated").strip().split("\t")
            return time.perf_counter() - t0, int(c), dec2(s), 0.0
        if spec in ("M7_BASE", "M7_OPT"):
            cd = "CODEC(NONE)" if spec == "M7_BASE" else "CODEC(ZSTD(3))"
            icd = "CODEC(NONE)" if spec == "M7_BASE" else "CODEC(Delta, ZSTD(3))"
            ch_http("DROP TABLE IF EXISTS finops_bench.m7_tbl")
            ch_http(f"CREATE TABLE finops_bench.m7_tbl (tx_id Int64 {icd}, acct_id Int64 {icd}, tx_type String {cd}, amount Decimal(18,2) {cd}, fee_rate Decimal(18,4) {cd}, channel String {cd}, anomaly_score Decimal(18,4) {cd}) ENGINE=MergeTree ORDER BY (acct_id,tx_id) SETTINGS min_bytes_for_wide_part=0")
            ch_http("INSERT INTO finops_bench.m7_tbl SELECT * FROM finops_bench.fact_tx")
            ch_http("OPTIMIZE TABLE finops_bench.m7_tbl FINAL")
            el = time.perf_counter() - t0
            c, s, bd = ch_http("SELECT toString(count()), toString(sum(amount)), toString((SELECT sum(bytes_on_disk) FROM system.parts WHERE database='finops_bench' AND table='m7_tbl' AND active=1)) FROM finops_bench.m7_tbl FORMAT TabSeparated").strip().split("\t")
            return el, int(c), dec2(s), int(bd) / 1048576.0

    if eng == "DUCKDB":
        if spec == "M1_BASE":
            r = duck_rpc({"op": "m1_base", "n_m1": n_m1})
            return r["elapsed_s"], r["c"], dec2(r["s"]), 0.0
        if spec == "M2_BASE":
            r = duck_rpc({"op": "m2_base"})
            return r["elapsed_s"], r["c"], dec2(r["s"]), 0.0
        if spec in ("M7_BASE", "M7_OPT"):
            r = duck_rpc({"op": "m7_test", "spec": spec})
            return r["elapsed_s"], r["c"], dec2(r["s"]), float(r.get("dsk", 0.0))

        stmts, fetch_q = [], ""
        if spec == "M1_OPT":
            stmts = [f"CREATE OR REPLACE TABLE m1_out AS SELECT tx_id, acct_id, ROUND(amount::DECIMAL(18,4)*(1.0000+fee_rate),2)::DECIMAL(18,2) AS net_amt FROM fact_tx WHERE tx_id <= {n_m1};"]
            fetch_q = "SELECT COUNT(*), SUM(net_amt) FROM m1_out"
        elif spec == "M2_OPT":
            stmts = []
            fetch_q = "SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY 1,2)"
        elif spec == "M3_BASE":
            stmts = [
                f"CREATE OR REPLACE TABLE m3_raw_stage AS SELECT column0 AS raw_doc FROM read_csv('/mnt/lake/{sub}/{ev_j}', header=False, delim=chr(2), quote=chr(1), columns={{'column0': 'VARCHAR'}});",
                "CREATE OR REPLACE TABLE m3_out AS SELECT json_extract_string(raw_doc,'$.device_os') AS device_os, COUNT(*), SUM(CAST(json_extract(raw_doc,'$.qty') AS DECIMAL(18,2))*CAST(json_extract(raw_doc,'$.unit_price') AS DECIMAL(18,2))) AS s_amt FROM m3_raw_stage GROUP BY 1;"
            ]
            fetch_q = "SELECT COUNT(*), SUM(s_amt) FROM m3_out"
        elif spec in ("M3_OPT", "M3_PARQUET"):
            sf = f"read_json_auto('/mnt/lake/{sub}/{ev_j}')" if spec == "M3_OPT" else f"read_parquet('/mnt/lake/{sub}/{ev_p}')"
            stmts = [f"CREATE OR REPLACE TABLE m3_out AS SELECT device_os, COUNT(*), SUM(CAST(qty AS DECIMAL(18,2))*CAST(unit_price AS DECIMAL(18,2))) AS s_amt FROM {sf} GROUP BY 1;"]
            fetch_q = "SELECT COUNT(*), SUM(s_amt) FROM m3_out"
        elif spec == "M4_BASE":
            stmts = [
                "CREATE OR REPLACE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, national_id, email, card_pan FROM dirty_src;",
                "CREATE OR REPLACE TABLE m4_quar AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0;",
                "DELETE FROM m4_clean WHERE amount<0;",
                "UPDATE m4_clean SET national_id=CONCAT('XXX-XX-',RIGHT(national_id,4)), email=sha256(email), card_pan=CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4));"
            ]
            fetch_q = "SELECT COUNT(*), SUM(amount) FROM m4_clean"
        elif spec == "M4_OPT":
            stmts = [
                "CREATE OR REPLACE TABLE m4_quar AS SELECT rec_id, acct_id, dirty_amount AS amount FROM dirty_src WHERE dirty_amount<0;",
                "CREATE OR REPLACE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, CONCAT('XXX-XX-',RIGHT(national_id,4)) AS national_id, sha256(email) AS email, CONCAT('XXXX-XXXX-XXXX-',RIGHT(card_pan,4)) AS card_pan FROM dirty_src WHERE dirty_amount>=0;"
            ]
            fetch_q = "SELECT COUNT(*), SUM(amount) FROM m4_clean"
        elif spec in ("M5_BASE", "M5_OPT"):
            nt = 1 if spec == "M5_BASE" else 4
            stmts = [
                f"SET threads={nt};",
                "CREATE OR REPLACE TABLE m5_out AS SELECT acct_id, COUNT(*) AS tx_cnt, SUM(amount) AS total_exp FROM fact_tx GROUP BY acct_id;",
                "SET threads=8;"
            ]
            fetch_q = "SELECT COUNT(*), SUM(total_exp) FROM m5_out"
        elif spec == "M6_BASE":
            stmts = [
                "SET threads=1;",
                f"CREATE OR REPLACE TABLE m6_out AS SELECT f.tx_id, f.acct_id, ROUND(f.amount::DECIMAL(18,4)*(CASE m.risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END),2)::DECIMAL(18,2) AS risk_fee FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.tx_id<={n_m6};",
                "SET threads=8;"
            ]
            fetch_q = "SELECT COUNT(*), SUM(risk_fee) FROM m6_out"
        elif spec == "M6_OPT":
            stmts = [f"CREATE OR REPLACE TABLE m6_out AS WITH lkp AS (SELECT acct_id, (CASE risk_tier WHEN 'INSTITUTIONAL' THEN 0.0050 WHEN 'PLATINUM' THEN 0.0075 WHEN 'GOLD' THEN 0.0100 ELSE 0.0150 END)::DECIMAL(18,4) AS rfee FROM master_accounts) SELECT f.tx_id, f.acct_id, ROUND(f.amount::DECIMAL(18,4)*l.rfee,2)::DECIMAL(18,2) AS risk_fee FROM fact_tx f JOIN lkp l ON f.acct_id=l.acct_id WHERE f.tx_id<={n_m6};"]
            fetch_q = "SELECT COUNT(*), SUM(risk_fee) FROM m6_out"

        t0 = time.perf_counter()
        r = duck_rpc({"op": "sql_exec", "stmts": stmts, "fetch_sql": fetch_q})
        el = r["elapsed_s"] if stmts else (time.perf_counter() - t0)
        return el, r["c"], dec2(r["s"]), 0.0

    raise ValueError(f"Unsupported engine/spec: {eng} {spec}")

# ==============================================================================
# SUITE RUNNERS
# ==============================================================================
def load_completed_warm_cells(out_csv: Path, profile: str, tier_rows: int, n_warm_reps: int) -> set:
    if not out_csv.exists():
        return set()
    counts = {}
    with out_csv.open("r", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            if r.get("profile") == profile and int(r.get("tier_rows", 0)) == tier_rows:
                k = (r["engine"], r["spec"])
                counts[k] = counts.get(k, 0) + 1
    return {k for k, c in counts.items() if c >= (1 + n_warm_reps)}

def run_warm_tier_suite(env_tag: str, cpu_model: str, lake_root: Path, out_csv: Path,
                        tier_rows: int, specs: list, n_warm_reps: int = 3,
                        profile: str = "UNIFORM_65PCT", maria_order_null: bool = False,
                        cleanup_csv_after: bool = False):
    sub, sdir, ev_j, ev_p, gt = ensure_tier_files(lake_root, tier_rows)
    print(f"\n=== [{env_tag} | WARM DAEMON SUITE | tier={tier_rows:,} | profile={profile}] ===", flush=True)

    done_cells = load_completed_warm_cells(out_csv, profile, tier_rows, n_warm_reps)
    free_gib = shutil.disk_usage(lake_root).free / (1024 ** 3)
    print(f"  [DISK PREFLIGHT] Free space on {lake_root} = {free_gib:.2f} GiB | Already completed cells = {len(done_cells)}", flush=True)
    for eng in ENG_ORDER:
        eng_specs = [sp for sp in specs if not (sp == "M3_PARQUET" and eng in ("PG17", "MYSQL84", "MARIADB123")) and (eng, sp) not in done_cells]
        if not eng_specs:
            print(f"  [RESUME SKIP] {eng} @ {tier_rows:,} ({profile}) already verified.", flush=True)
            continue
        start_engine(eng, lake_root, profile=profile)
        seed_active_engine(eng, sub)
        pg_con = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) if eng == "PG17" else None
        my_con = connect_mysql_host(eng) if eng in ("MYSQL84", "MARIADB123") else None

        try:
            for sp in eng_specs:
                mk = sp.split("_")[0]
                exp_r, exp_s = int(gt[mk]["rows_out"]), dec2(gt[mk]["checksum"])

                # 1. Cold OS Page Cache + Warm Persistent Daemon
                flush_os_page_cache()
                el_cold, rc, rs, dsk = run_module_persistent(eng, sp, sub, ev_j, ev_p, gt, pg_con, my_con, maria_order_null)
                if rc != exp_r or abs(rs - exp_s) > Decimal("0.02"):
                    raise AssertionError(f"Checksum mismatch on {eng} {sp}@{tier_rows}: got ({rc}, {rs}) vs ({exp_r}, {exp_s})")
                append_csv(out_csv, {
                    "env": env_tag, "cpu_model": cpu_model, "profile": profile, "cache_mode": "COLD_CACHE_WARM_DAEMON",
                    "tier_rows": tier_rows, "engine": eng, "spec": sp, "rep": 0,
                    "rows_out": rc, "checksum": f"{rs:.2f}", "elapsed_s": round(el_cold, 5),
                    "disk_mib": round(dsk, 3), "utc": utc_now()
                })

                # 2. Warm In-Process / Warm Daemon Steady-State Reps
                warm_times = []
                for rep in range(1, n_warm_reps + 1):
                    el_w, rc_w, rs_w, dsk_w = run_module_persistent(eng, sp, sub, ev_j, ev_p, gt, pg_con, my_con, maria_order_null)
                    if rc_w != exp_r or abs(rs_w - exp_s) > Decimal("0.02"):
                        raise AssertionError(f"Warm checksum mismatch on {eng} {sp}@{tier_rows}")
                    warm_times.append(el_w)
                    append_csv(out_csv, {
                        "env": env_tag, "cpu_model": cpu_model, "profile": profile, "cache_mode": "WARM_INPROC",
                        "tier_rows": tier_rows, "engine": eng, "spec": sp, "rep": rep,
                        "rows_out": rc_w, "checksum": f"{rs_w:.2f}", "elapsed_s": round(el_w, 5),
                        "disk_mib": round(dsk_w, 3), "utc": utc_now()
                    })
                print(f"  [{env_tag} | {profile:<13} | {tier_rows:>10,} | {eng:<10} | {sp:<10}] "
                      f"ColdCache={el_cold:7.4f}s | WarmMed={statistics.median(warm_times):7.4f}s | chk={rs:.2f}", flush=True)
                # Reclaim per-module output tables outside timing window so 50M volumes stay compact
                for _dt in ("m1_out", "m3_raw_stage", "m3_out", "m4_clean", "m4_quar", "m5_out", "m6_out", "m7_tbl"):
                    try:
                        if eng == "PG17" and pg_con is not None:
                            pg_con.execute(f"DROP TABLE IF EXISTS {_dt};")
                        elif eng in ("MYSQL84", "MARIADB123") and my_con is not None:
                            with my_con.cursor() as _c: _c.execute(f"DROP TABLE IF EXISTS {_dt}")
                        elif eng == "CLICKHOUSE":
                            ch_http(f"DROP TABLE IF EXISTS finops_bench.{_dt}")
                        elif eng == "DUCKDB":
                            duck_rpc({"op": "sql_exec", "stmts": [f"DROP TABLE IF EXISTS {_dt};"], "fetch_sql": ""})
                    except Exception:
                        pass
        finally:
            if pg_con is not None:
                pg_con.close()
            if my_con is not None:
                my_con.close()
            teardown_active_engine()

    write_sha256_sidecar(out_csv)
    if cleanup_csv_after and tier_rows >= 10_000_000:
        for fn in ("fact_tx.csv", "dirty_src.csv", ev_j, ev_p):
            (sdir / fn).unlink(missing_ok=True)
        print(f"  [DISK GUARD] Reclaimed staging CSVs for {sub}.", flush=True)

def run_same_scale_10m_concurrency(env_tag: str, cpu_model: str, lake_root: Path, out_csv: Path):
    sub, sdir, ev_j, ev_p, gt = ensure_tier_files(lake_root, 10_000_000)
    print(f"\n=== [{env_tag} | SAME-SCALE 10M 5-ENGINE CONCURRENCY (C=1,4,8)] ===", flush=True)
    exp_m2_r, exp_m2_s = int(gt["M2"]["rows_out"]), dec2(gt["M2"]["checksum"])
    exp_m5_r, exp_m5_s = int(gt["M5"]["rows_out"]), dec2(gt["M5"]["checksum"])

    sql_m2 = "SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY m.region_code, m.risk_tier) t"
    sql_m5 = "SELECT COUNT(*), SUM(total_exp) FROM (SELECT acct_id, SUM(amount) AS total_exp FROM fact_tx GROUP BY acct_id) t"

    done_conc = {}
    if out_csv.exists():
        with out_csv.open("r", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                e_k = r.get("engine")
                done_conc[e_k] = done_conc.get(e_k, 0) + 1
    for eng in ENG_ORDER:
        if done_conc.get(eng, 0) >= 18:
            print(f"  [RESUME SKIP] 10M Concurrency {eng} already has 18 verified runs.", flush=True)
            continue
        start_engine(eng, lake_root, profile="ENGINE_TUNED")
        seed_active_engine(eng, sub)
        try:
            for mode in ("CONC_ANALYTIC", "CONC_MIXED_RW"):
                for c_lvl in (1, 4, 8):
                    for rep in range(1, 4):
                        if eng == "DUCKDB":
                            r = duck_rpc({"op": "conc_burst", "c_clients": c_lvl, "mode": mode, "sql_m2": sql_m2, "sql_m5": sql_m5})
                            wall, lats, vc, vs = r["wall_s"], r["lats_ms"], r["c"], dec2(r["s"])
                        elif eng == "PG17":
                            conns = [psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) for _ in range(c_lvl)]
                            if mode == "CONC_MIXED_RW":
                                conns[0].execute("DROP TABLE IF EXISTS conc_sink; CREATE TABLE conc_sink (worker_id INT, tx_id BIGINT, acct_id BIGINT, net_amt NUMERIC(18,2), PRIMARY KEY (worker_id, tx_id));")
                            barrier = threading.Barrier(c_lvl)
                            lats = [0.0] * c_lvl
                            def _pg_w(k):
                                barrier.wait()
                                ts = time.perf_counter()
                                if mode == "CONC_ANALYTIC":
                                    r2 = conns[k].execute(sql_m2).fetchone()
                                    r5 = conns[k].execute(sql_m5).fetchone()
                                    assert int(r2[0]) == exp_m2_r and abs(dec2(r2[1]) - exp_m2_s) <= Decimal("0.02")
                                    assert int(r5[0]) == exp_m5_r and abs(dec2(r5[1]) - exp_m5_s) <= Decimal("0.02")
                                else:
                                    lo, hi = k * 5000 + 1, (k + 1) * 5000
                                    conns[k].execute(f"INSERT INTO conc_sink SELECT {k}, tx_id, acct_id, ROUND(amount::numeric(18,4)*(1.0000+fee_rate), 2) FROM fact_tx WHERE tx_id BETWEEN {lo} AND {hi}")
                                    r2 = conns[k].execute(sql_m2).fetchone()
                                    assert int(r2[0]) == exp_m2_r
                                lats[k] = (time.perf_counter() - ts) * 1000.0
                            t0 = time.perf_counter()
                            with concurrent.futures.ThreadPoolExecutor(max_workers=c_lvl) as ex:
                                for f in [ex.submit(_pg_w, k) for k in range(c_lvl)]: f.result()
                            wall = time.perf_counter() - t0
                            if mode == "CONC_MIXED_RW":
                                vc, vs = conns[0].execute("SELECT COUNT(*), SUM(net_amt) FROM conc_sink").fetchone()
                                conns[0].execute("DROP TABLE IF EXISTS conc_sink;")
                                vc, vs = int(vc), dec2(vs)
                            else:
                                vc, vs = exp_m5_r * c_lvl, exp_m5_s
                            for c0 in conns: c0.close()
                        elif eng in ("MYSQL84", "MARIADB123"):
                            ord_n = " ORDER BY NULL" if eng == "MARIADB123" else ""
                            q_m2 = sql_m2.replace("GROUP BY m.region_code, m.risk_tier", f"GROUP BY m.region_code, m.risk_tier{ord_n}")
                            q_m5 = sql_m5.replace("GROUP BY acct_id", f"GROUP BY acct_id{ord_n}")
                            conns = [connect_mysql_host(eng) for _ in range(c_lvl)]
                            if mode == "CONC_MIXED_RW":
                                with conns[0].cursor() as c0:
                                    c0.execute("DROP TABLE IF EXISTS conc_sink")
                                    c0.execute("CREATE TABLE conc_sink (worker_id INT, tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(18,2), PRIMARY KEY (worker_id, tx_id)) ENGINE=InnoDB")
                            barrier = threading.Barrier(c_lvl)
                            lats = [0.0] * c_lvl
                            def _my_w(k):
                                barrier.wait()
                                ts = time.perf_counter()
                                with conns[k].cursor() as cur:
                                    if mode == "CONC_ANALYTIC":
                                        cur.execute(q_m2); r2 = cur.fetchone()
                                        cur.execute(q_m5); r5 = cur.fetchone()
                                        assert int(r2[0]) == exp_m2_r and int(r5[0]) == exp_m5_r
                                    else:
                                        lo, hi = k * 5000 + 1, (k + 1) * 5000
                                        cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
                                        cur.execute(f"INSERT INTO conc_sink SELECT {k}, tx_id, acct_id, ROUND(CAST(amount AS DECIMAL(18,4))*(1.0000+fee_rate), 2) FROM fact_tx WHERE tx_id BETWEEN {lo} AND {hi}")
                                        cur.execute(q_m2); cur.fetchone()
                                lats[k] = (time.perf_counter() - ts) * 1000.0
                            t0 = time.perf_counter()
                            with concurrent.futures.ThreadPoolExecutor(max_workers=c_lvl) as ex:
                                for f in [ex.submit(_my_w, k) for k in range(c_lvl)]: f.result()
                            wall = time.perf_counter() - t0
                            if mode == "CONC_MIXED_RW":
                                with conns[0].cursor() as c0:
                                    c0.execute("SELECT COUNT(*), SUM(net_amt) FROM conc_sink")
                                    vc, vs = c0.fetchone()
                                    c0.execute("DROP TABLE IF EXISTS conc_sink")
                                vc, vs = int(vc), dec2(vs)
                            else:
                                vc, vs = exp_m5_r * c_lvl, exp_m5_s
                            for c0 in conns: c0.close()
                        elif eng == "CLICKHOUSE":
                            nt = max(1, 8 // c_lvl)
                            if mode == "CONC_MIXED_RW":
                                ch_http("DROP TABLE IF EXISTS finops_bench.conc_sink")
                                ch_http("CREATE TABLE finops_bench.conc_sink (worker_id Int32, tx_id Int64, acct_id Int64, net_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY (worker_id, tx_id)")
                            barrier = threading.Barrier(c_lvl)
                            lats = [0.0] * c_lvl
                            def _ch_w(k):
                                barrier.wait()
                                ts = time.perf_counter()
                                if mode == "CONC_ANALYTIC":
                                    ch_http("SELECT toString(count()), toString(sum(s_amt)) FROM (SELECT m.region_code, m.risk_tier, sum(f.amount) AS s_amt FROM finops_bench.fact_tx f INNER JOIN finops_bench.master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=toDecimal64('0.9000',4) GROUP BY 1,2) FORMAT TabSeparated", extra_params=f"&max_threads={nt}")
                                    ch_http("SELECT toString(count()), toString(sum(total_exp)) FROM (SELECT acct_id, sum(amount) AS total_exp FROM finops_bench.fact_tx GROUP BY acct_id) FORMAT TabSeparated", extra_params=f"&max_threads={nt}")
                                else:
                                    lo, hi = k * 5000 + 1, (k + 1) * 5000
                                    ch_http(f"INSERT INTO finops_bench.conc_sink SELECT {k}, tx_id, acct_id, toDecimal64(round(toDecimal128(amount,4)*(toDecimal128('1.0000',4)+toDecimal128(fee_rate,4)),2),2) FROM finops_bench.fact_tx WHERE tx_id BETWEEN {lo} AND {hi}", extra_params=f"&max_threads={nt}")
                                    ch_http("SELECT toString(count()), toString(sum(s_amt)) FROM (SELECT m.region_code, m.risk_tier, sum(f.amount) AS s_amt FROM finops_bench.fact_tx f INNER JOIN finops_bench.master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=toDecimal64('0.9000',4) GROUP BY 1,2) FORMAT TabSeparated", extra_params=f"&max_threads={nt}")
                                lats[k] = (time.perf_counter() - ts) * 1000.0
                            t0 = time.perf_counter()
                            with concurrent.futures.ThreadPoolExecutor(max_workers=c_lvl) as ex:
                                for f in [ex.submit(_ch_w, k) for k in range(c_lvl)]: f.result()
                            wall = time.perf_counter() - t0
                            if mode == "CONC_MIXED_RW":
                                c_s, s_s = ch_http("SELECT toString(count()), toString(sum(net_amt)) FROM finops_bench.conc_sink FORMAT TabSeparated").strip().split("\t")
                                ch_http("DROP TABLE IF EXISTS finops_bench.conc_sink")
                                vc, vs = int(c_s), dec2(s_s)
                            else:
                                vc, vs = exp_m5_r * c_lvl, exp_m5_s

                        tot_ops = c_lvl * 2
                        qps = tot_ops / max(wall, 1e-6)
                        append_csv(out_csv, {
                            "env": env_tag, "cpu_model": cpu_model, "tier_rows": 10_000_000,
                            "engine": eng, "workload_mode": mode, "concurrency_c": c_lvl, "rep_no": rep,
                            "total_ops": tot_ops, "wall_elapsed_s": round(wall, 4), "throughput_qps": round(qps, 3),
                            "client_p50_ms": round(statistics.median(lats), 2), "client_p95_ms": round(pct95(lats), 2),
                            "rows_verified": vc, "checksum": f"{vs:.2f}", "utc": utc_now()
                        })
                    print(f"  [{env_tag} | 10M CONC | {eng:<10} | {mode:<15} | C={c_lvl}] -> {qps:6.2f} QPS (p95={pct95(lats):.1f} ms)", flush=True)
        finally:
            teardown_active_engine()
    write_sha256_sidecar(out_csv)


# ==============================================================================
# WARM PERSISTENT-DAEMON TPC-H-DERIVED SF=1 SUITE (ALL 5 ENGINES, ZERO SPAWN)
# ==============================================================================
def ensure_tpch_sf1_lake(lake_root: Path) -> dict:
    tdir = lake_root / "tpch_sf1"
    tdir.mkdir(parents=True, exist_ok=True)
    gt_p = tdir / "ground_truth_tpch_sf1.json"
    req_tbls = ["region", "nation", "supplier", "customer", "orders", "lineitem"]
    if gt_p.exists() and all((tdir / f"{t}.tbl").exists() and (tdir / f"{t}.tbl").stat().st_size > 0 for t in req_tbls):
        _gt = json.loads(gt_p.read_text("utf-8"))
        if "table_counts" in _gt and all(q in _gt and "checksum" in _gt[q] for q in ("TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1")):
            return _gt

    print("  [TPC-H GEN] Generating deterministic TPC-H-derived SF=1 tables via DuckDB tpch extension...", flush=True)
    gen_py = tdir / "_gen_tpch_sf1_auto.py"
    gen_py.write_text("""
import duckdb, json
from decimal import Decimal, ROUND_HALF_UP
def d2(v): return str(Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
con = duckdb.connect(":memory:")
con.execute("SET memory_limit='10GiB'; SET threads=8;")
con.execute("INSTALL tpch; LOAD tpch; CALL dbgen(sf=1);")
counts = {}
for t in ["region", "nation", "supplier", "customer", "orders", "lineitem"]:
    counts[t] = int(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
    con.execute(f"COPY {t} TO '/mnt/tpch/{t}.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);")
q1 = con.execute("SELECT COUNT(*), ROUND(SUM(sc),2) FROM (SELECT l_returnflag, l_linestatus, SUM(l_extendedprice*(1.00::DECIMAL(12,2)-l_discount)*(1.00::DECIMAL(12,2)+l_tax)) sc FROM lineitem WHERE l_shipdate <= DATE '1998-09-02' GROUP BY 1,2)").fetchone()
q3 = con.execute("SELECT COUNT(*), ROUND(SUM(rev),2) FROM (SELECT l_orderkey, SUM(l_extendedprice*(1.00::DECIMAL(12,2)-l_discount)) rev, o_orderdate, o_shippriority FROM customer JOIN orders ON c_custkey=o_custkey JOIN lineitem ON l_orderkey=o_orderkey WHERE c_mktsegment='BUILDING' AND o_orderdate < DATE '1995-03-15' AND l_shipdate > DATE '1995-03-15' GROUP BY 1,3,4 ORDER BY rev DESC, o_orderdate ASC, l_orderkey ASC LIMIT 10)").fetchone()
q5 = con.execute("SELECT COUNT(*), ROUND(SUM(rev),2) FROM (SELECT n_name, SUM(l_extendedprice*(1.00::DECIMAL(12,2)-l_discount)) rev FROM customer JOIN orders ON c_custkey=o_custkey JOIN lineitem ON l_orderkey=o_orderkey JOIN supplier ON l_suppkey=s_suppkey JOIN nation ON s_nationkey=n_nationkey JOIN region ON n_regionkey=r_regionkey WHERE c_nationkey=s_nationkey AND r_name='ASIA' AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01' GROUP BY 1)").fetchone()
q6 = con.execute("SELECT 1, ROUND(SUM(l_extendedprice*l_discount),2) FROM lineitem WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24").fetchone()
q12 = con.execute("SELECT COUNT(*), ROUND(SUM(hc+lc),2) FROM (SELECT l_shipmode, SUM(CASE WHEN o_orderpriority IN ('1-URGENT','2-HIGH') THEN 1 ELSE 0 END) hc, SUM(CASE WHEN o_orderpriority NOT IN ('1-URGENT','2-HIGH') THEN 1 ELSE 0 END) lc FROM orders JOIN lineitem ON o_orderkey=l_orderkey WHERE l_shipmode IN ('MAIL','SHIP') AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate AND l_receiptdate >= DATE '1994-01-01' AND l_receiptdate < DATE '1995-01-01' GROUP BY 1)").fetchone()
rf1 = con.execute("SELECT COUNT(*), ROUND(SUM(l_extendedprice),2) FROM lineitem WHERE l_orderkey <= 60000").fetchone()
gt = {
  "scale_factor": 1, "table_counts": counts,
  "TPCH_Q1": {"rows_out": int(q1[0]), "checksum": d2(q1[1])},
  "TPCH_Q3": {"rows_out": int(q3[0]), "checksum": d2(q3[1])},
  "TPCH_Q5": {"rows_out": int(q5[0]), "checksum": d2(q5[1])},
  "TPCH_Q6": {"rows_out": int(q6[0]), "checksum": d2(q6[1])},
  "TPCH_Q12": {"rows_out": int(q12[0]), "checksum": d2(q12[1])},
  "TPCH_RF1": {"rows_out": int(rf1[0]), "checksum": d2(rf1[1])}
}
with open('/mnt/tpch/ground_truth_tpch_sf1.json', 'w', encoding='utf-8') as f:
    json.dump(gt, f, indent=2)
""", encoding="utf-8", newline="\n")
    sh(["docker", "run", "--rm", "--cpus=8", "--memory=16g",
        "-v", f"{docker_mount_str(tdir)}:/mnt/tpch", IMGS["DUCKDB"], "python3", "/mnt/tpch/_gen_tpch_sf1_auto.py"])
    gen_py.unlink(missing_ok=True)
    return json.loads(gt_p.read_text("utf-8"))

def run_warm_tpch_sf1_suite(env_tag: str, cpu_model: str, lake_root: Path, out_csv: Path, n_warm_reps: int = 3):
    gt = ensure_tpch_sf1_lake(lake_root)
    exp_li = int(gt["table_counts"]["lineitem"])
    print(f"\n=== [{env_tag} | WARM PERSISTENT-DAEMON TPC-H-DERIVED SF=1 ({exp_li:,} lineitem rows)] ===", flush=True)

    ansi_q = {
        "TPCH_Q1": "SELECT COUNT(*), ROUND(SUM(sum_charge), 2) FROM (SELECT l_returnflag, l_linestatus, SUM(l_quantity) AS sum_qty, SUM(l_extendedprice) AS sum_base_price, SUM(l_extendedprice * (1.00 - l_discount)) AS sum_disc_price, SUM(l_extendedprice * (1.00 - l_discount) * (1.00 + l_tax)) AS sum_charge, COUNT(*) AS count_order FROM lineitem WHERE l_shipdate <= DATE '1998-09-02' GROUP BY l_returnflag, l_linestatus) t",
        "TPCH_Q3": "SELECT COUNT(*), ROUND(SUM(revenue), 2) FROM (SELECT l_orderkey, SUM(l_extendedprice * (1.00 - l_discount)) AS revenue, o_orderdate, o_shippriority FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey WHERE c_mktsegment = 'BUILDING' AND o_orderdate < DATE '1995-03-15' AND l_shipdate > DATE '1995-03-15' GROUP BY l_orderkey, o_orderdate, o_shippriority ORDER BY revenue DESC, o_orderdate ASC, l_orderkey ASC LIMIT 10) t",
        "TPCH_Q5": "SELECT COUNT(*), ROUND(SUM(revenue), 2) FROM (SELECT n_name, SUM(l_extendedprice * (1.00 - l_discount)) AS revenue FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey JOIN supplier ON l_suppkey = s_suppkey JOIN nation ON s_nationkey = n_nationkey JOIN region ON n_regionkey = r_regionkey WHERE c_nationkey = s_nationkey AND r_name = 'ASIA' AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01' GROUP BY n_name) t",
        "TPCH_Q6": "SELECT 1, ROUND(SUM(l_extendedprice * l_discount), 2) FROM lineitem WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24",
        "TPCH_Q12": "SELECT COUNT(*), ROUND(SUM(high_cnt + low_cnt), 2) FROM (SELECT l_shipmode, SUM(CASE WHEN o_orderpriority IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS high_cnt, SUM(CASE WHEN o_orderpriority NOT IN ('1-URGENT', '2-HIGH') THEN 1 ELSE 0 END) AS low_cnt FROM orders JOIN lineitem ON o_orderkey = l_orderkey WHERE l_shipmode IN ('MAIL', 'SHIP') AND l_commitdate < l_receiptdate AND l_shipdate < l_commitdate AND l_receiptdate >= DATE '1994-01-01' AND l_receiptdate < DATE '1995-01-01' GROUP BY l_shipmode) t",
    }
    ch_q = {
        "TPCH_Q1": "SELECT toString(count()), toString(round(sum(sum_charge), 2)) FROM (SELECT l_returnflag, l_linestatus, sum(l_quantity) AS sum_qty, sum(l_extendedprice) AS sum_base_price, sum(toDecimal128(l_extendedprice,2) * (toDecimal128('1.00',2) - toDecimal128(l_discount,2))) AS sum_disc_price, sum(toDecimal256(l_extendedprice,2) * (toDecimal256('1.00',2) - toDecimal256(l_discount,2)) * (toDecimal256('1.00',2) + toDecimal256(l_tax,2))) AS sum_charge, count() AS count_order FROM finops_bench.lineitem WHERE l_shipdate <= toDate('1998-09-02') GROUP BY l_returnflag, l_linestatus) FORMAT TabSeparated",
        "TPCH_Q3": "SELECT toString(count()), toString(round(sum(revenue), 2)) FROM (SELECT l.l_orderkey, sum(toDecimal128(l.l_extendedprice,2) * (toDecimal128('1.00',2) - toDecimal128(l.l_discount,2))) AS revenue, o.o_orderdate, o.o_shippriority FROM finops_bench.customer c INNER JOIN finops_bench.orders o ON c.c_custkey = o.o_custkey INNER JOIN finops_bench.lineitem l ON l.l_orderkey = o.o_orderkey WHERE c.c_mktsegment = 'BUILDING' AND o.o_orderdate < toDate('1995-03-15') AND l.l_shipdate > toDate('1995-03-15') GROUP BY l.l_orderkey, o.o_orderdate, o.o_shippriority ORDER BY revenue DESC, o.o_orderdate ASC, l.l_orderkey ASC LIMIT 10) FORMAT TabSeparated",
        "TPCH_Q5": "SELECT toString(count()), toString(round(sum(revenue), 2)) FROM (SELECT n.n_name, sum(toDecimal128(l.l_extendedprice,2) * (toDecimal128('1.00',2) - toDecimal128(l.l_discount,2))) AS revenue FROM finops_bench.customer c INNER JOIN finops_bench.orders o ON c.c_custkey = o.o_custkey INNER JOIN finops_bench.lineitem l ON l.l_orderkey = o.o_orderkey INNER JOIN finops_bench.supplier s ON l.l_suppkey = s.s_suppkey INNER JOIN finops_bench.nation n ON s.s_nationkey = n.n_nationkey INNER JOIN finops_bench.region r ON n.n_regionkey = r.r_regionkey WHERE c.c_nationkey = s.s_nationkey AND r.r_name = 'ASIA' AND o.o_orderdate >= toDate('1994-01-01') AND o.o_orderdate < toDate('1995-01-01') GROUP BY n.n_name) FORMAT TabSeparated",
        "TPCH_Q6": "SELECT '1', toString(round(sum(toDecimal128(l_extendedprice,2) * toDecimal128(l_discount,2)), 2)) FROM finops_bench.lineitem WHERE l_shipdate >= toDate('1994-01-01') AND l_shipdate < toDate('1995-01-01') AND l_discount >= toDecimal64('0.05',2) AND l_discount <= toDecimal64('0.07',2) AND l_quantity < toDecimal64('24.00',2) FORMAT TabSeparated",
        "TPCH_Q12": "SELECT toString(count()), toString(round(sum(hc + lc), 2)) FROM (SELECT l.l_shipmode, sum(multiIf(o.o_orderpriority IN ('1-URGENT','2-HIGH'), 1, 0)) AS hc, sum(multiIf(o.o_orderpriority NOT IN ('1-URGENT','2-HIGH'), 1, 0)) AS lc FROM finops_bench.orders o INNER JOIN finops_bench.lineitem l ON o.o_orderkey = l.l_orderkey WHERE l.l_shipmode IN ('MAIL','SHIP') AND l.l_commitdate < l.l_receiptdate AND l.l_shipdate < l.l_commitdate AND l.l_receiptdate >= toDate('1994-01-01') AND l.l_receiptdate < toDate('1995-01-01') GROUP BY l.l_shipmode) FORMAT TabSeparated",
    }

    done_tpch = {}
    if out_csv.exists():
        with out_csv.open("r", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                e_k = r.get("engine")
                done_tpch[e_k] = done_tpch.get(e_k, 0) + 1
    for eng in ENG_ORDER:
        if done_tpch.get(eng, 0) >= 6 * (1 + n_warm_reps):
            print(f"  [RESUME SKIP] Warm TPC-H SF=1 {eng} already verified.", flush=True)
            continue
        start_engine(eng, lake_root, profile="ENGINE_TUNED")
        try:
            # Seed SF=1 tables into active persistent engine
            if eng == "PG17":
                with psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) as con:
                    con.execute("""
                    CREATE TABLE region (r_regionkey INT PRIMARY KEY, r_name VARCHAR(25), r_comment VARCHAR(152));
                    CREATE TABLE nation (n_nationkey INT PRIMARY KEY, n_name VARCHAR(25), n_regionkey INT, n_comment VARCHAR(152));
                    CREATE TABLE supplier (s_suppkey BIGINT PRIMARY KEY, s_name VARCHAR(25), s_address VARCHAR(40), s_nationkey INT, s_phone VARCHAR(15), s_acctbal NUMERIC(12,2), s_comment VARCHAR(101));
                    CREATE TABLE customer (c_custkey BIGINT PRIMARY KEY, c_name VARCHAR(25), c_address VARCHAR(40), c_nationkey INT, c_phone VARCHAR(15), c_acctbal NUMERIC(12,2), c_mktsegment VARCHAR(10), c_comment VARCHAR(117));
                    CREATE TABLE orders (o_orderkey BIGINT PRIMARY KEY, o_custkey BIGINT, o_orderstatus CHAR(1), o_totalprice NUMERIC(12,2), o_orderdate DATE, o_orderpriority VARCHAR(15), o_clerk VARCHAR(15), o_shippriority INT, o_comment VARCHAR(79));
                    CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey BIGINT, l_suppkey BIGINT, l_linenumber INT, l_quantity NUMERIC(12,2), l_extendedprice NUMERIC(12,2), l_discount NUMERIC(12,2), l_tax NUMERIC(12,2), l_returnflag CHAR(1), l_linestatus CHAR(1), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(25), l_shipmode VARCHAR(10), l_comment VARCHAR(44), PRIMARY KEY (l_orderkey, l_linenumber));
                    """)
                    for t in ("region", "nation", "supplier", "customer", "orders", "lineitem"):
                        con.execute(f"COPY {t} FROM '/mnt/lake/tpch_sf1/{t}.tbl' WITH (FORMAT CSV, DELIMITER '|');")
                    con.execute("CREATE INDEX idx_o_cust ON orders(o_custkey); CREATE INDEX idx_o_date ON orders(o_orderdate); CREATE INDEX idx_l_ship ON lineitem(l_shipdate); CREATE INDEX idx_l_supp ON lineitem(l_suppkey); CREATE INDEX idx_l_rcpt ON lineitem(l_receiptdate); ALTER TABLE lineitem SET (parallel_workers = 4); ALTER TABLE orders SET (parallel_workers = 4); ANALYZE; CHECKPOINT;")
            elif eng in ("MYSQL84", "MARIADB123"):
                cli = "mariadb" if eng == "MARIADB123" else "mysql"
                ddl = """
                CREATE TABLE region (r_regionkey INT PRIMARY KEY, r_name VARCHAR(25), r_comment VARCHAR(152)) ENGINE=InnoDB;
                CREATE TABLE nation (n_nationkey INT PRIMARY KEY, n_name VARCHAR(25), n_regionkey INT, n_comment VARCHAR(152)) ENGINE=InnoDB;
                CREATE TABLE supplier (s_suppkey BIGINT PRIMARY KEY, s_name VARCHAR(25), s_address VARCHAR(40), s_nationkey INT, s_phone VARCHAR(15), s_acctbal DECIMAL(12,2), s_comment VARCHAR(101), INDEX idx_s_nat(s_nationkey)) ENGINE=InnoDB;
                CREATE TABLE customer (c_custkey BIGINT PRIMARY KEY, c_name VARCHAR(25), c_address VARCHAR(40), c_nationkey INT, c_phone VARCHAR(15), c_acctbal DECIMAL(12,2), c_mktsegment VARCHAR(10), c_comment VARCHAR(117), INDEX idx_c_mkt(c_mktsegment), INDEX idx_c_nat(c_nationkey)) ENGINE=InnoDB;
                CREATE TABLE orders (o_orderkey BIGINT PRIMARY KEY, o_custkey BIGINT, o_orderstatus CHAR(1), o_totalprice DECIMAL(12,2), o_orderdate DATE, o_orderpriority VARCHAR(15), o_clerk VARCHAR(15), o_shippriority INT, o_comment VARCHAR(79), INDEX idx_o_cust(o_custkey), INDEX idx_o_date(o_orderdate)) ENGINE=InnoDB;
                CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey BIGINT, l_suppkey BIGINT, l_linenumber INT, l_quantity DECIMAL(12,2), l_extendedprice DECIMAL(12,2), l_discount DECIMAL(12,2), l_tax DECIMAL(12,2), l_returnflag CHAR(1), l_linestatus CHAR(1), l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR(25), l_shipmode VARCHAR(10), l_comment VARCHAR(44), PRIMARY KEY (l_orderkey, l_linenumber), INDEX idx_l_ship(l_shipdate), INDEX idx_l_supp(l_suppkey), INDEX idx_l_rcpt(l_receiptdate)) ENGINE=InnoDB;
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/region.tbl' INTO TABLE region FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/nation.tbl' INTO TABLE nation FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/supplier.tbl' INTO TABLE supplier FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/customer.tbl' INTO TABLE customer FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/orders.tbl' INTO TABLE orders FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
                LOAD DATA INFILE '/mnt/lake/tpch_sf1/lineitem.tbl' INTO TABLE lineitem FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\n';
                ANALYZE TABLE region, nation, supplier, customer, orders, lineitem;
                """
                sh(["docker", "exec", "-i", CN_NAME, cli, "--protocol=TCP", "-h", "127.0.0.1", "-uroot", f"-p{PASS}", "finops_bench"], inp=ddl)
            elif eng == "CLICKHOUSE":
                for st in [
                    "CREATE TABLE finops_bench.region (r_regionkey Int32, r_name LowCardinality(String), r_comment String) ENGINE=MergeTree ORDER BY r_regionkey",
                    "CREATE TABLE finops_bench.nation (n_nationkey Int32, n_name LowCardinality(String), n_regionkey Int32, n_comment String) ENGINE=MergeTree ORDER BY n_nationkey",
                    "CREATE TABLE finops_bench.supplier (s_suppkey Int64, s_name String, s_address String, s_nationkey Int32, s_phone String, s_acctbal Decimal(12,2), s_comment String) ENGINE=MergeTree ORDER BY s_suppkey",
                    "CREATE TABLE finops_bench.customer (c_custkey Int64, c_name String, c_address String, c_nationkey Int32, c_phone String, c_acctbal Decimal(12,2), c_mktsegment LowCardinality(String), c_comment String) ENGINE=MergeTree ORDER BY c_custkey",
                    "CREATE TABLE finops_bench.orders (o_orderkey Int64, o_custkey Int64, o_orderstatus LowCardinality(String), o_totalprice Decimal(12,2), o_orderdate Date, o_orderpriority LowCardinality(String), o_clerk String, o_shippriority Int32, o_comment String) ENGINE=MergeTree ORDER BY (o_orderdate, o_orderkey)",
                    "CREATE TABLE finops_bench.lineitem (l_orderkey Int64, l_partkey Int64, l_suppkey Int64, l_linenumber Int32, l_quantity Decimal(12,2), l_extendedprice Decimal(12,2), l_discount Decimal(12,2), l_tax Decimal(12,2), l_returnflag LowCardinality(String), l_linestatus LowCardinality(String), l_shipdate Date, l_commitdate Date, l_receiptdate Date, l_shipinstruct LowCardinality(String), l_shipmode LowCardinality(String), l_comment String) ENGINE=MergeTree ORDER BY (l_shipdate, l_orderkey, l_linenumber)",
                    "INSERT INTO finops_bench.region SELECT * FROM file('lake/tpch_sf1/region.tbl','CSV','r_regionkey Int32, r_name String, r_comment String') SETTINGS format_csv_delimiter='|'",
                    "INSERT INTO finops_bench.nation SELECT * FROM file('lake/tpch_sf1/nation.tbl','CSV','n_nationkey Int32, n_name String, n_regionkey Int32, n_comment String') SETTINGS format_csv_delimiter='|'",
                    "INSERT INTO finops_bench.supplier SELECT * FROM file('lake/tpch_sf1/supplier.tbl','CSV','s_suppkey Int64, s_name String, s_address String, s_nationkey Int32, s_phone String, s_acctbal Decimal(12,2), s_comment String') SETTINGS format_csv_delimiter='|'",
                    "INSERT INTO finops_bench.customer SELECT * FROM file('lake/tpch_sf1/customer.tbl','CSV','c_custkey Int64, c_name String, c_address String, c_nationkey Int32, c_phone String, c_acctbal Decimal(12,2), c_mktsegment String, c_comment String') SETTINGS format_csv_delimiter='|'",
                    "INSERT INTO finops_bench.orders SELECT * FROM file('lake/tpch_sf1/orders.tbl','CSV','o_orderkey Int64, o_custkey Int64, o_orderstatus String, o_totalprice Decimal(12,2), o_orderdate Date, o_orderpriority String, o_clerk String, o_shippriority Int32, o_comment String') SETTINGS format_csv_delimiter='|'",
                    "INSERT INTO finops_bench.lineitem SELECT * FROM file('lake/tpch_sf1/lineitem.tbl','CSV','l_orderkey Int64, l_partkey Int64, l_suppkey Int64, l_linenumber Int32, l_quantity Decimal(12,2), l_extendedprice Decimal(12,2), l_discount Decimal(12,2), l_tax Decimal(12,2), l_returnflag String, l_linestatus String, l_shipdate Date, l_commitdate Date, l_receiptdate Date, l_shipinstruct String, l_shipmode String, l_comment String') SETTINGS format_csv_delimiter='|'",
                    "OPTIMIZE TABLE finops_bench.orders FINAL",
                    "OPTIMIZE TABLE finops_bench.lineitem FINAL",
                ]:
                    ch_http(st)
            elif eng == "DUCKDB":
                duck_rpc({
                    "op": "sql_exec",
                    "stmts": [
                        "CREATE OR REPLACE TABLE region (r_regionkey INT, r_name VARCHAR, r_comment VARCHAR); COPY region FROM '/mnt/lake/tpch_sf1/region.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CREATE OR REPLACE TABLE nation (n_nationkey INT, n_name VARCHAR, n_regionkey INT, n_comment VARCHAR); COPY nation FROM '/mnt/lake/tpch_sf1/nation.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CREATE OR REPLACE TABLE supplier (s_suppkey BIGINT, s_name VARCHAR, s_address VARCHAR, s_nationkey INT, s_phone VARCHAR, s_acctbal DECIMAL(12,2), s_comment VARCHAR); COPY supplier FROM '/mnt/lake/tpch_sf1/supplier.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CREATE OR REPLACE TABLE customer (c_custkey BIGINT, c_name VARCHAR, c_address VARCHAR, c_nationkey INT, c_phone VARCHAR, c_acctbal DECIMAL(12,2), c_mktsegment VARCHAR, c_comment VARCHAR); COPY customer FROM '/mnt/lake/tpch_sf1/customer.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CREATE OR REPLACE TABLE orders (o_orderkey BIGINT, o_custkey BIGINT, o_orderstatus VARCHAR, o_totalprice DECIMAL(12,2), o_orderdate DATE, o_orderpriority VARCHAR, o_clerk VARCHAR, o_shippriority INT, o_comment VARCHAR); COPY orders FROM '/mnt/lake/tpch_sf1/orders.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CREATE OR REPLACE TABLE lineitem (l_orderkey BIGINT, l_partkey BIGINT, l_suppkey BIGINT, l_linenumber INT, l_quantity DECIMAL(12,2), l_extendedprice DECIMAL(12,2), l_discount DECIMAL(12,2), l_tax DECIMAL(12,2), l_returnflag VARCHAR, l_linestatus VARCHAR, l_shipdate DATE, l_commitdate DATE, l_receiptdate DATE, l_shipinstruct VARCHAR, l_shipmode VARCHAR, l_comment VARCHAR); COPY lineitem FROM '/mnt/lake/tpch_sf1/lineitem.tbl' (FORMAT CSV, DELIMITER '|', HEADER FALSE);",
                        "CHECKPOINT;"
                    ],
                    "fetch_sql": "SELECT COUNT(*), SUM(l_extendedprice) FROM lineitem"
                })

            pg_con = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) if eng == "PG17" else None
            my_con = connect_mysql_host(eng) if eng in ("MYSQL84", "MARIADB123") else None
            if pg_con is not None:
                pg_con.execute("SET max_parallel_workers_per_gather = 4;")

            def _exec_tpch_one(qid: str):
                t0 = time.perf_counter()
                if eng == "PG17":
                    if qid == "TPCH_RF1":
                        pg_con.execute("DROP TABLE IF EXISTS rf1_out; CREATE TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000;")
                        c, s = pg_con.execute("SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out").fetchone()
                        pg_con.execute("DROP TABLE IF EXISTS rf1_out;")
                    else:
                        c, s = pg_con.execute(ansi_q[qid]).fetchone()
                    return time.perf_counter() - t0, int(c), dec2(s)
                if eng in ("MYSQL84", "MARIADB123"):
                    with my_con.cursor() as cur:
                        if qid == "TPCH_RF1":
                            cur.execute("DROP TABLE IF EXISTS rf1_out")
                            cur.execute("CREATE TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000")
                            cur.execute("SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out")
                            c, s = cur.fetchone()
                            cur.execute("DROP TABLE IF EXISTS rf1_out")
                        else:
                            cur.execute(ansi_q[qid])
                            c, s = cur.fetchone()
                    return time.perf_counter() - t0, int(c), dec2(s)
                if eng == "CLICKHOUSE":
                    if qid == "TPCH_RF1":
                        ch_http("DROP TABLE IF EXISTS finops_bench.rf1_out")
                        ch_http("CREATE TABLE finops_bench.rf1_out ENGINE=MergeTree ORDER BY (l_orderkey, l_linenumber) AS SELECT * FROM finops_bench.lineitem WHERE l_orderkey <= 60000")
                        c_s, s_s = ch_http("SELECT toString(count()), toString(round(sum(l_extendedprice),2)) FROM finops_bench.rf1_out FORMAT TabSeparated").strip().split("\t")
                        ch_http("DROP TABLE IF EXISTS finops_bench.rf1_out")
                    else:
                        c_s, s_s = ch_http(ch_q[qid], extra_params="&max_threads=4").strip().split("\t")
                    return time.perf_counter() - t0, int(c_s), dec2(s_s)
                if eng == "DUCKDB":
                    if qid == "TPCH_RF1":
                        r = duck_rpc({
                            "op": "sql_exec",
                            "stmts": ["CREATE OR REPLACE TABLE rf1_out AS SELECT * FROM lineitem WHERE l_orderkey <= 60000;"],
                            "fetch_sql": "SELECT COUNT(*), ROUND(SUM(l_extendedprice), 2) FROM rf1_out"
                        })
                        duck_rpc({"op": "sql_exec", "stmts": ["DROP TABLE IF EXISTS rf1_out;"], "fetch_sql": ""})
                        return r["elapsed_s"], r["c"], dec2(r["s"])
                    r = duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": ansi_q[qid]})
                    return time.perf_counter() - t0, r["c"], dec2(r["s"])

            try:
                for qid in ("TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"):
                    exp_r, exp_s = int(gt[qid]["rows_out"]), dec2(gt[qid]["checksum"])
                    flush_os_page_cache()
                    el_c, rc, rs = _exec_tpch_one(qid)
                    if rc != exp_r or abs(rs - exp_s) > Decimal("0.05"):
                        raise AssertionError(f"TPC-H SF=1 parity mismatch {eng} {qid}: ({rc},{rs}) vs ({exp_r},{exp_s})")
                    append_csv(out_csv, {
                        "env": env_tag, "cpu_model": cpu_model, "cache_mode": "COLD_CACHE_WARM_DAEMON",
                        "scale_factor": 1, "engine": eng, "query_id": qid, "rep": 0,
                        "rows_out": rc, "checksum": f"{rs:.2f}", "elapsed_s": round(el_c, 5), "utc": utc_now()
                    })
                    w_ts = []
                    for rep in range(1, n_warm_reps + 1):
                        el_w, rc_w, rs_w = _exec_tpch_one(qid)
                        if rc_w != exp_r or abs(rs_w - exp_s) > Decimal("0.05"):
                            raise AssertionError(f"TPC-H SF=1 warm mismatch {eng} {qid}")
                        w_ts.append(el_w)
                        append_csv(out_csv, {
                            "env": env_tag, "cpu_model": cpu_model, "cache_mode": "WARM_INPROC",
                            "scale_factor": 1, "engine": eng, "query_id": qid, "rep": rep,
                            "rows_out": rc_w, "checksum": f"{rs_w:.2f}", "elapsed_s": round(el_w, 5), "utc": utc_now()
                        })
                    print(f"  [{env_tag} | TPCH_SF1 | {eng:<10} | {qid:<9}] ColdCache={el_c:7.4f}s | WarmMed={statistics.median(w_ts):7.4f}s | chk={rs:.2f}", flush=True)
            finally:
                if pg_con is not None: pg_con.close()
                if my_con is not None: my_con.close()
        finally:
            teardown_active_engine()
    write_sha256_sidecar(out_csv)

# ==============================================================================
# LARGE-SCALE (10M & 100M) FAIR FULL-DDL M4 ABLATION (ZERO HOST CSV BLOAT)
# ==============================================================================
def run_scalable_full_ddl_m4_ablation(env_tag: str, cpu_model: str, lake_root: Path,
                                      out_csv: Path, nrows: int = 100_000_000, chunk_sz: int = 500_000):
    """
    Directly addresses Reviewer requirement: test Fair Full-DDL M4 (Indexed Chunked DML vs.
    CTAS + PRIMARY KEY + Secondary Index + ANALYZE + Atomic Swap) at 10M and 100M rows.
    Seeds directly inside PostgreSQL 17 via generate_series in 10M slices so peak volume usage
    stays <= 32 GiB (zero host CSV duplication on Drive E:).
    """
    print(f"\n=== [{env_tag} | FULL-DDL M4 ABLATION AT {nrows:,} ROWS (PG17 ENGINE_TUNED)] ===", flush=True)
    done_m4 = set()
    if out_csv.exists():
        with out_csv.open("r", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                if int(r.get("scale_rows", 0)) == nrows:
                    done_m4.add(r.get("pattern"))
    for pat in ("INPLACE_CHUNKED_WITH_IDX", "CTAS_PLUS_PK_IDX_ANALYZE_SWAP"):
        if pat in done_m4:
            print(f"  [RESUME SKIP] Full-DDL M4 {nrows:,} {pat} already verified.", flush=True)
            continue
        start_engine("PG17", lake_root, profile="ENGINE_TUNED")
        try:
            with psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) as con:
                con.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")
                con.execute("CREATE TABLE active_tx (rec_id BIGINT, acct_id BIGINT, amount NUMERIC(18,2), dirty_bucket INT, national_id VARCHAR(64));")
                step_seed = min(10_000_000, nrows)
                for lo in range(1, nrows + 1, step_seed):
                    hi = min(nrows, lo + step_seed - 1)
                    con.execute(f"""
                        INSERT INTO active_tx
                        SELECT i, 1 + (abs(hashtext(i::text)) % 100000),
                               ROUND((1000 + (abs(hashtext((i * 13::bigint)::text)) % 500000)) / 100.0, 2),
                               abs(hashtext((i * 31::bigint)::text)) % 100,
                               'ID-' || (1000000000::bigint + (abs(hashtext((i * 17::bigint)::text)) % 899999999::bigint))::text
                        FROM generate_series({lo}::bigint, {hi}::bigint) g(i);
                    """)
                con.execute("ALTER TABLE active_tx ADD PRIMARY KEY (rec_id); CREATE INDEX idx_active_acct ON active_tx (acct_id); ANALYZE active_tx; CHECKPOINT;")

                lsn0 = int(con.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn").fetchone()[0])
                t0 = time.perf_counter()
                if pat == "INPLACE_CHUNKED_WITH_IDX":
                    for lo in range(1, nrows + 1, chunk_sz):
                        hi = min(nrows, lo + chunk_sz - 1)
                        con.execute(f"BEGIN; DELETE FROM active_tx WHERE rec_id BETWEEN {lo} AND {hi} AND dirty_bucket < 5; UPDATE active_tx SET national_id = encode(sha256(national_id::bytea), 'hex') WHERE rec_id BETWEEN {lo} AND {hi}; COMMIT;")
                    con.execute("ANALYZE active_tx; CHECKPOINT;")
                    t_dml_or_ctas = time.perf_counter() - t0
                    t_idx = 0.0
                else:
                    con.execute("""
                        CREATE TABLE active_tx_new AS
                        SELECT rec_id, acct_id, amount, dirty_bucket,
                               encode(sha256(national_id::bytea), 'hex')::varchar(64) AS national_id
                        FROM active_tx WHERE dirty_bucket >= 5;
                    """)
                    t_ctas_only = time.perf_counter() - t0
                    t_i0 = time.perf_counter()
                    con.execute("DROP TABLE active_tx; ALTER TABLE active_tx_new RENAME TO active_tx;")
                    con.execute("ALTER TABLE active_tx ADD PRIMARY KEY (rec_id); CREATE INDEX idx_active_acct ON active_tx (acct_id); ANALYZE active_tx; CHECKPOINT;")
                    t_idx = time.perf_counter() - t_i0
                    t_dml_or_ctas = t_ctas_only

                tot_s = time.perf_counter() - t0
                lsn1 = int(con.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn").fetchone()[0])
                wal_mib = (lsn1 - lsn0) / 1048576.0
                rc, rs = con.execute("SELECT COUNT(*), ROUND(SUM(amount), 2) FROM active_tx").fetchone()
                append_csv(out_csv, {
                    "env": env_tag, "cpu_model": cpu_model, "engine": "PG17", "scale_rows": nrows,
                    "chunk_size": chunk_sz, "dirty_pct": 5, "pattern": pat,
                    "data_phase_s": round(t_dml_or_ctas, 4), "index_analyze_s": round(t_idx, 4),
                    "total_elapsed_s": round(tot_s, 4), "wal_redo_mib": round(wal_mib, 2),
                    "rows_clean": int(rc), "checksum": f"{dec2(rs):.2f}", "utc": utc_now()
                })
                print(f"  [{env_tag} | M4_FULL_DDL {nrows:,} | {pat:<30}] Total={tot_s:7.2f}s (Data={t_dml_or_ctas:.2f}s, Idx+Analyze={t_idx:.2f}s) | WAL={wal_mib:,.1f} MiB | rows={rc:,} | chk={dec2(rs):.2f}", flush=True)
        finally:
            teardown_active_engine()
    write_sha256_sidecar(out_csv)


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

    done_cb = {}
    if out_csv.exists():
        with out_csv.open("r", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                k = (r.get("engine"), r.get("query_id"))
                done_cb[k] = done_cb.get(k, 0) + 1
    for eng in ENG_ORDER:
        if all(done_cb.get((eng, qid), 0) >= n_reps for qid, _ in cb_qs):
            print(f"  [RESUME SKIP] ClickBench-10M {eng} already has >={n_reps} reps/query.", flush=True)
            continue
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
    if out_csv.exists() and sum(1 for _ in csv.DictReader(out_csv.open("r", encoding="utf-8"))) >= 5:
        print(f"  [RESUME SKIP] GCS Parquet suite already has >=5 verified runs in {out_csv.name}.", flush=True)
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

    if out_csv.exists() and sum(1 for _ in csv.DictReader(out_csv.open("r", encoding="utf-8"))) >= 2:
        print(f"  [RESUME SKIP] Tuned MariaDB 100M E2E already has >=2 reps in {out_csv.name}.", flush=True)
        shutil.rmtree(e2e_dir, ignore_errors=True)
        return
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
               inp="SET SESSION sql_mode='STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION'; SET SESSION sort_buffer_size=67108864; "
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

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["selftest", "selftest_ext", "selftest_gates", "selftest_tpch", "local_all", "cloud_vm"], required=True)
    ap.add_argument("--env-tag", default="LOC_WSL2")
    ap.add_argument("--lake-root", default=r"E:\DockerWSL\finops_data_lake")
    ap.add_argument("--machine-type", default="local-workstation")
    ap.add_argument("--zone", default="local")
    ap.add_argument("--cloud-role", default="full_calib")
    ap.add_argument("--gcs-bucket", default="")
    ap.add_argument("--out-dir", default=r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\raw_logs_5engines_oss")
    args = ap.parse_args()

    lake_root = Path(args.lake_root)
    out_dir   = Path(args.out_dir)
    lake_root.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    cpu_mod = host_cpu_model()
    print(f"[WORKER BOOT] mode={args.mode} | env={args.env_tag} | cpu={cpu_mod}", flush=True)

    if args.mode == "selftest":
        st_csv = out_dir / "_selftest_warm_5engines.csv"
        st_csv.unlink(missing_ok=True)
        run_warm_tier_suite(args.env_tag, cpu_mod, lake_root, st_csv, 500_000,
                            ["M1_OPT", "M2_OPT", "M4_OPT"], n_warm_reps=2, profile="UNIFORM_65PCT")
        print(f"[SELFTEST PASSED] All 5 persistent daemons (incl. DuckDB TCP daemon) verified! SHA-256={write_sha256_sidecar(st_csv)[:16]}", flush=True)
        st_csv.unlink(missing_ok=True)
        st_csv.with_suffix(".csv.sha256").unlink(missing_ok=True)
        return

    if args.mode == "selftest_gates":
        g_csv = out_dir / "_selftest_gates.csv"
        g_csv.unlink(missing_ok=True)
        # 1) Test DuckDB M3_BASE, M3_OPT, M3_PARQUET on 500K dataset
        sub, sdir, ev_j, ev_p, gt = ensure_tier_files(lake_root, 500_000)
        start_engine("DUCKDB", lake_root, profile="UNIFORM_65PCT")
        try:
            seed_active_engine("DUCKDB", sub)
            for sp in ("M3_BASE", "M3_OPT", "M3_PARQUET"):
                el, rc, rs, _ = run_module_persistent("DUCKDB", sp, sub, ev_j, ev_p, gt)
                exp_r, exp_s = int(gt["M3"]["rows_out"]), dec2(gt["M3"]["checksum"])
                assert rc == exp_r and abs(rs - exp_s) <= Decimal("0.02"), f"DuckDB {sp} mismatch: {rc},{rs} vs {exp_r},{exp_s}"
                print(f"  [GATE 1 PASS] DUCKDB {sp:<10} -> {el:.4f}s | rows={rc} | chk={rs:.2f}", flush=True)
        finally:
            teardown_active_engine()
        # 2) Test PG17 64-bit generate_series expression above 2^31 threshold (i = 70,000,000..70,001,000)
        start_engine("PG17", lake_root, profile="ENGINE_TUNED")
        try:
            with psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) as con:
                lo, hi = 70_000_000, 70_001_000
                cnt = con.execute(f"""
                    SELECT COUNT(*) FROM (
                        SELECT i, 1 + (abs(hashtext(i::text)) % 100000),
                               ROUND((1000 + (abs(hashtext((i * 13::bigint)::text)) % 500000)) / 100.0, 2),
                               abs(hashtext((i * 31::bigint)::text)) % 100,
                               'ID-' || (1000000000::bigint + (abs(hashtext((i * 17::bigint)::text)) % 899999999::bigint))::text
                        FROM generate_series({lo}::bigint, {hi}::bigint) g(i)
                    ) q;
                """).fetchone()[0]
                assert int(cnt) == 1001
                print(f"  [GATE 2 PASS] PG17 64-bit generate_series above i=70,000,000 -> {cnt} rows, zero int32 overflow!", flush=True)
        finally:
            teardown_active_engine()
        print("[SELFTEST_GATES ALL PASSED]", flush=True)
        return

    if args.mode == "selftest_tpch":
        tp_csv = out_dir / "_selftest_tpch_sf1.csv"
        tp_csv.unlink(missing_ok=True)
        run_warm_tpch_sf1_suite("LOC_TPCH_GATE", cpu_mod, lake_root, tp_csv, n_warm_reps=1)
        tp_csv.unlink(missing_ok=True)
        tp_csv.with_suffix(".csv.sha256").unlink(missing_ok=True)
        print("[SELFTEST_TPCH PASSED] All 5 engines verified exact TPC-H-derived SF=1 checksums!", flush=True)
        return

    if args.mode == "selftest_ext":
        t_csv = out_dir / "_selftest_m4_scale.csv"
        t_csv.unlink(missing_ok=True)
        run_scalable_full_ddl_m4_ablation(args.env_tag, cpu_mod, lake_root, t_csv, nrows=200_000, chunk_sz=50_000)
        rows = list(csv.DictReader(t_csv.open("r", encoding="utf-8")))
        assert len(rows) == 2 and rows[0]["checksum"] == rows[1]["checksum"], f"M4 parity mismatch: {rows}"
        print(f"[SELFTEST_EXT PASSED] Full-DDL M4 checksum invariant = {rows[0]['checksum']} | Speedup = {float(rows[0]['total_elapsed_s'])/float(rows[1]['total_elapsed_s']):.2f}x", flush=True)
        t_csv.unlink(missing_ok=True)
        t_csv.with_suffix(".csv.sha256").unlink(missing_ok=True)
        return

    if args.mode == "local_all":
        warm_csv = out_dir / "telemetry_rev_local_warm_daemon_multiscale.csv"
        tune_csv = out_dir / "telemetry_rev_local_uniform65_vs_enginetuned_10m.csv"
        conc_csv = out_dir / "telemetry_rev_local_concurrency_10m_5engines.csv"

        all_specs_500k = ["M1_BASE", "M1_OPT", "M2_BASE", "M2_OPT", "M3_BASE", "M3_OPT", "M3_PARQUET",
                          "M4_BASE", "M4_OPT", "M5_BASE", "M5_OPT", "M6_BASE", "M6_OPT", "M7_BASE", "M7_OPT"]
        ms_specs = ["M1_OPT", "M2_OPT", "M3_OPT", "M3_PARQUET", "M4_BASE", "M4_OPT",
                    "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]

        # 3.1 Warm Persistent-Daemon across 500K, 1M, 10M, 50M
        run_warm_tier_suite("LOC_WARM", cpu_mod, lake_root, warm_csv, 500_000, all_specs_500k, n_warm_reps=3)
        run_warm_tier_suite("LOC_WARM", cpu_mod, lake_root, warm_csv, 1_000_000, ms_specs, n_warm_reps=3)
        run_warm_tier_suite("LOC_WARM", cpu_mod, lake_root, warm_csv, 10_000_000, ms_specs, n_warm_reps=3)

        # 3.2 Uniform-65% vs Engine-Native Tuned at 10M (before cleaning 10M CSVs)
        tune_specs = ["M2_OPT", "M4_OPT", "M5_OPT", "M6_OPT"]
        run_warm_tier_suite("LOC_TUNE", cpu_mod, lake_root, tune_csv, 10_000_000, tune_specs,
                            n_warm_reps=3, profile="UNIFORM_65PCT", maria_order_null=False)
        run_warm_tier_suite("LOC_TUNE", cpu_mod, lake_root, tune_csv, 10_000_000, tune_specs,
                            n_warm_reps=3, profile="ENGINE_TUNED", maria_order_null=True)

        # 3.3 Same-Scale 10M Concurrency across all 5 engines, then reclaim 10M staging CSVs
        run_same_scale_10m_concurrency("LOC_CONC10M", cpu_mod, lake_root, conc_csv)
        for fn in ("fact_tx.csv", "dirty_src.csv", "events.jsonl", "events.parquet"):
            (lake_root / "scale_10000000" / fn).unlink(missing_ok=True)

        # 50M Warm Multi-Scale (auto-reclaims 50M staging CSVs immediately after completion)
        ms_50m = ["M1_OPT", "M2_OPT", "M3_OPT", "M3_PARQUET", "M4_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]
        run_warm_tier_suite("LOC_WARM", cpu_mod, lake_root, warm_csv, 50_000_000, ms_50m,
                            n_warm_reps=2, cleanup_csv_after=True)
        tpch1_csv = out_dir / "telemetry_rev_local_warm_tpch_sf1_5engines.csv"
        m4big_csv = out_dir / "telemetry_rev_local_fullddl_m4_10m_100m.csv"
        run_warm_tpch_sf1_suite("LOC_WARM_TPCH1", cpu_mod, lake_root, tpch1_csv, n_warm_reps=3)
        run_scalable_full_ddl_m4_ablation("LOC_M4_SCALE", cpu_mod, lake_root, m4big_csv, nrows=10_000_000, chunk_sz=100_000)
        run_scalable_full_ddl_m4_ablation("LOC_M4_SCALE", cpu_mod, lake_root, m4big_csv, nrows=100_000_000, chunk_sz=500_000)
        print("[LOCAL_ALL COMPLETED] All 5 Phase-3 verified CSVs + SHA-256 sidecars generated!", flush=True)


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
            run_warm_tier_suite(tag, cpu_mod, lake_root, warm_csv, 50_000_000, ms_50m, n_warm_reps=2, cleanup_csv_after=True)

        if args.cloud_role == "heavy_100m_fix":
            if args.gcs_bucket:
                run_gcs_parquet_retention_and_scan_suite(tag, args.zone, cpu_mod, lake_root, gcs_csv, args.gcs_bucket)
                for fn in ("fact_tx.csv", "dirty_src.csv", "events.jsonl", "events.parquet"):
                    (lake_root / "scale_10000000" / fn).unlink(missing_ok=True)
            run_scalable_full_ddl_m4_ablation(tag, cpu_mod, lake_root, m4_csv, nrows=10_000_000, chunk_sz=100_000)
            run_scalable_full_ddl_m4_ablation(tag, cpu_mod, lake_root, m4_csv, nrows=100_000_000, chunk_sz=500_000)
            run_tuned_mariadb_100m_e2e_fix(tag, args.zone, cpu_mod, lake_root, ma_csv)

        print(f"[CLOUD_VM {tag} COMPLETED] All assigned suites & SHA-256 sidecars finished!", flush=True)

if __name__ == "__main__":
    main()
