import subprocess
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
GCLOUD = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.CMD"
PRJ = "cascade-sql-v4-msu-2026"

def run_g(args):
    r = subprocess.run([GCLOUD] + args, capture_output=True, text=True)
    return (r.stdout.strip() or r.stderr.strip())

print("=== [1] GCP Account & Project ===")
print(run_g(["config", "list"]))

print("\n=== [2] Billing Status on", PRJ, "===")
print(run_g(["billing", "projects", "describe", PRJ]))

print("\n=== [3] Compute Quotas in asia-southeast1 (CPUs, SSD_TOTAL_GB, LOCAL_SSD_TOTAL_GB) ===")
q_out = run_g(["compute", "regions", "describe", "asia-southeast1", f"--project={PRJ}", "--format=json"])
import json
try:
    qd = json.loads(q_out)
    for q in qd.get("quotas", []):
        if any(k in q["metric"] for k in ("CPUS", "SSD", "DISKS", "N2_CPUS", "N2D_CPUS", "PREEMPTIBLE")):
            print(f"  {q['metric']:<28} : usage={q['usage']} / limit={q['limit']}")
except Exception:
    print(q_out[:600])

print("\n=== [4] Existing BigQuery Billing Reconciler in Repo ===")
bq_script = V2 / "10_gcp_cloud_parity/reconcile_gcp_billing_bigquery.py"
if bq_script.exists():
    for i, ln in enumerate(bq_script.read_text(encoding="utf-8", errors="ignore").splitlines()[:45]):
        print(f"  L{i+1:>2}: {ln}")