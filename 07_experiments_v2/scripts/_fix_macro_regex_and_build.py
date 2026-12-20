import ast, subprocess, sys
from pathlib import Path

v2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
s17 = v2 / "07_experiments_v2/scripts/rev_step17_master_final_synthesis.py"
txt = s17.read_text("utf-8")

# Replace non-nested `\{[^\}]+\}` in set_macro with full-line greedy match `^\\newcommand\{\\{name}\}\{.*\}$`
old_fn = '''    def set_macro(txt, name, val):
        pat = rf"\\\\newcommand\\{{\\\\{name}\\}}\\{{[^\\}}]+\\}}"
        rep = f"\\\\newcommand{{\\\\{name}}}{{{val}}}"
        if re.search(pat, txt):
            return re.sub(pat, lambda _: rep, txt)
        return txt.rstrip() + "\\n" + rep + "\\n"'''

new_fn = '''    def set_macro(txt, name, val):
        pat = rf"^\\\\newcommand\\{{\\\\{name}\\}}\\{{.*\\}}$"
        rep = f"\\\\newcommand{{\\\\{name}}}{{{val}}}"
        if re.search(pat, txt, flags=re.MULTILINE):
            return re.sub(pat, lambda _: rep, txt, flags=re.MULTILINE)
        return txt.rstrip() + "\\n" + rep + "\\n"'''

if "flags=re.MULTILINE" not in txt:
    assert 'pat = rf"\\\\newcommand' in txt, "Could not find set_macro pattern in rev_step17"
    txt = txt.replace(
        'pat = rf"\\\\newcommand\\{{\\\\{name}\\}}\\{{[^\\}}]+\\}}"',
        'pat = rf"^\\\\newcommand\\{{\\\\{name}\\}}\\{{.*\\}}$"'
    ).replace(
        "if re.search(pat, txt):\n            return re.sub(pat, lambda _: rep, txt)",
        "if re.search(pat, txt, flags=re.MULTILINE):\n            return re.sub(pat, lambda _: rep, txt, flags=re.MULTILINE)"
    )

ast.parse(txt, filename=str(s17))
s17.write_text(txt, encoding="utf-8", newline="\n")
print("[PATCHED set_macro REGEX & AST VERIFIED] Running Step 17 full compilation & packaging...\n")

r = subprocess.run([sys.executable, str(s17)], cwd=str(v2))
sys.exit(r.returncode)