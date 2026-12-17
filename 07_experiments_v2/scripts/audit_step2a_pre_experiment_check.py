import shutil, subprocess
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")

print("=== [1] Exact Lines L525-L640 of reviewer_task2_real_diagnostics_memsens_tpch10.py ===")
t2_lines = (V2 / "07_experiments_v2/scripts/reviewer_task2_real_diagnostics_memsens_tpch10.py").read_text(encoding="utf-8").splitlines()
for idx in range(524, min(645, len(t2_lines))):
    print(f"  L{idx+1:>3}: {t2_lines[idx]}")

print("\n=== [2] Exact DuckDB Execution Lines L320-L370 in step_c1_3_tpch_sf1_out_of_sample.py ===")
tp_lines = (V2 / "07_experiments_v2/scripts/step_c1_3_tpch_sf1_out_of_sample.py").read_text(encoding="utf-8").splitlines()
for idx in range(319, min(375, len(tp_lines))):
    print(f"  L{idx+1:>3}: {tp_lines[idx]}")

print("\n=== [3] Local Disk Free Space & GCP Compute/Billing Readiness ===")
tot, used, free = shutil.disk_usage(str(V2))
print(f"  Drive E: Free = {free/(1024**3):.2f} GiB / Total = {tot/(1024**3):.2f} GiB")

gcloud = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.CMD"
if Path(gcloud).exists():
    b_chk = subprocess.run([gcloud, "billing", "projects", "describe", "cascade-sql-v4-msu-2026", "--format=value(billingEnabled,billingAccountName)"], capture_output=True, text=True)
    vms   = subprocess.run([gcloud, "compute", "instances", "list", "--project=cascade-sql-v4-msu-2026", "--format=table(name,zone,status)"], capture_output=True, text=True)
    bq_f  = list(V2.rglob("*billing*"))
    print("  GCP Billing Enabled:", b_chk.stdout.strip() or b_chk.stderr.strip())
    print("  Active GCE VMs:\n   ", (vms.stdout.strip() or "(none)"))
    print("  Repo Billing Scripts:", [str(p.relative_to(V2)) for p in bq_f])