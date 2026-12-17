import ast
import csv
from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
fp = v2 / "07_experiments_v2/raw_logs/gcp_live_3tier_and_100m_5engines/telemetry_gce_3tier_storage_20m.csv"

with fp.open("r", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))

tiers = sorted({r["tier_storage"] for r in rows})
specs = sorted({r["spec"] for r in rows})
engs  = sorted({r["engine"] for r in rows})
print("[INSPECT 3-TIER CSV] tier_storage =", tiers)
print("[INSPECT 3-TIER CSV] spec         =", specs)
print("[INSPECT 3-TIER CSV] engines      =", engs)

t_bal  = next(t for t in tiers if "bal" in t.lower())
t_ssd  = next(t for t in tiers if "ssd" in t.lower())
t_nvme = next(t for t in tiers if "nvme" in t.lower())
s_m4b  = next(s for s in specs if "M4" in s and "BASE" in s)
s_m4o  = next(s for s in specs if "M4" in s and "OPT" in s)
print(f"[MAPPED EXACT KEYS] bal={t_bal!r}, ssd={t_ssd!r}, nvme={t_nvme!r} | m4b={s_m4b!r}, m4o={s_m4o!r}")

synth_p = v2 / "07_experiments_v2/scripts/phaseE_master_synthesis_and_verifier.py"
txt = synth_p.read_text("utf-8")

# Replace the two 3-tier storage key occurrences (Table 5C and Figure 4c)
txt = txt.replace('("pd_balanced",', f'({t_bal!r},')
txt = txt.replace('("pd_ssd",',      f'({t_ssd!r},')
txt = txt.replace('("local_nvme",',  f'({t_nvme!r},')
txt = txt.replace('st_tiers = ["pd_balanced", "pd_ssd", "local_nvme"]',
                  f'st_tiers = [{t_bal!r}, {t_ssd!r}, {t_nvme!r}]')

if s_m4b != "M4_BASE":
    txt = txt.replace('and r["spec"] == "M4_BASE"', f'and r["spec"] == {s_m4b!r}')
if s_m4o != "M4_OPT":
    txt = txt.replace('r["tier_storage"] == st_key and r["engine"] == eng and r["spec"] == "M4_OPT"',
                      f'r["tier_storage"] == st_key and r["engine"] == eng and r["spec"] == {s_m4o!r}')
    txt = txt.replace('r["tier_storage"] == st and r["engine"] == eng and r["spec"] == "M4_OPT"',
                      f'r["tier_storage"] == st and r["engine"] == eng and r["spec"] == {s_m4o!r}')

ast.parse(txt, filename=str(synth_p))
synth_p.write_text(txt, encoding="utf-8", newline="\n")
print("[PATCHED & AST VERIFIED] phaseE_master_synthesis_and_verifier.py updated with exact 3-tier CSV keys.")