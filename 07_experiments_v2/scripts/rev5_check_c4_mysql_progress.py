import json, shutil, subprocess, tarfile, hashlib
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
OUT_HOST = V2 / "07_experiments_v2/raw_logs/gcp_rev5_empirical_closure"
GCLOUD = shutil.which("gcloud.cmd") or shutil.which("gcloud")
PROJECT = "cascade-sql-v4-msu-2026"
ZONE = "asia-southeast1-b"
VM = "finops-r5-360e2e"

def gc(args, timeout=60):
    return subprocess.run([GCLOUD, f"--project={PROJECT}", "--quiet"] + args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")

# 0. Check if VM is still running or already auto-reaped!
r_ls = gc(["compute", "instances", "list", "--format=json"])
vms = json.loads(r_ls.stdout) if r_ls.returncode == 0 and r_ls.stdout.strip() else []
if not vms:
    print("=== [GOOD NEWS] GCE VM IS ALREADY DELETED (0 active VMs)! Checking local files... ===")
    for fp in sorted(OUT_HOST.glob("telemetry_rev5_*")):
        print(f"  {fp.name:<68} | {fp.stat().st_size:>8,} B")
    raise SystemExit(0)

print(f"=== [VM ACTIVE] {vms[0]['name']} ({vms[0]['status']}) ===")

# 1. Backup current /mnt/pd_ssd/rev5_results immediately
r_b = gc(["compute", "ssh", VM, f"--zone={ZONE}", "--command=sudo python3 /tmp/gce_agent_ctl.py bundle /mnt/pd_ssd/rev5_results"])
if "BUNDLE_OK" in r_b.stdout:
    tgz = OUT_HOST / "_c4_live_backup.tar.gz"
    if gc(["compute", "scp", f"{VM}:/tmp/finops_results_bundle.tar.gz", str(tgz), f"--zone={ZONE}"], timeout=180).returncode == 0 and tgz.exists():
        with tarfile.open(tgz, "r:gz") as tf:
            try: tf.extractall(path=OUT_HOST, filter="data")
            except TypeError: tf.extractall(path=OUT_HOST)
        tgz.unlink(missing_ok=True)

c4_csv = OUT_HOST / "telemetry_rev5_cloud_100m_e2e_matched360g_completion_N2D_R5_360G.csv"
if c4_csv.exists():
    lines = c4_csv.read_text("utf-8").splitlines()
    print(f"\n=== [1] COMPLETED C4 ROWS SO FAR ({len(lines)-1} rows) ===")
    for ln in lines:
        print("  ", ln[:140])

# 2. Poll r5_c4_e2e_360g job log
r_p = gc(["compute", "ssh", VM, f"--zone={ZONE}", "--command=sudo python3 /tmp/gce_agent_ctl.py poll r5_c4_e2e_360g 0"])
if r_p.returncode == 0 and "POLL_JSON:" in r_p.stdout:
    data = json.loads(r_p.stdout[r_p.stdout.find("POLL_JSON:")+10:].splitlines()[0])
    print(f"\n=== [2] JOB r5_c4_e2e_360g STATE={data.get('rc')} (last 15 lines) ===")
    for ln in data.get("lines", [])[-15:]:
        print("  |", ln)

# 3. Live Docker stats & MySQL active SQL statement + data directory size
for title, cmd in [
    ("DOCKER LIVE CPU / MEM / BLOCK IO", "sudo docker stats --no-stream --format {{.Name}}___CPU={{.CPUPerc}}___MEM={{.MemUsage}}___IO={{.BlockIO}}"),
    ("MYSQL84 ACTIVE SQL & ELAPSED SECONDS", "sudo docker exec finops_w_active mysql -uroot -pFinOps2026_Bench -e \"SHOW FULL PROCESSLIST\" finops_bench"),
    ("MYSQL84 DATA DIR TABLE SIZES (/var/lib/mysql/finops_bench)", "sudo docker exec finops_w_active ls -lh /var/lib/mysql/finops_bench"),
]:
    print(f"\n=== [3] {title} ===")
    r = gc(["compute", "ssh", VM, f"--zone={ZONE}", f"--command={cmd}"])
    print(r.stdout.strip() if r.stdout.strip() else r.stderr.strip()[:300])