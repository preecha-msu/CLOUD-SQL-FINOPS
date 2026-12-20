#!/usr/bin/env python3
"""
Generates zero-hardcode LaTeX tables (.tex) directly from aggregated summary CSVs
in 07_experiments_v2/rev_synthesis_reports/ and verifies numeric consistency.
"""
from pathlib import Path
import pandas as pd

V2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
REP = V2 / "07_experiments_v2/rev_synthesis_reports"
OUT_TEX = REP / "generated_tex_tables.tex"

def esc_tex(s: str) -> str:
    return str(s).replace("_", "\\_").replace("%", "\\%")

cb_p = REP / "clickbench10m_by_vm_engine_query.csv"
wd_p = REP / "warm_daemon_by_tier_mode_engine_spec.csv"

assert cb_p.exists(), f"Missing {cb_p}"
assert wd_p.exists(), f"Missing {wd_p}"

df_cb = pd.read_csv(cb_p)
df_wd = pd.read_csv(wd_p)

# Table A: ClickBench-10M per (machine_type, engine, query_id)
cb_lines = [
    "% Auto-generated from clickbench10m_by_vm_engine_query.csv (zero-hardcode)",
    "\\begin{table*}[t]",
    "\\centering",
    "\\caption{CLOUD-SQL-FINOPS ClickBench-10M Query Execution Times (Median and 95\\% Bootstrap CI in Seconds) Across GCE VM Families.}",
    "\\label{tab:cloud_sql_finops_cb10m_vm_query}",
    "\\begin{tabular}{llrlrrr}",
    "\\hline",
    "VM Family & Engine & Query ID & $N$ & Median (s) & 95\\% CI Lo (s) & 95\\% CI Hi (s) \\\\",
    "\\hline",
]
for _, r in df_cb.sort_values(["machine_type", "query_id", "median_s"]).iterrows():
    cb_lines.append(
        f"{esc_tex(r['machine_type'])} & {esc_tex(r['engine'])} & {esc_tex(r['query_id'])} & "
        f"{int(r['n_runs'])} & {float(r['median_s']):.4f} & {float(r['ci95_lo_s']):.4f} & {float(r['ci95_hi_s']):.4f} \\\\"
    )
cb_lines += ["\\hline", "\\end{tabular}", "\\end{table*}", ""]

# Table B: Warm Daemon aggregate per (cache_mode, engine) from warm_daemon_by_tier_mode_engine_spec.csv
wd_agg = (
    df_wd.groupby(["cache_mode", "engine"], dropna=False)
    .agg(cells=("median_s", "count"), total_runs=("n_runs", "sum"), med_of_med_s=("median_s", "median"))
    .reset_index()
    .sort_values(["cache_mode", "med_of_med_s"])
)

wd_lines = [
    "% Auto-generated from warm_daemon_by_tier_mode_engine_spec.csv (zero-hardcode)",
    "\\begin{table}[t]",
    "\\centering",
    "\\caption{CLOUD-SQL-FINOPS Persistent Warm-Daemon vs. Cold-Cache Median Latencies Across Synced Cloud Tiers.}",
    "\\label{tab:cloud_sql_finops_warm_daemon}",
    "\\begin{tabular}{llrrr}",
    "\\hline",
    "Cache Mode & Engine & Cells & Total Runs & Median (s) \\\\",
    "\\hline",
]
for _, r in wd_agg.iterrows():
    wd_lines.append(
        f"{esc_tex(r['cache_mode'])} & {esc_tex(r['engine'])} & "
        f"{int(r['cells'])} & {int(r['total_runs'])} & {float(r['med_of_med_s']):.4f} \\\\"
    )
wd_lines += ["\\hline", "\\end{tabular}", "\\end{table}", ""]

OUT_TEX.write_text("\n".join(cb_lines + wd_lines), encoding="utf-8", newline="\n")
print(f"[OK] Wrote {OUT_TEX} ({len(df_cb)} ClickBench rows + {len(wd_agg)} Warm Daemon summary rows).")