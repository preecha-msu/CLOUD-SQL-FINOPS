import ast, re, subprocess, sys
from pathlib import Path

v2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
sub_dev = v2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
s17     = v2 / "07_experiments_v2/scripts/rev_step17_master_final_synthesis.py"

# 1. Inspect the exact Overfull \hbox context in main.log and line 96..108 of main.tex
log_txt = (sub_dev / "main.log").read_text("utf-8", errors="replace").splitlines()
print("=== [EXACT OVERFULL HBOX CONTEXT IN main.log] ===")
for i, ln in enumerate(log_txt):
    if "Overfull \\hbox" in ln:
        for k in range(max(0, i - 3), min(len(log_txt), i + 5)):
            print(f"  LOG L{k+1:04d}: {log_txt[k]}")

m_lines = (sub_dev / "main.tex").read_text("utf-8", errors="replace").splitlines()
print("\n=== [main.tex LINES 95..110] ===")
for lno in range(95, min(111, len(m_lines) + 1)):
    print(f"  main.tex L{lno:03d}: {m_lines[lno-1]}")

# 2. Patch rev_step17_master_final_synthesis.py:
#    (a) Clean Python 3.12 SyntaxWarning on `\$` -> `\\$`
#    (b) Wrap Eq. (1) (`\label{eq:qbill}`) or wide inline math/code at line 102 cleanly within `\columnwidth`!
s17_txt = s17.read_text("utf-8")
s17_txt = s17_txt.replace(r'return f"{s_str}s (\${c_e2:.2f}/\${c_n2d:.2f})"', r'return f"{s_str}s (\\${c_e2:.2f}/\\${c_n2d:.2f})"')

# Check what is at main.tex L98..106 and inject an exact clean column-fit rule in Step 17 right before writing main.tex
target_window = "\n".join(m_lines[94:108])
if "eq:qbill" in target_window or "P_{\\mathrm{pool}}" in target_window:
    print("\n[DETECTED] Overfull at line 102 is Eq. (1) (`eq:qbill`) overflowing single IEEE column -> splitting cleanly with `aligned`!")
    eq_fix_snippet = '''
    # Ensure Eq. (1) fits cleanly inside a single IEEE column with zero Overfull \\hbox
    m_txt = re.sub(
        r"\\\\begin\\{equation\\}\\s*\\\\label\\{eq:qbill\\}(.*?)\\\\end\\{equation\\}",
        r"""\\\\begin{equation}\\\\label{eq:qbill}
\\\\resizebox{0.89\\\\columnwidth}{!}{$\\\\displaystyle
\\\\begin{aligned}
P_{\\\\mathrm{std}}(D) &= \\\\max\\\\!\\\\left(10,\\\\left\\\\lceil\\\\frac{\\\\eta D}{1024}\\\\right\\\\rceil\\\\right), \\\\quad
P_{\\\\mathrm{pool}}(D,M) = \\\\frac{1}{M}\\\\max\\\\!\\\\left(10,\\\\left\\\\lceil\\\\sum_{j=1}^{M}\\\\frac{\\\\eta D_j}{1024}\\\\right\\\\rceil\\\\right),\\\\\\\\
\\\\tau_{\\\\mathrm{bill}}(t) &= \\\\max(60,t)
\\\\end{aligned}$}
\\\\end{equation}""",
        m_txt,
        flags=re.DOTALL,
    )
'''
else:
    print("\n[DETECTED] Applying targeted line-102 column-fit break rule before main.tex write!")
    eq_fix_snippet = '''
    # Prevent any >0pt Overfull \\hbox on long inline tokens/equations around line 102
    m_txt = m_txt.replace("\\\\begin{document}", "\\\\emergencystretch=1.5em\\n\\\\begin{document}", 1) if "\\\\emergencystretch" not in m_txt else m_txt
    m_txt = re.sub(
        r"(\\\\begin\\{equation\\}\\s*\\\\label\\{eq:qbill\\})(.*?)(\\\\end\\{equation\\})",
        lambda m: m.group(1) + "\\n\\\\resizebox{0.89\\\\columnwidth}{!}{$\\\\displaystyle " + " ".join(m.group(2).strip().splitlines()) + "$}\\n" + m.group(3),
        m_txt,
        flags=re.DOTALL,
    )
'''

anchor_write = '    for sub in (SUB_DEV, SUB_REL):\n        (sub / "main.tex").write_text(m_txt, encoding="utf-8", newline="\\n")'
if "resizebox{0.89" not in s17_txt:
    assert anchor_write in s17_txt, "Could not locate main.tex write anchor in rev_step17"
    s17_txt = s17_txt.replace(anchor_write, eq_fix_snippet + "\n" + anchor_write)

ast.parse(s17_txt, filename=str(s17))
s17.write_text(s17_txt, encoding="utf-8", newline="\n")
print("[PATCHED & AST VERIFIED] Running final zero-warning build & packaging...\n")

r = subprocess.run([sys.executable, str(s17)], cwd=str(v2))
sys.exit(r.returncode)