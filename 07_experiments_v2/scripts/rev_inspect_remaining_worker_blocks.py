#!/usr/bin/env python3
"""Read-only inspection of remaining unseen lines in finops_unified_warm_benchmark_worker.py + leftover GCP disks."""
import subprocess
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WK = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
w_lines = WK.read_text("utf-8", errors="replace").splitlines()

for title, lo, hi in [
    ("BLOCK A: L0320..L0519 (MySQL/MariaDB/CH/DuckDB start_engine & ensure_tier_files)", 319, 519),
    ("BLOCK B: L0929..L1105 (run_warm_tier_suite & 10M concurrency PG/MySQL/MariaDB)", 928, 1105),
    ("BLOCK C: L1424..L1545 (run_clickbench_10m_n10_suite)", 1423, 1545),
]:
    print(f"\n=== [{title}] ===")
    for i in range(lo, min(hi, len(w_lines))):
        print(f"L{i+1:04d}: {w_lines[i]}")

gcloud = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"
if Path(gcloud).exists():
    print("\n=== [CHECK ORPHAN GCE DISKS & BUCKETS] ===")
    r_d = subprocess.run([gcloud, "compute", "disks", "list", "--project=cascade-sql-v4-msu-2026"], capture_output=True, text=True)
    print("Disks:", r_d.stdout.strip() or "(0 disks)")
    r_b = subprocess.run([gcloud, "storage", "buckets", "list", "--project=cascade-sql-v4-msu-2026", "--format=value(name)"], capture_output=True, text=True)
    print("Buckets:", r_b.stdout.strip() or "(0 buckets)")