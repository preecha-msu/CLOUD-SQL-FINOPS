import re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
STEP4 = V2 / "07_experiments_v2/scripts/rev4_step04_surgical_manuscript_tables_and_fig1.py"
STEP5 = V2 / "07_experiments_v2/scripts/rev4_step05_fulltext_verifier_and_final_seal.py"

# 1) Add tight \renewcommand{\arraystretch}{0.88} inside tall double-column tables (tab2, tab5, tab6)
#    so Table 2's new 8-row unmerged Nickerson matrix never triggers Overfull \vbox (15.99pt) on float pages!
for tname in [
    "tab2_hardware_taxonomy_parity.tex",
    "tab5_kernel_diagnostics_and_memory_parity.tex",
    "tab6_disjoint_finops_100m.tex",
]:
    tp = SUB / "tables" / tname
    tt = tp.read_text(encoding="utf-8")
    if r"\renewcommand{\arraystretch}" not in tt:
        tt = tt.replace("\\scriptsize\n", "\\scriptsize\n\\renewcommand{\\arraystretch}{0.88}\n", 1)
        tp.write_text(tt, encoding="utf-8", newline="\n")
        print(f"  [TIGHTENED FLOAT HEIGHT] {tname} -> arraystretch=0.88")

# Persist the same arraystretch=0.88 inside rev4_step04's tab2 template so reproduce_all.py remains 100% idempotent
s4_txt = STEP4.read_text(encoding="utf-8")
if r"\renewcommand{\arraystretch}{0.88}" not in s4_txt:
    s4_txt = s4_txt.replace(
        "\\label{tab:taxonomy}\n\\scriptsize\n",
        "\\label{tab:taxonomy}\n\\scriptsize\n\\renewcommand{\\arraystretch}{0.88}\n",
        1,
    )
    STEP4.write_text(s4_txt, encoding="utf-8", newline="\n")
    print("  [SYNCED] Persisted arraystretch=0.88 into rev4_step04 template.")

# 2) Upgrade layout block in rev4_step05 to gently scale figure heights & IEEEtran float fractions so \vbox == 0 and pages == 12
s5_txt = STEP5.read_text(encoding="utf-8")

old_opt_block = re.search(
    r"# ==============================================================================\n# \[1/4\] PRECISION 12-PAGE[\s\S]*?assert len\(undef\) == 0 and len\(mult\) == 0, f\"Undefined/multiply-defined refs: \{undef\} \{mult\}\"",
    s5_txt,
)
assert old_opt_block is not None, "Could not locate [1/4] block in rev4_step05!"

new_opt_block = r'''# ==============================================================================
# [1/4] PRECISION 12-PAGE ($0 MOPC) & ZERO-OVERFULL (\hbox=0 AND \vbox=0) OPTIMIZATION
# ==============================================================================
print("=== [1/4] Precision 12-Page ($0 MOPC) & Zero-Overfull (hbox=0, vbox=0) Layout Optimization ===")
main_p = SUB / "main.tex"
mt = main_p.read_text(encoding="utf-8")

mt = re.sub(r"% === \[REV4-12PAGE-GUARD-START\] ===[\s\S]*?% === \[REV4-12PAGE-GUARD-END\] ===\n?", "", mt)
mt = mt.replace("\n\\emergencystretch=1.6em", "")

# Gently trim double-column figure widths so stacked top floats never exceed \textheight (\vbox overflow = 0)
fig_scales = [
    (r"width=0.96\textwidth]{figures/fig1_", r"width=0.87\textwidth]{figures/fig1_"),
    (r"width=0.91\textwidth]{figures/fig1_", r"width=0.87\textwidth]{figures/fig1_"),
    (r"width=0.88\textwidth]{figures/fig2_", r"width=0.79\textwidth]{figures/fig2_"),
    (r"width=0.82\textwidth]{figures/fig2_", r"width=0.79\textwidth]{figures/fig2_"),
    (r"width=0.88\textwidth]{figures/fig3_", r"width=0.79\textwidth]{figures/fig3_"),
    (r"width=0.82\textwidth]{figures/fig3_", r"width=0.79\textwidth]{figures/fig3_"),
    (r"width=0.88\textwidth]{figures/fig4_", r"width=0.80\textwidth]{figures/fig4_"),
    (r"width=0.88\textwidth]{figures/fig5_", r"width=0.80\textwidth]{figures/fig5_"),
    (r"width=0.94\textwidth]{figures/fig6_", r"width=0.86\textwidth]{figures/fig6_"),
    (r"width=0.90\textwidth]{figures/fig6_", r"width=0.86\textwidth]{figures/fig6_"),
    (r"width=0.86\textwidth]{figures/fig7_", r"width=0.80\textwidth]{figures/fig7_"),
    (r"width=0.82\textwidth]{figures/fig7_", r"width=0.80\textwidth]{figures/fig7_"),
    (r"width=0.79\textwidth]{figures/fig7_", r"width=0.80\textwidth]{figures/fig7_"),
]
for old_w, new_w in fig_scales:
    mt = mt.replace(old_w, new_w)

base_main = mt
# Sweep gentle baselinestretch candidates to pick the MOST READABLE setting achieving pages == 12 AND overfull == 0
chosen = None
for bs in ("0.985", "0.978", "0.972", "0.966", "0.960", "0.954"):
    guard = f"""% === [REV4-12PAGE-GUARD-START] ===
\\raggedbottom
\\renewcommand{{\\topfraction}}{{0.92}}
\\renewcommand{{\\dbltopfraction}}{{0.92}}
\\renewcommand{{\\textfraction}}{{0.06}}
\\renewcommand{{\\floatpagefraction}}{{0.88}}
\\renewcommand{{\\dblfloatpagefraction}}{{0.88}}
\\setlength{{\\textfloatsep}}{{5.0pt plus 1.0pt minus 1.5pt}}
\\setlength{{\\dbltextfloatsep}}{{5.0pt plus 1.0pt minus 1.5pt}}
\\setlength{{\\floatsep}}{{4.0pt plus 1.0pt minus 1.5pt}}
\\setlength{{\\dblfloatsep}}{{4.0pt plus 1.0pt minus 1.5pt}}
\\setlength{{\\intextsep}}{{4.5pt plus 1.0pt minus 1.5pt}}
\\setlength{{\\abovecaptionskip}}{{2.2pt plus 0.5pt minus 1.0pt}}
\\setlength{{\\belowcaptionskip}}{{0.0pt}}
\\setlength{{\\abovedisplayskip}}{{3.8pt plus 1.0pt minus 1.5pt}}
\\setlength{{\\belowdisplayskip}}{{3.8pt plus 1.0pt minus 1.5pt}}
\\renewcommand{{\\baselinestretch}}{{{bs}}}
\\AtBeginDocument{{\\emergencystretch=1.4em\\setlength{{\\itemsep}}{{1.0pt}}\\setlength{{\\parsep}}{{0pt}}\\setlength{{\\topsep}}{{2.0pt}}}}
% === [REV4-12PAGE-GUARD-END] ===
"""
    cand_tex = base_main.replace(r"\begin{document}", guard + r"\begin{document}", 1)
    main_p.write_text(cand_tex, encoding="utf-8", newline="\n")
    pages, overfull, undef, mult = compile_and_audit(SUB)
    print(f"  [TRY baselinestretch={bs}] pages={pages} | overfull={len(overfull)} | undef={len(undef)} | mult_lbl={len(mult)}")
    if len(overfull) > 0:
        for oh in overfull:
            print(f"    -> {oh}")
    if pages <= 12 and len(overfull) == 0 and len(undef) == 0 and len(mult) == 0:
        chosen = bs
        break

assert chosen is not None, f"Could not achieve pages<=12 & overfull==0 (last: pages={pages}, overfull={overfull})"
print(f"  >>> LOCKED OPTIMAL LAYOUT: baselinestretch={chosen} | pages={pages} | overfull=0 | undef=0 <<<")
assert pages <= 12 and len(overfull) == 0 and len(undef) == 0 and len(mult) == 0'''

s5_new = s5_txt[:old_opt_block.start()] + new_opt_block + s5_txt[old_opt_block.end():]
STEP5.write_text(s5_new, encoding="utf-8", newline="\n")
print("  [UPDATED] rev4_step05_fulltext_verifier_and_final_seal.py ready!")