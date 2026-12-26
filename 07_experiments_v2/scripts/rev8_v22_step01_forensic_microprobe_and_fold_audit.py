import hashlib, json, re
from pathlib import Path
import numpy as np
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SYN7 = EXP / "synthesis_rev7_v21"

print("======================================================================")
print(" [V2.2 STEP 1.1] FORENSIC AUDIT OF VM HARDWARE MANIFESTS & MICROPROBES")
print("======================================================================")
cb_dir = EXP / "raw_logs/gcp_rev_phase4_multivm_warm"
manifests = sorted(cb_dir.glob("vm_hardware_manifest_*.json"))
print(f"Found {len(manifests)} vm_hardware_manifest JSON files in {cb_dir.relative_to(V2)}:")
for mf in manifests:
    obj = json.loads(mf.read_text("utf-8", errors="replace"))
    print(f"  - {mf.name}: keys={list(obj.keys())}")
    print(f"      sample={json.dumps(obj, ensure_ascii=False)[:260]}")

probe_csvs = sorted(EXP.rglob("*probe*.csv")) + sorted(EXP.rglob("*spawn*.csv"))
seen_p = set()
print("\nAll hardware microprobe / spawn CSVs in 07_experiments_v2/:")
for pf in probe_csvs:
    if pf in seen_p:
        continue
    seen_p.add(pf)
    dfp = pd.read_csv(pf)
    print(f"  - {pf.relative_to(EXP).as_posix()} | rows={len(dfp)} | cols={list(dfp.columns)}")
    print(dfp.head(3).to_string(index=False))

print("\n--- Exact Structure of 7-VM ClickBench-10M Raw CSVs ---")
cb_files = sorted(cb_dir.glob("telemetry_rev_cloud_clickbench10m_n10_*.csv"))
for cf in cb_files[:2]:
    dfc = pd.read_csv(cf)
    print(f"  [{cf.name}] rows={len(dfc)} | cols={list(dfc.columns)}")
    qcol = "query_id" if "query_id" in dfc.columns else ("spec" if "spec" in dfc.columns else dfc.columns[0])
    print("    engines:", sorted(dfc["engine"].unique().tolist()), "| queries:", sorted(dfc[qcol].unique().tolist()))

print("\n======================================================================")
print(" [V2.2 STEP 1.2] REGIME COUNTS PER LOSO FOLD & GBR 245.9% DIAGNOSTICS")
print("======================================================================")
drv = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_local_warm_resource_vectors.csv")
drv = drv[drv["cache_mode"] == "WARM_INPROC"]
med_rv = drv.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(
    loc_warm_s=("elapsed_s", "median"),
    cpu_total_s=("cpu_total_s", "median"),
    cpu_user_s=("cpu_user_s", "median"),
    cpu_sys_s=("cpu_sys_s", "median"),
    eff_r_mib=("eff_r_mib", "median"),
    eff_w_mib=("eff_w_mib", "median"),
    mem_mib=("mem_mib", "max"),
)
dc_n2d = pd.read_csv(EXP / "raw_logs/gcp_rev_phase4_multivm_warm/telemetry_rev_cloud_warm_daemon_N2D_ZB_1.csv")
dc_n2d = dc_n2d[(dc_n2d["profile"] == "UNIFORM_65PCT") & (dc_n2d["cache_mode"] == "WARM_INPROC")]
mc_n2d = dc_n2d.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(cld_warm_s=("elapsed_s", "median"))
n2d = pd.merge(med_rv, mc_n2d, on=["tier_rows", "engine", "spec"], how="inner").reset_index(drop=True)

def classify_local_regime(row) -> str:
    t_loc = max(float(row["loc_warm_s"]), 1e-4)
    p_eff = min(8.0, max(1.0, float(row["cpu_total_s"]) / t_loc))
    cpu_util = min(1.0, (float(row["cpu_total_s"]) / p_eff) / t_loc)
    mem_m = float(row["mem_mib"])
    io_w = float(row["eff_w_mib"])
    io_tot = float(row["eff_r_mib"]) + io_w
    if (mem_m >= 9500.0 and io_w >= 250.0) or io_w >= 1500.0:
        return "1_Spill_Heavy"
    if io_tot >= 300.0:
        return "2_IO_Bound"
    if mem_m >= 4000.0:
        return "3_Memory_Bound"
    if cpu_util >= 0.75 and io_tot < 50.0:
        return "4_CPU_Bound"
    return "5_Mixed"

n2d["Regime"] = n2d.apply(classify_local_regime, axis=1)
print("Cross-tab of 5 Regimes x 4 Canonical Scales (checking training-fold sample counts when each scale is held out):")
ct = pd.crosstab(n2d["Regime"], n2d["tier_rows"], margins=True)
print(ct.to_string())

print("\nCloud latency distribution (min / median / max seconds) by scale:")
print(n2d.groupby("tier_rows")["cld_warm_s"].agg(["count", "min", "median", "max"]).to_string())

print("\n======================================================================")
print(" [V2.2 STEP 1.3] DOCKER @sha256 DIGESTS & FIGURE/TABLE REPRO SCRIPTS")
print("======================================================================")
digest_hits = []
for fp in sorted(V2.glob("*")) + sorted(EXP.rglob("*")):
    if fp.is_file() and fp.suffix.lower() in {".json", ".yml", ".yaml", ".sh", ".py", ".md", ".txt"} and fp.stat().st_size < 300_000:
        txt = fp.read_text("utf-8", errors="ignore")
        if "@sha256:" in txt:
            m_all = re.findall(r"[a-zA-Z0-9_./-]+@sha256:[0-9a-f]{16,64}", txt)
            if m_all:
                digest_hits.append((fp.relative_to(V2).as_posix(), list(dict.fromkeys(m_all))[:6]))
print(f"Files containing container @sha256 digests ({len(digest_hits)} files):")
for rp, dlist in digest_hits[:8]:
    print(f"  - {rp}: {dlist}")
