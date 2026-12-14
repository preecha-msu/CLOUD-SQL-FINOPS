import ctypes, subprocess, sys
from pathlib import Path

V2          = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR   = V2 / "09_docker_5engines_parity"
COMPOSE_F   = STACK_DIR / "docker-compose.locked.yml"
OVERRIDE_F  = STACK_DIR / "docker-compose.internal.override.yml"
SCRIPT_ULTR = V2 / "07_experiments_v2/scripts/step_c1_2b_ultra_50m_100m_5engines.py"

print("=== [1/3] Creating Host-Port-Free Compose Override (!reset []) to Bypass Windows Hyper-V WinNAT Port Exclusions ===", flush=True)
# All C1.2B executions run inside container namespace via `docker exec ... -h 127.0.0.1 -P 3306`,
# so exposing host ports 13306/13308/15432/18123 to Windows WinNAT is completely unnecessary!
OVERRIDE_F.write_text(
    "services:\n"
    "  pg17:\n"
    "    ports: !reset []\n"
    "  mysql84:\n"
    "    ports: !reset []\n"
    "  mariadb_plsql:\n"
    "    ports: !reset []\n"
    "  clickhouse:\n"
    "    ports: !reset []\n",
    encoding="utf-8", newline="\n"
)

# Patch compose_cmd in step_c1_2b_ultra to pass both docker-compose.locked.yml and docker-compose.internal.override.yml
txt = SCRIPT_ULTR.read_text(encoding="utf-8")
old_comp_call = '["docker", "compose", "-f", str(COMPOSE_F)] + args'
new_comp_call = '["docker", "compose", "-f", str(COMPOSE_F), "-f", str(STACK_DIR / "docker-compose.internal.override.yml")] + args'

if "docker-compose.internal.override.yml" not in txt:
    assert old_comp_call in txt, "Could not locate compose_cmd in step_c1_2b_ultra!"
    txt = txt.replace(old_comp_call, new_comp_call)
    compile(txt, str(SCRIPT_ULTR), "exec")
    SCRIPT_ULTR.write_text(txt, encoding="utf-8", newline="\n")
print("  [OK] Patched compose_cmd() to use internal-only ports (!reset []), preserving identical @sha256 images & 16.0 GiB cgroups.", flush=True)

print("\n=== [2/3] Removing Half-Created Container State & Probing MariaDB + MySQL Startup ===", flush=True)
for cname in ["finops_mariadb_plsql", "finops_mysql84"]:
    subprocess.run(["docker", "rm", "-f", cname], capture_output=True)

# Verify finops_mariadb_plsql starts cleanly without host port binding
r_test = subprocess.run(
    ["docker", "compose", "-f", str(COMPOSE_F), "-f", str(OVERRIDE_F), "--profile", "mariadb_plsql", "up", "-d"],
    cwd=str(STACK_DIR), capture_output=True, text=True
)
if r_test.returncode != 0:
    raise RuntimeError(f"Override startup test failed:\n{r_test.stderr}\n{r_test.stdout}")
subprocess.run(
    ["docker", "compose", "-f", str(COMPOSE_F), "-f", str(OVERRIDE_F), "--profile", "mariadb_plsql", "stop"],
    cwd=str(STACK_DIR), capture_output=True
)
print("  [VERIFIED] finops_mariadb_plsql started and stopped cleanly with zero Windows WinNAT port conflict!", flush=True)

# Prevent Windows Sleep throughout the final 60 runs (MARIADB123 30 + MYSQL84 30 at 100M)
ES_CONTINUOUS      = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)

print("\n=== [3/3] Smart-Resuming Final 60 Runs (#565 -> #624: MARIADB123 & MYSQL84 at 100M Rows) ===", flush=True)
try:
    subprocess.run([sys.executable, str(SCRIPT_ULTR), "--scales", "50000000", "100000000", "--reps", "3"], check=True)
finally:
    ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)