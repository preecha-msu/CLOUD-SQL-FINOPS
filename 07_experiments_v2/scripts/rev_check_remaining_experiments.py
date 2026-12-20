#!/usr/bin/env python3
"""Read-only diagnostic of remaining Phase 3 & Phase 4 experiments, Worker functions, disk space, Docker, and BigQuery export."""
import ast, shutil, subprocess
from pathlib import Path
import pandas as pd

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
P4 = V2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"
WK = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"

print("=== [1] DISK FREE SPACE & DOCKER DAEMON ===")
for drv in ("C:\\", "E:\\"):
    if Path(drv).exists():
        u = shutil.disk_usage(drv)
        print(f"  Drive {drv:<3} : Free = {u.free / (1024**3):6.2f} GiB / Total = {u.total / (1024**3):6.2f} GiB")
r_dk = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}} | CPUs={{.NCPU}} | Mem={{.MemTotal}}"], capture_output=True, text=True)
print("  Docker    :", r_dk.stdout.strip() if r_dk.returncode == 0 else f"NOT RUNNING ({r_dk.stderr.strip()[:80]})")

print("\n=== [2] FUNCTIONS & MODES CURRENTLY IN finops_unified_warm_benchmark_worker.py ===")
if WK.exists():
    src = WK.read_text("utf-8", errors="replace")
    tree = ast.parse(src, filename=str(WK))
    funcs = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    print("  Functions :", funcs)
    for ln in src.splitlines():
        if "--mode" in ln or "choices=" in ln:
            print("  ArgLine   :", ln.strip())
else:
    print("  [MISSING] Worker script not found at", WK)

print("\n=== [3] COVERAGE INSIDE SYNCED CLOUD WARM_DAEMON CSVs ===")
for fp in sorted(P4.glob("telemetry_rev_cloud_warm_daemon_*.csv")):
    df = pd.read_csv(fp)
    print(f"  File: {fp.name} (rows={len(df)})")
    piv = df.pivot_table(index=["tier_rows", "spec"], columns="engine", values="elapsed_s", aggfunc="count", fill_value=0)
    print(piv.to_string())

print("\n=== [4] LOCAL PHASE 3 OUTPUT LOGS CHECK ===")
loc_rev_dirs = list((V2 / "07_experiments_v2").rglob("*rev*local*")) + list((V2 / "07_experiments_v2").rglob("*warm*local*"))
print("  Existing local rev/warm files:", [str(p.relative_to(V2)) for p in loc_rev_dirs])

print("\n=== [5] BIGQUERY finops_billing_export TABLE CHECK ===")
bq_cmd = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\bq.cmd"
if Path(bq_cmd).exists():
    r_bq = subprocess.run([bq_cmd, "ls", "--project_id=cascade-sql-v4-msu-2026", "finops_billing_export"], capture_output=True, text=True)
    out = (r_bq.stdout + " " + r_bq.stderr).strip()
    print("  bq ls finops_billing_export ->", out if out else "(0 tables found)")