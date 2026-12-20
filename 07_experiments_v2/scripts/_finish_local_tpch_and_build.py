import hashlib, shutil, subprocess, sys
from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
p3 = v2 / "07_experiments_v2/raw_logs_5engines_oss"
target_csv = p3 / "telemetry_rev_local_warm_tpch_sf1.csv"

# 1. Check if the CSV was written under raw_logs or another subfolder
found_alt = [fp for fp in (v2 / "07_experiments_v2").rglob("*tpch_sf1*.csv") if "local" in fp.name.lower() and fp != target_csv]
if not target_csv.exists() and found_alt:
    shutil.copy2(found_alt[0], target_csv)
    print(f"[FOUND] Copied {found_alt[0]} -> {target_csv.name}")

# 2. Check log lines around TPCH in rev_phase3_local_all.log
llog = p3 / "rev_phase3_local_all.log"
if llog.exists():
    tp_lines = [ln for ln in llog.read_text("utf-8", errors="replace").splitlines() if "TPCH" in ln.upper() or "SF1" in ln.upper() or "SKIP" in ln.upper()]
    print("=== [LOG LINES MATCHING TPCH / SF1 / SKIP] ===")
    for ln in tp_lines[-12:]:
        print(" ", ln[:130])

# 3. If telemetry_rev_local_warm_tpch_sf1.csv is still missing or <120 rows, run ONLY the 5-minute Warm TPC-H-derived SF=1 local suite directly!
need_run = (not target_csv.exists()) or (len(target_csv.read_text("utf-8", errors="replace").splitlines()) - 1 < 120)
if need_run:
    print("\n=== [EXECUTING 5-MINUTE LOCAL WARM TPC-H-DERIVED SF=1 SUITE (120 RUNS)] ===")
    wk_path = v2 / "07_experiments_v2/gcp_cloud_payload"
    sys.path.insert(0, str(wk_path))
    import finops_unified_warm_benchmark_worker as wk

    # Locate or generate deterministic SF=1 directory used by the worker
    lake_root = v2 / "07_experiments_v2/data_lake"
    lake_root.mkdir(parents=True, exist_ok=True)
    cpu_mod = wk.detect_cpu_model()
    print(f"  Host CPU: {cpu_mod} | Lake root: {lake_root}")

    # Inspect signature of run_warm_tpch_sf1 in worker and execute cleanly
    import inspect
    sig = inspect.signature(wk.run_warm_tpch_sf1)
    print(f"  Calling wk.run_warm_tpch_sf1{sig} ...")
    params = list(sig.parameters.keys())
    if len(params) == 5:
        wk.run_warm_tpch_sf1("LOC_WARM", "local-wsl2", cpu_mod, lake_root, target_csv)
    elif len(params) == 4:
        wk.run_warm_tpch_sf1("LOC_WARM", cpu_mod, lake_root, target_csv)
    else:
        raise RuntimeError(f"Unexpected signature: {sig}")

    wk.rm_container()
    raw_b = target_csv.read_bytes()
    sha_h = hashlib.sha256(raw_b).hexdigest()
    target_csv.with_suffix(".csv.sha256").write_text(f"{sha_h}  {target_csv.name}\n", encoding="utf-8", newline="\n")
    n_rows = len(target_csv.read_text("utf-8", errors="replace").splitlines()) - 1
    print(f"  [DONE] {target_csv.name} -> {n_rows} rows | sha256={sha_h[:16]}")

# 4. Trigger Step 17 Master Final Synthesis immediately!
print("\n=== [LAUNCHING STEP 17 MASTER FINAL SYNTHESIS & PDF COMPILATION] ===")
r17 = subprocess.run([sys.executable, str(v2 / "07_experiments_v2/scripts/rev_step17_master_final_synthesis.py")], cwd=str(v2))
sys.exit(r17.returncode)