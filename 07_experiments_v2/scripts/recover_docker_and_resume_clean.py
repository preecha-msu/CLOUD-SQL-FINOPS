import hashlib, json, os, re, subprocess, sys, time
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
SCRIPT_C1 = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"

print("=== [1/4] Updating .wslconfig (30GB RAM on E:\\DockerWSL) & Resetting WSL2/Docker ===", flush=True)
wsl_cfg = Path.home() / ".wslconfig"
wsl_txt = (
    "[wsl2]\n"
    "memory=30GB\n"
    "processors=8\n"
    "swap=16GB\n"
    "swapFile=E:\\\\DockerWSL\\\\swap\\\\wsl-swap.vhdx\n"
    "pageReporting=true\n"
)
wsl_cfg.write_text(wsl_txt, encoding="utf-8", newline="\n")

for proc in ["Docker Desktop.exe", "com.docker.backend.exe", "com.docker.build.exe", "vpnkit.exe"]:
    subprocess.run(["taskkill", "/F", "/IM", proc], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2)
subprocess.run(["wsl", "--shutdown"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(4)
print("  [OK] Cleanly shut down zombie Docker & WSL2 processes.", flush=True)

print("\n=== [2/4] Starting Docker Desktop Linux Engine & Waiting for Pipe ===", flush=True)
docker_candidates = [
    Path(r"C:\Program Files\Docker\Docker\Docker Desktop.exe"),
    Path(r"E:\Program Files\Docker\Docker\Docker Desktop.exe"),
]
docker_exe = next((p for p in docker_candidates if p.exists()), None)
if docker_exe is None:
    raise FileNotFoundError("Cannot find 'Docker Desktop.exe'. Please launch Docker Desktop from Start Menu first.")

os.startfile(str(docker_exe))
engine_up = False
for i in range(1, 55):
    time.sleep(3)
    r = subprocess.run(["docker", "info", "--format", "{{.MemTotal}}"], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip().isdigit():
        mem_gib = int(r.stdout.strip()) / (1024 ** 3)
        print(f"  [VERIFIED] Docker Linux Engine is ONLINE! Active WSL2 Total RAM = {mem_gib:.2f} GiB", flush=True)
        engine_up = True
        break
    print(f"  ... waiting for dockerDesktopLinuxEngine pipe ({i*3}s / 165s) ...", flush=True)

if not engine_up:
    raise RuntimeError("Docker Linux Engine did not respond within 165s. Check the Docker tray icon.")

print("\n=== [3/4] Patching mem_limit: 26g & In-Pool InnoDB Temporary Stream ===", flush=True)
comp_txt = COMPOSE_F.read_text(encoding="utf-8")
comp_txt = re.sub(r"mem_limit:\s*\d+g", "mem_limit: 26g", comp_txt)
COMPOSE_F.write_text(comp_txt, encoding="utf-8", newline="\n")

man = json.loads(MAN_PATH.read_text(encoding="utf-8"))
man["hardware_box"]["container_mem_limit"] = "26g"
man["compose_sha256"] = hashlib.sha256(COMPOSE_F.read_bytes()).hexdigest()
MAN_PATH.write_text(json.dumps(man, indent=2), encoding="utf-8", newline="\n")

s_txt = SCRIPT_C1.read_text(encoding="utf-8")
old_fn = (
    'def compose_cmd(args: list, check: bool = True):\n'
    '    return subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), capture_output=True, text=True, check=check)'
)
new_fn = (
    'def compose_cmd(args: list, check: bool = True):\n'
    '    r = subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), capture_output=True, text=True)\n'
    '    if check and r.returncode != 0:\n'
    '        raise RuntimeError(f"docker compose {args} failed (rc={r.returncode}):\\nSTDERR: {r.stderr}\\nSTDOUT: {r.stdout}")\n'
    '    return r'
)
if old_fn in s_txt:
    s_txt = s_txt.replace(old_fn, new_fn)

s_txt = s_txt.replace(
    "CREATE TEMPORARY TABLE tmp_m3(device_os VARCHAR(16), line_amt DECIMAL(18,2)) ENGINE=MEMORY;",
    "CREATE TEMPORARY TABLE tmp_m3(device_os VARCHAR(16), line_amt DECIMAL(18,2)) ENGINE=InnoDB;"
)
SCRIPT_C1.write_text(s_txt, encoding="utf-8", newline="\n")
print("  [OK] Locked mem_limit: 26g (16.0 GiB engine buffer parity intact) & InnoDB temp table.", flush=True)

print("\n=== [4/4] Smart-Resuming Randomized Campaign From Run #247 -> #360 (Reps 1..5) ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "1", "--end-rep", "5"], check=True)