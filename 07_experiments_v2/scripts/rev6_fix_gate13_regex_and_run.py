import hashlib, subprocess, sys
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
rep_p = V2 / "reproduce_all.py"

txt = rep_p.read_text("utf-8")
old_blk = '''    s_counts = [int(x.replace("{,}", "").replace(",", "")) for x in re.findall(r"CSVs\\s*=\\s*(\\d+(?:\\{,\\}\\d+|,\\d+)?)", t2_ex)]
    c_counts = [int(x) for x in re.findall(r"\\((\\d+)\\s*CSVs\\s*=", t2_ex)]'''

new_blk = '''    pairs = re.findall(r"\\(\\$?(\\d+)\\$?\\s*CSVs\\s*\\$?=\\s*(\\d+(?:\\{,\\}\\d+|,\\d+)?)\\$?\\)", t2_ex)
    c_counts = [int(c) for c, _ in pairs]
    s_counts = [int(s.replace("{,}", "").replace(",", "")) for _, s in pairs]'''

assert old_blk in txt, "Target Gate 13 regex block not found in reproduce_all.py"
rep_p.write_text(txt.replace(old_blk, new_blk, 1), encoding="utf-8", newline="\n")

# Refresh root SHA256-Manifest.txt & IEEE_TCC_JOURNAL_SUBMISSION/SHA256SUMS.txt
def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

sums_lines = []
for fp in sorted(SUB_DIR.glob("*")):
    if fp.is_file() and fp.name != "SHA256SUMS.txt":
        sums_lines.append(f"{sha256_file(fp)}  {fp.name}")
(SUB_DIR / "SHA256SUMS.txt").write_text("\n".join(sums_lines) + "\n", encoding="utf-8", newline="\n")

rc = subprocess.run([sys.executable, "-X", "utf8", str(rep_p), "--verify-only"], cwd=str(V2))
if rc.returncode != 0:
    raise SystemExit(rc.returncode)