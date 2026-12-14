import hashlib, json, subprocess, sys
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
SCRIPT_C1 = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"

print("=== [1/3] Expanding Container OS/Allocator Headroom to 28g (Matching 32GB GCE Host While Keeping 16.0 GiB Engine Cache Exact) ===", flush=True)
comp_txt = COMPOSE_F.read_text(encoding="utf-8")
comp_txt = comp_txt.replace("mem_limit: 24g", "mem_limit: 28g")
COMPOSE_F.write_text(comp_txt, encoding="utf-8", newline="\n")

man = json.loads(MAN_PATH.read_text(encoding="utf-8"))
man["hardware_box"]["container_mem_limit"] = "28g"
man["compose_sha256"] = hashlib.sha256(COMPOSE_F.read_bytes()).hexdigest()
MAN_PATH.write_text(json.dumps(man, indent=2), encoding="utf-8", newline="\n")

wsl_cfg = Path.home() / ".wslconfig"
if wsl_cfg.exists():
    w_txt = wsl_cfg.read_text(encoding="utf-8")
    w_txt = w_txt.replace("memory=26GB", "memory=30GB")
    wsl_cfg.write_text(w_txt, encoding="utf-8", newline="\n")
print("  [OK] Updated mem_limit: 28g in docker-compose.locked.yml (16.0 GiB engine buffer parity unchanged).", flush=True)

print("\n=== [2/3] Adding Memory-Arena Cap & Auto-Recovery Retry Guard to step_c1_1_core500k_randomized_10reps.py ===", flush=True)
s_txt = SCRIPT_C1.read_text(encoding="utf-8")

# Cap temporary heap table in M3_OPT to 256MB instead of 1GB so glibc arena does not bloat mysqld RSS
s_txt = s_txt.replace(
    "SET SESSION max_heap_table_size=1073741824; SET SESSION tmp_table_size=1073741824;",
    "SET SESSION max_heap_table_size=268435456; SET SESSION tmp_table_size=268435456;"
)

# Wrap single workload execution with automatic container-ready recovery retry if daemon momentarily restarts
old_exec_blk = """                    flush_os_page_cache()
                    s0 = read_cgroup_snapshot(cname)
                    t0 = time.perf_counter()
                    rc, rs, egr, dsk = exec_500k_workload(eng_name, sp, gt)
                    elap = time.perf_counter() - t0
                    s1 = read_cgroup_snapshot(cname)"""

new_exec_blk = """                    for attempt in range(1, 3):
                        try:
                            wait_ready(prof, cname)
                            flush_os_page_cache()
                            s0 = read_cgroup_snapshot(cname)
                            t0 = time.perf_counter()
                            rc, rs, egr, dsk = exec_500k_workload(eng_name, sp, gt)
                            elap = time.perf_counter() - t0
                            s1 = read_cgroup_snapshot(cname)
                            break
                        except Exception as ex_run:
                            if attempt == 2:
                                raise
                            print(f"    [WARN] Transient daemon reset on {eng_name} {sp} ({ex_run}); restarting container cleanly & retrying...", flush=True)
                            stop_all()
                            compose_cmd(["--profile", prof, "up", "-d"])
                            wait_ready(prof, cname)"""

if "for attempt in range(1, 3):" not in s_txt:
    assert old_exec_blk in s_txt, "Target execution block not found in step_c1_1!"
    s_txt = s_txt.replace(old_exec_blk, new_exec_blk)
    SCRIPT_C1.write_text(s_txt, encoding="utf-8", newline="\n")
print("  [OK] Patched M3_OPT heap cap (256MB) & transient daemon auto-recovery.", flush=True)

print("\n=== [3/3] Smart-Resuming From Run #247 -> #360 (Completing Block Reps 1..5) ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "1", "--end-rep", "5"], check=True)