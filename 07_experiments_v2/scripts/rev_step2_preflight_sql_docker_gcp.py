#!/usr/bin/env python3
"""
Reviewer Revision — Step 2 (READ-ONLY PRE-EXECUTION SQL, DOCKER & GCP PREFLIGHT).
Inspects:
  1. Exact SQL of Fair M4 (PG17/MySQL/MariaDB) in phaseB_step2 to confirm why PG17 DML drops at 20% dirty.
  2. Exact SQL & MariaDB configuration in phaseC_100m_remote_worker.py (why S2 took ~9,788s / E2E 11,076s).
  3. Existing local 5-engine benchmark scripts (to reuse exact data generators & checksums for Warm 500K..50M).
  4. Local disk free space (C: and E:), active Docker containers/images, and active GCP VMs/disks/quotas.
"""
import json
import shutil
import subprocess
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SCRIPTS_DIR = V2 / "07_experiments_v2/scripts"
PAYLOAD_DIR = V2 / "07_experiments_v2/gcp_cloud_payload"

print("==========================================================================")
print(" [1] EXISTING BENCHMARK SCRIPTS IN 07_experiments_v2/scripts & tools")
print("==========================================================================")
for folder in (SCRIPTS_DIR, PAYLOAD_DIR, V2 / "tools"):
    if folder.exists():
        py_files = sorted(p.name for p in folder.glob("*.py"))
        print(f"  {folder.relative_to(V2)} ({len(py_files)} .py files):")
        for i in range(0, len(py_files), 3):
            print("    ", " | ".join(py_files[i:i+3]))

print("\n==========================================================================")
print(" [2] FAIR M4 SQL EXCERPT (phaseB_step2_run_local_fair_baselines_and_forensics.py)")
print("==========================================================================")
pb2 = SCRIPTS_DIR / "phaseB_step2_run_local_fair_baselines_and_forensics.py"
if pb2.exists():
    lines = pb2.read_text("utf-8", errors="replace").splitlines()
    for idx, ln in enumerate(lines, 1):
        if any(k in ln for k in ("INPLACE_CHUNKED", "CTAS_PLUS_PK", "DELETE FROM", "UPDATE ", "CREATE INDEX", "dirty_pct", "innodb_", "shared_buffers")):
            start = max(0, idx - 2)
            end = min(len(lines), idx + 3)
            print(f"  --- L{idx} ---")
            for j in range(start, end):
                print(f"    L{j+1:03d}: {lines[j][:115]}")

print("\n==========================================================================")
print(" [3] 100M E2E WORKER SQL & MARIADB CONFIG (phaseC_100m_remote_worker.py)")
print("==========================================================================")
pc100 = PAYLOAD_DIR / "phaseC_100m_remote_worker.py"
if pc100.exists():
    lines = pc100.read_text("utf-8", errors="replace").splitlines()
    print(f"  Total lines in phaseC_100m_remote_worker.py = {len(lines)}")
    for idx, ln in enumerate(lines, 1):
        if any(k in ln.lower() for k in ("mariadb", "sort_buffer", "alter table", "create index", "group by", "s2_", "innodb")):
            print(f"    L{idx:03d}: {ln[:118]}")

print("\n==========================================================================")
print(" [4] LOCAL DISK SPACE & DOCKER IMAGES / CONTAINERS")
print("==========================================================================")
for drv in ("C:\\", "E:\\"):
    if Path(drv).exists():
        u = shutil.disk_usage(drv)
        print(f"  Drive {drv} -> Free: {u.free / (1024**3):.2f} GiB / Total: {u.total / (1024**3):.2f} GiB")

r_img = subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}} ({{.Size}})"], capture_output=True, text=True)
print("  Docker images:\n   ", "\n    ".join(r_img.stdout.strip().splitlines()[:15]) if r_img.returncode == 0 else r_img.stderr.strip())

r_ps = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}} | {{.Image}} | {{.Status}}"], capture_output=True, text=True)
print("  Docker containers:\n   ", "\n    ".join(r_ps.stdout.strip().splitlines()[:15]) if r_ps.returncode == 0 else "NONE")

print("\n==========================================================================")
print(" [5] GCP ACTIVE RESOURCES (ZERO-ORPHAN CHECK) & BILLING ACCOUNT INFO")
print("==========================================================================")
GCLOUD = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"
PRJ = "cascade-sql-v4-msu-2026"
if Path(GCLOUD).exists():
    for label, args in [
        ("Active VMs", [GCLOUD, "compute", "instances", "list", f"--project={PRJ}"]),
        ("Active Disks", [GCLOUD, "compute", "disks", "list", f"--project={PRJ}"]),
        ("Billing Link", [GCLOUD, "billing", "projects", "describe", PRJ, "--format=json"]),
    ]:
        r = subprocess.run(args, capture_output=True, text=True)
        out = (r.stdout.strip() or r.stderr.strip())
        print(f"  {label}:\n    {out[:500]}")