import re, sys
from pathlib import Path

p = Path(sys.argv[1])
t = p.read_text(encoding="utf-8")
t = t.replace("\\\\caption{Out-of-sample", "\\caption{Out-of-sample")
t = re.sub(
    r"\\rho_s\s*=\s*0\.962--0\.976",
    r"\\rho_s = 0.9699--0.9782 at 500K--1M and 0.9065 at 50M",
    t,
)
t = t.replace("warm rank invariance", "warm rank concordance")
p.write_text(t, encoding="utf-8", newline="\n")
print("Patched:", p)
