import re
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

m_raw = (SUB / "main.tex").read_text(encoding="utf-8")
m_lines = m_raw.splitlines()

print("======================================================================")
print(" [AUDIT 1B-1] MAIN.TEX LINES 88..176 (SEC 3, 4, 5 - DUPLICATES & FOUR GCE)")
print("======================================================================")
for i in range(87, min(176, len(m_lines))):
    print(f"  {i+1:03d}: {m_lines[i]}")

print("\n======================================================================")
print(" [AUDIT 1B-2] CROSS-LINE LATEX WHITESPACE-BEFORE-PUNCTUATION AUDIT")
print("======================================================================")
# Strip LaTeX comments the exact way TeX lexer does: % eats to end-of-line INCLUDING newline + leading spaces?
# Wait: % eats newline AND leading whitespace on next line ONLY in macro args? No, TeX ignores leading spaces on every new line!
# UNLESS there is a space BEFORE % (e.g., "loaders %comment\n.") -> TeX sees "loaders ."!
for tf in sorted([SUB / "main.tex"] + list((SUB / "tables").glob("*.tex"))):
    raw = tf.read_text(encoding="utf-8")
    # Simulate TeX comment stripping: unescaped % removes through \n plus leading spaces on next line,
    # while un-commented single \n becomes a single space.
    tex_stream = re.sub(r"(?<!\\)%[^\n]*\n[ \t]*", "", raw)
    tex_stream_1line = re.sub(r"[ \t]*\n[ \t]*", " ", tex_stream)
    hits = list(re.finditer(r"([A-Za-z0-9\}\$])\s+([.,;:\)])", tex_stream_1line))
    if hits:
        print(f"  [{tf.name}] TeX-lexer spacing bugs = {len(hits)}")
        for h in hits:
            s = max(0, h.start() - 35)
            e = min(len(tex_stream_1line), h.end() + 20)
            print(f"    -> '{h.group(0)}' | ...{tex_stream_1line[s:e]}...")

print("\n======================================================================")
print(" [AUDIT 1B-3] EXACT CSV COUNT DIFF: rev_step17 vs rev2_step09 vs rev3")
print("======================================================================")
for sc_name in ["rev_step17_master_final_synthesis.py", "rev2_step09_master_manuscript_patch_and_package.py"]:
    sp = EXP / "scripts" / sc_name
    stxt = sp.read_text(encoding="utf-8", errors="replace")
    print(f"--- {sc_name} (corpus counting logic) ---")
    for i, ln in enumerate(stxt.splitlines()[:95], 1):
        if any(k in ln for k in ("csv", "CSV", "GLOB", "rglob", "11,", "5384", "6560", "GRAND", "ACTIVE", "disk", "0.4899", "tariff", "400", "500", "150")):
            print(f"  L{i:03d}: {ln}")

print("\n======================================================================")
print(" [AUDIT 1B-4] rev2_step06 LINES 131..266 & RV/100M DATA COVERAGE")
print("======================================================================")
s_rv = EXP / "scripts/rev2_step06_clean_dups_m4_summary_and_bootstrap_predictor.py"
rv_lines = s_rv.read_text(encoding="utf-8").splitlines()
for i in range(130, len(rv_lines)):
    print(f"  {i+1:03d}: {rv_lines[i]}")

drv = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_local_warm_resource_vectors.csv")
print("\n  [LOCAL RV TIERS & SPECS]:")
print(drv.groupby(["cache_mode", "tier_rows"])["engine"].agg(["count", "nunique"]).to_string())

print("\n  [CLOUD 100M MODULE & WARM FILES]:")
for fn in [
    "raw_logs/telemetry_gcp_ultrascale_100m.csv",
    "raw_logs/gcp_live_3tier_and_100m_5engines/telemetry_gcp_100m_complete_5engines.csv",
    "raw_logs_5engines_oss/telemetry_onprem_multiscale_5engines.csv",
    "raw_logs_5engines_oss/telemetry_rev_local_warm_daemon_multiscale.csv",
]:
    fp = EXP / fn
    if fp.exists():
        df_tmp = pd.read_csv(fp)
        cols = list(df_tmp.columns)[:12]
        t_col = next((c for c in df_tmp.columns if "tier" in c or "scale" in c or "rows" in c), None)
        tiers = sorted(df_tmp[t_col].unique().tolist()) if t_col else []
        print(f"  -> {fn} | rows={len(df_tmp)} | tiers={tiers} | cols={cols}")
