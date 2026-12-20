#!/usr/bin/env python3
"""
Reviewer Revision — Step 1 (READ-ONLY ZERO-BIAS FORENSIC AUDIT).
Audits:
  [A] Phase C 100M E2E per-zone completeness (N2D_ZB vs N2D_ZC) & partial E2/N2 E2E files.
  [B] Within-module Kendall tau_b, 500K/1M/10M/50M/100M Spearman rho_s, Rank Reversals,
      and Raw Time / Quantized Cost MAPE (5-Engine vs 4-Daemon-Engine without DuckDB cold spawn).
  [C] Eq. (1) 10-GiB Pool Volume Floor edge case & Table 6A tariff consistency ($0.4899 vs $0.5165 vs $0.4652).
  [D] Table 5A Fair M4 dirty-rate anomaly (PG17 1%->20% DML time, MySQL stock 100MB redo, 20% redo reduction).
  [E] GCP BigQuery Billing Export (cascade-sql-v4-msu-2026:finops_billing_export) live SKU check.
  [F] Residual string corruption & prose-vs-table numeric mismatches across all .tex files.
"""
import csv
import json
import math
import re
import statistics
import subprocess
import urllib.request
from pathlib import Path
from scipy.stats import kendalltau, spearmanr

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_DIR = V2 / "07_experiments_v2/raw_logs"
RAW_OSS = V2 / "07_experiments_v2/raw_logs_5engines_oss"
OUT_C   = RAW_DIR / "gcp_phaseC_multivm_calibration"
SUB_DIR = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
TAB_DIR = SUB_DIR / "tables"
ENG_ORD = ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]
DAEMONS = ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE"]

def read_csv(fp: Path):
    with fp.open("r", encoding="utf-8", errors="replace") as f:
        return list(csv.DictReader(f))

print("==========================================================================")
print(" [A] PHASE C E2E COMPLETENESS (N2D_ZB vs N2D_ZC & PARTIAL E2/N2 LOGS)")
print("==========================================================================")
for fp in sorted(OUT_C.glob("telemetry_phaseC_e2e_*.csv")):
    rows = read_csv(fp)
    by_eng = {}
    for r in rows:
        e = r["engine"]
        by_eng.setdefault(e, []).append((r.get("rep_no", "?"), float(r["e2e_total_s"]), r["rows_clean"], r["checksum"]))
    print(f"  File: {fp.name} (total rows={len(rows)})")
    for e, items in sorted(by_eng.items()):
        chks = {x[3] for x in items}
        ts = [round(x[1], 2) for x in items]
        print(f"    {e:<10} | n={len(items):>2} | times={ts} | chk={sorted(chks)}")

print("\n==========================================================================")
print(" [B] CALIBRATION AUDIT: KENDALL TAU_B, RHO_S (500K..100M), REVERSALS & MAPE")
print("==========================================================================")
def load_med(fp, fixed_tier=None):
    d = {}
    for r in read_csv(fp):
        t = fixed_tier if fixed_tier is not None else int(float(r.get("tier_rows") or r.get("scale_rows") or 0))
        e = r["engine"]
        sp = r.get("spec") or f"{r.get('module_code','')}_{r.get('variant_name','')}"
        d.setdefault((t, e, sp), []).append(float(r["elapsed_s"]))
    return {k: statistics.median(v) for k, v in d.items()}

m_loc = {
    **load_med(RAW_OSS / "telemetry_onprem_core500k_5engines_720runs.csv"),
    **load_med(RAW_OSS / "telemetry_onprem_multiscale_5engines.csv"),
}
m_n2 = {
    **load_med(RAW_DIR / "gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv"),
    **load_med(RAW_DIR / "gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_multiscale_5engines.csv"),
}
m_n2d = {
    **load_med(RAW_DIR / "gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv"),
    **load_med(RAW_DIR / "gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_multiscale_5engines.csv"),
    **load_med(RAW_DIR / "gcp_live_3tier_and_100m_5engines/telemetry_gce_100m_5engines_quiesced.csv", fixed_tier=100_000_000),
}

print("  Available tiers per testbed:")
print("    LOC tiers :", sorted({k[0] for k in m_loc}))
print("    N2  tiers :", sorted({k[0] for k in m_n2}))
print("    N2D tiers :", sorted({k[0] for k in m_n2d}))

R_N2D_HR = 0.38536 + (500.0 * 0.187 + 50.0 * 0.044) / 730.0
for tier_s in [500_000, 1_000_000, 10_000_000, 50_000_000, 100_000_000]:
    ks_5 = sorted(k for k in (set(m_loc) & set(m_n2d)) if k[0] == tier_s and k[1] in ENG_ORD)
    ks_4 = [k for k in ks_5 if k[1] in DAEMONS]
    if not ks_5:
        print(f"  Tier S={tier_s:>11,}: NO MATCHED LOC-vs-N2D 5-ENGINE DATA (LOC cells={sum(1 for k in m_loc if k[0]==tier_s)}, N2D cells={sum(1 for k in m_n2d if k[0]==tier_s)})")
        continue
    rho_5 = float(spearmanr([m_loc[k] for k in ks_5], [m_n2d[k] for k in ks_5])[0])
    rho_4 = float(spearmanr([m_loc[k] for k in ks_4], [m_n2d[k] for k in ks_4])[0])
    mape_t5 = statistics.mean(abs(m_loc[k] - m_n2d[k]) / m_n2d[k] * 100.0 for k in ks_5)
    med_t5  = statistics.median(abs(m_loc[k] - m_n2d[k]) / m_n2d[k] * 100.0 for k in ks_5)
    mape_q5 = statistics.mean(abs(max(60.0, m_loc[k]) - max(60.0, m_n2d[k])) / max(60.0, m_n2d[k]) * 100.0 for k in ks_5)

    specs = sorted({k[2] for k in ks_5})
    taus_5, taus_4, rev_list = [], [], []
    for sp in specs:
        e_present = [e for e in ENG_ORD if (tier_s, e, sp) in m_loc and (tier_s, e, sp) in m_n2d]
        if len(e_present) == 5:
            l_v = [m_loc[(tier_s, e, sp)] for e in e_present]
            c_v = [m_n2d[(tier_s, e, sp)] for e in e_present]
            tb5 = float(kendalltau(l_v, c_v)[0])
            taus_5.append(tb5)
            ord_l = sorted(e_present, key=lambda e: m_loc[(tier_s, e, sp)])
            ord_c = sorted(e_present, key=lambda e: m_n2d[(tier_s, e, sp)])
            if ord_l != ord_c:
                rev_list.append((sp, tb5, ord_l[:2], ord_c[:2]))
        d_present = [e for e in DAEMONS if (tier_s, e, sp) in m_loc and (tier_s, e, sp) in m_n2d]
        if len(d_present) == 4:
            tb4 = float(kendalltau([m_loc[(tier_s, e, sp)] for e in d_present], [m_n2d[(tier_s, e, sp)] for e in d_present])[0])
            taus_4.append(tb4)

    med_tau5 = statistics.median(taus_5) if taus_5 else float("nan")
    med_tau4 = statistics.median(taus_4) if taus_4 else float("nan")
    print(f"  Tier S={tier_s:>11,} (n={len(ks_5):>2}): rho_5eng={rho_5:.4f} vs rho_4daemon={rho_4:.4f} | "
          f"med_Kendall_tau(5eng)={med_tau5:.3f} vs (4daemon)={med_tau4:.3f} | "
          f"RawTime_MAPE={mape_t5:6.1f}% (MedAPE={med_t5:5.1f}%) | Quant60s_Cost_MAPE={mape_q5:5.1f}%")
    for sp, tb, top_l, top_c in rev_list[:5]:
        print(f"    -> Rank diff {sp:<8} (tau={tb:+.2f}): LOC top2={top_l} vs N2D top2={top_c}")

print("\n==========================================================================")
print(" [C] EQ. (1) 10-GiB POOL FLOOR & TABLE 6A TARIFF CONSISTENCY CHECK")
print("==========================================================================")
g100 = read_csv(RAW_DIR / "gcp_live_3tier_and_100m_5engines/telemetry_gce_100m_5engines_quiesced.csv")
R_E2E = 0.38536 + (220.0 * 0.187 + 50.0 * 0.044 + 375.0 * 0.088) / 730.0
R_ISO = 0.38536 + (500.0 * 0.187 + 50.0 * 0.044) / 730.0
R_C12 = 0.38536 + (300.0 * 0.187 + 50.0 * 0.044) / 730.0
print(f"  Tariffs: R_E2E(220SSD+375NVMe+50Boot)=${R_E2E:.6f}/h | R_ISO(500SSD+50Boot)=${R_ISO:.6f}/h | R_C12(300SSD+50Boot)=${R_C12:.6f}/h")
for eng in ENG_ORD:
    db = statistics.median(float(r["disk_mib"]) for r in g100 if r["engine"] == eng and r["spec"] == "M7_BASE")
    do = statistics.median(float(r["disk_mib"]) for r in g100 if r["engine"] == eng and r["spec"] == "M7_OPT")
    tb = statistics.median(float(r["elapsed_s"]) for r in g100 if r["engine"] == eng and r["spec"] == "M7_BASE")
    to = statistics.median(float(r["elapsed_s"]) for r in g100 if r["engine"] == eng and r["spec"] == "M7_OPT")
    tot_vol_no_floor   = math.ceil(20.0 * 1.15 * do / 1024.0)
    tot_vol_with_floor = max(10, tot_vol_no_floor)
    dp_floored = (max(10, math.ceil(20.0 * 1.15 * db / 1024.0)) - tot_vol_with_floor) / 20.0
    dt = to - tb
    fc_e2e = (0.187 * dp_floored) / (R_E2E * dt / 3600.0) if (dp_floored > 0 and dt > 0) else -1.0
    fc_iso = (0.187 * dp_floored) / (R_ISO * dt / 3600.0) if (dp_floored > 0 and dt > 0) else -1.0
    print(f"    {eng:<10} | M=20 opt vol: raw={tot_vol_no_floor:>3} GiB -> floored={tot_vol_with_floor:>3} GiB "
          f"(per-tbl {tot_vol_no_floor/20:.2f}->{tot_vol_with_floor/20:.2f}) | f_crit(@$0.4899)={fc_e2e:5.2f} vs (@$0.5165)={fc_iso:5.2f}")

print("\n==========================================================================")
print(" [D] TABLE 5A FAIR M4 DIRTY-RATE ANOMALY & REDO VOLUME CHECK")
print("==========================================================================")
m4s = read_csv(RAW_OSS / "telemetry_phaseB_stock_wal_and_fair_m4_full_ddl.csv")
for r in m4s:
    print(f"  {r['engine']:<10} | {r['wal_mode']:<18} | dirty={int(r['dirty_pct']):>2}% | {r['pattern']:<29} | "
          f"t={float(r['elapsed_s']):6.2f}s | wal_mib={float(r['wal_redo_mib']):7.1f} | verify={r['verify']}")

print("\n==========================================================================")
print(" [E] GCP BIGQUERY BILLING EXPORT LIVE REST CHECK (finops_billing_export)")
print("==========================================================================")
GCLOUD = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"
if Path(GCLOUD).exists():
    tk = subprocess.run([GCLOUD, "auth", "print-access-token"], capture_output=True, text=True)
    if tk.returncode == 0 and tk.stdout.strip():
        tok = tk.stdout.strip()
        url = "https://bigquery.googleapis.com/bigquery/v2/projects/cascade-sql-v4-msu-2026/datasets/finops_billing_export/tables"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                bqd = json.loads(resp.read().decode("utf-8"))
                tbls = [t["tableReference"]["tableId"] for t in bqd.get("tables", [])]
                print("  BigQuery tables in finops_billing_export:", tbls if tbls else "EMPTY (0 tables exported yet)")
                for tid in tbls:
                    q_url = "https://bigquery.googleapis.com/bigquery/v2/projects/cascade-sql-v4-msu-2026/queries"
                    sql = (f"SELECT sku.description, ROUND(SUM(cost),4), ROUND(SUM(usage.amount_in_pricing_units),4), usage.pricing_unit "
                           f"FROM `cascade-sql-v4-msu-2026.finops_billing_export.{tid}` GROUP BY 1, 4 ORDER BY 2 DESC LIMIT 15")
                    body = json.dumps({"query": sql, "useLegacySql": False}).encode("utf-8")
                    rq = urllib.request.Request(q_url, data=body, headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
                    with urllib.request.urlopen(rq, timeout=20) as qr:
                        qd = json.loads(qr.read().decode("utf-8"))
                        for row in qd.get("rows", []):
                            print("   SKU:", [f["v"] for f in row.get("f", [])])
        except Exception as ex:
            print("  BigQuery REST check error:", ex)
    else:
        print("  gcloud token unavailable:", tk.stderr.strip()[:200])

print("\n==========================================================================")
print(" [F] SCAN FOR RESIDUAL LEGACY STRINGS & PROSE-VS-TABLE DRIFT IN .TEX FILES")
print("==========================================================================")
patterns = [
    r"24\.8\.14\.14", r"2\.0\.0\.0", r"Zero Missing Cloud Engines", r"On-Premise",
    r"PL/?SQL", r"Overleaf", r"3-Regime", r"repair-by-keycache", r"shared-core",
    r"323\.5", r"9\{?,\}?763", r"181\\times", r"0\.004", r"38\.9\\%", r"1\.53\\times"
]
for fp in [SUB_DIR / "main.tex"] + sorted(TAB_DIR.glob("tab*.tex")):
    content = fp.read_text("utf-8", errors="replace")
    hits = [pat for pat in patterns if re.search(pat, content, flags=re.I)]
    if hits:
        print(f"  {fp.name:<48} -> matched: {hits}")