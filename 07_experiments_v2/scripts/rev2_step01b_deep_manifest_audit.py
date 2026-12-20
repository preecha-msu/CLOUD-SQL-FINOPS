import csv, json, re
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import spearmanr, kendalltau

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
MF_P = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/artifact_verification_manifest.json"
SUB_DIR = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
EXP_DIR = V2 / "07_experiments_v2"

mf = json.loads(MF_P.read_text("utf-8"))
act_list = mf["active_telemetry_csvs"]

print("=== [A1] MANIFEST-VERIFIED 60-CSV INVENTORY & TELEMETRY SCHEMAS ===")
print(f"Manifest active_telemetry_csvs entries: {len(act_list)}")
suite_rows = defaultdict(int)
suite_cnt = defaultdict(int)
schema_map = {}
resolved_paths = {}

for item in act_list:
    rel_p = item["path"] if isinstance(item, dict) else str(item)
    fp = V2 / rel_p
    if not fp.exists():
        hits = list(EXP_DIR.rglob(Path(rel_p).name))
        fp = hits[0] if hits else fp
    resolved_paths[fp.name] = fp
    with fp.open("r", encoding="utf-8", errors="replace") as f:
        rdr = csv.reader(f)
        hdr = next(rdr, [])
        nr = sum(1 for _ in rdr)
    fn = fp.name.lower()
    if "warm_daemon_multiscale" in fn:
        cat = "1_REV_WARM_MULTISCALE"
    elif "clickbench10m_n10" in fn:
        cat = "2_REV_CLICKBENCH_7VM_N10"
    elif "uniform65_vs_enginetuned" in fn:
        cat = "3_REV_TUNED_VS_UNIFORM65"
    elif "concurrency_10m" in fn:
        cat = "4_REV_CONCURRENCY_10M"
    elif "warm_tpch_sf1" in fn:
        cat = "5_REV_WARM_TPCH_SF1"
    elif "gcs" in fn:
        cat = "6_REV_GCS_PARQUET"
    elif "fullddl_m4" in fn:
        cat = "7_REV_FULLDDL_M4"
    else:
        cat = "0_BASELINE_CORPUS"
    suite_rows[cat] += nr
    suite_cnt[cat] += 1
    schema_map[cat] = hdr

tot_r = 0
for cat in sorted(suite_rows):
    tot_r += suite_rows[cat]
    print(f"  {cat:<26} | CSVs={suite_cnt[cat]:2d} | runs={suite_rows[cat]:6,d}")
    print(f"     cols: {schema_map[cat]}")
print(f"  >>> VERIFIED GRAND TOTAL = {tot_r:,d} runs across {len(act_list)} CSVs")

# Inspect baseline telemetry columns (check if cpu/io/rss/wal exist in baseline)
print("\n  --- Unique Telemetry Columns in 0_BASELINE_CORPUS ---")
base_cols = set()
for fn, fp in resolved_paths.items():
    if "telemetry_rev_" not in fn.lower() and fp.exists():
        with fp.open("r", encoding="utf-8", errors="replace") as f:
            base_cols.update(next(csv.reader(f), []))
print(f"  Baseline union cols: {sorted(base_cols)}")

print("\n=== [A2] WARM vs COLD_CACHE: RANK, PAIRWISE, REGRET, BLOCK-BOOT & E_CAL ===")
p_loc = resolved_paths.get("telemetry_rev_local_warm_daemon_multiscale.csv")
p_n2d = [v for k, v in resolved_paths.items() if "n2d" in k and "warm_daemon_multiscale" in k]
p_n2  = [v for k, v in resolved_paths.items() if "_n2_" in k and "warm_daemon_multiscale" in k]

if p_loc and p_n2d:
    dfl = pd.read_csv(p_loc)
    dfc = pd.read_csv(p_n2d[0])
    print(f"  Loaded Local ({len(dfl)} rows) & Cloud N2D ({p_n2d[0].name}, {len(dfc)} rows)")
    print(f"  cache_mode counts (Local): {dfl['cache_mode'].value_counts().to_dict()}")
    print(f"  cache_mode counts (N2D)  : {dfc['cache_mode'].value_counts().to_dict()}")

    for mode_tag in sorted(dfl["cache_mode"].unique()):
        sl = dfl[dfl["cache_mode"] == mode_tag]
        sc_df = dfc[dfc["cache_mode"] == mode_tag]
        gl = sl.groupby(["tier_rows", "engine", "spec"])["elapsed_s"].median().rename("t_loc")
        gc = sc_df.groupby(["tier_rows", "engine", "spec"])["elapsed_s"].median().rename("t_cld")
        m = pd.concat([gl, gc], axis=1).dropna().reset_index()
        m["mod"] = m["spec"].str.split("_").str[0]
        print(f"\n  >>> CACHE_MODE = {mode_tag} (Local vs GCE N2D) <<<")
        rng = np.random.default_rng(2026)

        for tr, grp in m.groupby("tier_rows"):
            rho, _ = spearmanr(grp["t_loc"], grp["t_cld"])
            tau, _ = kendalltau(grp["t_loc"], grp["t_cld"])
            # Block bootstrap by (engine, mod) clusters
            blocks = [g for _, g in grp.groupby(["engine", "mod"])]
            b_rhos = []
            for _ in range(2000):
                idx = rng.integers(0, len(blocks), size=len(blocks))
                samp = pd.concat([blocks[i] for i in idx], ignore_index=True)
                if samp["t_loc"].std() > 0 and samp["t_cld"].std() > 0:
                    r_b, _ = spearmanr(samp["t_loc"], samp["t_cld"])
                    if not np.isnan(r_b):
                        b_rhos.append(r_b)
            ci_lo, ci_hi = np.percentile(b_rhos, [2.5, 97.5]) if b_rhos else (np.nan, np.nan)

            ape = np.abs(grp["t_loc"] - grp["t_cld"]) / np.maximum(grp["t_cld"], 1e-9) * 100.0
            # Ephemeral 60s-floor cost APE vs Active per-second cost APE
            c_loc_60 = np.maximum(60.0, grp["t_loc"])
            c_cld_60 = np.maximum(60.0, grp["t_cld"])
            cape_60 = np.abs(c_loc_60 - c_cld_60) / c_cld_60 * 100.0

            # Top-1 winner accuracy, Relative Regret, and Pairwise within-spec accuracy
            regrets, pw_ok, pw_tot, top1_ok, n_sp = [], 0, 0, 0, 0
            for sp, sgrp in grp.groupby("spec"):
                if len(sgrp) < 2:
                    continue
                n_sp += 1
                win_idx = sgrp["t_loc"].idxmin()
                best_c = sgrp["t_cld"].min()
                pick_c = sgrp.loc[win_idx, "t_cld"]
                reg = (pick_c - best_c) / max(best_c, 1e-9) * 100.0
                regrets.append(reg)
                if reg < 1e-6:
                    top1_ok += 1
                vals_l = sgrp["t_loc"].to_numpy()
                vals_c = sgrp["t_cld"].to_numpy()
                for i in range(len(vals_l)):
                    for j in range(i + 1, len(vals_l)):
                        if (vals_l[i] - vals_l[j]) * (vals_c[i] - vals_c[j]) > 0:
                            pw_ok += 1
                        pw_tot += 1

            # Refactoring decision accuracy (does OPT beat BASE on both?)
            ref_ok, ref_tot = 0, 0
            for (eg, md), egrp in grp.groupby(["engine", "mod"]):
                mp = dict(zip(egrp["spec"], zip(egrp["t_loc"], egrp["t_cld"])))
                bk, ok = f"{md}_BASE", f"{md}_OPT"
                if bk in mp and ok in mp:
                    ref_tot += 1
                    if (mp[ok][0] < mp[bk][0]) == (mp[ok][1] < mp[bk][1]):
                        ref_ok += 1

            print(
                f"    Tier={int(tr):10,d} | rho={rho:.4f} [{ci_lo:.3f},{ci_hi:.3f}] | tau={tau:.4f} "
                f"| TimeMAPE={ape.mean():5.1f}% (Md={ape.median():4.1f}%) | Cost60sMAPE={cape_60.mean():4.1f}%"
            )
            print(
                f"       Top1={top1_ok}/{n_sp} | Regret_mean={np.mean(regrets):5.2f}% (max={np.max(regrets):5.2f}%) "
                f"| Pairwise={pw_ok}/{pw_tot} ({100*pw_ok/max(pw_tot,1):.1f}%) "
                f"| RefactorSign={ref_ok}/{ref_tot} ({100*ref_ok/max(ref_tot,1):.1f}%)"
            )

        if "WARM" in str(mode_tag).upper():
            print("\n  --- Per-Module E_cal^(m) Breakdown (WARM Mode, Local vs N2D) ---")
            rows_ec = []
            for (tr, eg, md), egrp in m.groupby(["tier_rows", "engine", "mod"]):
                mp = dict(zip(egrp["spec"], zip(egrp["t_loc"], egrp["t_cld"])))
                bk, ok = f"{md}_BASE", f"{md}_OPT"
                if bk in mp and ok in mp:
                    sl_r = mp[bk][0] / max(mp[ok][0], 1e-9)
                    sc_r = mp[bk][1] / max(mp[ok][1], 1e-9)
                    ec = abs(sl_r - sc_r) / max(sc_r, 1e-9) * 100.0
                    rows_ec.append({"tier": int(tr), "mod": md, "sp_cld": sc_r, "ecal": ec})
            ec_df = pd.DataFrame(rows_ec)
            piv = ec_df.pivot_table(index="mod", columns="tier", values="ecal", aggfunc="mean")
            print(piv.round(1).to_string())

print("\n=== [A3] RECURSIVE CPUINFO / HW MANIFESTS & LIFECYCLE BOOT/PULL LOGS ===")
for hp in sorted(EXP_DIR.rglob("*hw*")) + sorted(EXP_DIR.rglob("*cpu*")):
    if hp.is_file() and hp.suffix.lower() in (".json", ".txt", ".log", ".csv"):
        txt = hp.read_text("utf-8", errors="replace")
        cpus = sorted(set(m.strip() for m in re.findall(r"model name\s*:\s*([^\n\r\"\\]+)", txt)))
        if cpus or "cpu" in hp.name.lower() or "hw" in hp.name.lower():
            print(f"  {hp.relative_to(EXP_DIR)} -> models={cpus if cpus else txt[:100].strip()}")

# Check ClickBench 7-VM CSV cpu_model column directly!
print("\n  --- Verified `cpu_model` values recorded inside ClickBench 7-VM CSVs ---")
for fn, fp in sorted(resolved_paths.items()):
    if "clickbench10m_n10" in fn.lower() and fp.exists():
        cdf = pd.read_csv(fp)
        cmods = cdf["cpu_model"].unique().tolist() if "cpu_model" in cdf.columns else ["N/A"]
        mtypes = cdf["machine_type"].unique().tolist() if "machine_type" in cdf.columns else ["N/A"]
        zns = cdf["zone"].unique().tolist() if "zone" in cdf.columns else ["N/A"]
        print(f"  {fn:<56} | type={mtypes} | zone={zns} | cpu={cmods}")

# Check LaTeX formatted residual phrases
print("\n=== [A4] LATEX-AWARE RESIDUAL & OVERCLAIM SCAN ===")
rx_map = {
    "Audit_Logs": r"Audit[\s~]+Logs",
    "1690_count": r"1[\s,\{\}]*690",
    "EXPLAIN": r"EXPLAIN",
    "merged_claim": r"merged",
    "modulo": r"\bmodulo\b",
    "proving": r"\bproving\b",
    "algebraically": r"algebraically",
    "four_GCE": r"four[\s~]+GCE",
    "Zero_Missing": r"Zero[\s~]+Missing",
    "9.3_ratio": r"9\.3",
}
for tf in [SUB_DIR / "main.tex"] + sorted((SUB_DIR / "tables").glob("*.tex")):
    tc = tf.read_text("utf-8", errors="replace")
    for k, rx in rx_map.items():
        hits = re.findall(rx, tc, flags=re.IGNORECASE)
        if hits:
            print(f"  {tf.name:<45} | {k:<15} -> {len(hits)} hit(s)")