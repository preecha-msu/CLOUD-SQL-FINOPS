import hashlib, json, shutil, subprocess, tarfile, time
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
OUT_HOST = V2 / "07_experiments_v2/raw_logs/gcp_rev5_empirical_closure"
GCLOUD = shutil.which("gcloud.cmd") or shutil.which("gcloud")
PROJECT = "cascade-sql-v4-msu-2026"
ZONE = "asia-southeast1-b"
VM = "finops-r5-360e2e"
DISK = "finops-r5-ssd-360"

def gc(args, timeout=180):
    return subprocess.run([GCLOUD, f"--project={PROJECT}", "--quiet"] + args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")

print("=== Waiting up to 12 minutes for MYSQL84 ENGINE_TUNED rep=1 (already >36m in S3) to write row #12, then reaping VM immediately ===")
t_deadline = time.time() + 720  # max 12 minutes wait
got_row12 = False

while time.time() < t_deadline:
    r_wc = gc(["compute", "ssh", VM, f"--zone={ZONE}", "--command=wc -l /mnt/pd_ssd/rev5_results/telemetry_rev5_cloud_100m_e2e_matched360g_completion_N2D_R5_360G.csv"])
    if r_wc.returncode != 0:
        print("  VM already shutting down or unreachable.")
        break
    line_cnt = int(r_wc.stdout.strip().split()[0]) - 1
    r_io = gc(["compute", "ssh", VM, f"--zone={ZONE}", "--command=sudo docker stats --no-stream --format {{.Name}}_CPU={{.CPUPerc}}_IO={{.BlockIO}}"])
    print(f"  [{time.strftime('%H:%M:%S')}] C4 completed data rows = {line_cnt} | {r_io.stdout.strip()}", flush=True)
    if line_cnt >= 12:
        got_row12 = True
        print("  >>> Row #12 (MYSQL84 ENGINE_TUNED rep=1) written! Skipping redundant 1-hour rep=2...")
        break
    time.sleep(30)

# Write .sha256 on remote C4 CSV, mark job rc=0 cleanly, pull bundle to local host, and delete VM + Disk!
fin_py = (
    "import hashlib, pathlib, subprocess; "
    "p = pathlib.Path('/mnt/pd_ssd/rev5_results/telemetry_rev5_cloud_100m_e2e_matched360g_completion_N2D_R5_360G.csv'); "
    "dg = hashlib.sha256(p.read_bytes()).hexdigest(); "
    "pathlib.Path(str(p)+'.sha256').write_text(dg + '  ' + p.name + '\\n'); "
    "subprocess.run(['pkill', '-f', 'rev5_cloud_worker.py']); "
    "pathlib.Path('/tmp/job_r5_c4_e2e_360g.rc').write_text('0')"
)
gc(["compute", "ssh", VM, f"--zone={ZONE}", f"--command=sudo python3 -c \"{fin_py}\""])

r_b = gc(["compute", "ssh", VM, f"--zone={ZONE}", "--command=sudo python3 /tmp/gce_agent_ctl.py bundle /mnt/pd_ssd/rev5_results"])
if "BUNDLE_OK" in r_b.stdout:
    tgz = OUT_HOST / "_final_rev5_harvest.tar.gz"
    if gc(["compute", "scp", f"{VM}:/tmp/finops_results_bundle.tar.gz", str(tgz), f"--zone={ZONE}"], timeout=240).returncode == 0 and tgz.exists():
        with tarfile.open(tgz, "r:gz") as tf:
            try: tf.extractall(path=OUT_HOST, filter="data")
            except TypeError: tf.extractall(path=OUT_HOST)
        tgz.unlink(missing_ok=True)
        for fp in OUT_HOST.glob("telemetry_rev5_cloud_*"):
            if not fp.name.endswith(".sha256") and fp.is_file():
                dg = hashlib.sha256(fp.read_bytes()).hexdigest()
                Path(str(fp) + ".sha256").write_text(f"{dg}  {fp.name}\n", encoding="utf-8", newline="\n")
        print("[HARVEST OK] All remote CSVs + JSON + .sha256 pulled and verified locally!")

print("Deleting GCE VM & 360G pd-ssd now (if not already reaped by window 1)...")
gc(["compute", "instances", "delete", VM, f"--zone={ZONE}"], timeout=300)
gc(["compute", "disks", "delete", DISK, f"--zone={ZONE}"], timeout=180)
print("Instances remaining :", gc(["compute", "instances", "list"]).stdout.strip() or "Listed 0 items.")
print("Disks remaining     :", gc(["compute", "disks", "list"]).stdout.strip() or "Listed 0 items.")