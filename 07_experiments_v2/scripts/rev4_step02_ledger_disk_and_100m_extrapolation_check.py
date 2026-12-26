import json, re
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import spearmanr

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"

print("======================================================================")
print(" [1] EXACT CANONICAL CSV LEDGER (ACTIVE raw_logs + raw_logs_5engines_oss)")
print("======================================================================")
active_dirs = [EXP / "raw_logs", EXP / "raw_logs_5engines_oss"]
csv_files = []
for d in active_dirs:
    for p in sorted(d.rglob("telemetry_*.csv")):
        rel = str(p.relative_to(EXP)).replace("\\", "/")
        if any(skip in rel for skip in ("_archived", "_backup", "rescue_")):
            continue
        csv_files.append((rel, len(pd.read_csv(p)), Path(str(p) + ".sha256").exists()))

df_led = pd.DataFrame(csv_files, columns=["rel_path", "rows", "has_sha256"])
def classify_suite(rpath: str) -> str:
    if "gcp_rev3_empirical_closure" in rpath:
        return "S9_Rev3_Closure_LODSO_Forensics_100ME2E"
    if "rev2" in rpath:
        return "S8_Rev2_RV_FullDDL_SF10Tuned_3Mode_E2"
    if "gcs_parquet" in rpath:
        return "S7_Phase4_GCS_Object_Tier"
    if "warm_tpch" in rpath:
        return "S6_Phase3_4_Warm_TPCH_SF1"
    if "concurrency_10m" in rpath:
        return "S5_Phase3_4_SameScale_10M_Concurrency"
    if "uniform65_vs_enginetuned" in rpath:
        return "S4_Phase3_4_Uniform_vs_EngineTuned_10M"
    if "clickbench_10m" in rpath:
        return "S3_Phase4_7VM_ClickBench_10M"
    if "warm_daemon" in rpath or "fullddl_m4_10m_100m" in rpath or "e2_5spawn" in rpath:
        return "S2_Phase3_4_WarmDaemon_MultiScale_FullDDL100M"
    return "S1_Baseline_Core_MultiScale_100ME2E_3Tier_PhaseBC"

df_led["suite"] = df_led["rel_path"].apply(classify_suite)
suite_sum = df_led.groupby("suite", as_index=False).agg(files=("rel_path", "count"), sha_ok=("has_sha256", "sum"), runs=("rows", "sum"))
print(suite_sum.to_string(index=False))
print(f"  >>> GRAND TOTAL ACTIVE CSVs = {len(df_led)} (sha256={df_led['has_sha256'].sum()}) | TOTAL RUNS = {df_led['rows'].sum():,} <<<")
print("\n  [Files inside S9_Rev3 & S2 to verify exact 8-run gap in old Table 2]:")
for s_tag in ["S2_Phase3_4_WarmDaemon_MultiScale_FullDDL100M", "S9_Rev3_Closure_LODSO_Forensics_100ME2E"]:
    print(f"  -- {s_tag} --")
    for _, r in df_led[df_led["suite"] == s_tag].iterrows():
        print(f"     {r['rows']:>5} | {r['rel_path']}")

print("\n======================================================================")
print(" [2] GCE DISK SIZE (GiB) & TARIFF AUDIT ACROSS ALL ORCHESTRATOR SCRIPTS")
print("======================================================================")
for sp in sorted((EXP / "scripts").glob("*.py")):
    txt = sp.read_text(encoding="utf-8", errors="replace")
    hits = []
    for i, ln in enumerate(txt.splitlines(), 1):
        if re.search(r"(disk-size|size=|pd-ssd|ssd_gib|0\.4899|0\.48059|0\.38536|0\.187)", ln, re.IGNORECASE):
            if not ln.strip().startswith("#"):
                hits.append((i, ln.strip()[:120]))
    if hits and sp.name in (
        "rev_step5b_gce_multi_instance_orchestrator.py",
        "rev_step17_master_final_synthesis.py",
        "rev2_step03_gce_controlled_campaigns.py",
        "rev3_step05_gce_orchestrator.py",
    ):
        print(f"--- {sp.name} ---")
        for ln_no, s_ln in hits[:18]:
            print(f"  L{ln_no:03d}: {s_ln}")

print("\n======================================================================")
print(" [3] OUT-OF-SCALE EXTRAPOLATION TEST: TRAIN <=10M -> PREDICT 50M & 100M")
print("======================================================================")
# A) Check 50M extrapolation in Warm-Daemon RV dataset (strictly trained on <=10M ONLY, zero >=50M data)
pred_50 = pd.read_csv(EXP / "processed_csv/predictions_rev2_warm_rv_loeo_loso_cells.csv")
n2d_50 = pred_50[(pred_50["vm"] == "N2D_ZB_1") & (pred_50["tier_rows"] == 50_000_000)].copy()
# Note: in rev2_step06, max tier in warm_rv is 50M, so LOSO held-out at 50M WAS ALREADY trained exclusively on {500K, 1M, 10M}!
print(f"  [50M Held-Out = Strict Train {{500K,1M,10M}} -> Test 50M on N2D_ZB_1 | n={len(n2d_50)} cells]:")
n2d_50["ape_raw"] = np.abs(n2d_50["pred_raw"] - n2d_50["cld_warm_s"]) / n2d_50["cld_warm_s"] * 100.0
n2d_50["ape_rv"] = np.abs(n2d_50["pred_rv_loso"] - n2d_50["cld_warm_s"]) / n2d_50["cld_warm_s"] * 100.0
print("  Per-engine 50M RV-LOSO (Trained <=10M) breakdown:")
print(n2d_50.groupby("engine")[["cld_warm_s", "loc_warm_s", "pred_rv_loso", "ape_raw", "ape_rv"]].agg(
    {"cld_warm_s": "median", "loc_warm_s": "median", "pred_rv_loso": "median", "ape_raw": ["mean", "median"], "ape_rv": ["mean", "median"]}
).round(2).to_string())
print("\n  Top-8 worst APE cells at 50M (why mean MAPE=92.1% while MdAPE is much lower):")
print(n2d_50.sort_values("ape_rv", ascending=False)[["engine", "spec", "loc_warm_s", "cld_warm_s", "pred_rv_loso", "eff_w_mib", "eff_r_mib", "mem_mib", "ape_raw", "ape_rv"]].head(8).round(2).to_string(index=False))

# B) Check 100M multiscale dataset (Local cgroup telemetry vs Cloud 100M complete 5-engine telemetry)
loc_ms = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_onprem_multiscale_5engines.csv")
cld_100_files = list((EXP / "raw_logs").rglob("*100m*5engines*.csv")) + [EXP / "raw_logs/telemetry_gcp_930runs_verified.csv", EXP / "raw_logs/gcp_dual_arch"]
print("\n  [Inspecting available 1M/10M/50M/100M paired Local + Cloud multiscale columns]:")
print("  Local multiscale cols:", list(loc_ms.columns))
print("  Local multiscale tiers x engines:\n", loc_ms.groupby(["tier_rows", "engine"])["spec"].nunique().unstack().to_string())
for p100 in sorted((EXP / "raw_logs").rglob("*.csv")):
    rel100 = str(p100.relative_to(EXP)).replace("\\", "/")
    if any(k in rel100 for k in ("100m", "multiscale", "930runs", "dual_arch")) and "_archived" not in rel100:
        d_t = pd.read_csv(p100, nrows=5)
        print(f"  Cloud candidate: {rel100:<72} | cols={list(d_t.columns)[:10]}")
