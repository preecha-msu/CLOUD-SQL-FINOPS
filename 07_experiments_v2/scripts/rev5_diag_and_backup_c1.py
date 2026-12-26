import hashlib, shutil, subprocess, tarfile
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
OUT_HOST = V2 / "07_experiments_v2/raw_logs/gcp_rev5_empirical_closure"
GCLOUD = shutil.which("gcloud.cmd") or shutil.which("gcloud")
PROJECT = "cascade-sql-v4-msu-2026"
ZONE = "asia-southeast1-b"
VM = "finops-r5-360e2e"

def gc(args, timeout=90):
    return subprocess.run([GCLOUD, f"--project={PROJECT}", "--quiet"] + args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")

# 1. Immediately bundle & pull current /mnt/pd_ssd/rev5_results as a safe backup!
r_b = gc(["compute", "ssh", VM, f"--zone={ZONE}", "--command=sudo python3 /tmp/gce_agent_ctl.py bundle /mnt/pd_ssd/rev5_results"])
print("[BACKUP BUNDLE]", r_b.stdout.strip())
if "BUNDLE_OK" in r_b.stdout:
    tgz = OUT_HOST / "_backup_c1_now.tar.gz"
    r_scp = gc(["compute", "scp", f"{VM}:/tmp/finops_results_bundle.tar.gz", str(tgz), f"--zone={ZONE}"], timeout=180)
    if r_scp.returncode == 0 and tgz.exists():
        with tarfile.open(tgz, "r:gz") as tf:
            tf.extractall(path=OUT_HOST)
        tgz.unlink(missing_ok=True)
        c1_p = OUT_HOST / "telemetry_rev5_cloud_20m_s2_substage_sha2_N2D_R5_360G.csv"
        if c1_p.exists():
            dg = hashlib.sha256(c1_p.read_bytes()).hexdigest()
            Path(str(c1_p) + ".sha256").write_text(f"{dg}  {c1_p.name}\n", encoding="utf-8", newline="\n")
            lines = c1_p.read_text("utf-8").splitlines()
            print(f"[SAVED LOCAL] {c1_p.name} ({len(lines)-1} data rows) | SHA-256={dg[:16]}...")
            for ln in lines[-8:]:
                print("  ", ln)

# 2. Inspect exact active Linux processes & MariaDB SQL state inside container
for title, cmd in [
    ("REMOTE PYTHON / WORKER PROCESSES", "ps -eo pid,etime,pcpu,pmem,args --sort=-etime"),
    ("MARIADB ACTIVE SQL PROCESSLIST", "sudo docker exec finops_w_active mariadb -uroot -pFinOps2026_Bench -e 'SHOW FULL PROCESSLIST' finops_bench"),
    ("MARIADB INNODB OS LOG & BUFFER DIRTY PAGES", "sudo docker exec finops_w_active mariadb -uroot -pFinOps2026_Bench -e 'SHOW GLOBAL STATUS LIKE \"Innodb_buffer_pool_pages_dirty\"'"),
]:
    print(f"\n=== {title} ===")
    r = gc(["compute", "ssh", VM, f"--zone={ZONE}", f"--command={cmd}"])
    out = "\n".join(ln for ln in r.stdout.splitlines() if any(k in ln for k in ("rev5", "python", "docker", "Id", "finops", "Query", "Innodb", "PID")) or "PROCESSLIST" in title)
    print(out if out else r.stdout.strip() or r.stderr.strip()[:300])