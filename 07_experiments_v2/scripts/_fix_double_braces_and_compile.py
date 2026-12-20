import ast, re, subprocess, sys
from pathlib import Path

v2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
s17 = v2 / "07_experiments_v2/scripts/rev_step17_master_final_synthesis.py"
txt = s17.read_text("utf-8")

# 1. Un-double any `{{expr}}` inside f"""...""" where `expr` is actually a Python expression
#    containing `fin100[`, `tuned_med(`, or `fmt_be(`!
for py_prefix in ("fin100[", "tuned_med(", "fmt_be("):
    pat = re.compile(r"\{\{(" + re.escape(py_prefix) + r"[^\}]+)\}\}")
    matches = pat.findall(txt)
    print(f"Restoring {len(matches)} accidentally doubled Python f-expr(s) starting with `{py_prefix}`")
    txt = pat.sub(r"{\1}", txt)

# Also catch `\textbf{{{fin100[...` (triple braces where 2 were escaped -> had 4 braces `{{{{fin100...}}}}`)
for py_prefix in ("fin100[", "tuned_med(", "fmt_be("):
    pat3 = re.compile(r"\{\{\{(" + re.escape(py_prefix) + r"[^\}]+)\}\}\}")
    # Note: inside f-string, `\textbf{{{expr}}}` (3 braces) IS valid: `{{` -> literal `{`, `{expr}` -> value!
    # What failed earlier was `{{fin100[...]}}` (2 braces -> literal `{fin100[...]}`) or `{{{{fin100[...]}}}}` (4 braces -> literal `{{fin100[...]}}`).
    pat4 = re.compile(r"\{\{\{\{(" + re.escape(py_prefix) + r"[^\}]+)\}\}\}\}")
    if pat4.search(txt):
        print(f"Restoring quadruple-braced `\\textbf` f-expr(s) for `{py_prefix}`")
        txt = pat4.sub(r"{{{\1}}}", txt)

# 2. Replace `CB_LOAD_10M` (which produced `nan` because n10 CSVs store the 1,050 query runs CB_Q1..Q3)
#    with CSV-derived 3-Query Total Warm Latency & Compute Cost per 1,000 3-Query Suites ($/1K suites at active VM rates)!
old_cb_load_block = '''    cb_load_cells = " & ".join(
        "/".join(
            f"{float(df_cb[(df_cb['machine_type']==mt) & (df_cb['engine']==eg) & (df_cb['query_id']=='CB_LOAD_10M')]['elapsed_s'].median()):.1f}"
            for mt in ("e2-standard-8", "n2-standard-8", "n2d-standard-8")
        ) + "s"
        for eg in ENG_ORDER
    )'''

new_cb_load_block = '''    # Compute 3-Query Suite Sum (E2 / N2 / N2D s) & E2 vs. N2D Dollar Cost per 1,000 Suites directly from 1,050 verified runs
    R_ACT_MAP = {"e2-standard-8": 0.3208, "n2-standard-8": 0.4764, "n2d-standard-8": 0.4191}
    def fmt_cb_suite_cost(eg):
        sums = {}
        for mt in ("e2-standard-8", "n2-standard-8", "n2d-standard-8"):
            sums[mt] = sum(
                float(df_cb[(df_cb["machine_type"] == mt) & (df_cb["engine"] == eg) & (df_cb["query_id"] == q)]["elapsed_s"].median())
                for q in ("CB_Q1_FILTER_ROLLUP", "CB_Q2_URL_TOPK", "CB_Q3_USER_FUNNEL")
            )
        c_e2  = 1000.0 * sums["e2-standard-8"]  * R_ACT_MAP["e2-standard-8"]  / 3600.0
        c_n2d = 1000.0 * sums["n2d-standard-8"] * R_ACT_MAP["n2d-standard-8"] / 3600.0
        s_str = "/".join(f"{sums[m]:.2f}" for m in ("e2-standard-8", "n2-standard-8", "n2d-standard-8"))
        return f"{s_str}s (\\${c_e2:.2f}/\\${c_n2d:.2f})"
    cb_load_cells = " & ".join(fmt_cb_suite_cost(eg) for eg in ENG_ORDER)'''

if old_cb_load_block in txt:
    txt = txt.replace(old_cb_load_block, new_cb_load_block)
    txt = txt.replace(
        r"\texttt{{CB\_LOAD\_10M}} (\texttt{{E2 / N2 / N2D}} Ingest+Idx)",
        r"3-Query Sum (\texttt{{E2/N2/N2D}}, \$/1K Suites \texttt{{E2/N2D}})"
    )

# 3. Verify AST cleanly before writing!
ast.parse(txt, filename=str(s17))
s17.write_text(txt, encoding="utf-8", newline="\n")
print("[AST VERIFIED 100% CLEAN] Re-running rev_step17_master_final_synthesis.py...\n")

r = subprocess.run([sys.executable, str(s17)], cwd=str(v2))
sys.exit(r.returncode)