import re, zlib
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SUB_TEX = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source"

# 1. Inspect decompressed text operators inside fig1 PDF using built-in zlib (no pypdf needed!)
fig1_p = SUB_TEX / "figures/fig1_unified_5engine_dualcloud_workflow.pdf"
raw = fig1_p.read_bytes()
found_fig1_strings = []
for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, flags=re.S):
    for wb in (15, -15):
        try:
            dec = zlib.decompress(m.group(1), wb).decode("latin-1", errors="ignore")
            for pat in ("11,838", "11838", "11,833", "11833", "84", "82", "CSV"):
                if pat in dec:
                    # Extract parenthesized PDF text strings (...)
                    txts = re.findall(r"\(([^()]{1,120})\)", dec)
                    joined = " ".join(txts)
                    if any(k in joined for k in ("11,8", "1183", "84", "82", "CSV", "Run", "run", "Exec")):
                        found_fig1_strings.append(joined[:300])
                    break
            break
        except Exception:
            pass
print("=== [1] DECOMPRESSED TEXT INSIDE fig1_unified_5engine_dualcloud_workflow.pdf ===")
for s in dict.fromkeys(found_fig1_strings):
    print(" ", s)

# 2. Print full rev6_step04a_exact_canonical_ablation_and_rebuild_fig1.py
s4a = EXP / "scripts/rev6_step04a_exact_canonical_ablation_and_rebuild_fig1.py"
print("\n=== [2] FULL CODE: rev6_step04a_exact_canonical_ablation_and_rebuild_fig1.py ===")
for i, ln in enumerate(s4a.read_text("utf-8", errors="replace").splitlines(), 1):
    print(f"L{i:03d}: {ln}")

# 3. Print lines 85..437 of rev6_step02_ledger_predictors_ablation_and_lovo.py
s2 = EXP / "scripts/rev6_step02_ledger_predictors_ablation_and_lovo.py"
print("\n=== [3] LINES 85..437 OF rev6_step02_ledger_predictors_ablation_and_lovo.py ===")
for i, ln in enumerate(s2.read_text("utf-8", errors="replace").splitlines(), 1):
    if i >= 85:
        print(f"L{i:03d}: {ln}")
