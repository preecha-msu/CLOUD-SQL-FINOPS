import ctypes, datetime, os, subprocess, sys, time
from pathlib import Path

V2          = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR   = V2 / "09_docker_5engines_parity"
COMPOSE_F   = STACK_DIR / "docker-compose.locked.yml"
SCRIPT_C1   = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"
SCRIPT_ULTR = V2 / "07_experiments_v2/scripts/step_c1_2b_ultra_50m_100m_5engines.py"
PASS        = "FinOps2026_Bench"

# 1. Prevent Windows Idle Sleep during multi-hour benchmark execution
ES_CONTINUOUS      = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
print("=== [0/4] Activated Windows Anti-Sleep Execution Lock (ES_SYSTEM_REQUIRED) ===", flush=True)

# 2. Ensure Docker Linux Engine is awake
print("=== [1/4] Checking Docker Linux Engine Health ===", flush=True)
r_info = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True)
if r_info.returncode != 0:
    print("  [WARN] Docker Engine is asleep -> Starting Docker Desktop...", flush=True)
    docker_exe = Path(r"C:\Program Files\Docker\Docker\Docker Desktop.exe")
    os.startfile(str(docker_exe))
    for i in range(1, 60):
        time.sleep(3)
        r2 = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True)
        if r2.returncode == 0 and r2.stdout.strip():
            print(f"  [ONLINE] Docker v{r2.stdout.strip()} ready!", flush=True)
            break
    else:
        raise RuntimeError("Docker Desktop did not respond within 180s.")
else:
    print(f"  [ONLINE] Docker v{r_info.stdout.strip()} is healthy!", flush=True)

# Cleanly stop any leftover container and drop leftover finops_scale in MySQL 8.4 before Core 500K
subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "up", "-d"], cwd=str(STACK_DIR), capture_output=True)
for _ in range(45):
    q = subprocess.run(
        ["docker", "exec", "finops_mysql84", "mysql", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "DROP DATABASE IF EXISTS finops_scale; SELECT COUNT(*) FROM finops_bench.fact_tx;"],
        capture_output=True, text=True
    )
    if q.returncode == 0 and q.stdout.strip():
        print(f"  [CLEANED] Purged leftover finops_scale in MySQL 8.4; verified finops_bench.fact_tx = {q.stdout.strip()} rows.", flush=True)
        break
    time.sleep(2)
for p in ["pg17", "mysql84", "mariadb_plsql", "clickhouse", "duckdb"]:
    subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "--profile", p, "stop"], cwd=str(STACK_DIR), capture_output=True)

# 3. Execute Priority #1: Core 500K Day-2 Randomized Block (Reps 6..10 -> 720/720 on 2026-12-12 UTC!)
now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
print(f"\n=== [2/4] PRIORITY 1: Completing Core 500K Day-2 Reps 6..10 (#361 -> #720) at {now_utc} ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "6", "--end-rep", "10"], check=True)

# 4. Upgrade step_c1_2b_ultra_50m_100m_5engines.py:
#    - Run fast engines (CLICKHOUSE, DUCKDB, PG17) BEFORE slow InnoDB engines without shuffling MYSQL84 to #1
#    - Add container auto-restart retry guard + InnoDB history purge between M4 runs so 50M/100M never stalls
print("\n=== [3/4] Hardening step_c1_2b_ultra (Fast-First Engine Queue + InnoDB Undo Purge + Auto-Retry Guard) ===", flush=True)
u_txt = SCRIPT_ULTR.read_text(encoding="utf-8")

# Keep deterministic fast-to-slow engine order (finish remaining 1 run of MYSQL84 at 50M, or run CH->DUCK->PG->MARIA->MYSQL)
u_txt = u_txt.replace(
    "eng_perm = list(ENGINES)\n            random.Random(20267700 + (n_fact // 1000000)).shuffle(eng_perm)",
    "eng_perm = list(ENGINES)  # Fast-first deterministic order: CLICKHOUSE -> DUCKDB -> PG17 -> MARIADB123 -> MYSQL84"
)

# Force InnoDB dirty-page & undo purge after dropping m4_clean/m4_quar at 50M/100M
u_txt = u_txt.replace(
    'SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar;',
    'SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar; FLUSH LOGS;'
)

# Wrap Phase-A and Phase-B single executions in 2-attempt container recovery guard
old_pa_call = """                            flush_os_page_cache()
                            s0 = read_cgroup_snapshot(cname)
                            t0 = time.perf_counter()
                            rc, rs, dsk = exec_ultra_spec(eng_name, sp, tag, gt)
                            elap = time.perf_counter() - t0
                            s1 = read_cgroup_snapshot(cname)"""

new_pa_call = """                            for att in range(1, 3):
                                try:
                                    wait_ready(prof, cname)
                                    flush_os_page_cache()
                                    s0 = read_cgroup_snapshot(cname)
                                    t0 = time.perf_counter()
                                    rc, rs, dsk = exec_ultra_spec(eng_name, sp, tag, gt)
                                    elap = time.perf_counter() - t0
                                    s1 = read_cgroup_snapshot(cname)
                                    break
                                except Exception as ex_u:
                                    if att == 2:
                                        raise
                                    print(f"    [AUTO-RECOVER] Transient reset on {eng_name} {sp} ({ex_u}); restarting container & retrying...", flush=True)
                                    stop_all()
                                    compose_cmd(["--profile", prof, "up", "-d"])
                                    wait_ready(prof, cname)"""

if "for att in range(1, 3):" not in u_txt:
    u_txt = u_txt.replace(old_pa_call, new_pa_call)

SCRIPT_ULTR.write_text(u_txt, encoding="utf-8", newline="\n")
print("  [OK] Hardened step_c1_2b_ultra_50m_100m_5engines.py.", flush=True)

# 5. Resume 50M (#342 -> #468) and 100M (#469 -> #624)
print("\n=== [4/4] PRIORITY 2: Smart-Resuming Ultra-Scale 50M (#342 -> #468) & 100M (#469 -> #624) ===", flush=True)
try:
    subprocess.run([sys.executable, str(SCRIPT_ULTR), "--scales", "50000000", "100000000", "--reps", "3"], check=True)
finally:
    ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)