#!/usr/bin/env python3
"""Read-only inspection of Worker L1..L520, L930..L1357, L1610..L1682, GCE orchestrator, and active GCP VMs."""
import subprocess
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WK = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
ORCH = V2 / "07_experiments_v2/scripts/rev_step5b_gce_multi_instance_orchestrator.py"

w_lines = WK.read_text("utf-8", errors="replace").splitlines()
print("=== [1] WORKER L0070..L0320 (duck_rpc, start_engine, timeouts) ===")
for i in range(69, min(320, len(w_lines))):
    print(f"L{i+1:04d}: {w_lines[i]}")

print("\n=== [2] WORKER L1100..L1357 (10M concurrency & warm TPC-H SF=1) & L1610..L1682 (tuned MariaDB 100M) ===")
for i in list(range(1099, min(1357, len(w_lines)))) + list(range(1609, min(1682, len(w_lines)))):
    print(f"L{i+1:04d}: {w_lines[i]}")

if ORCH.exists():
    print("\n=== [3] ORCHESTRATOR (rev_step5b_gce_multi_instance_orchestrator.py) ===")
    for i, ln in enumerate(ORCH.read_text("utf-8", errors="replace").splitlines(), 1):
        print(f"L{i:04d}: {ln}")

print("\n=== [4] CURRENT LIVE GCE INSTANCES & LOG FILES ===")
gcloud = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"
if Path(gcloud).exists():
    r = subprocess.run([gcloud, "compute", "instances", "list", "--project=cascade-sql-v4-msu-2026"], capture_output=True, text=True)
    print(r.stdout.strip() or "(0 active GCE instances)")
for lg in sorted((V2 / "07_experiments_v2").rglob("*.log")):
    if "phase4" in str(lg).lower() or "rev" in lg.name.lower():
        print("  Found local log:", lg.relative_to(V2), f"({lg.stat().st_size:,} B)")