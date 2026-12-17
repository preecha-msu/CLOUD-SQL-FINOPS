import csv, hashlib, json, subprocess
from pathlib import Path

V2         = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]
PRJ        = "cascade-sql-v4-msu-2026"
OUT_C      = V2 / "07_experiments_v2/raw_logs/gcp_phaseC_multivm_calibration"

q = 'resource.type="gce_instance" AND (protoPayload.methodName:"compute.instances.insert" OR protoPayload.methodName:"compute.instances.delete") AND ("finops-100m-n10-zb" OR "finops-100m-n10-zc")'
r = subprocess.run(GCLOUD_INV + ["logging", "read", q, "--limit=20", "--format=json", f"--project={PRJ}"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace")

audit_entries = []
if r.returncode == 0 and r.stdout.strip():
    try:
        raw_logs = json.loads(r.stdout)
        for item in raw_logs:
            pp = item.get("protoPayload", {})
            audit_entries.append({
                "timestamp": item.get("timestamp"),
                "method": pp.get("methodName"),
                "resource": pp.get("resourceName"),
                "principal": pp.get("authenticationInfo", {}).get("principalEmail")
            })
    except Exception as e:
        audit_entries.append({"parse_error": str(e)})

(OUT_C / "gcp_audit_100m_n10.json").write_text(json.dumps(audit_entries, indent=2), encoding="utf-8")
print(f"=== [SERVER-SIDE GCE AUDIT LOGS: {len(audit_entries)} EVENTS] ===")
for ae in audit_entries:
    print(" ", ae)

print("\n=== [COMPLETE PHASE C CSV INVENTORY & SHA-256] ===")
for fp in sorted(OUT_C.glob("*.csv")):
    rows = fp.read_text("utf-8").splitlines()
    h = hashlib.sha256(fp.read_bytes()).hexdigest()[:16]
    print(f"  {fp.name:<58} | rows={max(0, len(rows)-1):>4} | sha256={h}")