import collections
import csv
import hashlib
import pathlib
import re
import subprocess
import sys

V2 = pathlib.Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
V1 = pathlib.Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS")
ONP_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
TASK2_SCRIPT = V2 / "07_experiments_v2/scripts/reviewer_task2_real_diagnostics_memsens_tpch10.py"
SF10_CSV = ONP_DIR / "telemetry_onprem_tpch_sf10_90runs.csv"

# 1. Patch Task 2 script safely and finish remaining 36/90 SF=10 runs if < 90
sf10_cnt = 0
if SF10_CSV.exists():
    sf10_cnt = max(0, sum(1 for ln in SF10_CSV.read_text(encoding="utf-8").splitlines() if ln.strip()) - 1)

print(f"=== [1/3] Checking Suite 2C (TPC-H SF=10 ~60M Rows) Progress: {sf10_cnt}/90 ===", flush=True)
if sf10_cnt < 90:
    txt = TASK2_SCRIPT.read_text(encoding="utf-8")
    txt = re.sub(r"VARCHAR\(\d+\)", "VARCHAR(200)", txt)
    txt = re.sub(r"CHAR\(\d+\)", "CHAR(4)", txt)
    txt = re.sub(r"SET SESSION sql_mode\s*=\s*'+", "SET SESSION sql_mode=''", txt)
    if "SET SESSION sql_mode=''" not in txt:
        txt = txt.replace(
            "CREATE DATABASE tpch; USE tpch;",
            "CREATE DATABASE IF NOT EXISTS tpch; USE tpch; SET SESSION sql_mode='';"
        )
    TASK2_SCRIPT.write_text(txt, encoding="utf-8")
    print("  -> Patched DDL & sql_mode cleanly. Resuming remaining TPC-H SF=10 runs...", flush=True)
    rc = subprocess.call([sys.executable, str(TASK2_SCRIPT)])
    if rc != 0:
        sys.exit(rc)

# 2. Verify all 3 Task-2 empirical CSVs
print("\n=== [2/3] Verifying Task 2 Real Execution Artifacts & SHA-256 ===", flush=True)
t2_files = [
    ONP_DIR / "telemetry_onprem_rootcause_diagnostics.csv",
    ONP_DIR / "telemetry_onprem_memory_sensitivity_180runs.csv",
    ONP_DIR / "telemetry_onprem_tpch_sf10_90runs.csv",
]
for fp in t2_files:
    if fp.exists():
        rows = list(csv.DictReader(fp.read_text(encoding="utf-8").splitlines()))
        sha = hashlib.sha256(fp.read_bytes()).hexdigest()[:16]
        print(f"  [OK] {fp.name:<50} | rows={len(rows):>3} | sha256={sha}", flush=True)
    else:
        print(f"  [MISSING] {fp}", flush=True)

# 3. Discover & Cross-Audit ALL On-Premise 100M & Live Google Cloud 100M Datasets
print("\n=== [3/3] Auditing All On-Premise 100M & Live Cloud 100M Datasets ===", flush=True)
candidates = []
for root in (V2, V1):
    if not root.exists():
        continue
    for p in root.rglob("*.csv"):
        nm = p.name.lower()
        if any(k in nm for k in ("ultrascale", "multiscale", "gcp_core", "100m")):
            if "summary" not in nm and "pareto" not in nm:
                candidates.append(p)

for fp in sorted(set(candidates)):
    raw = fp.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()[:16]
    rows = list(csv.DictReader(raw.decode("utf-8", errors="replace").splitlines()))
    if not rows:
        continue
    cols = list(rows[0].keys())
    t_col = next((c for c in ("tier_rows", "scale_rows", "rows_in") if c in cols), None)
    tiers = sorted({int(r[t_col]) for r in rows if r.get(t_col, "").isdigit()}) if t_col else []
    n_100m = sum(1 for r in rows if t_col and r.get(t_col) == "100000000")
    engs = sorted({r.get("engine", "") for r in rows})
    print(f"  -> {fp}", flush=True)
    print(f"     total_rows={len(rows):>4} | 100M_rows={n_100m:>3} | engines={engs} | tiers={tiers} | sha256={sha}", flush=True)
    if n_100m > 0:
        sp_col = next((c for c in ("spec", "workload", "module") if c in cols), None)
        el_col = next((c for c in ("elapsed_s", "wall_s") if c in cols), None)
        if sp_col and el_col:
            grp = collections.defaultdict(list)
            for r in rows:
                if r.get(t_col) == "100000000":
                    grp[(r[sp_col], r["engine"])].append(float(r[el_col]))
            for sp in sorted({k[0] for k in grp}):
                vals = []
                for e in sorted({k[1] for k in grp if k[0] == sp}):
                    vs = sorted(grp[(sp, e)])
                    med = vs[len(vs)//2]
                    vals.append(f"{e}={med:.2f}s(n={len(vs)})")
                print(f"       [100M {sp:<10}] " + " | ".join(vals), flush=True)