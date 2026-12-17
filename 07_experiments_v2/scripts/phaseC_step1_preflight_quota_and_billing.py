import json, subprocess
from pathlib import Path

SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]
PRJ = "cascade-sql-v4-msu-2026"

def gc(args):
    return subprocess.run(GCLOUD_INV + args + [f"--project={PRJ}", "--quiet"], capture_output=True, text=True)

print("=== [1] Active VMs & Disks (Must be empty before Phase C) ===")
print("  VMs  :", gc(["compute", "instances", "list", "--format=value(name,zone,status)"]).stdout.strip() or "NONE (Clean)")
print("  Disks:", gc(["compute", "disks", "list", "--format=value(name,zone,sizeGb)"]).stdout.strip() or "NONE (Clean)")

print("\n=== [2] Regional Quota in asia-southeast1 (Checking CPUs & SSD_TOTAL_GB for 4 parallel VMs) ===")
r_reg = gc(["compute", "regions", "describe", "asia-southeast1", "--format=json"])
if r_reg.returncode == 0:
    q_list = json.loads(r_reg.stdout).get("quotas", [])
    for q in q_list:
        if q.get("metric") in ("CPUS", "N2_CPUS", "N2D_CPUS", "E2_CPUS", "SSD_TOTAL_GB", "DISKS_TOTAL_GB", "IN_USE_ADDRESSES"):
            print(f"  {q['metric']:<18}: usage={q['usage']} / limit={q['limit']}")
else:
    print("  Quota query error:", r_reg.stderr[:300])

print("\n=== [3] GCP Billing Account & Cost Export Inspection ===")
r_bp = gc(["billing", "projects", "describe", PRJ, "--format=json"])
print("  Project Billing:", r_bp.stdout.strip() or r_bp.stderr.strip()[:300])
if r_bp.returncode == 0:
    ba = json.loads(r_bp.stdout).get("billingAccountName", "")
    if ba:
        r_ba = subprocess.run(GCLOUD_INV + ["billing", "accounts", "describe", ba, "--format=json", "--quiet"], capture_output=True, text=True)
        print("  Account Details:", r_ba.stdout.strip() or r_ba.stderr.strip()[:300])
r_bq = subprocess.run(GCLOUD_INV + ["bq", "datasets", "list", f"--project={PRJ}", "--format=json", "--quiet"], capture_output=True, text=True)
if r_bq.returncode != 0:
    # Try bq CLI directly if installed in Cloud SDK
    bq_cmd = SDK_ROOT / "bin/bq.cmd"
    if bq_cmd.exists():
        r_bq2 = subprocess.run([str(bq_cmd), "ls", f"--project_id={PRJ}"], capture_output=True, text=True)
        print("  BigQuery Datasets:", r_bq2.stdout.strip() or r_bq2.stderr.strip()[:300])