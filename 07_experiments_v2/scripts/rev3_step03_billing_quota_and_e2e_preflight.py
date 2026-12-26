import json, subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"

print("=== [1/3] QUERYING REAL BIGQUERY CLOUD BILLING EXPORT (finops_billing_export) ===")
r_ls = subprocess.run(["bq.cmd", "ls", "--format=json", "cascade-sql-v4-msu-2026:finops_billing_export"],
                      capture_output=True, text=True, encoding="utf-8", errors="ignore")
print("  Tables in finops_billing_export:", r_ls.stdout.strip() or r_ls.stderr.strip())

try:
    tbls = json.loads(r_ls.stdout) if r_ls.stdout.strip().startswith("[") else []
    for t in tbls:
        tid = t["tableReference"]["tableId"]
        fq = f"`cascade-sql-v4-msu-2026.finops_billing_export.{tid}`"
        sql = (
            f"SELECT service.description AS svc, sku.description AS sku, "
            f"ROUND(SUM(cost), 4) AS gross_cost, "
            f"ROUND(SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c), 0)), 4) AS credits, "
            f"ANY_VALUE(currency) AS curr, ROUND(ANY_VALUE(currency_conversion_rate), 4) AS fx_to_curr, "
            f"COUNT(*) AS rows_n, MIN(usage_start_time) AS min_t, MAX(usage_end_time) AS max_t "
            f"FROM {fq} WHERE project.id = 'cascade-sql-v4-msu-2026' "
            f"GROUP BY svc, sku ORDER BY gross_cost DESC LIMIT 25"
        )
        rq = subprocess.run(["bq.cmd", "query", "--use_legacy_sql=false", "--format=prettyjson", sql],
                            capture_output=True, text=True, encoding="utf-8", errors="ignore")
        print(f"\n  [BQ EXPORT SUMMARY: {tid}]\n{(rq.stdout.strip() or rq.stderr.strip())[:3500]}")
except Exception as e:
    print("  [BQ PARSE INFO]:", e)

print("\n=== [2/3] CHECKING EXACT GCE QUOTAS IN asia-southeast1 (N2D_CPUS, SSD_TOTAL_GB, LOCAL_SSD_TOTAL_GB) ===")
rq_reg = subprocess.run(["gcloud.cmd", "compute", "regions", "describe", "asia-southeast1", "--format=json"],
                        capture_output=True, text=True, encoding="utf-8", errors="ignore")
if rq_reg.returncode == 0:
    reg = json.loads(rq_reg.stdout)
    want = {"CPUS", "N2_CPUS", "N2D_CPUS", "E2_CPUS", "DISKS_TOTAL_GB", "SSD_TOTAL_GB", "LOCAL_SSD_TOTAL_GB", "IN_USE_ADDRESSES"}
    for q in reg.get("quotas", []):
        if q.get("metric") in want:
            print(f"  {q['metric']:<22}: usage={q['usage']} / limit={q['limit']} (avail={q['limit'] - q['usage']})")
else:
    print("  [QUOTA ERR]:", rq_reg.stderr[:500])

print("\n=== [3/3] LOCATING EXACT 100M 4-STAGE E2E PIPELINE WORKER SQL & MariaDB SF=10 SQL ===")
for cand in sorted(EXP.rglob("*.py")):
    if "_archived" in str(cand):
        continue
    txt = cand.read_text("utf-8", errors="ignore")
    if "s2_cleanse_idx_s" in txt or "241513588276" in txt or "TPCH_Q12" in txt:
        print(f"  [HIT] {cand.relative_to(EXP)} ({cand.stat().st_size:,} B)")
        for idx, ln in enumerate(txt.splitlines(), 1):
            if any(k in ln for k in ("s1_load_s", "s2_cleanse_idx_s", "shared_buffers", "TPCH_Q6", "TPCH_Q12", "MARIADB123")):
                print(f"    L{idx:04d}: {ln.strip()[:120]}")