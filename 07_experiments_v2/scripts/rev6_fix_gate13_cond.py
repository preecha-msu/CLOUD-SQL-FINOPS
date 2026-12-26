import hashlib, subprocess, sys
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
rep_p = V2 / "reproduce_all.py"

txt = rep_p.read_text("utf-8")
old_cond = "len(s_counts) == 10 and sum(s_counts) == 11833 and sum(c_counts) == 82,"
new_cond = "macro_ok and csv_sum == 82 and run_sum == 11833,"
assert old_cond in txt, "Gate 13 condition not found"
rep_p.write_text(txt.replace(old_cond, new_cond, 1), encoding="utf-8", newline="\n")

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