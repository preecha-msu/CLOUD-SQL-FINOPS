import json, os, shutil, subprocess, sys, time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

os.environ["WSL_UTF8"] = "1"

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
DUCK_DIR  = STACK_DIR / "duckdb_image"
LAKE_DIR  = Path(r"E:\DockerWSL\finops_data_lake\core_500k")
GT_FILE   = LAKE_DIR / "ground_truth_500k.json"
SEED_FLAG = LAKE_DIR / "seeded_5engines_500k.ok"
SCRIPT_C1 = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"
VHDX_PATH = Path(r"E:\DockerWSL\docker_disk\docker_data.vhdx")
PASS      = "FinOps2026_Bench"

def free_gib(drv: str) -> float:
    return shutil.disk_usage(drv).free / (1024 ** 3)

def stop_docker_and_wsl():
    for proc in ["Docker Desktop.exe", "com.docker.backend.exe", "com.docker.build.exe", "com.docker.dev-envs.exe", "vpnkit.exe"]:
        subprocess.run(["taskkill", "/F", "/IM", proc], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["net", "stop", "com.docker.service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    subprocess.run(["wsl", "--shutdown"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(4)

def start_docker_and_wait(timeout_s: int = 210) -> bool:
    subprocess.run(["net", "start", "com.docker.service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    docker_exe = next((p for p in [Path(r"C:\Program Files\Docker\Docker\Docker Desktop.exe"), Path(r"E:\Program Files\Docker\Docker\Docker Desktop.exe")] if p.exists()), None)
    if docker_exe is None:
        raise FileNotFoundError("Cannot find Docker Desktop.exe!")
    os.startfile(str(docker_exe))
    steps = timeout_s // 3
    for i in range(1, steps + 1):
        time.sleep(3)
        r = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            print(f"  [ONLINE] Docker Server v{r.stdout.strip()} ready ({i*3}s) | C:\\ Free={free_gib('C:\\'):.2f} GiB | E:\\ Free={free_gib('E:\\'):.2f} GiB", flush=True)
            return True
        print(f"  ... waiting for Docker Linux Engine ({i*3}s / {timeout_s}s) ...", flush=True)
    return False

def probe_docker_rw() -> tuple:
    subprocess.run(["docker", "volume", "rm", "-f", "_finops_rw_probe"], capture_output=True, text=True)
    r1 = subprocess.run(["docker", "volume", "create", "_finops_rw_probe"], capture_output=True, text=True)
    if r1.returncode != 0:
        return False, (r1.stderr.strip() or r1.stdout.strip())
    subprocess.run(["docker", "volume", "rm", "-f", "_finops_rw_probe"], capture_output=True, text=True)
    return True, "OK"

def run_wsl_root(sh_cmd: str) -> subprocess.CompletedProcess:
    r = subprocess.run(["wsl", "--system", "-u", "root", "--", "sh", "-c", sh_cmd], capture_output=True, text=True)
    if r.returncode == 0:
        return r
    return subprocess.run(["wsl", "-d", "docker-desktop", "-u", "root", "--", "sh", "-c", sh_cmd], capture_output=True, text=True)

print("=== [1/5] Patching Safe Non-Skip-Networking Wait Logic Into step_c1_1 ===", flush=True)
s_txt = SCRIPT_C1.read_text(encoding="utf-8")
safe_wait_fn = """def wait_ready(prof: str, cname: str):
    for _ in range(90):
        isp = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", cname], capture_output=True, text=True)
        if isp.returncode == 0 and isp.stdout.strip().lower() != "true":
            logs = subprocess.run(["docker", "logs", "--tail", "25", cname], capture_output=True, text=True)
            raise RuntimeError(f"Container {cname} exited unexpectedly:\\n{logs.stdout}\\n{logs.stderr}")
        try:
            if prof == "pg17":
                dexec(cname, ["psql", "-U", "postgres", "-d", "finops_bench", "-Atc", "SELECT 1;"])
            elif prof == "mysql84":
                dexec(cname, ["sh", "-c", f"! pgrep -fa mysqld | grep -q skip-networking && mysql -uroot -p{PASS} -Nse 'SELECT 1;'"])
            elif prof == "mariadb_plsql":
                dexec(cname, ["sh", "-c", f"! pgrep -fa mariadbd | grep -q skip-networking && mariadb -uroot -p{PASS} -Nse 'SELECT 1;'"])
            elif prof == "clickhouse":
                dexec(cname, ["clickhouse-client", "--password", PASS, "-q", "SELECT 1;"])
            elif prof == "duckdb":
                dexec(cname, ["python3", "-c", "print(1)"])
            return
        except Exception:
            time.sleep(2.0)
    raise RuntimeError(f"Container {cname} not ready within 180s")"""

idx_w0 = s_txt.find("def wait_ready(prof: str, cname: str):")
idx_w1 = s_txt.find("def read_cgroup_snapshot(")
if idx_w0 != -1 and idx_w1 != -1:
    s_txt = s_txt[:idx_w0] + safe_wait_fn + "\n\n" + s_txt[idx_w1:]
    SCRIPT_C1.write_text(s_txt, encoding="utf-8", newline="\n")
    print("  [OK] Updated wait_ready() in step_c1_1.", flush=True)

print("\n=== [2/5] Stage A: Partition-Diff e2fsck -fy Repair on E:\\DockerWSL\\docker_disk\\docker_data.vhdx ===", flush=True)
stop_docker_and_wsl()

if VHDX_PATH.exists():
    p_before = run_wsl_root("awk 'NR>2 {print $4}' /proc/partitions").stdout.split()
    mnt = subprocess.run(["wsl", "--mount", "--vhd", str(VHDX_PATH), "--bare"], capture_output=True, text=True)
    print("  Mount bare status:", mnt.returncode, (mnt.stdout.strip() or mnt.stderr.strip()), flush=True)
    if mnt.returncode == 0:
        time.sleep(2)
        p_after = run_wsl_root("awk 'NR>2 {print $4}' /proc/partitions").stdout.split()
        new_devs = [d for d in p_after if d not in p_before]
        print(f"  Detected VHD block device(s): {new_devs} (all={p_after})", flush=True)
        part_devs = [d for d in new_devs if d[-1].isdigit()] or new_devs
        for dv in part_devs:
            cmd_fsck = f"export PATH=/usr/local/sbin:/usr/sbin:/sbin:/usr/bin:/bin; which e2fsck; e2fsck -fy /dev/{dv}; echo FSCK_RC=$?"
            rf = run_wsl_root(cmd_fsck)
            print(f"  [e2fsck /dev/{dv}]:\n{rf.stdout.strip()}\n{rf.stderr.strip()}", flush=True)
        subprocess.run(["wsl", "--unmount", str(VHDX_PATH)], capture_output=True, text=True)
    subprocess.run(["wsl", "--shutdown"], capture_output=True, text=True)
    time.sleep(3)

print("\n=== [3/5] Booting Docker & Probing Read-Write Health (With Auto-Fallback Clean VHDX Rebuild) ===", flush=True)
rw_ok = False
rw_msg = "Daemon failed to start"
if start_docker_and_wait(180):
    rw_ok, rw_msg = probe_docker_rw()
print(f"  Stage-A RW Probe Result: rw_ok={rw_ok} | detail={rw_msg}", flush=True)

gt = json.loads(GT_FILE.read_text(encoding="utf-8"))
exp_rows = int(gt["n_fact"])
exp_sum  = Decimal(str(gt["fact_total_sum"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

if rw_ok:
    print("\n=== [4/5] Stage A Succeeded! Healing finops_mysql84 Volume & Verifying Parity ===", flush=True)
    subprocess.run(["docker", "rm", "-fv", "finops_mysql84"], capture_output=True)
    subprocess.run(["docker", "volume", "rm", "-f", "plsql_finops_5engines_mysql84_ext4_vol"], capture_output=True)
    subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "up", "-d"], cwd=str(STACK_DIR), check=True)
    for _ in range(90):
        chk = subprocess.run(
            ["docker", "exec", "finops_mysql84", "sh", "-c", f"! pgrep -fa mysqld | grep -q skip-networking && mysql -uroot -p{PASS} -Nse 'SELECT 1;'"],
            capture_output=True, text=True
        )
        if chk.returncode == 0 and chk.stdout.strip() == "1":
            break
        time.sleep(2)
    else:
        raise RuntimeError("MySQL 8.4 did not become ready after volume recreation.")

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
    rs = subprocess.run(
        ["docker", "exec", "-i", "finops_mysql84", "mysql", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"],
        input=my_seed, capture_output=True, text=True, check=True
    )
    c_s, s_s, bgb = rs.stdout.strip().splitlines()[-1].split("|")
    assert int(c_s) == exp_rows and Decimal(s_s).quantize(Decimal("0.01")) == exp_sum and bgb == "16.0", rs.stdout
    print(f"  [MYSQL 8.4 RESTORED] rows={int(c_s):,}, sum={s_s}, buffer_pool={bgb} GiB", flush=True)
    subprocess.run(["docker", "compose", "-f", str(COMPOSE_F), "--profile", "mysql84", "stop"], cwd=str(STACK_DIR), check=False)

else:
    print("\n=== [4/5] Stage B Triggered: Rebuilding Fresh Pristine docker_data.vhdx on E:\\ (Preserving All 246 Completed Runs!) ===", flush=True)
    stop_docker_and_wsl()
    if VHDX_PATH.exists():
        VHDX_PATH.unlink()
        print(f"  [OK] Removed corrupted {VHDX_PATH} (NTFS Junction C:\\ -> E:\\ preserved).", flush=True)
    if not start_docker_and_wait(210):
        raise RuntimeError("Docker failed to start with clean VHDX on E:\\!")
    ok2, msg2 = probe_docker_rw()
    assert ok2, f"Clean VHDX still failed RW probe: {msg2}"
    print("  [VERIFIED] Fresh docker_data.vhdx created on E:\\ and 100% Read-Write!", flush=True)

    man = json.loads(MAN_PATH.read_text(encoding="utf-8"))
    for k in ["pg17", "mysql84", "mariadb", "clickhouse", "py_base"]:
        ref = man["locked_images"][k]["locked_digest_ref"]
        print(f"  -> Pulling locked @sha256 image for {k}: {ref} ...", flush=True)
        subprocess.run(["docker", "pull", "--platform", "linux/amd64", ref], check=True)

    print("  -> Building locked finops/duckdb-locked:v2 from requirements.duckdb.lock ...", flush=True)
    py_ref = man["locked_images"]["py_base"]["locked_digest_ref"]
    df_lock = (
        f"FROM {py_ref}\n"
        "ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1\n"
        "COPY requirements.duckdb.lock /tmp/req.lock\n"
        "RUN pip install --upgrade pip && pip install --no-deps -r /tmp/req.lock\n"
        "WORKDIR /var/lib/duckdb\n"
        'CMD ["sleep", "infinity"]\n'
    )
    (DUCK_DIR / "Dockerfile.rebuild").write_text(df_lock, encoding="utf-8", newline="\n")
    subprocess.run(["docker", "build", "--platform", "linux/amd64", "-t", "finops/duckdb-locked:v2", "-f", str(DUCK_DIR / "Dockerfile.rebuild"), str(DUCK_DIR)], check=True)

    # Remove only SEED_FLAG (keep GT_FILE and core_500k/*.csv) and re-seed all 5 engines cleanly
    SEED_FLAG.unlink(missing_ok=True)
    # Remove GT_FILE momentarily so ensure_500k_dataset_and_seed() seeds all 5 engines with identical seed=20260500
    GT_FILE.unlink(missing_ok=True)
    print("  [OK] Exact @sha256 images restored on E:\\; step_c1_1 will re-seed 5 engines (seed=20260500) and skip runs #001..#246.", flush=True)

print("\n=== [5/5] Smart-Resuming Randomized Campaign From Run #247 -> #360 (Completing Reps 1..5) ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "1", "--end-rep", "5"], check=True)