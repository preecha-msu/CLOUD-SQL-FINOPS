import hashlib, re, zlib
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SYN6 = EXP / "synthesis_rev6_tcc85"
SUB_TEX = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source"

print("======================================================================")
print(" STEP 1.1: FULL REPOSITORY CSV INVENTORY vs. 82-CSV MASTER LEDGER")
print("======================================================================")
led_p = SYN6 / "master_experiment_ledger_82csvs.csv"
df_led = pd.read_csv(led_p)
led_paths = set(df_led["rel_path"].astype(str).str.replace("\\", "/", regex=False))
print(f"Master Ledger: {len(df_led)} CSVs | analyzed_runs={int(df_led['analyzed_runs'].sum()):,}")

all_raw_csvs = sorted((EXP / "raw_logs").rglob("*.csv"))
raw_rel = {}
for fp in all_raw_csvs:
    rp = fp.relative_to(EXP).as_posix()
    try:
        nrows = len(pd.read_csv(fp))
    except Exception as e:
        nrows = -1
    raw_rel[rp] = (nrows, fp.stat().st_size, hashlib.sha256(fp.read_bytes()).hexdigest()[:12])

print(f"All CSVs under 07_experiments_v2/raw_logs/: {len(raw_rel)} files | total_rows={sum(v[0] for v in raw_rel.values() if v[0] >= 0):,}")
extra_in_raw = sorted(set(raw_rel.keys()) - led_paths)
not_in_raw = sorted(led_paths - set(raw_rel.keys()))
print(f"\nCSVs in raw_logs/ NOT in 82-CSV ledger ({len(extra_in_raw)}):")
for rp in extra_in_raw:
    print(f"  + EXTRA: {rp} | rows={raw_rel[rp][0]} | bytes={raw_rel[rp][1]} | sha12={raw_rel[rp][2]}")

print(f"\nCSVs in 82-CSV ledger outside raw_logs/ ({len(not_in_raw)}):")
for rp in not_in_raw:
    fp = EXP / rp
    nr = len(pd.read_csv(fp)) if fp.exists() else -1
    print(f"  * NON-RAW LEDGER ENTRY: {rp} | exists={fp.exists()} | rows={nr}")

print("\n======================================================================")
print(" STEP 1.2: FIGURE 1 PDF TEXT & GENERATOR SCRIPT INSPECTION (11,838/84)")
print("======================================================================")
for fp in sorted((SUB_TEX / "figures").glob("fig1*.pdf")) + [V2 / "IEEE_TCC_JOURNAL_SUBMISSION/CLOUD-SQL-FINOPS_Manuscript.pdf"]:
    if not fp.exists():
        continue
    txt_chunks = []
    try:
        import pypdf
        rd = pypdf.PdfReader(str(fp))
        pages_to_check = rd.pages if fp.name.startswith("fig1") else rd.pages[:4]
        for idx, pg in enumerate(pages_to_check, 1):
            t = pg.extract_text() or ""
            for pat in ("11,838", "11838", "11,833", "11833", "84", "82"):
                if pat in t:
                    for ln in t.splitlines():
                        if any(k in ln for k in ("11,838", "11838", "11,833", "84", "82", "CSV", "run", "Run", "Exec")):
                            txt_chunks.append(f"p.{idx}: {ln.strip()}")
                    break
    except Exception as e:
        txt_chunks.append(f"pypdf err: {e}")
    print(f"[{fp.name}] Extracted inventory lines:")
    for c in dict.fromkeys(txt_chunks):
        print("  ", c)

print("\nScripts containing '11,838' or '11838' or '84 CSV' or building fig1:")
for sp in sorted((EXP / "scripts").glob("*.py")) + sorted((V2 / "08_analysis_and_manuscript_v2").rglob("*.py")):
    if not sp.is_file():
        continue
    st = sp.read_text("utf-8", errors="ignore")
    hits = [k for k in ("11,838", "11838", "84 CSV", "fig1_") if k in st]
    if hits:
        print(f"  - {sp.relative_to(V2)} :: {hits}")
        for idx, ln in enumerate(st.splitlines(), 1):
            if any(k in ln for k in ("11,838", "11838", "84 CSV", "84 files")):
                print(f"      L{idx}: {ln.strip()[:120]}")

print("\n======================================================================")
print(" STEP 1.3: SYNTHESIS DATASETS & SCHEMA AUDIT FOR LEAKAGE / REGIMES / LMM")
print("======================================================================")
for csv_p in sorted(SYN6.glob("*.csv")):
    df_c = pd.read_csv(csv_p)
    print(f"  [{csv_p.name}] shape={df_c.shape} | cols={list(df_c.columns)}")

# Also check where the 223-cell dataset is stored or constructed in rev6_step02
s2_p = EXP / "scripts/rev6_step02_ledger_predictors_ablation_and_lovo.py"
if s2_p.exists():
    print("\n--- rev6_step02_ledger_predictors_ablation_and_lovo.py (Key Sections) ---")
    s2_lines = s2_p.read_text("utf-8", errors="ignore").splitlines()
    print(f"Total lines in rev6_step02: {len(s2_lines)}")
    for idx, ln in enumerate(s2_lines, 1):
        if any(k in ln for k in ("def ", "read_csv", "LOSO", "LOVO", "LOEO", "Ridge", "RandomForest", "ElasticNet", "223", "anchor", "spill")):
            print(f"  L{idx:03d}: {ln[:115]}")

s3_p = EXP / "scripts/rev6_step03_ablation_fix_mixed_effects_and_multicloud_adapter.py"
if s3_p.exists():
    print("\n--- rev6_step03_ablation_fix_mixed_effects_and_multicloud_adapter.py (Key Sections) ---")
    s3_lines = s3_p.read_text("utf-8", errors="ignore").splitlines()
    print(f"Total lines in rev6_step03: {len(s3_lines)}")
    for idx, ln in enumerate(s3_lines, 1):
        if any(k in ln for k in ("def ", "read_csv", "Mixed", "mixed", "icc", "ICC", "regret", "PI", "coverage")):
            print(f"  L{idx:03d}: {ln[:115]}")
