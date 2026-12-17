import csv, json, re, statistics
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
EXP_DIR = V2 / "07_experiments_v2"
ANA_DIR = V2 / "08_analysis_and_manuscript_v2"
SUB_DIR = ANA_DIR / "ieee_tcc_submission"
OUT_C   = EXP_DIR / "raw_logs/gcp_phaseC_multivm_calibration"

print("=== [1. PHASE A / B / EXISTING SCRIPTS & ARTIFACTS] ===")
for base in (EXP_DIR, ANA_DIR):
    for fp in sorted(base.rglob("*")):
        if fp.is_file() and fp.suffix.lower() in (".py", ".json", ".csv") and "gcp_dual_arch" not in str(fp):
            if any(k in fp.name.lower() for k in ("phasea", "phaseb", "fair", "forensic", "wal", "fig", "tab", "synth", "verify", "build", "macro")):
                print(f"  {str(fp.relative_to(V2)):<82} ({fp.stat().st_size:,} B)")

print("\n=== [2. CURRENT finops_v2_verified_macros.tex] ===")
mac_p = SUB_DIR / "finops_v2_verified_macros.tex"
if mac_p.exists():
    print(mac_p.read_text("utf-8", errors="replace").strip())

print("\n=== [3. PHASE C SUITE C1: COLD vs WARM & CLOUD IN-PROCESS DUCKDB CONCURRENCY] ===")
c1_rows = []
for fp in sorted(OUT_C.glob("telemetry_phaseC_cold_warm_and_concurrency_*.csv")):
    with fp.open("r", encoding="utf-8") as f:
        c1_rows.extend(list(csv.DictReader(f)))

by_c1 = {}
for r in c1_rows:
    k = (r["suite"], r["scale_rows"], r["c_clients"], r["vm_tag"])
    by_c1.setdefault(k, []).append((float(r["elapsed_s"]), float(r["qps"]), float(r["p95_ms"])))
for k in sorted(by_c1):
    el = statistics.median([x[0] for x in by_c1[k]])
    qp = statistics.median([x[1] for x in by_c1[k]])
    p9 = statistics.median([x[2] for x in by_c1[k]])
    print(f"  suite={k[0]:<22} | scale={k[1]:<8} | C={k[2]:<2} | vm={k[3]:<6} | med_s={el:7.4f} | med_qps={qp:7.2f} | p95_ms={p9:7.2f}")

print("\n=== [4. PHASE C SUITE C2: CLICKBENCH-DERIVED 10M (MEDIAN BY VM & ENGINE)] ===")
c2_rows = []
for fp in sorted(OUT_C.glob("telemetry_phaseC_clickbench_derived_10m_*.csv")):
    with fp.open("r", encoding="utf-8") as f:
        c2_rows.extend(list(csv.DictReader(f)))

by_c2_load = {}
by_c2_q = {}
for r in c2_rows:
    by_c2_load[(r["engine"], r["vm_tag"])] = float(r["load_s"])
    by_c2_q.setdefault((r["engine"], r["query_id"], r["vm_tag"]), []).append(float(r["elapsed_s"]))

for eng in ("DUCKDB", "CLICKHOUSE", "PG17", "MYSQL84", "MARIADB123"):
    loads = " | ".join(f"{vm}:{by_c2_load.get((eng,vm),0):.2f}s" for vm in ("E2_ZB","N2_ZB","N2D_ZB","N2D_ZC"))
    print(f"  {eng:<10} LOAD -> {loads}")
    for qid in sorted({k[1] for k in by_c2_q if k[0] == eng}):
        qs = " | ".join(f"{vm}:{statistics.median(by_c2_q.get((eng,qid,vm),[0])):.3f}s" for vm in ("E2_ZB","N2_ZB","N2D_ZB","N2D_ZC"))
        print(f"    {qid:<12} -> {qs}")

print("\n=== [5. PHASE C SUITE C3: 100M STAGE BREAKDOWN BY ZONE] ===")
c3_rows = []
for fp in sorted(OUT_C.glob("telemetry_phaseC_e2e_100m_n10_*.csv")):
    with fp.open("r", encoding="utf-8") as f:
        c3_rows.extend(list(csv.DictReader(f)))

by_c3 = {}
for r in c3_rows:
    by_c3.setdefault((r["engine"], r["vm_tag"]), []).append(r)
for (eng, vm), grp in sorted(by_c3.items()):
    s1 = statistics.median([float(x["s1_load_s"]) for x in grp])
    s2 = statistics.median([float(x["s2_cleanse_idx_s"]) for x in grp])
    s3 = statistics.median([float(x["s3_join_agg_s"]) for x in grp])
    s4 = statistics.median([float(x["s4_persist_ckpt_s"]) for x in grp])
    st = statistics.median([float(x["e2e_total_s"]) for x in grp])
    print(f"  {eng:<10} | {vm:<11} (n={len(grp)}) | S1={s1:6.2f}s | S2={s2:8.2f}s | S3={s3:7.2f}s | S4={s4:6.2f}s | MedTot={st:8.2f}s")

print("\n=== [6. CITATION & PLSQL AUDIT IN main.tex] ===")
mtxt = (SUB_DIR / "main.tex").read_text("utf-8", errors="replace")
btxt = (SUB_DIR / "references.bib").read_text("utf-8", errors="replace")
bib_keys = set(re.findall(r"@\w+\{([^,]+),", btxt))
cited_keys = set()
for m in re.findall(r"\\cite\{([^}]+)\}", mtxt):
    for k in m.split(","):
        cited_keys.add(k.strip())
missing_bib = sorted(cited_keys - bib_keys)
unused_bib  = sorted(bib_keys - cited_keys)
print(f"  Cited keys in main.tex: {len(cited_keys)} | Missing from references.bib: {missing_bib}")
print(f"  Currently unused in references.bib ({len(unused_bib)}): {unused_bib}")
print(f"  Occurrences of 'PLSQL' or 'PL/SQL' in main.tex: {len(re.findall(r'PL/?SQL', mtxt, flags=re.I))}")