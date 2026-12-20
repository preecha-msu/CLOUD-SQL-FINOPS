import csv, subprocess
from pathlib import Path
import pandas as pd

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
p3 = v2 / "07_experiments_v2/raw_logs_5engines_oss"
p4 = v2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"

print("=== [1] RUNNING DOCKER CONTAINERS & PYTHON WORKER PROCESSES ===")
r_dk = subprocess.run(["docker", "ps", "--format", "{{.Names}} | {{.Image}} | {{.Status}}"], capture_output=True, text=True)
print("  Docker ps :", r_dk.stdout.strip() or "(0 active containers)")
r_py = subprocess.run(["powershell", "-NoProfile", "-Command",
    "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Select-Object ProcessId,CommandLine | Format-List"],
    capture_output=True, text=True)
for ln in r_py.stdout.splitlines():
    if ln.strip():
        print(" ", ln.strip()[:135])

print("\n=== [2] WARM_DAEMON COVERAGE AT 50M (LOCAL vs N2_ZB_1 vs N2D_ZB_1) ===")
for lbl, fp in [
    ("LOC_WARM", p3 / "telemetry_rev_local_warm_daemon_multiscale.csv"),
    ("N2_ZB_1 ", p4 / "telemetry_rev_cloud_warm_daemon_N2_ZB_1.csv"),
    ("N2D_ZB_1", p4 / "telemetry_rev_cloud_warm_daemon_N2D_ZB_1.csv"),
]:
    if fp.exists():
        df = pd.read_csv(fp)
        print(f"  {lbl} total={len(df)} | by tier:", df.groupby("tier_rows")["elapsed_s"].count().to_dict())
        df50 = df[df["tier_rows"] == 50_000_000]
        if not df50.empty:
            print("    50M by engine:", df50.groupby("engine")["elapsed_s"].count().to_dict())

print("\n=== [3] NEW CLOUD 10M & 100M FULL-DDL M4 RESULTS & GCS PARQUET SUMMARY ===")
m4_p = p4 / "telemetry_rev_cloud_fullddl_m4_10m_100m_N2D_ZC_1.csv"
if m4_p.exists():
    print(pd.read_csv(m4_p)[["scale_rows", "pattern", "data_phase_s", "index_analyze_s", "total_elapsed_s", "wal_redo_mib", "checksum"]].to_string(index=False))

gcs_dfs = [pd.read_csv(f) for f in sorted(p4.glob("telemetry_rev_cloud_gcs_parquet_10m_*.csv"))]
if gcs_dfs:
    gdf = pd.concat(gcs_dfs, ignore_index=True)
    print("\n  GCS Parquet medians by VM:")
    print(gdf.groupby(["vm_tag", "zone"])[["parquet_zstd_mib", "gcs_upload_s", "gcs_fetch_s", "duckdb_scan_after_fetch_s", "gcs_total_cold_query_s", "pd_parquet_direct_scan_s"]].median().to_string())

print("\n=== [4] CLOUD ORCHESTRATOR LOG ERRORS / WARNINGS / LAST 25 LINES ===")
clog = v2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_orchestrator_resume.log"
if clog.exists():
    clines = clog.read_text("utf-8", errors="replace").splitlines()
    for i, ln in enumerate(clines, 1):
        if any(k in ln for k in ("ERROR RECORDED", "WARNING", "ZERO-LEAK", "COMPLETED ALL", "DELETED & QUOTA", "No space left", "AssertionError", "RuntimeError")):
            print(f"  L{i:05d}: {ln[:135]}")
    print("  --- Cloud Log Tail ---")
    for ln in clines[-15:]:
        print(" ", ln[:135])

print("\n=== [5] LOCAL PHASE 3 LOG LAST 15 LINES ===")
llog = p3 / "rev_phase3_local_all.log"
if llog.exists():
    for ln in llog.read_text("utf-8", errors="replace").splitlines()[-15:]:
        print(" ", ln[:135])