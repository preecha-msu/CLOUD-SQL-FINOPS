import csv, json, statistics
from pathlib import Path
from scipy.stats import spearmanr

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_OSS = V2 / "07_experiments_v2/raw_logs_5engines_oss"
RAW_DIR = V2 / "07_experiments_v2/raw_logs"
SUB_DIR = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

print("=== [1. MAIN.TEX HEADER (L1..L72) & TAIL (L225..END)] ===")
mlines = (SUB_DIR / "main.tex").read_text("utf-8", errors="replace").splitlines()
for i in range(0, min(72, len(mlines))):
    print(f"  L{i+1:03d}: {mlines[i]}")
print("  ...")
for i in range(max(0, len(mlines)-25), len(mlines)):
    print(f"  L{i+1:03d}: {mlines[i]}")

print("\n=== [2. PHASE B RAW FILES CONTENT] ===")
for fp in sorted(RAW_OSS.glob("*")):
    if fp.is_file() and fp.stat().st_size < 10000:
        print(f"--- {fp.name} ---")
        print(fp.read_text("utf-8", errors="replace").strip())

print("\n=== [3. WITHIN-SCALE vs POOLED SPEARMAN RHO (LOCAL vs GCE INTEL N2 vs GCE AMD N2D)] ===")
# Inspect core500k and multiscale CSV structure to compute exact within-scale rank correlation
f_n2_500  = RAW_DIR / "gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv"
f_n2d_500 = RAW_DIR / "gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv"
f_n2_ms   = RAW_DIR / "gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_multiscale_5engines.csv"
f_n2d_ms  = RAW_DIR / "gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_multiscale_5engines.csv"

# Also check where local 5-engine core500k & multiscale files live
for fp in sorted((V2 / "07_experiments_v2").rglob("*5engines*.csv")):
    print("  5ENG_CSV:", fp.relative_to(V2), f"({fp.stat().st_size:,} B)")

def load_medians(fp):
    out = {}
    if not fp.exists():
        return out
    with fp.open("r", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            tier = int(float(r.get("tier_rows") or r.get("scale_rows") or 0))
            eng  = r.get("engine", "")
            spec = r.get("spec") or (r.get("module_code", "") + "_" + r.get("variant_name", ""))
            el   = float(r["elapsed_s"])
            out.setdefault((tier, eng, spec), []).append(el)
    return {k: statistics.median(v) for k, v in out.items()}

m_n2  = {**load_medians(f_n2_500),  **load_medians(f_n2_ms)}
m_n2d = {**load_medians(f_n2d_500), **load_medians(f_n2d_ms)}

# Find local 5-engine core500k + multiscale CSVs in raw_logs_5engines_oss
m_loc = {}
for fp in sorted(RAW_OSS.glob("*.csv")):
    if "core500k" in fp.name or "multiscale" in fp.name:
        m_loc.update(load_medians(fp))

common_keys = sorted(set(m_loc) & set(m_n2) & set(m_n2d))
print(f"  Matched (tier, engine, spec) cells across LOC, N2, N2D = {len(common_keys)}")
tiers = sorted({k[0] for k in common_keys})
for t in tiers:
    ks = [k for k in common_keys if k[0] == t]
    if len(ks) >= 5:
        v_loc = [m_loc[k] for k in ks]
        v_n2  = [m_n2[k]  for k in ks]
        v_n2d = [m_n2d[k] for k in ks]
        r_li, p_li = spearmanr(v_loc, v_n2)
        r_la, p_la = spearmanr(v_loc, v_n2d)
        r_ia, p_ia = spearmanr(v_n2,  v_n2d)
        # Also speedup ratio correlation within scale if _BASE and _OPT pairs exist
        print(f"  Tier {t:>10,} rows (n={len(ks):>2} cells): rho(LOC,N2)={r_li:.4f} (p={p_li:.2e}) | rho(LOC,N2D)={r_la:.4f} (p={p_la:.2e}) | rho(N2,N2D)={r_ia:.4f}")

if len(common_keys) >= 5:
    v_loc = [m_loc[k] for k in common_keys]
    v_n2  = [m_n2[k]  for k in common_keys]
    v_n2d = [m_n2d[k] for k in common_keys]
    print(f"  POOLED ALL TIERS (n={len(common_keys):>3} cells): rho(LOC,N2)={spearmanr(v_loc,v_n2)[0]:.4f} | rho(LOC,N2D)={spearmanr(v_loc,v_n2d)[0]:.4f} | rho(N2,N2D)={spearmanr(v_n2,v_n2d)[0]:.4f}")