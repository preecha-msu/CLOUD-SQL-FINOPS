import re, zipfile
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_TEX = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source"
EXP_SCRIPTS = V2 / "07_experiments_v2/scripts"

mac_p = SUB_TEX / "finops_v2_verified_macros.tex"
defined = set(re.findall(r"\\newcommand\{\\([A-Za-z]+)\}", mac_p.read_text("utf-8")))

# 1. Also check if IEEE_TCC_LaTeX_Source_Package.zip still has the intact 129-macro finops_v2_verified_macros.tex!
zip_p = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/IEEE_TCC_LaTeX_Source_Package.zip"
zip_macros = {}
if zip_p.exists():
    with zipfile.ZipFile(zip_p, "r") as zf:
        if "finops_v2_verified_macros.tex" in zf.namelist():
            ztxt = zf.read("finops_v2_verified_macros.tex").decode("utf-8", errors="replace")
            for m in re.finditer(r"\\newcommand\{\\([A-Za-z]+)\}\{(.+)\}", ztxt):
                zip_macros[m.group(1)] = m.group(2).strip()
print(f"Macros inside sealed IEEE_TCC_LaTeX_Source_Package.zip: {len(zip_macros)}")

# 2. Scan all \FinOps... macros referenced across main.tex and tables/tab*.tex
used = set()
for tf in [SUB_TEX / "main.tex"] + sorted((SUB_TEX / "tables").glob("tab*.tex")):
    used.update(re.findall(r"\\(FinOps[A-Za-z]+)", tf.read_text("utf-8")))

missing_from_disk = sorted(used - defined)
missing_from_zip  = sorted(used - set(zip_macros.keys()))
print(f"Currently defined on disk: {len(defined)} | Referenced in TeX: {len(used)}")
print(f"Missing on disk: {len(missing_from_disk)} -> {missing_from_disk}")
print(f"Missing from ZIP backup: {len(missing_from_zip)} -> {missing_from_zip}")

# 3. Search scripts for any remaining definitions if needed
found_defs = {}
for m in missing_from_disk:
    if m in zip_macros:
        found_defs[m] = zip_macros[m]
    else:
        for sp in sorted(EXP_SCRIPTS.glob("rev*.py")):
            txt = sp.read_text("utf-8", errors="ignore")
            hit = re.search(r"newcommand\{+\\+" + m + r"\}+\{([^\n]+)\}", txt)
            if hit:
                found_defs[m] = hit.group(1)
            hit2 = re.search(r'"' + m + r'"\s*:\s*"([^"]+)"', txt)
            if hit2 and m not in found_defs:
                found_defs[m] = hit2.group(1)

print(f"\nRecovered {len(found_defs)}/{len(missing_from_disk)} missing macro values:")
for k in missing_from_disk:
    print(f"  {k:<36} => {found_defs.get(k, 'NOT_FOUND')}")