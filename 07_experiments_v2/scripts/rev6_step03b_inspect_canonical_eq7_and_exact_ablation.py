from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"

print("=== [1] INSPECT CANONICAL EQ.(7) IMPLEMENTATION IN rev2_step02 & rev4_step03 ===")
for sname in ["rev2_step02_ledger_bq_and_model_proto.py", "rev4_step03_canonical_ledger_extrapolation_and_figs.py"]:
    sp = EXP / "scripts" / sname
    if sp.exists():
        print(f"\n--- {sname} ---")
        lines = sp.read_text("utf-8", errors="replace").splitlines()
        for idx, ln in enumerate(lines, 1):
            if any(k in ln for k in ("nnls", "phi", "9500", "6884", "bw_", "1469", "mape", "loso", "loeo", "Ridge", "beta", "pred", "72.0", "223")):
                print(f"  L{idx:03d}: {ln[:135]}")

pred_csv = EXP / "processed_csv/predictions_rev2_warm_rv_loeo_loso_cells.csv"
if pred_csv.exists():
    df_p = pd.read_csv(pred_csv)
    print(f"\n=== [2] EXISTING predictions_rev2_warm_rv_loeo_loso_cells.csv (rows={len(df_p)}) ===")
    print("  Columns:", list(df_p.columns))
    print(df_p.head(3).to_string())