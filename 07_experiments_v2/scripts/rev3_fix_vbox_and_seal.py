from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
s07 = V2 / "07_experiments_v2/scripts/rev3_step07_seal_manuscript_and_submission_bundle.py"
txt = s07.read_text(encoding="utf-8")

# 1) กระชับข้อความ Patch A, B, C ให้สั้นคมขึ้น (คืนพื้นที่แนวตั้ง ~30pt โดยตัวเลขครบ 100%)
old_a = ' (and under controlled $360\\text{ GiB}$ \\texttt{pd-ssd} Engine-Tuned vs.\\ Uniform-$65\\%$ $10^8$-row E2E runs, parallel maintenance tuning cuts PG17 from $435.9\\text{ s}$ to $284.1\\text{ s}$ [$-34.8\\%$, $\\$0.0379$/run] and ClickHouse from $279.6\\text{ s}$ to $268.8\\text{ s}$ [$\\$0.0359$/run], while DuckDB finishes in $64.2\\text{ s}$ [$\\$0.0086$/run])'
new_a = ' (on $360\\text{ GiB}$ \\texttt{pd-ssd} $10^8$-row E2E runs, engine tuning cuts PG17 from $435.9$ to $284.1\\text{ s}$ [$-34.8\\%$, $\\$0.0379$/run] and ClickHouse from $279.6$ to $268.8\\text{ s}$ [$\\$0.0359$/run], vs.\\ DuckDB $64.2\\text{ s}$ [$\\$0.0086$/run])'

old_b = ' (varying MySQL \\texttt{innodb\\_ddl\\_threads}\\,$\\in\\,\\{1,2,4\\}$ holds $2\\text{M}$-row CTAS+Idx invariant at $12.68$--$12.88\\text{ s}$ vs.\\ MariaDB\'s $20.82\\text{ s}$ bulk-load penalty; on $\\text{SF}=10$ \\texttt{lineitem}, clustered PK+\\texttt{l\\_receiptdate} indexing equalizes warm \\texttt{Q6} at $2.65$ vs.\\ $2.76\\text{ s}$, whereas wide scan \\texttt{Q12} triggers persistent MariaDB warm buffer thrashing [$111.1\\text{ s}$, $4.40\\text{ GiB}$ physical reads vs.\\ MySQL $27.3$--$67.5\\text{ s}$]; Table~\\ref{tab:memsens}A tuning likewise preserves 5-engine rank order)'
new_b = ' (MySQL \\texttt{innodb\\_ddl\\_threads}\\,$\\in\\,\\{1,2,4\\}$ keeps $2\\text{M}$-row CTAS+Idx invariant at $12.68$--$12.88\\text{ s}$ vs.\\ MariaDB $20.82\\text{ s}$; on $\\text{SF}=10$ \\texttt{lineitem}, PK+receipt indexing equalizes warm \\texttt{Q6} [$2.65$ vs.\\ $2.76\\text{ s}$], while \\texttt{Q12} causes MariaDB warm buffer thrashing [$111.1\\text{ s}$, $4.40\\text{ GiB}$ reads vs.\\ MySQL $27.3$--$67.5\\text{ s}$]; Table~\\ref{tab:memsens}A tuning preserves rank order)'

old_c = '; cross-tier $50\\text{M}$-row $S_2$ log-ratios vs.\\ $375\\text{ GiB}$ Local NVMe ($\\mathrm{LODSO}=\\ln[S_{2,\\text{tier}}/S_{2,\\text{NVMe}}]$) stay near zero on PG17 ($-0.0635$ to $+0.0021$) and MySQL ($+0.0070$ to $+0.0138$) across $150$/$360\\text{ GiB}$ \\texttt{pd-ssd}, while MariaDB remains engine-bound ($3{,}610$--$4{,}381\\text{ s}$, $\\mathrm{LODSO}=-0.1937$ to $-0.0882$)'
new_c = '; $50\\text{M}$-row $S_2$ log-ratios vs.\\ $375\\text{ GiB}$ Local NVMe ($\\mathrm{LODSO}=\\ln[S_{2,\\text{tier}}/S_{2,\\text{NVMe}}]$) stay near zero on PG17 ($-0.0635$..$+0.0021$) and MySQL ($+0.0070$..$+0.0138$) across $150$/$360\\text{ GiB}$ \\texttt{pd-ssd}, while MariaDB stays engine-bound ($3{,}610$--$4{,}381\\text{ s}$, $\\mathrm{LODSO}=-0.1937$..$-0.0882$)'

assert old_a in txt and old_b in txt and old_c in txt, "Target strings not found in rev3_step07!"
txt = txt.replace(old_a, new_a, 1).replace(old_b, new_b, 1).replace(old_c, new_c, 1)

# 2) ให้บล็อก PAGE-GUARD ทำงานทั้งกรณี n_pages > 12 หรือเจอ Overfull \vbox!
old_guard = "if n_pages > 12:"
new_guard = "if n_pages > 12 or any('vbox' in o for o in overfull):"
assert old_guard in txt, "if n_pages > 12 not found!"
txt = txt.replace(old_guard, new_guard, 1)

# 3) เพิ่มการหดช่องว่าง itemize เล็กน้อยและคลายความตึงหน้า (\raggedbottom) หากยังมี vbox ตกค้างหลังรอบ 2
old_hbox_block = """if len(overfull) > 0:
    for oh in overfull:
        print("  [OVERFULL DETAIL]:", oh)
    # Apply gentle emergency stretch if any single narrow column line spilled by a few pt
    if "\\\\emergencystretch" not in mtxt:
        mtxt = mtxt.replace("\\\\begin{document}", "\\\\begin{document}\\n\\\\emergencystretch=1.4em", 1)
        main_path.write_text(mtxt, encoding="utf-8", newline="\\n")
        compile_tex(SUB)
        n_pages, overfull, undef = inspect_log(SUB)
        print(f"[SUB COMPILE #3] pages={n_pages} | overfull={len(overfull)} | undef={len(undef)}")"""

new_hbox_block = """if len(overfull) > 0:
    for oh in overfull:
        print("  [OVERFULL DETAIL]:", oh)
    if "% [REV3-VBOX-GUARD]" not in mtxt:
        mtxt = mtxt.replace(
            "\\\\begin{document}",
            "% [REV3-VBOX-GUARD]\\n\\\\raggedbottom\\n\\\\setlength{\\\\textfloatsep}{6.0pt plus 1.0pt minus 2.0pt}\\n\\\\setlength{\\\\dbltextfloatsep}{6.0pt plus 1.0pt minus 2.0pt}\\n\\\\setlength{\\\\intextsep}{6.0pt plus 1.0pt minus 2.0pt}\\n\\\\begin{document}\\n\\\\emergencystretch=1.5em",
            1,
        )
        main_path.write_text(mtxt, encoding="utf-8", newline="\\n")
        compile_tex(SUB)
        n_pages, overfull, undef = inspect_log(SUB)
        print(f"[SUB COMPILE #3] pages={n_pages} | overfull={len(overfull)} | undef={len(undef)}")"""

assert old_hbox_block in txt, "overfull block not found!"
txt = txt.replace(old_hbox_block, new_hbox_block, 1)

# ทำความสะอาด tag SPACE-TUNE/VBOX-GUARD เก่าตอนต้นรอบด้วยเพื่อความ idempotent 100%
clean_anchor = 'mtxt = re.sub(r"%\\s*\\[REV3-B12-START\\][\\s\\S]*?%\\s*\\[REV3-B12-END\\]", "", mtxt)'
clean_extra = (
    clean_anchor + "\n"
    'mtxt = re.sub(r"% \\[REV3-SPACE-TUNE\\][\\s\\S]*?(?=\\\\begin\\{document\\})", "", mtxt)\n'
    'mtxt = re.sub(r"% \\[REV3-VBOX-GUARD\\][\\s\\S]*?(?=\\\\begin\\{document\\})", "", mtxt)\n'
    'mtxt = mtxt.replace("\\n\\\\emergencystretch=1.5em", "").replace("\\n\\\\emergencystretch=1.4em", "")'
)
txt = txt.replace(clean_anchor, clean_extra, 1)

s07.write_text(txt, encoding="utf-8", newline="\n")
print("[OK] Patched rev3_step07 with compact Rev-3 phrasing + automatic \\vbox glue relief!")
