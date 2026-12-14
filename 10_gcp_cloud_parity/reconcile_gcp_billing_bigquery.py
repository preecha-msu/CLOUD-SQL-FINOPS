#!/usr/bin/env python3
"""Reconciles Analytical FinOps Cost Equation C(w,e) Against Actual GCP BigQuery Billing Export."""
import argparse, csv, json
from pathlib import Path
from google.cloud import bigquery

ap = argparse.ArgumentParser()
ap.add_argument("--bq-table", required=True, help="e.g. myproj.billing_export.gcp_billing_export_resource_v1_XXXXXX")
ap.add_argument("--out-json", default="gcp_billing_reconciliation_report.json")
args = ap.parse_args()

client = bigquery.Client()
sql = f"""
SELECT
  labels.value AS finops_arch,
  sku.id AS sku_id,
  sku.description AS sku_desc,
  SUM(usage.amount_in_pricing_units) AS usage_units,
  usage.pricing_unit AS pricing_unit,
  SUM(cost) + SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c), 0)) AS net_billed_usd,
  SUM(cost) AS list_cost_usd
FROM `{args.bq_table}`, UNNEST(labels) AS labels
WHERE labels.key = 'finops_arch'
  AND EXISTS (SELECT 1 FROM UNNEST(labels) l2 WHERE l2.key = 'finops_exp' AND l2.value = 'plsql_finops_v2_oss5')
GROUP BY 1, 2, 3, 5
ORDER BY 1, list_cost_usd DESC
"""
rows = [dict(r) for r in client.query(sql).result()]
Path(args.out_json).write_text(json.dumps({"line_items": rows}, indent=2, default=str), encoding="utf-8")
print(f"[OK] Exported {len(rows)} actual GCP SKU billing rows -> {args.out_json}")
