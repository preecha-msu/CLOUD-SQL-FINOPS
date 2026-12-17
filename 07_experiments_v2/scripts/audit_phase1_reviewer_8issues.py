import collections, csv, json, re, shutil, subprocess
from pathlib import Path
import numpy as np

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ONP_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
CLD_DIR = V2 / "07_experiments_v2/raw_logs/gcp_dual_arch"
ANA_DIR = V2 / "08_analysis_and_manuscript_v2"
SUB_DIR = ANA_DIR / "ieee_tcc_submission"

print("======================================================================")
print("[AUDIT 1] TPC-H SF=10 SQL & CSV Inspection (Why PG17 Q3/Q5/Q12 = 0.09s?)")
print("======================================================================")
sf10_csv = list(csv.DictReader((ONP_DIR / "telemetry_onprem_tpch_sf10_90runs.csv").read_text(encoding="utf-8").splitlines()))
print("  SF=10 CSV columns:", list(sf10_csv[0].keys()))
for q in ["TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"]:
    sub = [r for r in sf10_csv if r["query_id"] == q and r["cache_state"] == "WARM"]
    info = " | ".join(f"{r['engine']}:{float(r['elapsed_s']):.3f}s(rows={r.get('rows_out','?')},chk={str(r.get('checksum','?'))[:12]})" for r in sub[::2])
    print(f"  [{q:<8}] {info}")

t2_script = (V2 / "07_experiments_v2/scripts/reviewer_task2_real_diagnostics_memsens_tpch10.py").read_text(encoding="utf-8")
for pat_name, pat in [("SF=10 Export/Load", r"(COPY|LOAD DATA|DELIMITER|TPCH_Q3|TPCH_Q5)")]:
    lines = [f"L{i+1}: {ln.strip()}" for i, ln in enumerate(t2_script.splitlines()) if re.search(pat, ln)]
    print("  --- Key lines in reviewer_task2_real_diagnostics_memsens_tpch10.py ---")
    for ln in lines[:28]:
        print("   ", ln[:115])

print("\n======================================================================")
print("[AUDIT 2] Table III Anomaly: DuckDB Intel N2 M3 & M4 Raw 10 Paired Reps")
print("======================================================================")
n2_core = list(csv.DictReader((CLD_DIR / "GCE_N2_INTEL_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv").read_text(encoding="utf-8").splitlines()))
rep_k = "block_rep" if "block_rep" in n2_core[0] else "rep_no"
sp_k  = "spec" if "spec" in n2_core[0] else "variant_name"
for mod in ("M3", "M4"):
    b_map = {int(r[rep_k]): float(r["elapsed_s"]) for r in n2_core if r["engine"]=="DUCKDB" and r[sp_k]==f"{mod}_BASE"}
    o_map = {int(r[rep_k]): float(r["elapsed_s"]) for r in n2_core if r["engine"]=="DUCKDB" and r[sp_k]==f"{mod}_OPT"}
    ks = sorted(set(b_map) & set(o_map))
    pairs_str = ", ".join(f"r{k}:{b_map[k]:.2f}->{o_map[k]:.2f}({b_map[k]/o_map[k]:.2f}x)" for k in ks)
    print(f"  [N2_INTEL DUCKDB {mod}] med_B={np.median(list(b_map.values())):.3f}s, med_O={np.median(list(o_map.values())):.3f}s | {pairs_str}")

print("\n======================================================================")
print("[AUDIT 3] Section 5 Prose Claims vs Table III Actual Min-Max Ranges")
print("======================================================================")
core_dir = list(csv.DictReader((ANA_DIR / "summary_rigorous_core500k_directional.csv").read_text(encoding="utf-8").splitlines()))
for mod in ["M1", "M2", "M3", "M4", "M5", "M6", "M7"]:
    onp_v = [float(r["speedup_x"]) for r in core_dir if r["env"]=="ONPREM" and r["module"]==mod]
    cld_v = [float(r["speedup_x"]) for r in core_dir if r["env"]!="ONPREM" and r["module"]==mod]
    det   = " | ".join(f"{r['engine']}={float(r['speedup_x']):.2f}x" for r in core_dir if r["env"]=="ONPREM" and r["module"]==mod)
    print(f"  [{mod}] OnPrem range={min(onp_v):.2f}x..{max(onp_v):.2f}x | Cloud max={max(cld_v):.2f}x | OnP: {det}")

print("\n======================================================================")
print("[AUDIT 4] Why DuckDB AMD N2D TPC-H SF=1 Takes ~10s Even on RF1?")
print("======================================================================")
for env_k, p_csv in [
    ("ONPREM",   ONP_DIR / "telemetry_onprem_tpch_sf1_5engines_150runs.csv"),
    ("N2_INTEL", CLD_DIR / "GCE_N2_INTEL_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv"),
    ("N2D_AMD",  CLD_DIR / "GCE_N2D_AMD_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv"),
]:
    rows = list(csv.DictReader(p_csv.read_text(encoding="utf-8").splitlines()))
    qk = "query_id" if "query_id" in rows[0] else "spec"
    dk = [r for r in rows if r["engine"] == "DUCKDB"]
    q_meds = {q: float(np.median([float(x["elapsed_s"]) for x in dk if x[qk]==q])) for q in sorted({x[qk] for x in dk})}
    print(f"  [{env_k:<8} DUCKDB TPC-H SF=1] {q_meds}")

for py_tp in sorted(V2.rglob("*tpch*.py")):
    if "task" in py_tp.name or "audit_" in py_tp.name: continue
    txt = py_tp.read_text(encoding="utf-8", errors="ignore")
    if "DUCKDB" in txt:
        print(f"  -> TPC-H Runner script: {py_tp.relative_to(V2)}")
        for i, ln in enumerate(txt.splitlines()):
            if any(k in ln for k in ("DUCKDB", "drop_caches", "RF1", "docker")):
                print(f"     L{i+1}: {ln.strip()[:110]}")
        break

print("\n======================================================================")
print("[AUDIT 5] ClickHouse M7_BASE Codec, WAL/Redo Configs & GCP CLI Readiness")
print("======================================================================")
for py_ms in sorted(V2.rglob("*multiscale*.py")) + sorted(V2.rglob("*compose*.yml")):
    txt = py_ms.read_text(encoding="utf-8", errors="ignore")
    if any(k in txt for k in ("M7_BASE", "max_wal_size", "innodb_redo_log", "innodb_log_file_size")):
        print(f"  -> Config/DDL in {py_ms.relative_to(V2)}:")
        for i, ln in enumerate(txt.splitlines()):
            if any(k in ln for k in ("M7_BASE", "M7_OPT", "CODEC", "max_wal_size", "innodb_redo", "innodb_log_file")):
                print(f"     L{i+1}: {ln.strip()[:110]}")

gcloud_bin = shutil.which("gcloud") or shutil.which("gcloud.cmd")
docker_bin = shutil.which("docker")
print(f"\n  [ENV CHECK] docker={docker_bin is not None} | gcloud={gcloud_bin}")
if gcloud_bin:
    g_acc = subprocess.run([gcloud_bin, "auth", "list", "--format=value(account)"], capture_output=True, text=True)
    g_prj = subprocess.run([gcloud_bin, "config", "get-value", "project"], capture_output=True, text=True)
    print(f"  [GCP READY] active_accounts={g_acc.stdout.strip().splitlines()} | project={g_prj.stdout.strip()}")