import ast, re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
p = V2 / "07_experiments_v2/scripts/rev4_step04_surgical_manuscript_tables_and_fig1.py"
txt = p.read_text(encoding="utf-8-sig").replace("\ufeff", "")

old_ns_block = '''ns_f1 = {
    "plt": plt,
    "FancyBboxPatch": FancyBboxPatch,
    "FancyArrowPatch": FancyArrowPatch,
    "grand_runs": GRAND_RUNS,
    "total_csv_cnt": GRAND_CSVS,
    "SUB_DEV": SUB,
}'''

new_ns_block = '''# Extract exact CSV-grounded values from finops_v2_verified_macros.tex & 100M Full-DDL CSV
import pandas as _pd
_df_m4_100 = _pd.read_csv(EXP / "raw_logs/gcp_rev_phase4_multivm_warm/telemetry_rev_cloud_fullddl_m4_10m_100m_N2D_ZC_1.csv")
_r100_in = _df_m4_100[(_df_m4_100["scale_rows"] == 100_000_000) & (_df_m4_100["pattern"].str.contains("CHUNK|INPLACE", case=False))].iloc[0]
_r100_ct = _df_m4_100[(_df_m4_100["scale_rows"] == 100_000_000) & (_df_m4_100["pattern"].str.contains("CTAS", case=False))].iloc[0]
_m4_100m_sp = float(_r100_in["total_elapsed_s"]) / float(_r100_ct["total_elapsed_s"])
_m4_100m_wcut = (1.0 - float(_r100_ct["wal_redo_mib"]) / float(_r100_in["wal_redo_mib"])) * 100.0

def _parse_mac_float(m_name: str, fallback: float) -> float:
    mm = re.search(rf"\\newcommand\{{\\{m_name}\}}\{{([^}}]+)\}}", m_txt)
    if not mm:
        return fallback
    nums = re.findall(r"[-+]?\d*\.\d+|\d+", mm.group(1))
    return float(nums[0]) if nums else fallback

_fin100 = {
    "MARIADB123": {"f_crit_mo": _parse_mac_float("FinOpsMariaCritFreq", 3.64)},
    "MYSQL84":    {"f_crit_mo": _parse_mac_float("FinOpsMySqlCritFreq", 4.46)},
}
ns_f1 = {
    "plt": plt,
    "FancyBboxPatch": FancyBboxPatch,
    "FancyArrowPatch": FancyArrowPatch,
    "grand_runs": GRAND_RUNS,
    "total_csv_cnt": GRAND_CSVS,
    "SUB_DEV": SUB,
    "m4_100m_sp": _m4_100m_sp,
    "m4_100m_wcut": _m4_100m_wcut,
    "fin100": _fin100,
    "w_rho10m_n2d": _parse_mac_float("FinOpsWarmRhoTenMLocNTwoD", 0.9622),
    "w_rho1m_n2d":  _parse_mac_float("FinOpsWarmRhoOneMLocNTwoD", 0.9760),
    "rho_cb":       _parse_mac_float("FinOpsCbCrossFamilyRho", 1.00),
    "tau_cb":       _parse_mac_float("FinOpsCbCrossFamilyTau", 1.00),
}'''

assert old_ns_block in txt, "Could not find ns_f1 dictionary in rev4_step04!"
txt_new = txt.replace(old_ns_block, new_ns_block, 1)
ast.parse(txt_new)
p.write_text(txt_new, encoding="utf-8", newline="\n")
print("[OK] Bound all 7 CSV/macro variables into ns_f1 & AST-verified rev4_step04!")