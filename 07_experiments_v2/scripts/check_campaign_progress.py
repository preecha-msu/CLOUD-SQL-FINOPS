import argparse, collections, csv, datetime, os, shutil, subprocess, time
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
RAW_DIR   = V2 / "07_experiments_v2/raw_logs_5engines_oss"
LAKE_DIR  = Path(r"E:\DockerWSL\finops_data_lake")
VHDX_PATH = Path(r"E:\DockerWSL\docker_disk\docker_data.vhdx")
PASS      = "FinOps2026_Bench"

def gib(b: int) -> float:
    return b / (1024 ** 3)

def bar(done: int, total: int, width: int = 22) -> str:
    pct = min(1.0, done / total) if total else 0.0
    filled = int(round(pct * width))
    return "[" + ("#" * filled) + ("-" * (width - filled)) + f"] {done:>4}/{total:<4} ({pct*100:5.1f}%)"

def inspect_once():
    now_local = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S (THA)")
    now_utc   = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S (UTC)")
    print("==============================================================================")
    print(f"=== PLSQL-FINOPS-V2 LIVE PROGRESS MONITOR | {now_local} | {now_utc} ===")
    print("==============================================================================")

    # 1. Active Python Campaign Process Check
    print("\n[1] ACTIVE PYTHON BENCHMARK PROCESSES:")
    ps_cmd = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        "Select-Object ProcessId, CreationDate, CommandLine | ConvertTo-Json -Compress"
    )
    r_ps = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
    active_runners = []
    if r_ps.returncode == 0 and r_ps.stdout.strip():
        import json
        try:
            objs = json.loads(r_ps.stdout.strip())
            if isinstance(objs, dict):
                objs = [objs]
            for o in objs:
                cmd_line = str(o.get("CommandLine") or "")
                if "check_campaign_progress.py" in cmd_line:
                    continue
                if any(k in cmd_line for k in ["step_c1_", "run_day2", "finops", "PLSQL-FINOPS-V2"]):
                    active_runners.append((o.get("ProcessId"), cmd_line))
        except Exception:
            pass

    if active_runners:
        for pid, cmd_l in active_runners:
            short_cmd = cmd_l if len(cmd_l) <= 105 else ("..." + cmd_l[-102:])
            print(f"  [RUNNING] PID={pid} -> {short_cmd}")
    else:
        print("  [IDLE] No active benchmark python.exe process detected.")

    # 2. Active Docker Container & Live SQL Query Inspection
    print("\n[2] ACTIVE DOCKER CONTAINER & LIVE ENGINE ACTIVITY:")
    r_st = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.BlockIO}}"],
        capture_output=True, text=True, timeout=10
    )
    running_containers = []
    if r_st.returncode == 0 and r_st.stdout.strip():
        for ln in r_st.stdout.strip().splitlines():
            parts = ln.split("|")
            if len(parts) == 4:
                cname, cpu_p, mem_u, blk_io = parts
                running_containers.append(cname)
                print(f"  [CONTAINER UP] {cname:<22} | CPU={cpu_p:<8} | MEM={mem_u:<23} | IO={blk_io}")

                # Non-blocking peek at active SQL statement inside the engine
                if cname == "finops_pg17":
                    q = subprocess.run(
                        ["docker", "exec", cname, "env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atc",
                         "SELECT datname || ' | ' || ROUND(EXTRACT(EPOCH FROM (now()-query_start))::numeric,1) || 's | ' || LEFT(regexp_replace(query, E'[\\n\\r]+', ' ', 'g'), 85) FROM pg_stat_activity WHERE state='active' AND query NOT LIKE '%pg_stat_activity%';"],
                        capture_output=True, text=True, timeout=5
                    )
                    if q.returncode == 0 and q.stdout.strip():
                        print(f"    └─ Active SQL: {q.stdout.strip().splitlines()[0]}")
                elif cname in ("finops_mysql84", "finops_mariadb_plsql"):
                    cli = "mariadb" if "mariadb" in cname else "mysql"
                    q = subprocess.run(
                        ["docker", "exec", cname, cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse",
                         "SELECT CONCAT(IFNULL(DB,'-'), ' | ', TIME, 's | ', IFNULL(STATE,'-'), ' | ', LEFT(REPLACE(INFO,'\\n',' '), 75)) FROM information_schema.PROCESSLIST WHERE COMMAND!='Sleep' AND INFO NOT LIKE '%PROCESSLIST%';"],
                        capture_output=True, text=True, timeout=5
                    )
                    if q.returncode == 0 and q.stdout.strip():
                        for ql in q.stdout.strip().splitlines()[:2]:
                            print(f"    └─ Active SQL: {ql}")
                elif cname == "finops_clickhouse":
                    q = subprocess.run(
                        ["docker", "exec", cname, "clickhouse-client", "--password", PASS, "-q",
                         "SELECT concat(toString(round(elapsed,1)), 's | ', left(replaceAll(query,'\\n',' '), 85)) FROM system.processes WHERE query NOT LIKE '%system.processes%';"],
                        capture_output=True, text=True, timeout=5
                    )
                    if q.returncode == 0 and q.stdout.strip():
                        print(f"    └─ Active SQL: {q.stdout.strip().splitlines()[0]}")
    else:
        print("  [NO RUNNING CONTAINERS] (Either between container transitions, generating dataset, or finished)")

    # 3. Overall Telemetry CSV Campaign Summary
    print("\n[3] OVERALL TELEMETRY CAMPAIGN PROGRESS:")
    campaigns = [
        ("B3   Smoke Parity Audit (100K)",    STACK_DIR / "telemetry_smoke_5engines_72runs.csv",                72),
        ("C1.1 Core 500K Randomized (10x)",   RAW_DIR / "telemetry_onprem_core500k_5engines_720runs.csv",      720),
        ("C1.2 Multi-Scale (1M/10M/50M/100M)",RAW_DIR / "telemetry_onprem_multiscale_5engines.csv",            624),
        ("C1.3 Out-of-Sample TPC-H SF=1",     RAW_DIR / "telemetry_onprem_tpch_sf1_5engines_150runs.csv",      150),
        ("C1.4 Concurrency C={1,4,8}",        RAW_DIR / "telemetry_onprem_concurrency_5engines_150runs.csv",   150),
    ]
    grand_done, grand_target = 0, 0
    for label, fpath, target in campaigns:
        cnt = 0
        if fpath.exists():
            with open(fpath, "r", encoding="utf-8") as f:
                cnt = sum(1 for _ in csv.DictReader(f))
        grand_done += cnt
        grand_target += target
        print(f"  {label:<35} : {bar(cnt, target)}")
    print(f"  {'TOTAL ON-PREMISE REAL EXECUTIONS':<35} : {bar(grand_done, grand_target)}")

    # 4. Detailed Breakdown of Multi-Scale (1M / 10M / 50M / 100M) & Core 500K Multi-Day
    ms_csv = RAW_DIR / "telemetry_onprem_multiscale_5engines.csv"
    if ms_csv.exists():
        by_tier = collections.Counter()
        by_tier_eng = collections.defaultdict(collections.Counter)
        last_ms_rows = collections.deque(maxlen=4)
        with open(ms_csv, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                tr = int(r["tier_rows"])
                by_tier[tr] += 1
                by_tier_eng[tr][r["engine"]] += 1
                last_ms_rows.append(r)

        print("\n[4] MULTI-SCALE (1M / 10M / 50M / 100M) DETAILED BREAKDOWN:")
        eng_targets = {"PG17": 30, "MYSQL84": 30, "MARIADB123": 30, "CLICKHOUSE": 33, "DUCKDB": 33}
        for tr, t_name in [(1_000_000, "1M Rows"), (10_000_000, "10M Rows"), (50_000_000, "50M Rows"), (100_000_000, "100M Rows")]:
            d_cnt = by_tier[tr]
            eng_detail = " | ".join(f"{e}:{by_tier_eng[tr][e]}/{t}" for e, t in eng_targets.items())
            print(f"  {t_name:<10} {bar(d_cnt, 156, 16)} -> {eng_detail}")

        if last_ms_rows:
            print("  Latest recorded Multi-Scale executions:")
            for r in last_ms_rows:
                print(f"    #{int(r['run_id']):03d} | Scale={int(r['tier_rows']):>11,} | Rep={r['rep_no']} | {r['engine']:<10} {r['spec']:<11} | {float(r['elapsed_s']):8.3f}s | {r['captured_utc'][:19]}Z")

    c500_csv = RAW_DIR / "telemetry_onprem_core500k_5engines_720runs.csv"
    if c500_csv.exists():
        rep_cnt = collections.Counter()
        utc_days = collections.Counter()
        last_c500 = None
        with open(c500_csv, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rep_cnt[int(r["block_rep"])] += 1
                utc_days[r["captured_utc"][:10]] += 1
                last_c500 = r
        print("\n[5] CORE 500K RANDOMIZED BLOCK (REPS 1..10 & MULTI-DAY UTC AUDIT):")
        rep_str = " ".join(f"R{k}:{rep_cnt[k]}/72" for k in range(1, 11))
        print(f"  Per-Block : {rep_str}")
        print(f"  UTC Dates : {dict(utc_days)}")
        if last_c500:
            print(f"  Last Row  : #{int(last_c500['run_id']):03d} | Rep {last_c500['block_rep']} | {last_c500['engine']} {last_c500['spec']} ({last_c500['elapsed_s']}s at {last_c500['captured_utc'][:19]}Z)")

    # 5. Disk & Data Lake Staging Health
    c_free = gib(shutil.disk_usage("C:\\").free)
    e_free = gib(shutil.disk_usage("E:\\").free)
    vhdx_sz = gib(VHDX_PATH.stat().st_size) if VHDX_PATH.exists() else 0.0
    active_lake_dirs = []
    if LAKE_DIR.exists():
        for d in sorted(LAKE_DIR.iterdir()):
            if d.is_dir():
                sz_g = gib(sum(fp.stat().st_size for fp in d.rglob("*") if fp.is_file()))
                if sz_g >= 0.01:
                    active_lake_dirs.append(f"{d.name}({sz_g:.2f}GiB)")

    print("\n[6] DISK & DATA LAKE HEALTH:")
    print(f"  Drive C:\\ Free = {c_free:6.2f} GiB | Drive E:\\ Free = {e_free:6.2f} GiB | docker_data.vhdx = {vhdx_sz:6.2f} GiB")
    print(f"  Active Data Lake Folders: {', '.join(active_lake_dirs) if active_lake_dirs else '(clean)'}")
    print("==============================================================================\n")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", type=int, default=0, help="Refresh every N seconds (e.g. --watch 30)")
    args = ap.parse_args()
    if args.watch > 0:
        while True:
            os.system("cls")
            inspect_once()
            time.sleep(args.watch)
    else:
        inspect_once()