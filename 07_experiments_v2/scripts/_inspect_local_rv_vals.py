import csv
from collections import Counter
from pathlib import Path

fp = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\raw_logs_5engines_oss\telemetry_rev2_local_warm_resource_vectors.csv")
with fp.open("r", encoding="utf-8", errors="replace", newline="") as f:
    rows = list(csv.DictReader(f))

print("Total rows:", len(rows))
for col in ("engine", "cache_mode", "tier_rows", "spec", "env", "cpu_model"):
    vals = Counter((r.get(col) or "").strip() for r in rows)
    print(f"\n[{col}] -> {dict(sorted(vals.items()))}")