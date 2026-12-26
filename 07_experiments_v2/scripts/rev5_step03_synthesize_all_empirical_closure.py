import hashlib, json
from pathlib import Path
import numpy as np
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
CLOS = EXP / "raw_logs/gcp_rev5_empirical_closure"
OUT_SYN = EXP / "synthesis_rev5"
OUT_SYN.mkdir(parents=True, exist_ok=True)

print("=== [1] SHA-256 INTEGRITY AUDIT OF ALL REV-5 EMPIRICAL CLOSURE ARTIFACTS ===")
artifact_ledger = []
for fp in sorted(CLOS.glob("*")):
    if not fp.is_file() or fp.name.endswith(".sha256") or fp.name.startswith("_"):
        continue
    dg = hashlib.sha256(fp.read_bytes()).hexdigest()
    sc = Path(str(fp) + ".sha256")
    sc.write_text(f"{dg}  {fp.name}\n", encoding="utf-8", newline="\n")
    n_rows = None
    if fp.suffix == ".csv":
        df_tmp = pd.read_csv(fp)
        n_rows = int(len(df_tmp))
    artifact_ledger.append({
        "file": fp.name,
        "bytes": fp.stat().st_size,
        "csv_rows": n_rows,
        "sha256": dg,
    })
    print(f"  [OK] {fp.name:<66} | rows={str(n_rows):<5} | sha256={dg[:16]}...")

# ------------------------------------------------------------------------------
# [2] SUITE C1 + LOCAL S2: SHA-256 vs CTAS/INDEX BOTTLENECK ISOLATION
# ------------------------------------------------------------------------------
print("\n=== [2] SUITE C1: CLOUD 20M S2 SUBSTAGE & SHA2 ISOLATION (MEDIAN ACROSS REPS) ===")
df_c1 = pd.read_csv(CLOS / "telemetry_rev5_cloud_20m_s2_substage_sha2_N2D_R5_360G.csv")
c1_med = (
    df_c1.groupby(["engine", "substage"], as_index=False)
    .agg(med_elapsed_s=("elapsed_s", "median"), med_wal_mib=("wal_redo_mib", "median"), n=("rep", "count"))
)
c1_piv = c1_med.pivot(index="engine", columns="substage", values="med_elapsed_s").round(3)
c1_piv["delta_sha2_only_s"] = (c1_piv["SUB2_SCAN_PLUS_SHA2_EXPR"] - c1_piv["SUB1_SCAN_FILTER_ONLY"]).round(3)
print(c1_piv.to_string())

# ------------------------------------------------------------------------------
# [3] SUITE C2 + LOCAL 20M RV: CLOUD-ANCHOR CALIBRATION (20M -> 50M OUT-OF-SCALE)
# ------------------------------------------------------------------------------
print("\n=== [3] SUITE C2: 20M LOCAL vs CLOUD ANCHOR RATIO & 50M SPILL CALIBRATION ===")
df_loc20 = pd.read_csv(CLOS / "telemetry_rev5_local_20m_warm_resource_vectors.csv")
df_cld20 = pd.read_csv(CLOS / "telemetry_rev5_cloud_anchor_20m_warm_N2D_R5_360G.csv")

loc20_w = (
    df_loc20[df_loc20["cache_mode"] == "WARM_INPROC"]
    .groupby(["engine", "spec"], as_index=False)
    .agg(
        loc_med_s=("elapsed_s", "median"),
        cpu_total_s=("cpu_total_s", "median"),
        eff_r_mib=("eff_r_mib", "median"),
        eff_w_mib=("eff_w_mib", "median"),
        mem_mib=("mem_mib", "median"),
    )
)
cld_mode_col = "cache_mode" if "cache_mode" in df_cld20.columns else ("mode" if "mode" in df_cld20.columns else None)
df_cld20_w = df_cld20[df_cld20[cld_mode_col].astype(str).str.contains("WARM", case=False, na=False)] if cld_mode_col else df_cld20
spec_col_c2 = "spec" if "spec" in df_cld20_w.columns else "module_spec"
el_col_c2 = "elapsed_s" if "elapsed_s" in df_cld20_w.columns else "exec_time_s"

cld20_w = (
    df_cld20_w.groupby(["engine", spec_col_c2], as_index=False)
    .agg(cld_360g_med_s=(el_col_c2, "median"))
    .rename(columns={spec_col_c2: "spec"})
)
anc20 = pd.merge(loc20_w, cld20_w, on=["engine", "spec"], how="inner")
anc20["cld_to_loc_ratio_20m"] = (anc20["cld_360g_med_s"] / anc20["loc_med_s"].clip(lower=1e-4)).round(3)

eng_anc_summary = (
    anc20.groupby("engine", as_index=False)
    .agg(
        n_specs=("spec", "count"),
        med_loc_20m_s=("loc_med_s", "median"),
        med_cld_20m_s=("cld_360g_med_s", "median"),
        med_ratio_cld_loc=("cld_to_loc_ratio_20m", "median"),
        max_ratio_cld_loc=("cld_to_loc_ratio_20m", "max"),
        sum_loc_20m_s=("loc_med_s", "sum"),
        sum_cld_20m_s=("cld_360g_med_s", "sum"),
    )
)
print(eng_anc_summary.to_string(index=False))

# Print write/sort heavy specs at 20M (M1_OPT, M2_BASE, M4_BASE, M4_OPT, M7_BASE, M7_OPT)
heavy_specs = ["M1_OPT", "M2_BASE", "M4_BASE", "M4_OPT", "M7_BASE", "M7_OPT"]
print("\n  -- 20M Heavy/Spill Specs (Local vs Cloud 360G pd-ssd) --")
print(anc20[anc20["spec"].isin(heavy_specs)].sort_values(["spec", "engine"])[["spec", "engine", "loc_med_s", "cld_360g_med_s", "cld_to_loc_ratio_20m", "eff_r_mib", "eff_w_mib"]].to_string(index=False))

meta20_p = CLOS / "telemetry_rev5_cloud_anchor_20m_cost_meta_N2D_R5_360G.json"
meta20 = json.loads(meta20_p.read_text("utf-8")) if meta20_p.exists() else {}
rate_360g = 0.38536 + 360 * (0.187 / 730.0) + 50 * (0.044 / 730.0)
anchor_wall_s = float(meta20.get("total_suite_wall_s", 0.0))
anchor_cost_usd = round((anchor_wall_s / 3600.0) * rate_360g, 4)
print(f"\n  20M Cloud-Anchor Full 5-Engine Profiling Wall Time = {anchor_wall_s:.1f}s ({anchor_wall_s/60.0:.1f} min) => Direct Anchor Cost = ${anchor_cost_usd:.4f} USD (@ ${rate_360g:.5f}/h)")

# ------------------------------------------------------------------------------
# [4] SUITE C3: MATCHED-INDEX TPC-H SF=10 (3 RDBMS x 6 QUERIES)
# ------------------------------------------------------------------------------
print("\n=== [4] SUITE C3: MATCHED-INDEX TPC-H SF=10 (~60M LINEITEM, 7 IDENTICAL B+TREE INDEXES) ===")
df_c3 = pd.read_csv(CLOS / "telemetry_rev5_cloud_tpch_sf10_matched_index_3rdbms_N2D_R5_360G.csv")
c3_load = df_c3.groupby("engine_config", as_index=False).agg(
    load_data_s=("load_data_s", "first"),
    index_build_s=("index_build_s", "first"),
    load_index_s=("load_index_s", "first"),
)
print("  -- SF=10 Matched-Index Load + 7-Index Build Times (s) --")
print(c3_load.to_string(index=False))

c3_q = (
    df_c3.groupby(["engine_config", "query_id", "cache_mode"], as_index=False)
    .agg(med_s=("elapsed_s", "median"))
)
c3_warm_piv = c3_q[c3_q["cache_mode"] == "WARM"].pivot(index="query_id", columns="engine_config", values="med_s").round(4)
c3_cold_piv = c3_q[c3_q["cache_mode"] == "COLD_CACHE"].pivot(index="query_id", columns="engine_config", values="med_s").round(4)
c3_warm_piv["GEOMEAN_6Q_WARM"] = None
print("\n  -- SF=10 Matched-Index WARM Median Latency (s) --")
for col in ["PG17", "MYSQL84", "MARIADB123"]:
    if col in c3_warm_piv.columns:
        vals = c3_warm_piv[col].dropna().values
        print(f"    Geomean Warm 6Q ({col:<10}) = {float(np.exp(np.mean(np.log(np.clip(vals, 1e-5, None))))):.4f}s | Sum 6Q = {float(np.sum(vals)):.3f}s")
print(c3_warm_piv[["PG17", "MYSQL84", "MARIADB123"]].to_string())
print("\n  -- SF=10 Matched-Index COLD_CACHE Latency (s) --")
print(c3_cold_piv[["PG17", "MYSQL84", "MARIADB123"]].to_string())

# ------------------------------------------------------------------------------
# [5] SUITE C4 + REV3 MERGE: MATCHED 360 GiB pd-ssd 100M 4-STAGE E2E ACROSS ALL ENGINES
# ------------------------------------------------------------------------------
print("\n=== [5] SUITE C4 + REV3: COMPLETE MATCHED-360G pd-ssd 100M 4-STAGE E2E TABLE ===")
df_c4 = pd.read_csv(CLOS / "telemetry_rev5_cloud_100m_e2e_matched360g_completion_N2D_R5_360G.csv")
c4_sum = (
    df_c4.groupby(["engine", "tuning_profile"], as_index=False)
    .agg(
        n_reps=("rep", "count"),
        s1_med_s=("s1_load_s", "median"),
        s2_med_s=("s2_cleanse_idx_s", "median"),
        s3_med_s=("s3_join_agg_s", "median"),
        s4a_no_opt_med_s=("s4a_persist_no_optfinal_s", "median"),
        s4b_opt_final_med_s=("s4b_optimize_final_only_s", "median"),
        s4_full_med_s=("s4_persist_ckpt_s", "median"),
        e2e_no_opt_med_s=("e2e_no_optfinal_s", "median"),
        e2e_full_med_s=("e2e_total_s", "median"),
    )
)
c4_sum["cost_no_opt_usd"] = ((c4_sum["e2e_no_opt_med_s"] / 3600.0) * rate_360g).round(5)
c4_sum["cost_full_usd"] = ((c4_sum["e2e_full_med_s"] / 3600.0) * rate_360g).round(5)
print("  -- New Rev-5 360G 100M E2E Runs --")
print(c4_sum.to_string(index=False))

# Also load Rev-3 360G 100M E2E (PG17 UNIFORM/TUNED, DUCKDB TUNED) & Rev-2/3 MariaDB Tuned 100M if present
r3_candidates = list((EXP / "raw_logs").rglob("*100m_e2e*360*.csv")) + list((EXP / "raw_logs").rglob("*telemetry_rev3_cloud_100m_e2e*.csv"))
print("\n  -- Existing Rev-3 360G 100M E2E Reference Files Found --")
r3_rows = []
for rp in sorted(set(r3_candidates)):
    d3 = pd.read_csv(rp)
    print(f"    {rp.relative_to(EXP)} ({len(d3)} rows)")
    if {"engine", "tuning_profile", "e2e_total_s"}.issubset(d3.columns):
        g3 = d3.groupby(["ssd_gib", "engine", "tuning_profile"], as_index=False).agg(
            n_reps=("rep", "count"),
            s1=("s1_load_s", "median"),
            s2=("s2_cleanse_idx_s", "median"),
            s3=("s3_join_agg_s", "median"),
            s4=("s4_persist_ckpt_s", "median"),
            e2e=("e2e_total_s", "median"),
        )
        print(g3.to_string(index=False))
        r3_rows.extend(g3.to_dict(orient="records"))

# Save consolidated JSON + SHA-256
out_json = OUT_SYN / "rev5_phase3_closure_synthesis.json"
payload = {
    "rate_n2d_8_360g_pdssd_50g_boot_usd_per_h": round(rate_360g, 6),
    "artifacts": artifact_ledger,
    "c1_cloud_20m_s2_substage": c1_med.to_dict(orient="records"),
    "c2_anchor_20m_engine_summary": eng_anc_summary.to_dict(orient="records"),
    "c2_anchor_20m_all_cells": anc20.to_dict(orient="records"),
    "c2_anchor_20m_direct_cost": {
        "wall_s": anchor_wall_s,
        "cost_usd": anchor_cost_usd,
    },
    "c3_tpch_sf10_matched_load": c3_load.to_dict(orient="records"),
    "c3_tpch_sf10_matched_queries": c3_q.to_dict(orient="records"),
    "c4_100m_e2e_360g_new": c4_sum.to_dict(orient="records"),
    "rev3_100m_e2e_360g_existing": r3_rows,
}
out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8", newline="\n")
dg_syn = hashlib.sha256(out_json.read_bytes()).hexdigest()
Path(str(out_json) + ".sha256").write_text(f"{dg_syn}  {out_json.name}\n", encoding="utf-8", newline="\n")
print(f"\n=== [PHASE 3 SYNTHESIS SAVED] {out_json.relative_to(V2)} | SHA-256={dg_syn} ===")