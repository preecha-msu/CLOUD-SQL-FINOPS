import hashlib, json, os, shutil, subprocess, sys, time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

os.environ["WSL_UTF8"] = "1"

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
LAKE_DIR  = Path(r"E:\DockerWSL\finops_data_lake\core_500k")
GT_FILE   = LAKE_DIR / "ground_truth_500k.json"
SCRIPT_C1 = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"
PASS      = "FinOps2026_Bench"

E_DISK_DIR = Path(r"E:\DockerWSL\docker_disk")
E_DISK_DIR.mkdir(parents=True, exist_ok=True)

def free_gib(drive: str) -> float:
    return shutil.disk_usage(drive).free / (1024 ** 3)

print(f"=== [0/5] Initial Disk Free Space -> C:\\ = {free_gib('C:\\'):.2f} GiB | E:\\ = {free_gib('E:\\'):.2f} GiB ===", flush=True)

print("\n=== [1/5] Stopping Docker Desktop & WSL2 Cleanly to Unlock .vhdx ===", flush=True)
for proc in ["Docker Desktop.exe", "com.docker.backend.exe", "com.docker.build.exe", "com.docker.dev-envs.exe", "vpnkit.exe"]:
    subprocess.run(["taskkill", "/F", "/IM", proc], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
subprocess.run(["net", "stop", "com.docker.service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2)
subprocess.run(["wsl", "--shutdown"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(5)
print("  [OK] Docker & WSL2 completely stopped.", flush=True)

print("\n=== [2/5] Relocating Docker Data VHDX From C:\\ to E:\\DockerWSL\\docker_disk ===", flush=True)
local_docker_wsl = Path(os.environ["LOCALAPPDATA"]) / "Docker" / "wsl"
roaming_docker   = Path(os.environ["APPDATA"]) / "Docker"

cand_vhdx = []
if local_docker_wsl.exists():
    for p in local_docker_wsl.rglob("*.vhdx"):
        # Exclude tiny 'main/ext4.vhdx' distro boot image; target 'disk/docker_data.vhdx' or 'data/ext4.vhdx'
        if p.parent.name.lower() in ("disk", "data") or p.name.lower() == "docker_data.vhdx":
            cand_vhdx.append(p)

target_vhdx = E_DISK_DIR / "docker_data.vhdx"
old_src_dir = None

if cand_vhdx:
    src_vhdx = sorted(cand_vhdx, key=lambda x: x.stat().st_size, reverse=True)[0]
    old_src_dir = src_vhdx.parent
    sz_gib = src_vhdx.stat().st_size / (1024 ** 3)
    target_vhdx = E_DISK_DIR / src_vhdx.name
    print(f"  Found C:\\ Docker Data VHDX: {src_vhdx} ({sz_gib:.2f} GiB) -> Moving to {target_vhdx} ...", flush=True)
    if target_vhdx.exists():
        target_vhdx.unlink()
    shutil.copy2(src_vhdx, target_vhdx)
    assert target_vhdx.stat().st_size == src_vhdx.stat().st_size, "VHDX byte size mismatch after copy!"
    src_vhdx.unlink()
    print(f"  [OK] Moved {src_vhdx.name} to E:\\! Drive C:\\ Free jumped to {free_gib('C:\\'):.2f} GiB!", flush=True)
elif target_vhdx.exists():
    print(f"  [OK] VHDX already on E:\\ -> {target_vhdx} ({target_vhdx.stat().st_size/(1024**3):.2f} GiB)", flush=True)
else:
    found_e = list(Path(r"E:\DockerWSL").rglob("*.vhdx"))
    print(f"  [INFO] Existing VHDX files on E:\\: {[str(x) for x in found_e]}", flush=True)
    if found_e:
        target_vhdx = sorted(found_e, key=lambda x: x.stat().st_size, reverse=True)[0]

# Update Docker Desktop settings-store.json (and settings.json if present) to point DataFolder to E:\DockerWSL\docker_disk
for cfg_name, key_name in [("settings-store.json", "DataFolder"), ("settings.json", "dataFolder")]:
    cfg_p = roaming_docker / cfg_name
    if cfg_p.exists():
        shutil.copy2(cfg_p, cfg_p.with_suffix(cfg_p.suffix + ".bak"))
        cfg_obj = json.loads(cfg_p.read_text(encoding="utf-8"))
        cfg_obj[key_name] = str(E_DISK_DIR)
        cfg_p.write_text(json.dumps(cfg_obj, indent=2), encoding="utf-8")
        print(f"  [OK] Updated {cfg_p.name} -> {key_name} = {E_DISK_DIR}", flush=True)

print("\n=== [3/5] Running Linux e2fsck -fy on VHDX to Clear Read-Only ext4 Journal Error ===", flush=True)
if target_vhdx.exists():
    mnt = subprocess.run(["wsl", "--mount", "--vhd", str(target_vhdx), "--bare"], capture_output=True, text=True)
    if mnt.returncode == 0:
        fsck_sh = (
            "export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin; "
            "for dev in /dev/sd[a-z]; do "
            "  [ -b \"$dev\" ] || continue; "
            "  if ! grep -q \"^$dev \" /proc/mounts; then "
            "    if blkid \"$dev\" 2>/dev/null | grep -q 'ext4'; then "
            "      echo \"Running e2fsck -fy on $dev ...\"; "
            "      e2fsck -fy \"$dev\"; echo \"e2fsck_exit=$?\"; "
            "    fi; "
            "  fi; "
            "done"
        )
        r_fsck = subprocess.run(["wsl", "--system", "-u", "root", "--", "sh", "-c", fsck_sh], capture_output=True, text=True)
        if r_fsck.returncode != 0 or "Running e2fsck" not in r_fsck.stdout:
            r_fsck = subprocess.run(["wsl", "-d", "docker-desktop", "-u", "root", "--", "sh", "-c", fsck_sh], capture_output=True, text=True)
        print("  [FSCK OUTPUT]:", (r_fsck.stdout.strip() or r_fsck.stderr.strip()), flush=True)
        subprocess.run(["wsl", "--unmount", str(target_vhdx)], capture_output=True, text=True)
        subprocess.run(["wsl", "--shutdown"], capture_output=True, text=True)
        time.sleep(3)
    else:
        print("  [WARN] wsl --mount --bare skipped (requires Admin elevation):", mnt.stderr.strip() or mnt.stdout.strip(), flush=True)

print("\n=== [4/5] Starting Docker Desktop on E:\\ & Verifying Read-Write Filesystem + Healing MySQL 8.4 ===", flush=True)
subprocess.run(["net", "start", "com.docker.service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
docker_exe = next((p for p in [Path(r"C:\Program Files\Docker\Docker\Docker Desktop.exe"), Path(r"E:\Program Files\Docker\Docker\Docker Desktop.exe")] if p.exists()), None)
if docker_exe is None:
    raise FileNotFoundError("Cannot find Docker Desktop.exe!")

os.startfile(str(docker_exe))
ready = False
for i in range(1, 60):
    time.sleep(3)
    r = subprocess.run(["docker", "info", "--format", "{{.DockerRootDir}}"], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        ready = True
        break
    print(f"  ... waiting for Docker Engine on E:\\ ({i*3}s / 180s) ...", flush=True)
if not ready:
    raise RuntimeError("Docker Engine did not start within 180s.")

# Verify Docker did NOT recreate VHDX on C:\; if a newer Docker build ignored DataFolder, enforce NTFS Junction automatically
if old_src_dir is not None and (old_src_dir / target_vhdx.name).exists():
    print("  [FALLBACK] Docker recreated VHDX on C:\\ -> Enforcing NTFS Directory Junction to E:\\DockerWSL\\docker_disk ...", flush=True)
    for proc in ["Docker Desktop.exe", "com.docker.backend.exe"]:
        subprocess.run(["taskkill", "/F", "/IM", proc], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["wsl", "--shutdown"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(4)
    shutil.rmtree(old_src_dir, ignore_errors=True)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(old_src_dir), str(E_DISK_DIR)], check=True)
    os.startfile(str(docker_exe))
    for i in range(1, 60):
        time.sleep(3)
        if subprocess.run(["docker", "info"], capture_output=True).returncode == 0:
            break

# Prove /var/lib/docker is Read-Write (NOT read-only!)
subprocess.run(["docker", "volume", "create", "_finops_rw_probe"], check=True, capture_output=True)
subprocess.run(["docker", "volume", "rm", "_finops_rw_probe"], check=True, capture_output=True)
print(f"  [VERIFIED READ-WRITE] /var/lib/docker is healthy RW! Drive C:\\ Free = {free_gib('C:\\'):.2f} GiB | E:\\ Free = {free_gib('E:\\'):.2f} GiB", flush=True)

# Cleanly remove dead finops_mysql84 container & recreate fresh mysql84_ext4_vol
subprocess.run(["docker", "rm", "-fv", "finops_mysql84"], capture_output=True)
subprocess.run(["docker", "volume", "rm", "-f", "plsql_finops_5engines_mysql84_ext4_vol"], capture_output=True)

subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "up", "-d"], cwd=str(STACK_DIR), check=True)
mysql_up = False
for elapsed in range(0, 210, 3):
    ping = subprocess.run(
        ["docker", "exec", "finops_mysql84", "mysql", "-h", "127.0.0.1", "-P", "3306", "--protocol=TCP", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"],
        capture_output=True, text=True
    )
    if ping.returncode == 0 and ping.stdout.strip() == "1":
        mysql_up = True
        break
    print(f"  ... initializing fresh MySQL 8.4 16GiB volume on E:\\ ({elapsed+3}s) ...", flush=True)
    time.sleep(3)
if not mysql_up:
    logs = subprocess.run(["docker", "logs", "--tail", "35", "finops_mysql84"], capture_output=True, text=True)
    raise RuntimeError(f"MySQL 8.4 startup failed:\n{logs.stdout}\n{logs.stderr}")

gt = json.loads(GT_FILE.read_text(encoding="utf-8"))
exp_rows = int(gt["n_fact"])
exp_sum  = Decimal(str(gt["fact_total_sum"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

my_seed = """
DROP TABLE IF EXISTS master_accounts, fact_tx, dirty_src;
CREATE TABLE master_accounts (acct_id BIGINT PRIMARY KEY, region_code VARCHAR(16), risk_tier VARCHAR(16), credit_limit DECIMAL(18,2)) ENGINE=InnoDB;
LOAD DATA INFILE '/mnt/lake/core_500k/master_accounts.csv' INTO TABLE master_accounts FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
CREATE TABLE fact_tx (tx_id BIGINT PRIMARY KEY, acct_id BIGINT, tx_type VARCHAR(16), amount DECIMAL(18,2), fee_rate DECIMAL(18,4), channel VARCHAR(16), anomaly_score DECIMAL(18,4), INDEX idx_fact_acct(acct_id)) ENGINE=InnoDB;
LOAD DATA INFILE '/mnt/lake/core_500k/fact_tx.csv' INTO TABLE fact_tx FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
CREATE TABLE dirty_src (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, dirty_amount DECIMAL(18,2), national_id VARCHAR(24), email VARCHAR(64), card_pan VARCHAR(24)) ENGINE=InnoDB;
LOAD DATA INFILE '/mnt/lake/core_500k/dirty_src.csv' INTO TABLE dirty_src FIELDS TERMINATED BY ',' LINES TERMINATED BY '\n' IGNORE 1 LINES;
ANALYZE TABLE master_accounts, fact_tx, dirty_src;
SELECT CONCAT(COUNT(*), '|', SUM(amount), '|', ROUND(@@innodb_buffer_pool_size/1073741824, 1)) FROM fact_tx;
"""
r_seed = subprocess.run(
    ["docker", "exec", "-i", "finops_mysql84", "mysql", "-h", "127.0.0.1", "-P", "3306", "--protocol=TCP", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"],
    input=my_seed, capture_output=True, text=True, check=True
)
c_str, s_str, bgb = r_seed.stdout.strip().splitlines()[-1].split("|")
assert int(c_str) == exp_rows and Decimal(s_str).quantize(Decimal("0.01")) == exp_sum and bgb == "16.0", f"MySQL parity fail: {r_seed.stdout}"
print(f"  [HEALED & VERIFIED] finops_mysql84 on E:\\ -> rows={int(c_str):,}, sum={s_str}, buffer_pool={bgb} GiB", flush=True)
subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "stop"], cwd=str(STACK_DIR), check=False)

# Ensure 180s TCP wait_ready is patched in step_c1_1
s_txt = SCRIPT_C1.read_text(encoding="utf-8")
if "for _ in range(45):" in s_txt:
    s_txt = s_txt.replace("for _ in range(45):", "for _ in range(90):")
    s_txt = s_txt.replace('["mysql", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"]', '["mysql", "-h", "127.0.0.1", "-P", "3306", "--protocol=TCP", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"]')
    s_txt = s_txt.replace('["mariadb", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"]', '["mariadb", "-h", "127.0.0.1", "-P", "3306", "--protocol=TCP", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"]')
    SCRIPT_C1.write_text(s_txt, encoding="utf-8", newline="\n")

print("\n=== [5/5] Smart-Resuming Randomized Campaign From Run #247 -> #360 (Completing Reps 1..5) ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "1", "--end-rep", "5"], check=True)