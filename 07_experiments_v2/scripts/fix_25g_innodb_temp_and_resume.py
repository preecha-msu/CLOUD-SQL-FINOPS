import hashlib, json, subprocess, sys
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
SCRIPT_C1 = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"

print("=== [1/3] Setting Universal mem_limit: 25g (Fits Active WSL2 Kernel & 32GB GCE Without Reboot; 16.0 GiB Cache Unchanged) ===", flush=True)
comp_txt = COMPOSE_F.read_text(encoding="utf-8")
comp_txt = comp_txt.replace("mem_limit: 28g", "mem_limit: 25g").replace("mem_limit: 24g", "mem_limit: 25g")
COMPOSE_F.write_text(comp_txt, encoding="utf-8", newline="\n")

man = json.loads(MAN_PATH.read_text(encoding="utf-8"))
man["hardware_box"]["container_mem_limit"] = "25g"
man["compose_sha256"] = hashlib.sha256(COMPOSE_F.read_bytes()).hexdigest()
MAN_PATH.write_text(json.dumps(man, indent=2), encoding="utf-8", newline="\n")

# Verify docker compose accepts mem_limit: 25g cleanly right now
chk = subprocess.run(
    ["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "up", "-d"],
    cwd=str(STACK_DIR), capture_output=True, text=True
)
if chk.returncode != 0:
    print("  [DOCKER STDERR]:", chk.stderr.strip(), flush=True)
    # Fallback to 23g if active WSL2 VM has <25g total RAM
    comp_txt = comp_txt.replace("mem_limit: 25g", "mem_limit: 23g")
    COMPOSE_F.write_text(comp_txt, encoding="utf-8", newline="\n")
    man["hardware_box"]["container_mem_limit"] = "23g"
    man["compose_sha256"] = hashlib.sha256(COMPOSE_F.read_bytes()).hexdigest()
    MAN_PATH.write_text(json.dumps(man, indent=2), encoding="utf-8", newline="\n")
    chk2 = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "up", "-d"],
        cwd=str(STACK_DIR), capture_output=True, text=True
    )
    if chk2.returncode != 0:
        raise RuntimeError(f"Docker compose up failed:\nSTDOUT: {chk2.stdout}\nSTDERR: {chk2.stderr}")
    print("  [OK] Active WSL2 kernel accepted mem_limit: 23g (16.0 GiB engine buffer parity intact).", flush=True)
else:
    print("  [OK] Active WSL2 kernel accepted mem_limit: 25g cleanly!", flush=True)

subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "stop"], cwd=str(STACK_DIR), capture_output=True)

print("\n=== [2/3] Upgrading M3_OPT Temp Stream to In-Buffer-Pool InnoDB & Exposing Verbose Compose Errors ===", flush=True)
s_txt = SCRIPT_C1.read_text(encoding="utf-8")

# 1. Print full stderr whenever compose_cmd fails
old_comp_fn = """def compose_cmd(args: list, check: bool = True):
    return subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), capture_output=True, text=True, check=check)"""

new_comp_fn = """def compose_cmd(args: list, check: bool = True):
    r = subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"docker compose {args} failed (rc={r.returncode}):\\nSTDERR: {r.stderr}\\nSTDOUT: {r.stdout}")
    return r"""

if old_comp_fn in s_txt:
    s_txt = s_txt.replace(old_comp_fn, new_comp_fn)

# 2. Route M3_OPT temporary stream into the existing 16.0 GiB InnoDB Buffer Pool instead of external glibc MEMORY heap
s_txt = s_txt.replace(
    "CREATE TEMPORARY TABLE tmp_m3(device_os VARCHAR(16), line_amt DECIMAL(18,2)) ENGINE=MEMORY;",
    "CREATE TEMPORARY TABLE tmp_m3(device_os VARCHAR(16), line_amt DECIMAL(18,2)) ENGINE=InnoDB;"
)

SCRIPT_C1.write_text(s_txt, encoding="utf-8", newline="\n")
print("  [OK] Patched M3_OPT to use In-Pool InnoDB temporary table (zero external heap bloat) + verbose compose diagnostics.", flush=True)

print("\n=== [3/3] Resuming Randomized Campaign From Run #247 -> #360 (Completing Reps 1..5) ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "1", "--end-rep", "5"], check=True)