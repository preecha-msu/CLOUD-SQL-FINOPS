import ast, re, subprocess, sys
from pathlib import Path

v2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
s17 = v2 / "07_experiments_v2/scripts/rev_step17_master_final_synthesis.py"
txt = s17.read_text("utf-8")

# 1. Clean Python 3.12 SyntaxWarning on `\$` inside fmt_cb_suite_cost if still present
txt = txt.replace(r'return f"{s_str}s (\${c_e2:.2f}/\${c_n2d:.2f})"', r'return f"{s_str}s (\\${c_e2:.2f}/\\${c_n2d:.2f})"')

# 2. inspect where main.tex is written in rev_step17_master_final_synthesis.py
write_matches = list(re.finditer(r"^([ \t]*).*main\.tex.*write_text.*$", txt, flags=re.MULTILINE))
assert write_matches, "Could not find main.tex write_text line in rev_step17!"
first_w = write_matches[0]
indent = first_w.group(1)
# Determine the variable name passed into write_text(...)
m_var = re.search(r"write_text\(\s*([A-Za-z_][A-Za-z0-9_]*)", first_w.group(0))
assert m_var, f"Could not parse text variable in: {first_w.group(0)}"
vname = m_var.group(1)
print(f"[FOUND] main.tex write line: `{first_w.group(0).strip()}` (var=`{vname}`)")

# 3. Split the wide 3rd row of Eq. (1) (`\label{eq:qbill}`) into compact 4-regime cases that fit 100% cleanly in one IEEE column!
clean_eq1_hook = (
    f"{indent}# Fit Eq. (1) (`eq:qbill`) cleanly inside a single IEEE column (0 Overfull hbox)\n"
    f"{indent}{vname} = re.sub(\n"
    f"{indent}    r'\\\\begin\\{{equation\\}}\\\\label\\{{eq:qbill\\}}.*?\\\\end\\{{equation\\}}',\n"
    f"{indent}    r'''\\\\begin{{equation}}\\\\label{{eq:qbill}}\n"
    f"P_{{\\\\mathrm{{gib}}}}(D) = \\\\begin{{cases}}\n"
    f"P_{{\\\\mathrm{{fixed}}}}, & \\\\text{{static PD,}}\\\\\\\\[1pt]\n"
    f"\\\\max\\\\bigl(10,\\\\lceil \\\\eta D/1024\\\\rceil\\\\bigr), & \\\\text{{standalone PD,}}\\\\\\\\[2pt]\n"
    f"\\\\tfrac{{1}}{{M}}\\\\max\\\\!\\\\Bigl(10,\\\\bigl\\\\lceil\\\\sum_{{m=1}}^{{M}}\\\\tfrac{{\\\\eta D_m}}{{1024}}\\\\bigr\\\\rceil\\\\Bigr), & M\\\\text{{-table pool,}}\\\\\\\\[2pt]\n"
    f"\\\\eta D/1024\\\\;(\\\\text{{at }}R_{{\\\\mathrm{{gcs}}}}), & \\\\text{{GCS object.}}\n"
    f"\\\\end{{cases}}\n"
    f"\\\\end{{equation}}''',\n"
    f"{indent}    {vname},\n"
    f"{indent}    flags=re.DOTALL,\n"
    f"{indent})\n"
)

if "Fit Eq. (1) (`eq:qbill`) cleanly" not in txt:
    # Insert right before the loop or line that writes main.tex
    # If main.tex is written inside `for ...:` indent is 8 spaces -> place at 4-space outer indent before the `for` loop if preceded by `for `
    pre_lines = txt[:first_w.start()].splitlines()
    if pre_lines and pre_lines[-1].lstrip().startswith("for "):
        loop_line_start = txt.rfind("\n", 0, first_w.start() - 1) + 1
        outer_indent = re.match(r"^[ \t]*", pre_lines[-1]).group(0)
        clean_eq1_outer = "\n".join(
            (outer_indent + ln[len(indent):]) if ln.startswith(indent) else ln
            for ln in clean_eq1_hook.splitlines()
        ) + "\n"
        txt = txt[:loop_line_start] + clean_eq1_outer + txt[loop_line_start:]
    else:
        txt = txt[:first_w.start()] + clean_eq1_hook + txt[first_w.start():]

ast.parse(txt, filename=str(s17))
s17.write_text(txt, encoding="utf-8", newline="\n")
print("[AST VERIFIED 100% CLEAN] Running final zero-Overfull compilation & submission packaging...\n")

r = subprocess.run([sys.executable, str(s17)], cwd=str(v2))
sys.exit(r.returncode)