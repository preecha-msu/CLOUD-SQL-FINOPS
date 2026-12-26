import hashlib, json, re
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
OUT_DIR = EXP / "synthesis_rev6_tcc85"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# 1. Inspect how rev4_step04 / rev4_step05 counted the exact 76 CSVs = 11,273 runs (prior to S10's +6 CSVs = +560 runs)
print("=== [1] INSPECTING CANONICAL LEDGER RULE IN REV4 SCRIPTS ===")
for sname in [
    "rev4_step03a_inspect_fig1_fig7_and_68csvs.py",
    "rev4_step04_surgical_manuscript_tables_and_fig1.py",
    "rev4_step05_fulltext_verifier_and_final_seal.py",
    "upgrade_fig1_ieee_tcc_style.py",
    "rev2_step08_sha256_fig7_and_inspect_tex.py",
]:
    sp = EXP / "scripts" / sname
    if sp.exists():
        txt = sp.read_text("utf-8", errors="replace")
        print(f"\n--- {sname} ({len(txt.splitlines())} lines) ---")
        for i, ln in enumerate(txt.splitlines(), 1):
            if any(k in ln for k in ("11,273", "11273", "76", "fig1_", "fig7_", "Four", "four", "VM", "Suite", "S1", "S9", "csv", "ledger")):
                if i <= 260 or "fig1" in ln.lower() or "11,273" in ln or "11273" in ln:
                    print(f"  L{i:03d}: {ln[:130]}")

# 2. Also check existing ledger JSON/CSV files in synthesis/processed/derived folders
print("\n=== [2] EXISTING LEDGER / MANIFEST FILES IN 07_experiments_v2 ===")
for fp in sorted(EXP.rglob("*ledger*")) + sorted(EXP.rglob("*manifest*")) + sorted(EXP.rglob("*reconcil*")) + sorted(EXP.rglob("*provenance*")):
    if fp.is_file():
        print(f"  {str(fp.relative_to(EXP)):<72} | {fp.stat().st_size:>9,} B")