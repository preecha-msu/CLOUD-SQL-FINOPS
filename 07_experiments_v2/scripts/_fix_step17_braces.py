import ast
import re
from pathlib import Path

p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\rev_step17_master_final_synthesis.py")
raw_lines = p.read_text("utf-8").splitlines()

fixed_lines = []
for ln in raw_lines:
    if "FinOpsGcsColdSpanS" in ln and "gcs_cold_min" in ln:
        ln = r"\\newcommand{{\\FinOpsGcsColdSpanS}}{{{gcs_cold_min:.2f}\\text{{--}}{gcs_cold_max:.2f}\\text{{ s}}}}"
    elif "Cold GCS Fetch+Scan" in ln and "gcs_cold_min" in ln:
        ln = ln.replace("{gcs_cold_max:.2f}\\text{{s}}}}$", "{gcs_cold_max:.2f}}}\\text{{s}}$")
        ln = ln.replace("{gcs_cold_max:.2f}\\\\text{{s}}}}$", "{gcs_cold_max:.2f}}}\\\\text{{s}}$")
    # Fix empty LaTeX macro suffix `{}` inside single-line f"..." strings (e.g., \FinOps...{} -> \FinOps...{{}})
    if ln.lstrip().startswith('f"') or 'f"\\' in ln or 'f"ClickHouse' in ln or 'f"CTAS' in ln:
        ln = re.sub(r"(\\[A-Za-z]+)\{\}", r"\1{{}}", ln)
    fixed_lines.append(ln)

src = "\n".join(fixed_lines) + "\n"

def is_valid_py_fexpr(content: str) -> bool:
    s = content.strip()
    if not s:
        return False
    try:
        ast.parse("f'{" + content.replace("\\", "\\\\").replace("'", "\\'") + "}'")
        return True
    except SyntaxError:
        return False

def sanitize_fstring_body(body: str) -> str:
    out = []
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if ch == "{":
            if i + 1 < n and body[i + 1] == "{":
                out.append("{{")
                i += 2
                continue
            j = i + 1
            found = -1
            while j < n:
                if body[j] == "{":
                    if j + 1 < n and body[j + 1] == "{":
                        j += 2
                        continue
                    else:
                        break
                elif body[j] == "}":
                    if j + 1 < n and body[j + 1] == "}":
                        cand = body[i + 1 : j]
                        if is_valid_py_fexpr(cand):
                            found = j
                            break
                        j += 2
                        continue
                    found = j
                    break
                j += 1
            if found != -1 and is_valid_py_fexpr(body[i + 1 : found]):
                out.append(body[i : found + 1])
                i = found + 1
            else:
                out.append("{{")
                i += 1
        elif ch == "}":
            if i + 1 < n and body[i + 1] == "}":
                out.append("}}")
                i += 2
            else:
                out.append("}}")
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)

src_clean = re.sub(
    r'f"""(.*?)"""',
    lambda m: 'f"""' + sanitize_fstring_body(m.group(1)) + '"""',
    src,
    flags=re.DOTALL,
)

# Full-file AST parse gate before saving
ast.parse(src_clean, filename=str(p))
p.write_text(src_clean, encoding="utf-8", newline="\n")
print("[AST VERIFIED 100% CLEAN] rev_step17_master_final_synthesis.py saved and syntax-checked!")