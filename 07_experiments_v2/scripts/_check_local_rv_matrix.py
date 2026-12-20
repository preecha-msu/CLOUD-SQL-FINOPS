import csv
from collections import Counter, defaultdict
from pathlib import Path

fp = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\raw_logs_5engines_oss\telemetry_rev2_local_warm_resource_vectors.csv")
assert fp.exists(), f"Missing file: {fp}"

with fp.open("r", encoding="utf-8", errors="replace", newline="") as f:
    reader = csv.DictReader(f)
    rows = list(reader)
    cols = reader.fieldnames or []

print(f"Total rows: {len(rows)} | Columns: {cols}")
if not rows:
    raise SystemExit(0)

engines = sorted({r.get("engine", "") for r in rows})
scales = sorted({r.get("scale_rows", "") for r in rows}, key=lambda x: int(x) if x.isdigit() else 0)
modules = sorted({r.get("module", "") for r in rows})

has_rep = "rep" in cols
has_status = any(c in cols for c in ("status", "exec_status", "error"))

matrix = Counter()
status_issues = Counter()
for r in rows:
    key = (r.get("engine", ""), r.get("scale_rows", ""), r.get("module", ""))
    matrix[key] += 1
    for sc in ("status", "exec_status", "error"):
        val = (r.get(sc) or "").strip()
        if val and val.upper() not in ("OK", "SUCCESS", "COMPLETED", "0", "NONE", "NULL"):
            status_issues[(r.get("engine", ""), sc, val[:80])] += 1

expected_reps = 5
print(f"\nEngines ({len(engines)}): {engines}")
print(f"Scales  ({len(scales)}): {scales}")
print(f"Modules ({len(modules)}): {modules}\n")

missing_or_short = []
for eng in engines:
    print(f"=== ENGINE: {eng} ===")
    hdr = f"{'MODULE':<14} | " + " | ".join(f"{s:>10}" for s in scales)
    print(hdr)
    print("-" * len(hdr))
    for mod in modules:
        cells = []
        for sc in scales:
            n = matrix[(eng, sc, mod)]
            cells.append(f"{n:>10}")
            if n < expected_reps:
                missing_or_short.append((sc, eng, mod, n))
        print(f"{mod:<14} | " + " | ".join(cells))
    print()

print(f"=== CELLS WITH n < {expected_reps} (count={len(missing_or_short)}) ===")
for sc, eng, mod, n in sorted(missing_or_short):
    print(f"  scale={sc:<10} engine={eng:<12} module={mod:<12} n={n}")

if status_issues:
    print("\n=== NON-OK STATUS / ERROR VALUES ===")
    for k, v in sorted(status_issues.items()):
        print(f"  {k} -> {v}")