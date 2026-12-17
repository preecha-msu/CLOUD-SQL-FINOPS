import json, subprocess, urllib.request, urllib.error
from pathlib import Path

SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]
PRJ        = "cascade-sql-v4-msu-2026"

tok_r = subprocess.run(GCLOUD_INV + ["auth", "print-access-token", "--quiet"], capture_output=True, text=True)
if tok_r.returncode != 0:
    raise RuntimeError(f"Failed to get OAuth token: {tok_r.stderr}")
TOKEN = tok_r.stdout.strip()

def api_json(url, method="GET", payload=None):
    headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode("utf-8", errors="replace")[:500]}

print("=== [1] Direct BigQuery REST Check on finops_billing_export ===")
st_bq, res_bq = api_json(f"https://bigquery.googleapis.com/bigquery/v2/projects/{PRJ}/datasets/finops_billing_export/tables")
tables = res_bq.get("tables", [])
print(f"  HTTP {st_bq} | Tables count = {len(tables)}")
for t in tables:
    tid = t["tableReference"]["tableId"]
    print(f"    -> Found BQ table: {tid}")
    q_sql = (
        f"SELECT service.description AS svc, sku.description AS sku, currency, "
        f"ROUND(SUM(cost), 4) AS gross_cost, ROUND(SUM(usage.amount_in_pricing_units), 4) AS usage_amt, "
        f"usage.pricing_unit AS unit FROM `{PRJ}.finops_billing_export.{tid}` "
        f"GROUP BY 1, 2, 3, 6 ORDER BY gross_cost DESC LIMIT 20"
    )
    st_q, res_q = api_json(
        f"https://bigquery.googleapis.com/bigquery/v2/projects/{PRJ}/queries",
        method="POST",
        payload={"query": q_sql, "useLegacySql": False}
    )
    print(f"    -> Query HTTP {st_q}: rows={res_q.get('totalRows', '0')}")
    for row in res_q.get("rows", [])[:15]:
        vals = [f.get("v") for f in row.get("f", [])]
        print("      ", vals)

print("\n=== [2] GCP Cloud Audit Logs: Server-Verified GCE VM & Disk Lifecycle Events ===")
log_body = {
    "resourceNames": [f"projects/{PRJ}"],
    "filter": (
        'logName="projects/' + PRJ + '/logs/cloudaudit.googleapis.com%2Factivity" AND '
        'protoPayload.methodName:("v1.compute.instances.insert" OR "v1.compute.instances.delete" '
        'OR "v1.compute.disks.insert" OR "v1.compute.disks.delete")'
    ),
    "orderBy": "timestamp desc",
    "pageSize": 30
}
st_lg, res_lg = api_json("https://logging.googleapis.com/v2/entries:list", method="POST", payload=log_body)
entries = res_lg.get("entries", [])
print(f"  HTTP {st_lg} | Recent GCE lifecycle audit entries retrieved = {len(entries)}")
for ent in entries[:16]:
    ts   = ent.get("timestamp", "")
    pp   = ent.get("protoPayload", {})
    meth = pp.get("methodName", "")
    rn   = pp.get("resourceName", "").split("/")[-1]
    op_f = ent.get("operation", {}).get("first", False)
    op_l = ent.get("operation", {}).get("last", False)
    print(f"    {ts:<26} | {meth:<30} | {rn:<34} | first={str(op_f):<5} last={str(op_l)}")