import subprocess
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
DIR_R3 = V2 / "07_experiments_v2/raw_logs/gcp_rev3_empirical_closure"
PROJECT = "cascade-sql-v4-msu-2026"

SDK_ROOT = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BPY = SDK_ROOT / "platform/bundledpython/python.exe"
GPY = SDK_ROOT / "lib/gcloud.py"
INV = [str(BPY), str(GPY)] if (BPY.exists() and GPY.exists()) else [str(SDK_ROOT / "bin/gcloud.CMD")]

def gc(args, timeout=45):
    return subprocess.run(INV + args + [f"--project={PROJECT}", "--quiet"],
                          capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")

print("=== [1/4] ACTIVE GCE VMs & DISKS RIGHT NOW ===")
r_vm = gc(["compute", "instances", "list", "--format=table(name,zone,machineType.basename(),status,creationTimestamp)"])
print(r_vm.stdout.strip() or "(No active VMs — all waves have finished and reaped!)")

r_dk = gc(["compute", "disks", "list", "--filter=name~'finops-r3'", "--format=table(name,zone.basename(),sizeGb,type.basename(),status)"])
print(r_dk.stdout.strip() or "(No active finops-r3 disks)")

print("\n=== [2/4] LIVE CONTAINER CPU / DISK ACTIVITY INSIDE finops-r3-w2-360e2e (IF RUNNING) ===")
if "finops-r3-w2-360e2e" in (r_vm.stdout or ""):
    probe_cmd = "sudo docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.BlockIO}}'"
    # Use zero-metacharacter python one-liner via gce_agent_ctl poll + df/docker ps
    r_poll = gc(["compute", "ssh", "finops-r3-w2-360e2e", "--zone=asia-southeast1-b",
                 "--command=sudo docker ps --format {{.Names}}={{.Status}}"], timeout=45)
    print("  Active Docker Containers :", (r_poll.stdout.strip() or r_poll.stderr.strip()))

    r_top = gc(["compute", "ssh", "finops-r3-w2-360e2e", "--zone=asia-southeast1-b",
                "--command=sudo docker stats --no-stream"], timeout=45)
    print("  Live Docker CPU/RAM/IO   :\n" + (r_top.stdout.strip() or r_top.stderr.strip()))

    r_df = gc(["compute", "ssh", "finops-r3-w2-360e2e", "--zone=asia-southeast1-b",
               "--command=df -h /mnt/pd_ssd"], timeout=45)
    print("  /mnt/pd_ssd Disk Usage   :\n" + (r_df.stdout.strip() or r_df.stderr.strip()))

    r_tail = gc(["compute", "ssh", "finops-r3-w2-360e2e", "--zone=asia-southeast1-b",
                 "--command=tail -n 15 /tmp/job_bench_r3.log"], timeout=45)
    print("  Last 15 lines on VM      :\n" + (r_tail.stdout.strip() or r_tail.stderr.strip()))
else:
    print("  finops-r3-w2-360e2e is NOT running (already finished & deleted).")

print("\n=== [3/4] LOCAL ORCHESTRATOR LOG TAIL (LAST 15 LINES) ===")
for lg_name in ("rev3_live_final_wave.log", "rev3_live_orchestrator_resume.log", "rev3_live_orchestrator.log"):
    lp = DIR_R3 / lg_name
    if lp.exists():
        lines = lp.read_text("utf-8", errors="ignore").splitlines()
        print(f"  [{lg_name}] total_lines={len(lines)} | last_modified={lp.stat().st_mtime:.0f}")
        for ln in lines[-12:]:
            print("   ", ln)
        break

print("\n=== [4/4] VERIFIED REV-3 CSVs ALREADY SYNCED ON HOST ===")
for p in sorted(DIR_R3.glob("*.csv")):
    df = pd.read_csv(p)
    print(f"  [CSV] {p.name:<68} | rows={len(df):>3}")