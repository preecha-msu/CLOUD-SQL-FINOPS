import csv, json, re, subprocess
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import spearmanr, kendalltau

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
EXP = V2 / "07_experiments_v2"
MF = json.loads((V2 / "IEEE_TCC_JOURNAL_SUBMISSION/artifact_verification_manifest.json").read_text("utf-8"))

print("=== [1] ALL 24 REVISION CSVs + BASELINE TELEMETRY FEATURE COVERAGE ===")
rev_files, base_files = [], []
for item in MF["active_telemetry_csvs"]:
    rel_p = item["path"] if isinstance(item, dict) else str(item)
    fp = V2 / rel_p
    if not fp.exists():
        hits = list(EXP.rglob(Path(rel_p).name))
        fp = hits[0] if hits else fp
    with fp.open("r", encoding="utf-8", errors="replace") as f:
        rdr = csv.reader(f)
        hdr = next(rdr, [])
        nr = sum(1 for _ in rdr)
    if "telemetry_rev_" in fp.name.lower():
        rev_files.append((fp, nr, hdr))
    else:
        base_files.append((fp, nr, hdr))

rev_sum = 0
for fp, nr, _ in sorted(rev_files, key=lambda x: x[0].name):
    rev_sum += nr
    print(f"  [REV ] {fp.name:<58} | rows={nr:5,d}")
print(f"  >>> TOTAL REVISION RUNS across {len(rev_files)} CSVs = {rev_sum:,d}")

print("\n  --- Baseline CSVs containing Kernel/Cgroup Resource Vectors (CPU / Block IO / WAL) ---")
feat_keys = {"cgroup_cpu_s", "blk_read_mb", "blk_read_mib", "blk_write_mb", "blk_write_mib", "wal_or_redo_mib", "wal_redo_mib"}
for fp, nr, hdr in sorted(base_files, key=lambda x: x[0].name):
    present = sorted(feat_keys.intersection(hdr))
    if present:
        print(f"  [FEAT] {fp.name:<54} | rows={nr:4d} | {present}")

print("\n=== [2] WARM vs COLD_CACHE: RANK, PAIRWISE, REGRET, BLOCK-BOOT & PER-MODULE E_CAL ===")
warm_map = {}
for fp, nr, _ in rev_files:
    fn = fp.name.lower()
    if "warm" in fn and "tpch" not in fn:
        warm_map[fp.name] = fp
print("  Matched multiscale warm CSVs:", list(warm_map.keys()))

p_loc = [v for k, v in warm_map.items() if "local" in k.lower()]
p_n2d = [v for k, v in warm_map.items() if "n2d" in k.lower()]
p_n2  = [v for k, v in warm_map.items() if "_n2_" in k.lower()]

if p_loc and p_n2d:
    dfl = pd.read_csv(p_loc[0])
    dfc = pd.read_csv(p_n2d[0])
    rng = np.random.default_rng(2026)
    for mode_tag in sorted(dfl["cache_mode"].unique()):
        sl = dfl[dfl["cache_mode"] == mode_tag]
        sc_df = dfc[dfc["cache_mode"] == mode_tag]
        gl = sl.groupby(["tier_rows", "engine", "spec"])["elapsed_s"].median().rename("t_loc")
        gc = sc_df.groupby(["tier_rows", "engine", "spec"])["elapsed_s"].median().rename("t_cld")
        m = pd.concat([gl, gc], axis=1).dropna().reset_index()
        m["mod"] = m["spec"].str.split("_").str[0]
        print(f"\n  >>> MODE = {mode_tag} (Local vs GCE N2D, {len(m)} matched cells) <<<")
        for tr, grp in m.groupby("tier_rows"):
            rho, _ = spearmanr(grp["t_loc"], grp["t_cld"])
            tau, _ = kendalltau(grp["t_loc"], grp["t_cld"])
            blocks = [g for _, g in grp.groupby(["engine", "mod"])]
            b_rhos = []
            for _ in range(2000):
                idx = rng.integers(0, len(blocks), size=len(blocks))
                samp = pd.concat([blocks[i] for i in idx], ignore_index=True)
                if samp["t_loc"].std() > 0 and samp["t_cld"].std() > 0:
                    rb, _ = spearmanr(samp["t_loc"], samp["t_cld"])
                    if not np.isnan(rb):
                        b_rhos.append(rb)
            lo, hi = np.percentile(b_rhos, [2.5, 97.5]) if b_rhos else (np.nan, np.nan)
            ape = np.abs(grp["t_loc"] - grp["t_cld"]) / np.maximum(grp["t_cld"], 1e-9) * 100.0
            cape60 = np.abs(np.maximum(60.0, grp["t_loc"]) - np.maximum(60.0, grp["t_cld"])) / np.maximum(60.0, grp["t_cld"]) * 100.0

            regrets, pw_ok, pw_tot, top1_ok, n_sp = [], 0, 0, 0, 0
            for sp, sgrp in grp.groupby("spec"):
                if len(sgrp) < 2:
                    continue
                n_sp += 1
                w_idx = sgrp["t_loc"].idxmin()
                best_c = sgrp["t_cld"].min()
                pick_c = sgrp.loc[w_idx, "t_cld"]
                reg = (pick_c - best_c) / max(best_c, 1e-9) * 100.0
                regrets.append(reg)
                if reg < 1e-6:
                    top1_ok += 1
                vl, vc = sgrp["t_loc"].to_numpy(), sgrp["t_cld"].to_numpy()
                for i in range(len(vl)):
                    for j in range(i + 1, len(vl)):
                        if (vl[i] - vl[j]) * (vc[i] - vc[j]) > 0:
                            pw_ok += 1
                        pw_tot += 1
            print(
                f"    Tier={int(tr):10,d} | rho={rho:.4f} [{lo:.3f},{hi:.3f}] | tau={tau:.4f} "
                f"| TimeMAPE={ape.mean():5.1f}% (Md={ape.median():4.1f}%) | Cost60sMAPE={cape60.mean():4.1f}% "
                f"| Top1={top1_ok}/{n_sp} | Regret={np.mean(regrets):4.2f}% (Max={np.max(regrets):4.2f}%) "
                f"| Pairwise={pw_ok}/{pw_tot} ({100*pw_ok/max(pw_tot,1):.1f}%)"
            )

        if "WARM" in str(mode_tag).upper():
            rows_ec = []
            for (tr, eg, md), egrp in m.groupby(["tier_rows", "engine", "mod"]):
                mp = dict(zip(egrp["spec"], zip(egrp["t_loc"], egrp["t_cld"])))
                bk, ok = f"{md}_BASE", f"{md}_OPT"
                if bk in mp and ok in mp:
                    sl_r = mp[bk][0] / max(mp[ok][0], 1e-9)
                    sc_r = mp[bk][1] / max(mp[ok][1], 1e-9)
                    ec = abs(sl_r - sc_r) / max(sc_r, 1e-9) * 100.0
                    rows_ec.append({"tier": int(tr), "mod": md, "ecal": ec})
            piv = pd.DataFrame(rows_ec).pivot_table(index="mod", columns="tier", values="ecal", aggfunc="mean")
            print("\n  --- Per-Module Speedup Calibration Error E_cal^(m) (%) [WARM] ---")
            print(piv.round(1).to_string())

print("\n=== [3] CLOUD LIFECYCLE LOGS (VM BOOT/PULL OVERHEAD) & GCLOUD READINESS ===")
for lf in sorted(EXP.rglob("*.log")) + sorted(EXP.rglob("*lifecycle*.json")) + sorted(EXP.rglob("*billing*.json")):
    if any(k in lf.name.lower() for k in ("cloud", "gce", "phase3", "phase4", "lifecycle", "billing")):
        sz = lf.stat().st_size
        print(f"  Log/JSON: {lf.relative_to(EXP)} ({sz:,d} B)")

try:
    r_gc = subprocess.run(["gcloud", "config", "get-value", "project"], capture_output=True, text=True, timeout=10, shell=True)
    print(f"  gcloud active project: {r_gc.stdout.strip() or r_gc.stderr.strip()}")
except Exception as e:
    print(f"  gcloud check error: {e}")