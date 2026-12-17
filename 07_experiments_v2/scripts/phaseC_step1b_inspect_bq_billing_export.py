import json, subprocess
from pathlib import Path

SDK_ROOT = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BQ_CMD   = str(SDK_ROOT / "bin/bq.cmd")
PRJ      = "cascade-sql-v4-msu-2026"

def bq(args):
    return subprocess.run([BQ_CMD] + args, capture_output=True, text=True, encoding="utf-8", errors="replace")

print("=== [1] Tables inside finops_billing_export ===")
r_ls = bq(["ls", "--format=prettyjson", f"{PRJ}:finops_billing_export"])
print(r_ls.stdout.strip() or r_ls.stderr.strip())

if r_ls.returncode == 0 and r_ls.stdout.strip().startswith("["):
    tbls = json.loads(r_ls.stdout)
    for t in tbls:
        tid = t["tableReference"]["tableId"]
        full_t = f"`{PRJ}.finops_billing_export.{tid}`"
        print(f"\n=== [2] Querying SKU summary from {full_t} ===")
        q = (
            f"SELECT service.description AS svc, sku.description AS sku, "
            f"currency, ROUND(SUM(cost), 4) AS gross_cost, "
            f"ROUND(SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c), 0)), 4) AS credits, "
            f"ROUND(SUM(usage.amount_in_pricing_units), 4) AS usage_amt, usage.pricing_unit AS unit, "
            f"MIN(usage_start_time) AS first_utc, MAX(usage_end_time) AS last_utc "
            f"FROM {full_t} GROUP BY 1, 2, 3, 7 ORDER BY gross_cost DESC LIMIT 25"
        )
        rq = bq(["query", "--use_legacy_sql=false", "--format=pretty", f"--project_id={PRJ}", q])
        print(rq.stdout.strip() or rq.stderr.strip()[:600])