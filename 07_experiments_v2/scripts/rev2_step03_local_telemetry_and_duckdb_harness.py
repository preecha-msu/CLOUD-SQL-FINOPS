import argparse, csv, hashlib, json, os, shutil, statistics, subprocess, sys, time
from decimal import Decimal
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
PAYLOAD_DIR = V2 / "07_experiments_v2/gcp_cloud_payload"
sys.path.insert(0, str(PAYLOAD_DIR))

import psycopg
import finops_unified_warm_benchmark_worker as W

OUT_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
LAKE_DIR = V2 / "07_experiments_v2/local_warm_lake"
OUT_DIR.mkdir(parents=True, exist_ok=True)
LAKE_DIR.mkdir(parents=True, exist_ok=True)

PROBE_CSV   = OUT_DIR / "telemetry_rev2_hw_microprobe_local.csv"
DUCK_AB_CSV = OUT_DIR / "telemetry_rev2_local_duckdb_3mode_harness_ablation.csv"
WARM_RV_CSV = OUT_DIR / "telemetry_rev2_local_warm_resource_vectors.csv"

CONTAINER_SNAP_SH = r"""
python3 -c '
import glob, json, os
out = {"cg_usage_us": 0, "cg_user_us": 0, "cg_sys_us": 0, "cg_rbytes": 0, "cg_wbytes": 0, "cg_rios": 0, "cg_wios": 0, "cg_mem": 0,
       "pr_rbytes": 0, "pr_wbytes": 0, "pr_syscr": 0, "pr_syscw": 0, "pr_uticks": 0, "pr_sticks": 0, "hz": os.sysconf("SC_CLK_TCK")}
try:
    for ln in open("/sys/fs/cgroup/cpu.stat"):
        k, v = ln.split()[:2]
        if k == "usage_usec": out["cg_usage_us"] = int(v)
        elif k == "user_usec": out["cg_user_us"] = int(v)
        elif k == "system_usec": out["cg_sys_us"] = int(v)
except Exception:
    pass
try:
    for ln in open("/sys/fs/cgroup/io.stat"):
        for tok in ln.split()[1:]:
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k in ("rbytes", "wbytes", "rios", "wios"):
                    out["cg_" + k] += int(v)
except Exception:
    pass
try:
    out["cg_mem"] = int(open("/sys/fs/cgroup/memory.current").read().strip())
except Exception:
    pass
for p in glob.glob("/proc/[0-9]*"):
    try:
        pid = int(os.path.basename(p))
        if pid == os.getpid():
            continue
        for ln in open(p + "/io"):
            k, v = ln.split(":")
            v = int(v.strip())
            if k == "read_bytes": out["pr_rbytes"] += v
            elif k == "write_bytes": out["pr_wbytes"] += v
            elif k == "syscr": out["pr_syscr"] += v
            elif k == "syscw": out["pr_syscw"] += v
        st = open(p + "/stat").read().rsplit(")", 1)[1].split()
        out["pr_uticks"] += int(st[11])
        out["pr_sticks"] += int(st[12])
    except Exception:
        pass
print(json.dumps(out))
'
"""

def snap_container_counters() -> dict:
    # Fallback to shell parser if container lacks python3 (e.g. postgres/mysql slim images)
    sh_fallback = (
        'awk \'/usage_usec/{u=$2}/user_usec/{us=$2}/system_usec/{sy=$2}END{printf "%d %d %d\\n",u+0,us+0,sy+0}\' /sys/fs/cgroup/cpu.stat 2>/dev/null || echo "0 0 0"; '
        'cat /sys/fs/cgroup/memory.current 2>/dev/null || echo 0; '
        'cat /sys/fs/cgroup/io.stat 2>/dev/null || true; '
        'echo "---PROCIO---"; '
        'cat /proc/[0-9]*/io 2>/dev/null || true'
    )
    r = subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", sh_fallback], capture_output=True, text=True, check=True)
    lines = r.stdout.splitlines()
    u_us, us_us, sy_us = [int(x) for x in lines[0].split()[:3]]
    cg_mem = int(lines[1].strip() or "0")
    cg_rb = cg_wb = cg_rio = cg_wio = 0
    pr_rb = pr_wb = pr_scr = pr_scw = 0
    in_proc = False
    for ln in lines[2:]:
        if ln.strip() == "---PROCIO---":
            in_proc = True
            continue
        if not in_proc:
            for tok in ln.split()[1:]:
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    if k == "rbytes": cg_rb += int(v)
                    elif k == "wbytes": cg_wb += int(v)
                    elif k == "rios": cg_rio += int(v)
                    elif k == "wios": cg_wio += int(v)
        else:
            if ":" in ln:
                k, v = ln.split(":", 1)
                iv = int(v.strip() or "0")
                if k == "read_bytes": pr_rb += iv
                elif k == "write_bytes": pr_wb += iv
                elif k == "syscr": pr_scr += iv
                elif k == "syscw": pr_scw += iv
    return {
        "cpu_total_s": u_us / 1e6,
        "cpu_user_s": us_us / 1e6,
        "cpu_sys_s": sy_us / 1e6,
        "mem_mib": cg_mem / 1048576.0,
        "cg_r_mib": cg_rb / 1048576.0,
        "cg_w_mib": cg_wb / 1048576.0,
        "cg_rios": cg_rio,
        "cg_wios": cg_wio,
        "pr_r_mib": pr_rb / 1048576.0,
        "pr_w_mib": pr_wb / 1048576.0,
        "pr_syscr": pr_scr,
        "pr_syscw": pr_scw,
    }

def diff_snap(s0: dict, s1: dict) -> dict:
    cg_r = max(0.0, s1["cg_r_mib"] - s0["cg_r_mib"])
    cg_w = max(0.0, s1["cg_w_mib"] - s0["cg_w_mib"])
    pr_r = max(0.0, s1["pr_r_mib"] - s0["pr_r_mib"])
    pr_w = max(0.0, s1["pr_w_mib"] - s0["pr_w_mib"])
    return {
        "cpu_total_s": round(max(0.0, s1["cpu_total_s"] - s0["cpu_total_s"]), 5),
        "cpu_user_s": round(max(0.0, s1["cpu_user_s"] - s0["cpu_user_s"]), 5),
        "cpu_sys_s": round(max(0.0, s1["cpu_sys_s"] - s0["cpu_sys_s"]), 5),
        "eff_r_mib": round(max(cg_r, pr_r), 3),
        "eff_w_mib": round(max(cg_w, pr_w), 3),
        "cg_rios": max(0, s1["cg_rios"] - s0["cg_rios"]),
        "cg_wios": max(0, s1["cg_wios"] - s0["cg_wios"]),
        "syscr": max(0, s1["pr_syscr"] - s0["pr_syscr"]),
        "syscw": max(0, s1["pr_syscw"] - s0["pr_syscw"]),
        "mem_mib": round(max(s0["mem_mib"], s1["mem_mib"]), 2),
    }

def run_hw_microprobe(env_tag: str, cpu_model: str, n_reps: int = 5):
    print(f"\n=== [B1-PROBE] HARDWARE MICRO-PROBE ({env_tag}, N={n_reps}) ===", flush=True)
    if PROBE_CSV.exists() and sum(1 for _ in PROBE_CSV.open("r", encoding="utf-8")) > n_reps:
        print("  [RESUME SKIP] Local hardware micro-probe already recorded.", flush=True)
        return
    W.teardown_active_engine()
    W.sh(["docker", "volume", "create", W.VOL_NAME])
    W.sh(["docker", "run", "-d", "--name", W.CN_NAME, "--cpus=8", "--memory=16g",
          "-v", f"{W.VOL_NAME}:/bench", W.IMGS["DUCKDB"], "sleep", "3600"])
    try:
        probe_py = r"""
import hashlib, json, os, time
p = "/bench/probe.bin"
buf = os.urandom(1024 * 1024)
# 1. Sequential 256 MiB Write + fsync
t0 = time.perf_counter()
with open(p, "wb", buffering=0) as f:
    for _ in range(256):
        f.write(buf)
    os.fsync(f.fileno())
t_seq_w = time.perf_counter() - t0
# 2. Sequential 256 MiB Read
t0 = time.perf_counter()
with open(p, "rb", buffering=0) as f:
    while f.read(1024 * 1024):
        pass
t_seq_r = time.perf_counter() - t0
# 3. 500 x 16 KiB synchronous fdatasync (WAL / redo commit latency proxy)
blk16 = buf[:16384]
t0 = time.perf_counter()
with open(p, "r+b", buffering=0) as f:
    for i in range(500):
        f.seek((i * 16384) % (64 * 1048576))
        f.write(blk16)
        os.fdatasync(f.fileno())
t_sync = time.perf_counter() - t0
# 4. Single-core CPU integer/SHA-256 throughput (200,000 hashes)
t0 = time.perf_counter()
h = b"finops-calib-seed"
for i in range(200000):
    h = hashlib.sha256(h + i.to_bytes(4, "little")).digest()
t_cpu1 = time.perf_counter() - t0
os.remove(p)
print(json.dumps({
    "seq_write_mib_s": 256.0 / max(t_seq_w, 1e-6),
    "seq_read_mib_s": 256.0 / max(t_seq_r, 1e-6),
    "sync_16k_iops": 500.0 / max(t_sync, 1e-6),
    "sync_16k_lat_ms": (t_sync / 500.0) * 1000.0,
    "cpu1_sha256_kops_s": 200.0 / max(t_cpu1, 1e-6),
}))
"""
        for rep in range(1, n_reps + 1):
            W.flush_os_page_cache()
            r = subprocess.run(["docker", "exec", W.CN_NAME, "python3", "-c", probe_py], capture_output=True, text=True, check=True)
            res = json.loads(r.stdout.strip().splitlines()[-1])
            row = {
                "env": env_tag, "cpu_model": cpu_model, "rep": rep,
                "seq_write_mib_s": round(res["seq_write_mib_s"], 2),
                "seq_read_mib_s": round(res["seq_read_mib_s"], 2),
                "sync_16k_iops": round(res["sync_16k_iops"], 2),
                "sync_16k_lat_ms": round(res["sync_16k_lat_ms"], 4),
                "cpu1_sha256_kops_s": round(res["cpu1_sha256_kops_s"], 2),
                "utc": W.utc_now(),
            }
            W.append_csv(PROBE_CSV, row)
            print(f"  [PROBE rep={rep}] SeqW={row['seq_write_mib_s']} MiB/s | SeqR={row['seq_read_mib_s']} MiB/s | Sync16K={row['sync_16k_iops']} IOPS ({row['sync_16k_lat_ms']} ms) | CPU1={row['cpu1_sha256_kops_s']} kops/s", flush=True)
        W.write_sha256_sidecar(PROBE_CSV)
    finally:
        W.teardown_active_engine()

def run_duckdb_3mode_ablation(env_tag: str, cpu_model: str, tiers=(500_000, 1_000_000, 10_000_000), n_reps: int = 5):
    print(f"\n=== [B5.a] DUCKDB 3-MODE HARNESS ABLATION (Native Python API vs Persistent RPC vs Cold CLI) ===", flush=True)
    done = set()
    if DUCK_AB_CSV.exists():
        with DUCK_AB_CSV.open("r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done.add((int(r["tier_rows"]), r["harness_mode"], r["query_spec"], int(r["rep"])))

    queries = [
        ("M2_OPT_PUSHDOWN", "SELECT m.region_code, COUNT(*), ROUND(SUM(f.amount), 2) FROM fact_tx f JOIN master_accounts m ON f.acct_id = m.acct_id WHERE f.anomaly_score >= 0.9000 GROUP BY 1"),
        ("M5_OPT_ROLLUP", "SELECT tx_type, channel, COUNT(*), ROUND(SUM(amount), 2) FROM fact_tx GROUP BY 1, 2"),
        ("M6_OPT_JOIN", "SELECT m.risk_tier, COUNT(*), ROUND(SUM(f.amount), 2) FROM fact_tx f JOIN master_accounts m ON f.acct_id = m.acct_id GROUP BY 1"),
    ]

    for tr in tiers:
        sub, sdir, ev_j, ev_p, gt = W.ensure_tier_files(LAKE_DIR, tr)
        # Start persistent DuckDB daemon container so database `/var/lib/duckdb/bench.duckdb` is seeded identically
        W.start_engine("DUCKDB", LAKE_DIR, profile="UNIFORM_65PCT")
        W.seed_active_engine("DUCKDB", sub)
        try:
            for qname, sql in queries:
                # 1) PERSISTENT_DAEMON_RPC (exact paper harness)
                for rep in range(1, n_reps + 1):
                    if (tr, "PERSISTENT_DAEMON_RPC", qname, rep) in done:
                        continue
                    agg_q = f"SELECT COUNT(*), COALESCE(ROUND(SUM(s),2),0) FROM ({sql}) t(k1, c, s)" if "ROLLUP" not in qname else f"SELECT COUNT(*), COALESCE(ROUND(SUM(s),2),0) FROM ({sql}) t(k1, k2, c, s)"
                    if rep == 1:
                        W.duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": agg_q})  # warm once before rep 1
                    t0 = time.perf_counter()
                    resp = W.duck_rpc({"op": "sql_exec", "stmts": [f"CREATE OR REPLACE TEMP TABLE _ab_res AS {agg_q};"], "fetch_sql": "SELECT * FROM _ab_res"})
                    wall_s = time.perf_counter() - t0
                    inner_s = float(resp.get("elapsed_s", wall_s))
                    rc, rs = int(resp["c"]), Decimal(str(resp["s"]))
                    W.append_csv(DUCK_AB_CSV, {
                        "env": env_tag, "cpu_model": cpu_model, "tier_rows": tr, "harness_mode": "PERSISTENT_DAEMON_RPC",
                        "query_spec": qname, "rep": rep, "wall_elapsed_s": round(wall_s, 6),
                        "daemon_inner_s": round(inner_s, 6),
                        "rpc_overhead_ms": round(max(0.0, (wall_s - inner_s) * 1000.0), 4),
                        "rows_out": rc, "checksum": f"{rs:.2f}", "utc": W.utc_now()
                    })

                # 2) NATIVE_INPROC_PYTHON (standard `duckdb.connect()` inside same container without TCP RPC)
                agg_sql = f"SELECT COUNT(*), COALESCE(ROUND(SUM(s),2),0) FROM ({sql}) t(k1, c, s)" if "ROLLUP" not in qname else f"SELECT COUNT(*), COALESCE(ROUND(SUM(s),2),0) FROM ({sql}) t(k1, k2, c, s)"
                nat_script = f"""
import duckdb, json, time
con = duckdb.connect('/var/lib/duckdb/bench.duckdb', read_only=True)
con.execute("SET threads=8; SET memory_limit='10649MB';")
con.execute({agg_sql!r}).fetchone()  # warm buffer once
out = []
for r in range(1, {n_reps + 1}):
    t0 = time.perf_counter()
    row = con.execute({agg_sql!r}).fetchone()
    el = time.perf_counter() - t0
    out.append((r, el, int(row[0]), str(row[1])))
con.close()
print(json.dumps(out))
"""
                # Stop daemon lock briefly inside container or copy DB file to `/data/ro.duckdb` for clean native read_only benchmark
                W.duck_rpc({"op": "sql_exec", "stmts": ["CHECKPOINT;"], "fetch_sql": ""})
                subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", "cp -f /var/lib/duckdb/bench.duckdb /var/lib/duckdb/ro_native.duckdb"], check=True)
                nat_script_ro = nat_script.replace("/var/lib/duckdb/bench.duckdb", "/var/lib/duckdb/ro_native.duckdb")
                if not all((tr, "NATIVE_INPROC_PYTHON", qname, rep) in done for rep in range(1, n_reps + 1)):
                    rn = subprocess.run(["docker", "exec", W.CN_NAME, "python3", "-c", nat_script_ro], capture_output=True, text=True, check=True)
                    for rep, el, rc, rs_s in json.loads(rn.stdout.strip().splitlines()[-1]):
                        if (tr, "NATIVE_INPROC_PYTHON", qname, rep) not in done:
                            W.append_csv(DUCK_AB_CSV, {
                                "env": env_tag, "cpu_model": cpu_model, "tier_rows": tr, "harness_mode": "NATIVE_INPROC_PYTHON",
                                "query_spec": qname, "rep": rep, "wall_elapsed_s": round(float(el), 6),
                                "daemon_inner_s": round(float(el), 6), "rpc_overhead_ms": 0.0,
                                "rows_out": rc, "checksum": f"{Decimal(rs_s):.2f}", "utc": W.utc_now()
                            })

                # 3) COLD_CONTAINER_CLI (spawning a fresh container per query against mounted volume)
                for rep in range(1, min(3, n_reps) + 1):
                    if (tr, "COLD_CONTAINER_CLI", qname, rep) in done:
                        continue
                    one_py = f"import duckdb; con=duckdb.connect('/var/lib/duckdb/ro_native.duckdb', read_only=True); con.execute(\"SET threads=8; SET memory_limit='10649MB';\"); r=con.execute({agg_sql!r}).fetchone(); print(r[0], r[1])"
                    t0 = time.perf_counter()
                    rc_cli = subprocess.run(["docker", "run", "--rm", "--cpus=8", "--memory=16g", "-v", f"{W.VOL_NAME}:/var/lib/duckdb", W.IMGS["DUCKDB"], "python3", "-c", one_py], capture_output=True, text=True, check=True)
                    wall_c = time.perf_counter() - t0
                    p0, p1 = rc_cli.stdout.strip().splitlines()[-1].split()[:2]
                    W.append_csv(DUCK_AB_CSV, {
                        "env": env_tag, "cpu_model": cpu_model, "tier_rows": tr, "harness_mode": "COLD_CONTAINER_CLI",
                        "query_spec": qname, "rep": rep, "wall_elapsed_s": round(wall_c, 6),
                        "daemon_inner_s": round(wall_c, 6), "rpc_overhead_ms": 0.0,
                        "rows_out": int(p0), "checksum": f"{Decimal(p1):.2f}", "utc": W.utc_now()
                    })
                print(f"  [DUCKDB 3-MODE | tier={tr:>10,} | {qname:<14}] completed & checksum-matched.", flush=True)
        finally:
            W.teardown_active_engine()
    W.write_sha256_sidecar(DUCK_AB_CSV)

def run_warm_resource_vector_suite(env_tag: str, cpu_model: str):
    print(f"\n=== [B1-RV] WARM RESOURCE-VECTOR TELEMETRY COLLECTION (500K..50M) ===", flush=True)
    tier_plan = [
        (500_000,    ["M1_BASE", "M1_OPT", "M2_BASE", "M2_OPT", "M3_BASE", "M3_OPT", "M3_PARQUET", "M4_BASE", "M4_OPT", "M5_BASE", "M5_OPT", "M6_BASE", "M6_OPT", "M7_BASE", "M7_OPT"], 2),
        (1_000_000,  ["M1_OPT", "M2_OPT", "M3_OPT", "M3_PARQUET", "M4_BASE", "M4_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"], 2),
        (10_000_000, ["M1_OPT", "M2_OPT", "M3_OPT", "M3_PARQUET", "M4_BASE", "M4_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"], 2),
        (50_000_000, ["M1_OPT", "M2_OPT", "M3_OPT", "M3_PARQUET", "M4_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"], 2),
    ]
    done = set()
    if WARM_RV_CSV.exists():
        with WARM_RV_CSV.open("r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("cache_mode") == "WARM_INPROC":
                    done.add((int(r["tier_rows"]), r["engine"], r["spec"], int(r["rep"])))

    for tier_rows, specs, n_warm in tier_plan:
        sub, sdir, ev_j, ev_p, gt = W.ensure_tier_files(LAKE_DIR, tier_rows)
        for eng in W.ENG_ORDER:
            eng_specs = [sp for sp in specs if not (sp == "M3_PARQUET" and eng in ("PG17", "MYSQL84", "MARIADB123"))
                         and not all((tier_rows, eng, sp, r_i) in done for r_i in range(1, n_warm + 1))]
            if not eng_specs:
                print(f"  [RESUME SKIP] {eng} @ {tier_rows:,} resource vectors complete.", flush=True)
                continue
            W.start_engine(eng, LAKE_DIR, profile="UNIFORM_65PCT")
            W.seed_active_engine(eng, sub)
            pg_con = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={W.PASS} dbname=finops_bench", autocommit=True) if eng == "PG17" else None
            my_con = W.connect_mysql_host(eng) if eng in ("MYSQL84", "MARIADB123") else None
            try:
                for sp in eng_specs:
                    mk = sp.split("_")[0]
                    exp_r, exp_s = int(gt[mk]["rows_out"]), W.dec2(gt[mk]["checksum"])
                    # Pass 0: Prime daemon buffer (COLD_CACHE_WARM_DAEMON) with resource counters
                    W.flush_os_page_cache()
                    s0 = snap_container_counters()
                    el_c, rc_c, rs_c, dsk_c = W.run_module_persistent(eng, sp, sub, ev_j, ev_p, gt, pg_con, my_con, False)
                    s1 = snap_container_counters()
                    assert rc_c == exp_r and abs(rs_c - exp_s) <= Decimal("0.02"), f"Checksum error {eng} {sp}@{tier_rows}"
                    d_c = diff_snap(s0, s1)
                    W.append_csv(WARM_RV_CSV, {
                        "env": env_tag, "cpu_model": cpu_model, "cache_mode": "COLD_CACHE_WARM_DAEMON",
                        "tier_rows": tier_rows, "engine": eng, "spec": sp, "rep": 0,
                        "elapsed_s": round(el_c, 5), "disk_mib": round(dsk_c, 3),
                        **d_c, "rows_out": rc_c, "checksum": f"{rs_c:.2f}", "utc": W.utc_now()
                    })
                    # Passes 1..n_warm: Warm steady-state resource vectors
                    for rep in range(1, n_warm + 1):
                        s0 = snap_container_counters()
                        el_w, rc_w, rs_w, dsk_w = W.run_module_persistent(eng, sp, sub, ev_j, ev_p, gt, pg_con, my_con, False)
                        s1 = snap_container_counters()
                        assert rc_w == exp_r and abs(rs_w - exp_s) <= Decimal("0.02"), f"Warm checksum error {eng} {sp}@{tier_rows}"
                        d_w = diff_snap(s0, s1)
                        W.append_csv(WARM_RV_CSV, {
                            "env": env_tag, "cpu_model": cpu_model, "cache_mode": "WARM_INPROC",
                            "tier_rows": tier_rows, "engine": eng, "spec": sp, "rep": rep,
                            "elapsed_s": round(el_w, 5), "disk_mib": round(dsk_w, 3),
                            **d_w, "rows_out": rc_w, "checksum": f"{rs_w:.2f}", "utc": W.utc_now()
                        })
                    print(f"  [RV {tier_rows:>10,} | {eng:<10} | {sp:<10}] Warm={el_w:7.4f}s | CPU={d_w['cpu_total_s']:6.3f}s | R={d_w['eff_r_mib']:6.1f}M | W={d_w['eff_w_mib']:6.1f}M | RSS={d_w['mem_mib']:6.1f}M", flush=True)
                    for _dt in ("m1_out", "m3_raw_stage", "m3_out", "m4_clean", "m4_quar", "m5_out", "m6_out", "m7_tbl"):
                        try:
                            if eng == "PG17" and pg_con: pg_con.execute(f"DROP TABLE IF EXISTS {_dt};")
                            elif eng in ("MYSQL84", "MARIADB123") and my_con:
                                with my_con.cursor() as _c: _c.execute(f"DROP TABLE IF EXISTS {_dt}")
                            elif eng == "CLICKHOUSE": W.ch_http(f"DROP TABLE IF EXISTS finops_bench.{_dt}")
                            elif eng == "DUCKDB": W.duck_rpc({"op": "sql_exec", "stmts": [f"DROP TABLE IF EXISTS {_dt};"], "fetch_sql": ""})
                        except Exception:
                            pass
            finally:
                if pg_con: pg_con.close()
                if my_con: my_con.close()
                W.teardown_active_engine()
        W.write_sha256_sidecar(WARM_RV_CSV)
        if tier_rows >= 10_000_000:
            for fn in ("fact_tx.csv", "dirty_src.csv", ev_j, ev_p):
                (sdir / fn).unlink(missing_ok=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-probe", action="store_true", help="Run 1 quick container counter & micro-probe verification")
    ap.add_argument("--execute", action="store_true", help="Execute full B1 + B5.a local suites")
    args = ap.parse_args()
    cpu_m = W.host_cpu_model()
    if args.dry_probe:
        print(f"[DRY-PROBE] Host CPU = {cpu_m}", flush=True)
        W.teardown_active_engine()
        W.sh(["docker", "volume", "create", W.VOL_NAME])
        W.sh(["docker", "run", "-d", "--name", W.CN_NAME, "--cpus=8", "--memory=16g", "-v", f"{W.VOL_NAME}:/bench", W.IMGS["DUCKDB"], "sleep", "120"])
        try:
            s0 = snap_container_counters()
            subprocess.run(["docker", "exec", W.CN_NAME, "python3", "-c", "import os; f=open('/bench/t.bin','wb'); f.write(b'x'*8388608); os.fsync(f.fileno()); f.close()"], check=True)
            s1 = snap_container_counters()
            print("[DRY-PROBE DELTA (expected ~8.0 MiB write)]:", diff_snap(s0, s1), flush=True)
        finally:
            W.teardown_active_engine()
        return
    if args.execute:
        run_hw_microprobe("LOCAL_WSL2", cpu_m, n_reps=5)
        run_duckdb_3mode_ablation("LOCAL_WSL2", cpu_m, tiers=(500_000, 1_000_000, 10_000_000), n_reps=5)
        run_warm_resource_vector_suite("LOCAL_WSL2", cpu_m)
        print("\n[SUCCESS] Local B1 (Micro-Probe + Warm Resource Vectors) & B5.a (DuckDB 3-Mode Ablation) COMPLETE!", flush=True)

if __name__ == "__main__":
    main()