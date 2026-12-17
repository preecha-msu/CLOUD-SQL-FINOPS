#!/usr/bin/env python3
"""
Step 1 (READ-ONLY): Zero-Bias Forensic Code, Equation, Checksum & CSV Provenance Audit.
Does NOT modify any manuscript or telemetry files. Verifies every CSV row count, SHA-256,
cross-engine checksum invariance, FinOps algebraic consistency, and calibration error E_cal(S).
"""
import csv, hashlib, json, math, re, statistics
from pathlib import Path
from scipy.stats import spearmanr

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_DIR = V2 / "07_experiments_v2/raw_logs"
RAW_OSS = V2 / "07_experiments_v2/raw_logs_5engines_oss"
OUT_C   = RAW_DIR / "gcp_phaseC_multivm_calibration"
SUB_DIR = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
SYNTH_P = V2 / "07_experiments_v2/scripts/phaseE_master_synthesis_and_verifier.py"

def read_csv(fp: Path):
    with fp.open("r", encoding="utf-8", errors="replace") as f:
        return list(csv.DictReader(f))

print("==========================================================================")
print(" [AUDIT 1] EXACT CSV ROW INVENTORY & SHA-256 (NO HARDCODED BASELINES)")
print("==========================================================================")
INPUT_DATA_NAMES = {"dirty_src.csv", "fact_tx.csv", "master_accounts.csv"}
all_csvs = []
for root_d in (RAW_OSS, RAW_DIR):
    for fp in sorted(root_d.rglob("*.csv")):
        if fp.name in INPUT_DATA_NAMES:
            continue
        rows = read_csv(fp)
        sha = hashlib.sha256(fp.read_bytes()).hexdigest()[:16]
        rel = str(fp.relative_to(V2 / "07_experiments_v2"))
        all_csvs.append((rel, len(rows), sha, fp))

active_5eng_total = 0
all_files_total = 0
for rel, nrows, sha, fp in all_csvs:
    all_files_total += nrows
    is_legacy = any(k in rel for k in (
        "telemetry_gcp_930runs",
        "telemetry_gcp_ultrascale_100m",
        "telemetry_v2_gcp_core_3engines",
        "telemetry_v2_gcp_ultrascale_3engines",
        "telemetry_v2_onprem_4engines",
        "telemetry_v2_ultrascale_4engines",
    ))
    tag = "LEGACY_ARCHIVE" if is_legacy else "ACTIVE_5ENG"
    if not is_legacy:
        active_5eng_total += nrows
    print(f"  [{tag:<14}] {rel:<78} | rows={nrows:>4} | sha256={sha}")

print(f"\n  -> Sum of ACTIVE 5-Engine Telemetry CSV Rows = {active_5eng_total:,}")
print(f"  -> Sum of ALL CSV Rows (including v1/3-eng/4-eng archives) = {all_files_total:,}")

print("\n==========================================================================")
print(" [AUDIT 2] CROSS-ENGINE CHECKSUM INVARIANCE GATE (EDGE-CASE CHECK)")
print("==========================================================================")
c3_rows = []
for fp in sorted(OUT_C.glob("telemetry_phaseC_e2e_100m_n10_*.csv")):
    c3_rows.extend(read_csv(fp))
chk_100m = {(r["engine"], r["rows_clean"], r["checksum"]) for r in c3_rows}
print(f"  100M E2E 2-Zone (n={len(c3_rows)} runs) distinct (rows_clean, checksum) pairs:")
for item in sorted(chk_100m):
    print("   ", item)

tpch10 = read_csv(RAW_OSS / "telemetry_onprem_tpch_sf10_verified_90runs.csv")
print("  TPC-H SF=10 Verified (n=90 runs) max decimal delta across 5 engines per query:")
for qid in sorted({r["query_id"] for r in tpch10}):
    vals = [float(r["checksum"]) for r in tpch10 if r["query_id"] == qid]
    rows_o = {int(r["rows_out"]) for r in tpch10 if r["query_id"] == qid}
    print(f"    {qid:<10} | rows_out={sorted(rows_o)} | min_chk={min(vals):.2f} | max_chk={max(vals):.2f} | max_diff={max(vals)-min(vals):.4f}")

m1_f = read_csv(RAW_OSS / "telemetry_phaseB_fair_m1_batch_ablation.csv")
m4_f = read_csv(RAW_OSS / "telemetry_phaseB_stock_wal_and_fair_m4_full_ddl.csv")
print(f"  Fair M1 (n={len(m1_f)}) distinct checksums: {sorted({r['checksum'] for r in m1_f})}")
print(f"  Fair M4 (n={len(m4_f)}) distinct verify tokens by dirty_pct:")
for dp in sorted({int(r["dirty_pct"]) for r in m4_f}):
    vset = sorted({r["verify"] for r in m4_f if int(r["dirty_pct"]) == dp})
    print(f"    dirty={dp:>2}% -> {vset}")

print("\n==========================================================================")
print(" [AUDIT 3] FINOPS EQUATION DIMENSIONAL & NUMERICAL VERIFICATION")
print("==========================================================================")
g100 = read_csv(RAW_DIR / "gcp_live_3tier_and_100m_5engines/telemetry_gce_100m_5engines_quiesced.csv")
print("  Checking 100M isolated CSV columns:", list(g100[0].keys()) if g100 else "EMPTY")
for eng in ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]:
    m7b = [r for r in g100 if r["engine"] == eng and r["spec"] == "M7_BASE"]
    m7o = [r for r in g100 if r["engine"] == eng and r["spec"] == "M7_OPT"]
    tb = statistics.median(float(x["elapsed_s"]) for x in m7b) if m7b else -1
    to = statistics.median(float(x["elapsed_s"]) for x in m7o) if m7o else -1
    db_col = next((c for c in (g100[0].keys() if g100 else []) if ("disk" in c.lower() or "mib" in c.lower() or "mb" in c.lower()) and "mem" not in c.lower()), None)
    db_val = [x[db_col] for x in m7b][:1] if db_col else ["N/A"]
    do_val = [x[db_col] for x in m7o][:1] if db_col else ["N/A"]
    opt_sum = 0.0
    for m_idx in range(1, 8):
        sub = [float(x["elapsed_s"]) for x in g100 if x["engine"] == eng and x["spec"] == f"M{m_idx}_OPT"]
        opt_sum += statistics.median(sub) if sub else 0.0
    print(f"    {eng:<10} | CSV Sum(M1..M7_OPT)={opt_sum:8.2f}s | M7_BASE={tb:7.2f}s | M7_OPT={to:7.2f}s | disk_col({db_col})={db_val}->{do_val}")

R_EXEC_500 = 0.5165
R_SSD      = 0.187
M7_FOOT    = {
    "PG17": (7659.5, 7659.5),
    "MYSQL84": (8072.0, 3024.0),
    "MARIADB123": (8105.3, 3072.1),
    "CLICKHOUSE": (5342.8, 382.6),
    "DUCKDB": (5451.0, 1469.5),
}
print("\n  Exact Break-Even Comparison (Shared M=20 Pool, eta=1.15):")
for eng in ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]:
    tb = statistics.median(float(x["elapsed_s"]) for x in g100 if x["engine"] == eng and x["spec"] == "M7_BASE")
    to = statistics.median(float(x["elapsed_s"]) for x in g100 if x["engine"] == eng and x["spec"] == "M7_OPT")
    db, do = M7_FOOT[eng]
    p_pool_b = math.ceil(20.0 * 1.15 * db / 1024.0) / 20.0
    p_pool_o = math.ceil(20.0 * 1.15 * do / 1024.0) / 20.0
    dp_pool  = p_pool_b - p_pool_o
    dt       = max(60.0, to) - max(60.0, tb)
    if dp_pool <= 0:
        h_arch = float("inf") if dt > 0 else 0.0
        f_crit = 0.0
    elif dt <= 0:
        h_arch = 0.0
        f_crit = float("inf")
    else:
        dc_exec = R_EXEC_500 * (to - tb) / 3600.0
        h_arch  = dc_exec / (R_SSD * dp_pool)
        f_crit  = (R_SSD * dp_pool) / dc_exec
    print(f"    {eng:<10} | dP_pool={dp_pool:5.2f} GiB | dt_raw={to-tb:+8.2f}s | H_arch*={h_arch:6.3f} mo ({h_arch*30.417:5.1f} d) | f_crit*={f_crit:6.2f} runs/mo")

print("\n==========================================================================")
print(" [AUDIT 4] WITHIN-SCALE CALIBRATION ERROR E_cal(S) FROM RAW CSVs")
print("==========================================================================")
def load_speedups(fp):
    by_c = {}
    for r in read_csv(fp):
        t = int(float(r.get("tier_rows") or r.get("scale_rows") or 0))
        e = r["engine"]
        sp = r.get("spec") or f"{r.get('module_code','')}_{r.get('variant_name','')}"
        if "_" not in sp:
            continue
        m, v = sp.split("_", 1)
        if v in ("BASE", "OPT"):
            by_c.setdefault((t, e, m, v), []).append(float(r["elapsed_s"]))
    out = {}
    for (t, e, m, v), vals in by_c.items():
        if v == "BASE" and (t, e, m, "OPT") in by_c:
            out[(t, e, m)] = statistics.median(vals) / statistics.median(by_c[(t, e, m, "OPT")])
    return out

sp_loc = {
    **load_speedups(RAW_OSS / "telemetry_onprem_core500k_5engines_720runs.csv"),
    **load_speedups(RAW_OSS / "telemetry_onprem_multiscale_5engines.csv"),
}
sp_n2 = {
    **load_speedups(RAW_DIR / "gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv"),
    **load_speedups(RAW_DIR / "gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_multiscale_5engines.csv"),
}
sp_n2d = {
    **load_speedups(RAW_DIR / "gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv"),
    **load_speedups(RAW_DIR / "gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_multiscale_5engines.csv"),
}

common_sp = sorted(set(sp_loc) & set(sp_n2) & set(sp_n2d))
for tier_s in sorted({k[0] for k in common_sp}):
    ks = [k for k in common_sp if k[0] == tier_s]
    err_n2  = [abs(sp_loc[k] / sp_n2[k]  - 1.0) * 100.0 for k in ks]
    err_n2d = [abs(sp_loc[k] / sp_n2d[k] - 1.0) * 100.0 for k in ks]
    print(f"  Scale S={tier_s:>10,} rows (n={len(ks):>2} module-engine pairs): "
          f"median E_cal(LOC->N2)={statistics.median(err_n2):5.1f}% | median E_cal(LOC->N2D)={statistics.median(err_n2d):5.1f}%")

print("\n==========================================================================")
print(" [AUDIT 5] SCAN FOR HARDCODED NUMERIC LITERALS IN SYNTHESIS SCRIPT")
print("==========================================================================")
stxt = SYNTH_P.read_text("utf-8").splitlines()
for idx, line in enumerate(stxt, 1):
    if any(tok in line for tok in ("5060", "+ 5", "ISO_SUM_S =", "M7_FOOT_MIB =", "gce_m4 =", "loc_m4 =", "codec_mib =", "[3.3, 13.0, 25.5]")):
        print(f"  L{idx:03d}: {line.strip()[:115]}")