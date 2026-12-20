import csv
from collections import Counter
from pathlib import Path

fp = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\raw_logs_5engines_oss\telemetry_rev2_local_warm_resource_vectors.csv")
with fp.open("r", encoding="utf-8", errors="replace", newline="") as f:
    rows = list(csv.DictReader(f))

engines = sorted({r.get("engine", "") for r in rows})
scales = sorted({r.get("tier_rows", "") for r in rows}, key=lambda x: int(x) if x.isdigit() else 0)
specs = sorted({r.get("spec", "") for r in rows})
cache_modes = sorted({r.get("cache_mode", "") for r in rows})

print(f"Rows={len(rows)} | CacheModes={cache_modes} | Scales={scales}")
cnt = Counter((r.get("engine", ""), r.get("tier_rows", ""), r.get("spec", ""), r.get("cache_mode", "")) for r in rows)

expected_reps = 5
missing = []
for eng in engines:
    print(f"\n=== {eng} ===")
    for sp in specs:
        parts = []
        for sc in scales:
            n_w = cnt[(eng, sc, sp, "WARM")]
            n_c = cnt[(eng, sc, sp, "COLD_CACHE")]
            parts.append(f"{sc}:W={n_w}/C={n_c}")
            if n_w and n_w < expected_reps:
                missing.append((eng, sc, sp, "WARM", n_w))
        print(f"  {sp:<14} " + " | ".join(parts))

print(f"\nWARM cells with 0 < n < {expected_reps}: {len(missing)}")
for item in missing:
    print(" ", item)