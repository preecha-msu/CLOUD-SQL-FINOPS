import csv, math, re, statistics, subprocess
from collections import defaultdict
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB     = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
ONP_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
DUAL_N2 = V2 / "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2_INTEL_PDSSD"
DUAL_ND = V2 / "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2D_AMD_PDSSD"
GCE_NEW = V2 / "07_experiments_v2/raw_logs/gcp_live_3tier_and_100m_5engines"

def read_csv(p: Path):
    return list(csv.DictReader(p.read_text("utf-8").splitlines()))

def rankdata(vals):
    n = len(vals)
    idx = sorted(range(n), key=lambda i: vals[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(vals[idx[j+1]] - vals[idx[i]]) < 1e-12:
            j += 1
        avg_r = 0.5 * (i + 1 + j + 1)
        for k in range(i, j + 1):
            ranks[idx[k]] = avg_r
        i = j + 1
    return ranks

def spearman_rho(xs, ys):
    if len(xs) < 3:
        return float("nan")
    rx, ry = rankdata(xs), rankdata(ys)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx)**2 for a in rx) * sum((b - my)**2 for b in ry))
    return num / den if den > 0 else 0.0

print("==========================================================================")
print(" [AUDIT 1] GCE 10-GiB MINIMUM & NO-SHRINK QUANTIZED STORAGE EDGE-CASE TEST")
print("==========================================================================")
g100 = read_csv(GCE_NEW / "telemetry_gce_100m_5engines_quiesced.csv")
d_med = defaultdict(list)
t_med = defaultdict(list)
for r in g100:
    d_med[(r["engine"], r["spec"])].append(float(r["disk_mib"]))
    t_med[(r["engine"], r["spec"])].append(float(r["elapsed_s"]))

R_SSD = 0.187
R_OBJ = 0.023  # GCS Standard Asia-Southeast1 ($/GiB-mo approx)
R_EXEC_N2D = 0.38536 + (500.0 * 0.187 + 50.0 * 0.044) / 730.0

def p_quantized_gce(d_mib, m_tables=1, eta=1.15):
    return max(10, math.ceil(eta * m_tables * d_mib / 1024.0))

for eng in ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]:
    db = statistics.median(d_med[(eng, "M7_BASE")])
    do = statistics.median(d_med[(eng, "M7_OPT")])
    tb = statistics.median(t_med[(eng, "M7_BASE")])
    to = statistics.median(t_med[(eng, "M7_OPT")])
    # Compare Naive Continuous vs GCE M=1 Standalone (10 GiB min) vs GCE M=30 Shared Pool
    p1_b, p1_o   = p_quantized_gce(db, 1),  p_quantized_gce(do, 1)
    p30_b, p30_o = p_quantized_gce(db, 30), p_quantized_gce(do, 30)
    dp1  = p1_b - p1_o
    dp30 = p30_b - p30_o
    tco_1_opt  = R_EXEC_N2D * (to / 3600.0) + p1_o * R_SSD
    tco_30_sav = dp30 * R_SSD
    print(f"  {eng:<11} | Raw->Opt: {db:>6.1f}->{do:>6.1f} MiB | M=1 PD: {p1_b}->{p1_o} GiB (dP={dp1} GiB, 30d=${tco_1_opt:.3f}) | M=30 Pool: {p30_b}->{p30_o} GiB (dP={dp30} GiB, saves ${tco_30_sav:.2f}/mo)")

print("\n==========================================================================")
print(" [AUDIT 2] POOLED vs. WITHIN-SCALE SPEARMAN RHO (SCALE-CONFOUNDING CHECK)")
print("==========================================================================")
def load_medians(csv_path):
    rows = read_csv(csv_path)
    g = defaultdict(list)
    for r in rows:
        tr = int(r.get("tier_rows", r.get("scale_rows", 0)))
        sp = r.get("spec", r.get("query_id", r.get("workload_mode", "")))
        g[(tr, r["engine"], sp)].append(float(r["elapsed_s"]))
    return {k: statistics.median(v) for k, v in g.items()}

m_loc_500 = load_medians(ONP_DIR / "telemetry_onprem_core500k_5engines_720runs.csv")
m_n2_500  = load_medians(DUAL_N2 / "telemetry_onprem_core500k_5engines_720runs.csv")
m_nd_500  = load_medians(DUAL_ND / "telemetry_onprem_core500k_5engines_720runs.csv")

m_loc_ms  = load_medians(ONP_DIR / "telemetry_onprem_multiscale_5engines.csv")
m_n2_ms   = load_medians(DUAL_N2 / "telemetry_onprem_multiscale_5engines.csv")
m_nd_ms   = load_medians(DUAL_ND / "telemetry_onprem_multiscale_5engines.csv")
m_gce_100 = {(100_000_000, eng, sp): statistics.median(vals) for (eng, sp), vals in t_med.items()}

all_loc = {**m_loc_500, **m_loc_ms}
all_n2  = {**m_n2_500,  **m_n2_ms}
all_nd  = {**m_nd_500,  **m_nd_ms, **m_gce_100}

for scale_lbl, filt_fn in [
    ("POOLED (All Scales 500K-100M)", lambda k: True),
    ("WITHIN 500K Only             ", lambda k: k[0] == 500_000),
    ("WITHIN 1M Only               ", lambda k: k[0] == 1_000_000),
    ("WITHIN 10M Only              ", lambda k: k[0] == 10_000_000),
    ("WITHIN 100M Only (Loc vs N2D)", lambda k: k[0] == 100_000_000),
]:
    k_ln2 = sorted(k for k in all_loc if k in all_n2 and filt_fn(k))
    k_lnd = sorted(k for k in all_loc if k in all_nd and filt_fn(k))
    k_22d = sorted(k for k in all_n2  if k in all_nd and filt_fn(k))
    r_ln2 = spearman_rho([all_loc[k] for k in k_ln2], [all_n2[k] for k in k_ln2])
    r_lnd = spearman_rho([all_loc[k] for k in k_lnd], [all_nd[k] for k in k_lnd])
    r_22d = spearman_rho([all_n2[k]  for k in k_22d], [all_nd[k] for k in k_22d])
    print(f"  {scale_lbl} | Loc-vs-N2: rho={r_ln2:.4f} (n={len(k_ln2)}) | Loc-vs-N2D: rho={r_lnd:.4f} (n={len(k_lnd)}) | N2-vs-N2D: rho={r_22d:.4f} (n={len(k_22d)})")

print("\n==========================================================================")
print(" [AUDIT 3] TPC-H SF=10 TRUE RATIOS & DUCKDB CLOUD COLD-START ARTIFACT")
print("==========================================================================")
t10 = read_csv(ONP_DIR / "telemetry_onprem_tpch_sf10_verified_90runs.csv")
w10 = defaultdict(list)
for r in t10:
    if r["cache_state"] == "WARM":
        w10[(r["query_id"], r["engine"])].append(float(r["elapsed_s"]))
w10_m = {k: statistics.median(v) for k, v in w10.items()}
for q in ["TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"]:
    pg, ch, dk, my, ma = (w10_m[(q, e)] for e in ["PG17", "CLICKHOUSE", "DUCKDB", "MYSQL84", "MARIADB123"])
    print(f"  {q:<9} Warm | PG={pg:>6.2f}s | CH={ch:>6.2f}s | DK={dk:>5.2f}s | MY={my:>6.2f}s | MA={ma:>6.2f}s || PG/DK={pg/dk:>5.1f}x | CH/PG={ch/pg:>5.2f}x | MY/PG={my/pg:>5.2f}x")

print("\n  [DuckDB GCE 1M vs 10M Cold-Container Artifact Check (AMD N2D)]:")
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M4_OPT", "M6_OPT", "M7_OPT"]:
    t1m  = m_nd_ms.get((1_000_000, "DUCKDB", sp), -1)
    t10m = m_nd_ms.get((10_000_000, "DUCKDB", sp), -1)
    t100 = m_gce_100.get((100_000_000, "DUCKDB", sp), -1)
    print(f"    DuckDB {sp:<8} on GCE N2D: 1M={t1m:>6.2f}s  ->  10M={t10m:>6.2f}s  ->  100M={t100:>6.2f}s")

print("\n==========================================================================")
print(" [AUDIT 4] EXACT ENGINE PATCH VERSIONS, STOCK WAL DEFAULTS & BIBTEX CHECK")
print("==========================================================================")
img_checks = [
    ("PG17_VER",    ["docker", "run", "--rm", "postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7", "postgres", "--version"]),
    ("MYSQL_VER",   ["docker", "run", "--rm", "mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084", "mysqld", "--version"]),
    ("MARIADB_VER", ["docker", "run", "--rm", "mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba", "mariadbd", "--version"]),
    ("CH_VER",      ["docker", "run", "--rm", "clickhouse/clickhouse-server@sha256:676c877c6fac3ad6aa3fd6c27fa0bf7aae3fd5acfd58fa4fc4fb76af6736da28", "clickhouse-server", "--version"]),
    ("DUCKDB_VER",  ["docker", "run", "--rm", "finops/duckdb-locked:v2", "python3", "-c", "import duckdb; print('DuckDB Python pkg:', duckdb.__version__)"]),
]
for lbl, cmd in img_checks:
    r = subprocess.run(cmd, capture_output=True, text=True)
    out = (r.stdout.strip() or r.stderr.strip()).splitlines()
    print(f"  {lbl:<12}: {out[0] if out else 'NOT_FOUND_LOCALLY'}")

bib_txt = (SUB / "references.bib").read_text("utf-8")
entries = re.findall(r"@\w+\{([^,]+),([\s\S]*?)\n\}", bib_txt)
print(f"\n  BibTeX total entries = {len(entries)}")
for key, body in entries:
    has_doi = "doi" in body.lower()
    if key in ("harby2025datalakehouse", "gallinucci2019approximate") or not has_doi:
        j_m = re.search(r"(?:journal|booktitle)\s*=\s*\{([^}]+)\}", body, re.I)
        y_m = re.search(r"year\s*=\s*\{([^}]+)\}", body, re.I)
        print(f"    [BIB INSPECT] {key:<28} | year={y_m.group(1) if y_m else '?':<4} | has_doi={str(has_doi):<5} | venue={j_m.group(1)[:48] if j_m else 'misc/url'}")