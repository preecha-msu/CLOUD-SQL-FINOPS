import collections, csv, json, os, platform, subprocess
from pathlib import Path
import numpy as np
from scipy import stats

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ONP_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
CLD_DIR = V2 / "07_experiments_v2/raw_logs/gcp_dual_arch"
ANA_DIR = V2 / "08_analysis_and_manuscript_v2"

print("=== [1] EXACT ON-PREMISE HARDWARE & WSL2 KERNEL SPECS ===")
for label, ps_q in [
    ("CPU",  "(Get-CimInstance Win32_Processor).Name"),
    ("Cores","\"Physical=$((Get-CimInstance Win32_Processor).NumberOfCores), Logical=$((Get-CimInstance Win32_Processor).NumberOfLogicalProcessors)\""),
    ("RAM",  "[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB, 2)"),
    ("Disks","(Get-PhysicalDisk | Select-Object FriendlyName,MediaType,BusType,Size | ConvertTo-Json -Compress)"),
]:
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps_q], capture_output=True, text=True)
    print(f"  {label:<6}: {r.stdout.strip()}")
r_wsl = subprocess.run(["wsl", "-e", "uname", "-r"], capture_output=True, text=True)
print(f"  WSL2  : {r_wsl.stdout.strip()}")

print("\n=== [2] AUDIT REVIEWER ISSUE #3: DIRECTIONAL SPEEDUP (>1x) VS SLOWDOWN (<1x) ===")
core_rows = list(csv.DictReader((ANA_DIR / "summary_core500k_3envs_2160runs.csv").read_text(encoding="utf-8").splitlines()))
for env in ("ONPREM", "N2_INTEL", "N2D_AMD"):
    sub = [r for r in core_rows if r["env"] == env]
    sig_all  = [r for r in sub if r["sig_holm_m7"] == "True"]
    sig_fast = [r for r in sig_all if float(r["speedup_x"]) > 1.0]
    sig_slow = [r for r in sig_all if float(r["speedup_x"]) < 1.0]
    print(f"  {env:<8} | Total Holm p<0.05 = {len(sig_all):>2}/35 | TRUE Improvements (>1x) = {len(sig_fast):>2}/35 | Slowdowns (<1x) = {len(sig_slow):>2}/35 -> {[(x['engine'], x['module'], x['speedup_x']) for x in sig_slow]}")

print("\n=== [3] AUDIT REVIEWER ISSUE #1: CONCURRENCY C=8 QPS, P95_MS & MVCC_RETRIES ===")
for env, fp in [
    ("ONPREM",   ONP_DIR / "telemetry_onprem_concurrency_5engines_150runs.csv"),
    ("N2D_AMD",  CLD_DIR / "GCE_N2D_AMD_PDSSD/telemetry_onprem_concurrency_5engines_150runs.csv"),
]:
    rows = list(csv.DictReader(fp.read_text(encoding="utf-8").splitlines()))
    grp = collections.defaultdict(list)
    for r in rows:
        if int(r["concurrency_c"]) == 8:
            grp[(r["workload_mode"], r["engine"])].append((float(r["throughput_qps"]), float(r["client_p95_ms"]), int(r.get("mvcc_retries", 0) or 0)))
    for wm in sorted({k[0] for k in grp}):
        line = " | ".join(
            f"{e}: {np.median([x[0] for x in grp[(wm,e)]]):.1f}qps (p95={np.median([x[1] for x in grp[(wm,e)]]):.0f}ms, retry={sum(x[2] for x in grp[(wm,e)])})"
            for e in ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]
        )
        print(f"  [{env:<7} | {wm:<14} C=8] {line}")

print("\n=== [4] AUDIT REVIEWER ISSUE #2: TPC-H SF=1 RAW VALUES & DUCKDB CLOUD OVERHEAD ===")
for env, fp in [
    ("ONPREM",   ONP_DIR / "telemetry_onprem_tpch_sf1_5engines_150runs.csv"),
    ("N2_INTEL", CLD_DIR / "GCE_N2_INTEL_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv"),
    ("N2D_AMD",  CLD_DIR / "GCE_N2D_AMD_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv"),
]:
    rows = list(csv.DictReader(fp.read_text(encoding="utf-8").splitlines()))
    qk = "query_id" if "query_id" in rows[0] else "spec"
    grp = collections.defaultdict(list)
    for r in rows:
        grp[(r[qk], r["engine"])].append((float(r["elapsed_s"]), float(r.get("cgroup_cpu_s", 0) or 0)))
    for q in sorted({k[0] for k in grp}):
        s = " | ".join(f"{e}={np.median([x[0] for x in grp[(q,e)]]):.2f}s(cpu={np.median([x[1] for x in grp[(q,e)]]):.2f}s)" for e in ["PG17", "CLICKHOUSE", "DUCKDB"])
        print(f"  [{env:<8} | {q:<8}] {s}")

print("\n=== [5] AUDIT ANOMALIES: MARIADB M2 (50M vs 100M) & MYSQL M1 (50M vs 100M) PER-REP ===")
ms_rows = list(csv.DictReader((ONP_DIR / "telemetry_onprem_multiscale_5engines.csv").read_text(encoding="utf-8").splitlines()))
for eng, sp in [("MARIADB123", "M2_OPT"), ("MYSQL84", "M1_OPT"), ("MARIADB123", "M4_BASE"), ("MYSQL84", "M4_BASE")]:
    for tier in (50_000_000, 100_000_000):
        hits = [(int(r["rep_no"]), float(r["elapsed_s"]), float(r.get("cgroup_cpu_s",0) or 0), float(r.get("cgroup_mem_mb",0) or 0))
                for r in ms_rows if r["engine"] == eng and r["spec"] == sp and int(r["tier_rows"]) == tier]
        hits.sort()
        print(f"  {eng:<10} {sp:<8} {tier//1_000_000:>3}M -> reps(elap_s, cpu_s, mem_mb) = {hits}")

print("\n=== [6] AUDIT GIT TRACKED CLUTTER FILES IN REPOSITORY ===")
r_git = subprocess.run(["git", "ls-files"], cwd=str(V2), capture_output=True, text=True)
clutter = [f for f in r_git.stdout.splitlines() if any(k in f.lower() for k in ["texput", "gemini_generated", "proposal", "preview", ".aux", ".log", ".out", ".blg", "overleaf-q1", "workspace.zip"])]
print(f"  Found {len(clutter)} clutter/stale tracked files:")
for cf in clutter:
    print("   ->", cf)