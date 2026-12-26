import datetime, hashlib, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "07_experiments_v2"
OUT7 = EXP / "synthesis_rev7_v21"
OUT8 = EXP / "synthesis_rev8_v22"
SUB_DIR = ROOT / "IEEE_TCC_JOURNAL_SUBMISSION"
rep_p = ROOT / "reproduce_all.py"

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

# 1. Fix Python 3.12+ SyntaxWarning ('\%' -> r'\%') & V2.2 banner in reproduce_all.py
rt = rep_p.read_text("utf-8")
rt = rt.replace('("5.40\\%" not in main_tex)', '(r"5.40\\%" not in main_tex)')
rt = rt.replace('"48.4\\%" in main_tex', 'r"48.4\\%" in main_tex')
rt = rt.replace('"45.44\\%" in main_tex', 'r"45.44\\%" in main_tex')
rt = rt.replace("CLOUD-SQL-FINOPS (V2.1): 35-GATE V2.2", "CLOUD-SQL-FINOPS (V2.2): 35-GATE")
rep_p.write_text(rt, encoding="utf-8", newline="\n")

# 2. Replace hardcoded r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2" in all scripts under 07_experiments_v2/scripts/
#    with portable relative path Path(__file__).resolve().parents[2] so renaming folder to CLOUD-SQL-FINOPS works seamlessly!
old_path_lit = 'Path(r"E:\\TeachPree\\Research_Academic_Services\\PLSQL-FINOPS-V2")'
patched_scripts = 0
for sp in sorted((EXP / "scripts").glob("*.py")):
    if sp.name == "rev8_v22_step03c_zero_syntaxwarning_and_rename_ready.py":
        continue
    st = sp.read_text("utf-8", errors="replace")
    orig = st
    st = st.replace(old_path_lit, "Path(__file__).resolve().parents[2]")
    if st != orig:
        sp.write_text(st, encoding="utf-8", newline="\n")
        patched_scripts += 1

# 3. Also ensure README.md and top-level docs use CLOUD-SQL-FINOPS (not PLSQL-FINOPS)
patched_docs = 0
for dp in sorted(ROOT.glob("*.md")) + sorted(SUB_DIR.glob("*.md")) + sorted(SUB_DIR.glob("*.txt")):
    if dp.name in {"SHA256SUMS.txt", "SHA256-Manifest.txt"}:
        continue
    dt = dp.read_text("utf-8", errors="replace")
    if "PLSQL-FINOPS" in dt:
        dp.write_text(dt.replace("PLSQL-FINOPS-V2", "CLOUD-SQL-FINOPS").replace("PLSQL-FINOPS", "CLOUD-SQL-FINOPS"), encoding="utf-8", newline="\n")
        patched_docs += 1

print(f"[OK] Fixed SyntaxWarnings in reproduce_all.py | Portable-patched {patched_scripts} scripts & {patched_docs} docs for CLOUD-SQL-FINOPS!")

# 4. Reseal manifests & checksums
man_json = SUB_DIR / "artifact_verification_manifest.json"
m_obj = json.loads(man_json.read_text("utf-8")) if man_json.exists() else {}
m_obj["sealed_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
m_obj["reproduce_entrypoint_sha256"] = sha256_file(rep_p)
man_json.write_text(json.dumps(m_obj, indent=2), encoding="utf-8", newline="\n")

sums_lines = [f"{sha256_file(fp)}  {fp.name}" for fp in sorted(SUB_DIR.glob("*")) if fp.is_file() and fp.name != "SHA256SUMS.txt"]
(SUB_DIR / "SHA256SUMS.txt").write_text("\n".join(sums_lines) + "\n", encoding="utf-8", newline="\n")

root_man = ROOT / "SHA256-Manifest.txt"
existing_map = {}
if root_man.exists():
    for ln in root_man.read_text("utf-8").splitlines():
        parts = ln.strip().split(None, 1)
        if len(parts) == 2 and (ROOT / parts[1].strip()).is_file():
            existing_map[parts[1].strip()] = sha256_file(ROOT / parts[1].strip())
for fp in sorted(OUT7.glob("*.csv")) + sorted(OUT8.glob("*.csv")) + [OUT8 / "CLEANROOM_REPRODUCTION_AUDIT_REPORT.md", rep_p] + sorted(SUB_DIR.glob("*")):
    if fp.is_file():
        existing_map[fp.relative_to(ROOT).as_posix()] = sha256_file(fp)
root_man.write_text("\n".join(f"{dg}  {rf}" for rf, dg in sorted(existing_map.items())) + "\n", encoding="utf-8", newline="\n")

# Run with -W error::SyntaxWarning to prove ZERO Python warnings!
rc = subprocess.run([sys.executable, "-X", "utf8", "-W", "error::SyntaxWarning", str(rep_p), "--verify-only"], cwd=str(ROOT))
if rc.returncode != 0:
    sys.exit(rc.returncode)
