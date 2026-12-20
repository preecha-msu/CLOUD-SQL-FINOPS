import ast, re, subprocess, sys
from pathlib import Path

v2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
s17 = v2 / "07_experiments_v2/scripts/rev_step17_master_final_synthesis.py"
txt = s17.read_text("utf-8")

# 1. Clean Python SyntaxWarning on `\$` if still present
txt = txt.replace(r'return f"{s_str}s (\${c_e2:.2f}/\${c_n2d:.2f})"', r'return f"{s_str}s (\\${c_e2:.2f}/\\${c_n2d:.2f})"')

# 2. Show lines in rev_step17 that mention `[5/7]` or `eq:qbill` or `main.tex` so we patch with 100% precision
lines = txt.splitlines()
print("=== [ANCHOR LINES IN rev_step17_master_final_synthesis.py] ===")
for idx, ln in enumerate(lines, 1):
    if any(k in ln for k in ("eq:qbill", "[5/7]", "[6/7]", 'main.tex')):
        print(f"  L{idx:04d}: {ln}")

# 3. Inject an unconditional post-Step-5 sanitizer right after the `[5/7]` print statement!
#    At `[5/7]`, BOTH `SUB_DEV/main.tex` and `SUB_REL/main.tex` have ALREADY been written to disk,
#    and `[6/7]` (pdflatex compilation) runs right after `[5/7]`!
m5 = re.search(r'^([ \t]*)print\([^\n]*\[5/7\][^\n]*\)\s*$', txt, flags=re.MULTILINE)
assert m5, "Could not locate `[5/7]` print statement in rev_step17!"
ind = m5.group(1)

post_step5_eq1_fix = f"""
{ind}# Guarantee Eq. (1) (`eq:qbill`) fits strictly inside one IEEE column (Overfull = 0) in all submission dirs
{ind}for _sub_dir in [
{ind}    Path(r"E:\\TeachPree\\Research_Academic_Services\\PLSQL-FINOPS-V2\\08_analysis_and_manuscript_v2\\ieee_tcc_submission"),
{ind}    Path(r"E:\\TeachPree\\Research_Academic_Services\\PLSQL-FINOPS-V2\\IEEE_TCC_JOURNAL_SUBMISSION"),
{ind}]:
{ind}    _mp = _sub_dir / "main.tex"
{ind}    if _mp.exists():
{ind}        _mt = _mp.read_text("utf-8")
{ind}        _mt_new, _n_eq = re.subn(
{ind}            r"\\\\begin\\{{equation\\}}\\\\label\\{{eq:qbill\\}}.*?\\\\end\\{{equation\\}}",
{ind}            r'''\\\\begin{{equation}}\\\\label{{eq:qbill}}
P_{{\\\\mathrm{{gib}}}}(D) = \\\\begin{{cases}}
P_{{\\\\mathrm{{fixed}}}}, & \\\\text{{static PD,}}\\\\\\\\[1pt]
\\\\max\\\\bigl(10,\\\\lceil \\\\eta D/1024\\\\rceil\\\\bigr), & \\\\text{{standalone PD,}}\\\\\\\\[2pt]
\\\\tfrac{{1}}{{M}}\\\\max\\\\!\\\\Bigl(10,\\\\bigl\\\\lceil\\\\sum_{{m=1}}^{{M}}\\\\tfrac{{\\\\eta D_m}}{{1024}}\\\\bigr\\\\rceil\\\\Bigr), & M\\\\text{{-table pool,}}\\\\\\\\[2pt]
\\\\eta D/1024\\\\;(\\\\text{{at }}R_{{\\\\mathrm{{gcs}}}}), & \\\\text{{GCS object.}}
\\\\end{{cases}}
\\\\end{{equation}}''',
{ind}            _mt,
{ind}            flags=re.DOTALL,
{ind}        )
{ind}        assert _n_eq >= 1, f"eq:qbill not matched in {{_mp}}"
{ind}        _mp.write_text(_mt_new, encoding="utf-8", newline="\\n")
"""

if "Guarantee Eq. (1) (`eq:qbill`) fits strictly" not in txt:
    insert_pos = m5.end()
    txt = txt[:insert_pos] + "\n" + post_step5_eq1_fix + txt[insert_pos:]

ast.parse(txt, filename=str(s17))
s17.write_text(txt, encoding="utf-8", newline="\n")
print("\n[PATCHED AFTER [5/7] & AST VERIFIED] Launching final synthesis, compilation & ZIP packaging...\n")

r = subprocess.run([sys.executable, str(s17)], cwd=str(v2))
sys.exit(r.returncode)