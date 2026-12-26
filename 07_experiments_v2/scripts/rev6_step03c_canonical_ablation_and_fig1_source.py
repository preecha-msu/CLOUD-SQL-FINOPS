import json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.linear_model import LinearRegression, ElasticNetCV
from sklearn.ensemble import RandomForestRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
OUT_DIR = EXP / "synthesis_rev6_tcc85"

# 1. Read exact lines L180..246 of rev4_step03_canonical_ledger_extrapolation_and_figs.py to guarantee 100% mathematical parity
s43 = (EXP / "scripts/rev4_step03_canonical_ledger_extrapolation_and_figs.py").read_text("utf-8").splitlines()
print("=== [1] EXACT CANONICAL FITTER CODE IN rev4_step03 (L180..246) ===")
for i in range(179, min(246, len(s43))):
    print(f"  L{i+1:03d}: {s43[i]}")

# 2. Load canonical 223-cell N2D warm dataset directly from predictions_rev2_warm_rv_loeo_loso_cells.csv
df_p = pd.read_csv(EXP / "processed_csv/predictions_rev2_warm_rv_loeo_loso_cells.csv")
n2d = df_p[df_p["vm"] == "N2D_ZB_1"].copy().reset_index(drop=True)
print(f"\n=== [2] VERIFY CANONICAL N2D CELLS (n={len(n2d)}) ===")
ape_loso_orig = 100.0 * np.abs(n2d["pred_rv_loso"] - n2d["cld_warm_s"]) / n2d["cld_warm_s"]
ape_loeo_orig = 100.0 * np.abs(n2d["pred_rv_loeo"] - n2d["cld_warm_s"]) / n2d["cld_warm_s"]
ape_raw_orig  = 100.0 * np.abs(n2d["pred_raw"] - n2d["cld_warm_s"]) / n2d["cld_warm_s"]
print(f"  Stored canonical MAPEs on n={len(n2d)}: Raw={ape_raw_orig.mean():.2f}% | RV-LOSO={ape_loso_orig.mean():.2f}% | RV-LOEO={ape_loeo_orig.mean():.2f}%")

# 3. Also print exact Figure 1 drawing block in upgrade_fig1_ieee_tcc_style.py & rev_step17_master_final_synthesis.py
print("\n=== [3] EXACT FIGURE 1 GENERATOR LINES IN upgrade_fig1_ieee_tcc_style.py ===")
uf1 = (EXP / "scripts/upgrade_fig1_ieee_tcc_style.py").read_text("utf-8").splitlines()
for i, ln in enumerate(uf1, 1):
    print(f"  L{i:03d}: {ln}")