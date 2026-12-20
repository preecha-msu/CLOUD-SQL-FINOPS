import re
from pathlib import Path

v2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
sub_dev = v2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

# 1. Show the VERY FIRST `! ` error in main.log with 15 lines before and 15 lines after
log_lines = (sub_dev / "main.log").read_text("utf-8", errors="replace").splitlines()
print("=== [EXACT FIRST ERROR IN main.log] ===")
for idx, ln in enumerate(log_lines):
    if ln.startswith("! "):
        for k in range(max(0, idx - 12), min(len(log_lines), idx + 18)):
            print(f"  L{k+1:04d}: {log_lines[k]}")
        break

# 2. Check per-cell `$` parity, `{}` balance, and column `&` count across tab1..tab9 & macros
print("\n=== [CELL-LEVEL LATEX AUDIT ACROSS ALL TABLES & MACROS] ===")
for tf in [sub_dev / "finops_v2_verified_macros.tex"] + sorted((sub_dev / "tables").glob("*.tex")):
    lines = tf.read_text("utf-8", errors="replace").splitlines()
    expected_cols = None
    for lno, raw_ln in enumerate(lines, 1):
        ln = raw_ln.split("%")[0] if not raw_ln.lstrip().startswith("%") else ""
        # Remove escaped \% before splitting comments accurately
        ln_nc = re.sub(r"\\%", "PCT_TOK", raw_ln)
        if "%" in ln_nc:
            ln_nc = ln_nc.split("%", 1)[0]
        ln_nc = ln_nc.replace("PCT_TOK", "\\%")
        if not ln_nc.strip():
            continue
        m_tab = re.search(r"\\begin\{tabular\}\{([^\}]+)\}", ln_nc)
        if m_tab:
            spec = re.sub(r"L\{[^\}]+\}|p\{[^\}]+\}|\|", "X", m_tab.group(1))
            expected_cols = len([c for c in spec if c in "lrcX"])
            continue
        if "\\end{tabular}" in ln_nc:
            expected_cols = None
            continue
        if expected_cols and "\\\\" in ln_nc and "\\multicolumn" not in ln_nc:
            cells = re.split(r"(?<!\\)&", ln_nc.split("\\\\")[0])
            if len(cells) != expected_cols:
                print(f"  [COL COUNT MISMATCH] {tf.name}:L{lno:03d} got {len(cells)} cols, expected {expected_cols} -> {raw_ln}")
            for ci, cell in enumerate(cells, 1):
                c_clean = re.sub(r"\\[\{\}\$]", "", cell)
                if c_clean.count("$") % 2 != 0 or c_clean.count("{") != c_clean.count("}"):
                    print(f"  [CELL IMBALANCE] {tf.name}:L{lno:03d} cell#{ci} ({{={c_clean.count('{')}, }}={c_clean.count('}')}, $={c_clean.count('$')}) -> {cell.strip()}")