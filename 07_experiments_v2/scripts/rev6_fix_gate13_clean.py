import hashlib, subprocess, sys
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
rep_p = V2 / "reproduce_all.py"

txt = rep_p.read_text("utf-8")

# Replace the Gate 13 extraction block cleanly without regex-dollar escaping ambiguity
idx_start = txt.find('    t2_ex = expand((SUB_TEX / "tables/tab2_hardware_taxonomy_parity.tex").read_text("utf-8"))')
idx_end   = txt.find('    check_gate(13, "Table 2 Exact 10-Suite Additive Sum (82 CSVs = 11,833)",')
assert idx_start != -1 and idx_end != -1 and idx_end > idx_start

clean_extract = '''    t2_ex = expand((SUB_TEX / "tables/tab2_hardware_taxonomy_parity.tex").read_text("utf-8"))
    t2_norm = t2_ex.replace("$", "").replace("{,}", "").replace(",", "")
    pairs = re.findall(r"\\((\\d+)\\s*CSVs\\s*=\\s*(\\d+)\\)", t2_norm)
    c_counts = [int(c) for c, _ in pairs]
    s_counts = [int(s) for _, s in pairs]
'''

txt = txt[:idx_start] + clean_extract + txt[idx_end:]
rep_p.write_text(txt, encoding="utf-8", newline="\n")

# Refresh SHA256SUMS.txt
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