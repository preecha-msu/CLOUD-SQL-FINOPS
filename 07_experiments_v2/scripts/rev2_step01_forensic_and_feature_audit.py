import csv, json, math, re
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import spearmanr, kendalltau

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
MANIFEST_P = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/artifact_verification_manifest.json"
SUB_DIR = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
P3_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"

print("=== [1] EXACT RUN-COUNT & SUITE INVENTORY AUDIT (10,094 vs 10,102) ===")
if MANIFEST_P.exists():
    mf = json.loads(MANIFEST_P.read_text("utf-8"))
    csv_entries = mf.get("verified_csv_manifest", mf.get("csv_files", []))
    print(f"Manifest keys: {list(mf.keys())}")
    for k in ("baseline_runs", "new_revision_runs", "grand_total_runs", "active_csv_count"):
        if k in mf:
            print(f"  {k}: {mf[k]}")

# Scan all active CSVs directly across raw_logs directories
all_csvs = []
for d in [
    V2 / "07_experiments_v2/raw_logs",
    V2 / "07_experiments_v2/raw_logs_5engines_oss",
]:
    if d.exists():
        for fp in sorted(d.glob("*.csv")):
            with fp.open("r", encoding="utf-8", errors="replace") as f:
                nrows = max(0, sum(1 for _ in f) - 1)
                f.seek(0)
                hdr = next(csv.reader(f), [])
            all_csvs.append((d.name, fp.name, nrows, hdr))

suite_totals = defaultdict(int)
suite_files = defaultdict(list)
for dname, fname, nrows, hdr in all_csvs:
    fl = fname.lower()
    if "telemetry_rev_" in fl:
        if "warm_daemon_multiscale" in fl:
            cat = "REV_WARM_DAEMON_MULTISCALE"
        elif "clickbench10m_n10" in fl:
            cat = "REV_CLICKBENCH_10M_7VM_N10"
        elif "uniform65_vs_enginetuned" in fl:
            cat = "REV_TUNED_VS_UNIFORM65_10M"
        elif "concurrency_10m" in fl:
            cat = "REV_CONCURRENCY_10M_5ENG"
        elif "warm_tpch_sf1" in fl:
            cat = "REV_WARM_TPCH_SF1"
        elif "fullddl_m4" in fl:
            cat = "REV_FULLDDL_M4_10M_100M"
        elif "gcs_parquet" in fl:
            cat = "REV_GCS_PARQUET_TIER"
        else:
            cat = "REV_OTHER"
    else:
        cat = f"BASELINE_({dname})"
    suite_totals[cat] += nrows
    suite_files[cat].append((fname, nrows, hdr))

grand_sum = 0
for cat in sorted(suite_totals.keys()):
    print(f"  [{cat:<30}] files={len(suite_files[cat]):2d} | rows={suite_totals[cat]:6,d}")
    if cat.startswith("REV_"):
        for fn, nr, hd in suite_files[cat]:
            print(f"      - {fn:<58} rows={nr:4d} | cols={hd}")
    grand_sum += suite_totals[cat]
print(f"  >>> RAW DIRECTORY SCAN SUM = {grand_sum:,d} rows across {len(all_csvs)} CSVs")

print("\n=== [2] WARM DAEMON vs COLD BASELINE: ORDINAL RANK, DECISION REGRET & MAPE ===")
f_loc = P3_DIR / "telemetry_rev_local_warm_daemon_multiscale.csv"
f_n2d = P3_DIR / "telemetry_rev_cloud_n2d_zb_1_warm_daemon_multiscale.csv"
f_n2  = P3_DIR / "telemetry_rev_cloud_n2_zb_1_warm_daemon_multiscale.csv"

if f_loc.exists() and f_n2d.exists():
    dfl = pd.read_csv(f_loc)
    dfc = pd.read_csv(f_n2d)
    print(f"Warm CSV columns: {list(dfl.columns)}")
    if "phase" in dfl.columns:
        print(f"Warm phases present: {dfl['phase'].unique().tolist()}")
    # Filter warm steady-state runs (exclude cold_cache pass 0 if tagged)
    w_loc = dfl[dfl["phase"].astype(str).str.upper().str.contains("WARM")] if "phase" in dfl.columns else dfl
    w_cld = dfc[dfc["phase"].astype(str).str.upper().str.contains("WARM")] if "phase" in dfc.columns else dfc

    key_cols = [c for c in ("rows", "scale_rows", "engine", "spec", "module_spec") if c in w_loc.columns]
    sc_col = "rows" if "rows" in w_loc.columns else "scale_rows"
    sp_col = "spec" if "spec" in w_loc.columns else "module_spec"
    el_col = "elapsed_s" if "elapsed_s" in w_loc.columns else [c for c in w_loc.columns if "elap" in c or "time" in c][0]

    g_loc = w_loc.groupby([sc_col, "engine", sp_col])[el_col].median().rename("t_loc")
    g_cld = w_cld.groupby([sc_col, "engine", sp_col])[el_col].median().rename("t_cld")
    m_df = pd.concat([g_loc, g_cld], axis=1).dropna().reset_index()

    for sc, grp in m_df.groupby(sc_col):
        rho, _ = spearmanr(grp["t_loc"], grp["t_cld"])
        tau, _ = kendalltau(grp["t_loc"], grp["t_cld"])
        ape = np.abs(grp["t_loc"] - grp["t_cld"]) / np.maximum(grp["t_cld"], 1e-9) * 100.0
        # Top-1 winner regret per module spec across the 5 engines
        regrets = []
        top1_hits = 0
        n_specs = 0
        for sp, sgrp in grp.groupby(sp_col):
            if len(sgrp) < 2:
                continue
            n_specs += 1
            idx_loc_win = sgrp["t_loc"].idxmin()
            t_cld_best = sgrp["t_cld"].min()
            t_cld_chosen = sgrp.loc[idx_loc_win, "t_cld"]
            regret_pct = (t_cld_chosen - t_cld_best) / max(t_cld_best, 1e-9) * 100.0
            regrets.append(regret_pct)
            if regret_pct < 1e-6:
                top1_hits += 1
        print(
            f"  Scale={int(sc):10,d} | cells={len(grp):2d} | rho_s={rho:.4f} | tau_b={tau:.4f} "
            f"| Time_MAPE={ape.mean():6.1f}% (MdAPE={ape.median():5.1f}%) "
            f"| Top1_Match={top1_hits}/{n_specs} | Mean_Regret={np.mean(regrets):5.2f}% (Max={np.max(regrets):5.2f}%)"
        )

    print("\n  --- Module-Stratified Speedup Calibration Error E_cal^(m) (Warm Local vs Warm N2D) ---")
    opt_rows = []
    for (sc, eng), egrp in m_df.groupby([sc_col, "engine"]):
        smap = dict(zip(egrp[sp_col], zip(egrp["t_loc"], egrp["t_cld"])))
        for m_idx in range(1, 8):
            b_k, o_k = f"M{m_idx}_BASE", f"M{m_idx}_OPT"
            if b_k in smap and o_k in smap:
                sp_loc = smap[b_k][0] / max(smap[o_k][0], 1e-9)
                sp_cld = smap[b_k][1] / max(smap[o_k][1], 1e-9)
                ecal = abs(sp_loc - sp_cld) / max(sp_cld, 1e-9) * 100.0
                opt_rows.append({"scale": sc, "engine": eng, "module": f"M{m_idx}", "sp_loc": sp_loc, "sp_cld": sp_cld, "ecal": ecal})
    odf = pd.DataFrame(opt_rows)
    if not odf.empty:
        for sc, sgrp in odf.groupby("scale"):
            active_m = sgrp[sgrp["module"].isin(["M1", "M2", "M4", "M6"])]["ecal"].mean()
            unity_m  = sgrp[sgrp["module"].isin(["M3", "M5", "M7"])]["ecal"].mean()
            all_m    = sgrp["ecal"].mean()
            print(f"  Scale={int(sc):10,d} | All_Mod E_cal={all_m:5.1f}% | Active(M1,2,4,6)={active_m:5.1f}% | NearUnity(M3,5,7)={unity_m:5.1f}%")

print("\n=== [3] HARDWARE CPUINFO (E2 HETEROGENEITY) & VM LIFECYCLE OVERHEAD LOG CHECK ===")
for hp in sorted(P3_DIR.glob("*hw_manifest*.json")) + sorted(P3_DIR.glob("*cpuinfo*")):
    txt = hp.read_text("utf-8", errors="replace")
    m_cpu = re.findall(r"model name\s*:\s*([^\n\r\"\\]+)", txt)
    cpu_str = m_cpu[0].strip() if m_cpu else txt[:120].strip()
    print(f"  HW File: {hp.name:<52} -> {cpu_str}")

print("\n=== [4] MANUSCRIPT RESIDUAL PHRASE & OVERCLAIMING WORD AUDIT ===")
patterns = [
    "reconciled against Cloud Audit Logs",
    "Zero Missing Cloud Engines",
    "four GCE configurations",
    "1,690",
    "9.3\\times",
    "9.3x",
    "EXPLAIN forensics",
    "no cells were merged",
    "algebraically exact",
    "proving",
    "modulo",
]
tex_targets = [SUB_DIR / "main.tex"] + sorted((SUB_DIR / "tables").glob("*.tex"))
for tf in tex_targets:
    if not tf.exists():
        continue
    tcontent = tf.read_text("utf-8", errors="replace")
    for pat in patterns:
        cnt = len(re.findall(re.escape(pat), tcontent, flags=re.IGNORECASE))
        if cnt > 0:
            print(f"  [HIT] {tf.name:<45} | `{pat}` -> {cnt} occurrence(s)")