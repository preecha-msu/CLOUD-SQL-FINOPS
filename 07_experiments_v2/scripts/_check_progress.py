import csv, datetime, shutil, subprocess
from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")

print("=== [1] DISK FREE SPACE ===")
for drv in ("C:/", "E:/"):
    if Path(drv).exists():
        u = shutil.disk_usage(drv)
        print(f"  {drv:<4} Free = {u.free / (1024**3):6.2f} GiB / {u.total / (1024**3):6.2f} GiB")

for label, d in [
    ("LOCAL PHASE 3 CSVs", v2 / "07_experiments_v2/raw_logs_5engines_oss"),
    ("CLOUD PHASE 4 CSVs", v2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"),
]:
    print(f"\n=== [2] {label} ===")
    files = sorted(d.glob("telemetry_rev_*.csv"))
    if not files:
        print("  (no telemetry_rev_*.csv files written yet)")
    for fp in files:
        with fp.open("r", encoding="utf-8", errors="replace") as f:
            n = sum(1 for _ in csv.DictReader(f))
        ts = datetime.datetime.fromtimestamp(fp.stat().st_mtime).strftime("%H:%M:%S")
        print(f"  {fp.name:<56} | rows={n:>5} | updated={ts}")

for tag, lp in [
    ("LOCAL LOG TAIL", v2 / "07_experiments_v2/raw_logs_5engines_oss/rev_phase3_local_all.log"),
    ("CLOUD LOG TAIL", v2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_orchestrator_resume.log"),
]:
    print(f"\n=== [3] {tag} ===")
    if lp.exists():
        lines = lp.read_text("utf-8", errors="replace").splitlines()
        for ln in lines[-8:]:
            print(" ", ln[:125])
    else:
        print("  (log file not created yet)")

gcloud = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd")
if gcloud.exists():
    r = subprocess.run([str(gcloud), "compute", "instances", "list", "--project=cascade-sql-v4-msu-2026"],
                       capture_output=True, text=True, errors="replace")
    print("\n=== [4] ACTIVE GCE VMs ===")
    print(r.stdout.strip() or "  (0 active GCE VMs)")