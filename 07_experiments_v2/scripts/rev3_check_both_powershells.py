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
    return subprocess.run(
        INV + args + [f"--project={PROJECT}", "--quiet"],
        capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace"
    )

print("=== [1/4] LOCAL WINDOWS PYTHON ORCHESTRATOR PROCESSES (BOTH POWERSHELLS) ===")
ps_cmd = (
    "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
    "Where-Object { $_.CommandLine -match 'rev3_' } | "
    "Select-Object ProcessId, CreationDate, CommandLine | Format-List"
)
r_ps = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd],
                      capture_output=True, text=True, encoding="utf-8", errors="replace")
print(r_ps.stdout.strip() or "  (No local rev3_*.py python processes running — check [4/4] if all jobs finished!)")

print("\n=== [2/4] ACTIVE GCE VMs & DISKS ON GCP RIGHT NOW ===")
r_vm = gc(["compute", "instances", "list", "--format=table(name,zone.basename(),machineType.basename(),status,creationTimestamp)"])
vm_txt = r_vm.stdout.strip()
print(vm_txt or "  (0 active VMs — all VMs have completed and reaped!)")

r_dk = gc(["compute", "disks", "list", "--filter=name~'finops-r3'", "--format=table(name,zone.basename(),sizeGb,type.basename(),status)"])
print(r_dk.stdout.strip() or "  (0 active finops-r3 disks)")

print("\n=== [3/4] LIVE HEALTH & LOG TAIL INSIDE BOTH VMs (W1A & W2) ===")
TARGETS = [
    ("PS-Window #1 (W2 360G S2 + 100M E2E)", "finops-r3-w2-360e2e", "asia-southeast1-b"),
    ("PS-Window #2 (W1A SF=10 Parquet + Forensics)", "finops-r3-w1a-ctl", "asia-southeast1-c"),
]

for label, vm, zone in TARGETS:
    print(f"\n--- {label} | {vm} ({zone}) ---")
    if vm not in vm_txt:
        print(f"  [STATUS] {vm} is NOT active on GCE (either already finished & reaped, or not started).")
        continue

    r_cont = gc(["compute", "ssh", vm, f"--zone={zone}", "--command=sudo docker stats --no-stream"], timeout=45)
    print("  [Docker CPU / RAM / Block I/O]:")
    for ln in (r_cont.stdout.strip() or r_cont.stderr.strip()).splitlines():
        print("   ", ln)

    r_df = gc(["compute", "ssh", vm, f"--zone={zone}", "--command=df -h /mnt/pd_ssd"], timeout=45)
    print("  [Disk Space /mnt/pd_ssd]:")
    for ln in (r_df.stdout.strip() or r_df.stderr.strip()).splitlines():
        print("   ", ln)

    r_rc = gc(["compute", "ssh", vm, f"--zone={zone}", "--command=head -n 1 /tmp/job_boot_r3.rc /tmp/job_bench_r3.rc 2>/dev/null || true"], timeout=35)
    if r_rc.stdout.strip():
        print("  [Job RC files]:", r_rc.stdout.strip().replace("\n", " | "))

    r_log = gc(["compute", "ssh", vm, f"--zone={zone}", "--command=tail -n 18 /tmp/job_bench_r3.log 2>/dev/null || tail -n 12 /tmp/job_boot_r3.log"], timeout=45)
    print("  [Latest 18 Log Lines on VM]:")
    for ln in (r_log.stdout.strip() or r_log.stderr.strip()).splitlines():
        print("   ", ln)

print("\n=== [4/4] REV-3 ARTIFACT COMPLETION CHECKLIST ON HOST ===")
EXPECTED = [
    ("B1.1 MySQL DDL Threads (20 runs)",      "telemetry_rev3_cloud_mysql_ddl_threads_2m_N2D_W1A_CTL.csv", 20),
    ("B1.2 DuckDB SF=10 Parquet Build (3 r)", "telemetry_rev3_cloud_duckdb_sf10_parquet_build_N2D_W1A_CTL.csv", 3),
    ("B1.3 MariaDB/MySQL SF=10 Q6/Q12 (24 r)","telemetry_rev3_cloud_mariadb_mysql_sf10_q6_q12_forensics_N2D_W1A_CTL.csv", 24),
    ("B1.3 EXPLAIN FORMAT=JSON Plans",        "explain_rev3_cloud_mariadb_mysql_sf10_q6_q12_N2D_W1A_CTL.json", 1),
    ("B2a  Disk Throttle 150G PD-SSD (8 r)",  "telemetry_rev3_cloud_disk_throttle_PD_SSD_150G_N2D_W1B_150NV.csv", 8),
    ("B2a  Disk Throttle 375G NVMe (8 r)",    "telemetry_rev3_cloud_disk_throttle_LOCAL_NVME_375G_N2D_W1B_150NV.csv", 8),
    ("B2b  Disk Throttle 360G PD-SSD (8 r)",  "telemetry_rev3_cloud_disk_throttle_PD_SSD_360G_N2D_W2_360E2E.csv", 8),
    ("B3   100M E2E Tuned vs Uniform (15 r)", "telemetry_rev3_cloud_100m_e2e_enginetuned_vs_uniform_N2D_W2_360E2E.csv", 15),
]
for title, fname, target_n in EXPECTED:
    fp = DIR_R3 / fname
    if not fp.exists():
        print(f"  [PENDING ] {title:<39} -> {fname} (not synced yet)")
    elif fp.suffix == ".csv":
        n_r = len(pd.read_csv(fp))
        tag = "DONE 100%" if n_r >= target_n else f"IN-PROG {n_r}/{target_n}"
        print(f"  [{tag:<9}] {title:<39} -> {n_r}/{target_n} rows ({fp.stat().st_size:,} B)")
    else:
        print(f"  [DONE 100%] {title:<39} -> {fp.stat().st_size:,} B")