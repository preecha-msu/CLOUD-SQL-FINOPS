import csv, hashlib, json, statistics
from collections import defaultdict
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
GCE_DIR = V2 / "07_experiments_v2/raw_logs/gcp_live_3tier_and_100m_5engines"
ONP_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"

print("=== [1] SHA-256 & Row-Count Verification of All New Campaign Artifacts ===")
targets = [
    GCE_DIR / "fio_local_nvme.json",
    GCE_DIR / "fio_pd_balanced.json",
    GCE_DIR / "fio_pd_ssd.json",
    GCE_DIR / "telemetry_gce_3tier_storage_20m.csv",
    GCE_DIR / "telemetry_gce_100m_5engines_quiesced.csv",
    ONP_DIR / "telemetry_onprem_tpch_sf10_verified_90runs.csv",
    ONP_DIR / "telemetry_onprem_tpch_sf10_realdata_compression.csv",
    ONP_DIR / "telemetry_onprem_wal_redo_and_chunked_dml_ablation.csv",
    ONP_DIR / "telemetry_onprem_outofcore_20m_cgroup_4_8_16gib.csv",
    ONP_DIR / "telemetry_onprem_quiesce_mariadb_100m_m2_5reps.csv",
]
for fp in targets:
    if fp.exists():
        h = hashlib.sha256(fp.read_bytes()).hexdigest()[:16]
        n_rows = len(list(csv.DictReader(fp.read_text("utf-8").splitlines()))) if fp.suffix == ".csv" else 1
        print(f"  [OK] {fp.name:<56} | rows={n_rows:<4} | size={fp.stat().st_size:>7,} B | sha256={h}")
    else:
        print(f"  [MISSING] {fp}")

print("\n=== [2] Live GCE 100M 5-Engine Completeness & Median Latency / Disk Summary ===")
p100 = GCE_DIR / "telemetry_gce_100m_5engines_quiesced.csv"
r100 = list(csv.DictReader(p100.read_text("utf-8").splitlines()))
by_es = defaultdict(list)
dsk_es = defaultdict(list)
chk_by_spec = defaultdict(set)

for r in r100:
    k = (r["engine"], r["spec"])
    by_es[k].append(float(r["elapsed_s"]))
    dsk_es[k].append(float(r["disk_mib"]))
    chk_by_spec[r["spec"]].add(r["checksum"])

for sp, cset in sorted(chk_by_spec.items()):
    status = "EXACT_PARITY" if len(cset) == 1 else f"DIFF:{cset}"
    print(f"  Checksum Gate {sp:<12}: {status} ({list(cset)[0]})")

ENGINES = ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]
PIPE_SPECS = ["M1_OPT", "M2_OPT", "M3_OPT", "M4_OPT", "M5_OPT", "M6_OPT", "M7_OPT"]

print("\n  Engine       | Reps/Spec | 7-Mod Opt Pipeline Sum (s) | M5_BASE -> M5_OPT (s) | M7_BASE -> M7_OPT Disk (MiB) & Write (s)")
print("  " + "-"*108)
for eng in ENGINES:
    counts = [len(by_es[(eng, sp)]) for sp in PIPE_SPECS]
    pipe_sum = sum(statistics.median(by_es[(eng, sp)]) for sp in PIPE_SPECS if by_es[(eng, sp)])
    m5b = statistics.median(by_es[(eng, "M5_BASE")]) if by_es[(eng, "M5_BASE")] else -1
    m5o = statistics.median(by_es[(eng, "M5_OPT")])  if by_es[(eng, "M5_OPT")]  else -1
    m7b_d = statistics.median(dsk_es[(eng, "M7_BASE")]) if dsk_es[(eng, "M7_BASE")] else -1
    m7o_d = statistics.median(dsk_es[(eng, "M7_OPT")])  if dsk_es[(eng, "M7_OPT")]  else -1
    m7b_t = statistics.median(by_es[(eng, "M7_BASE")])  if by_es[(eng, "M7_BASE")]  else -1
    m7o_t = statistics.median(by_es[(eng, "M7_OPT")])   if by_es[(eng, "M7_OPT")]   else -1
    print(f"  {eng:<12} | {str(set(counts)):<9} | {pipe_sum:>24.2f}s | {m5b:>8.2f} -> {m5o:<8.2f} | {m7b_d:>7.1f} -> {m7o_d:<7.1f} MiB ({m7b_t:.1f}s -> {m7o_t:.1f}s)")

print("\n=== [3] Live GCE 3-Tier Cloud Storage Virtualization (20M Rows) Median Summary ===")
p20 = GCE_DIR / "telemetry_gce_3tier_storage_20m.csv"
r20 = list(csv.DictReader(p20.read_text("utf-8").splitlines()))
g20 = defaultdict(list)
for r in r20:
    g20[(r["tier_storage"], r["spec"], r["engine"])].append(float(r["elapsed_s"]))

for tier in ("PD_BALANCED", "PD_SSD", "LOCAL_NVME"):
    print(f"  --- Tier: {tier} ---")
    for sp in ("M1_OPT", "M2_OPT", "M4_BASE", "M4_OPT", "M7_BASE", "M7_OPT"):
        vals = " | ".join(f"{e}={statistics.median(g20[(tier, sp, e)]):>6.2f}s" for e in ENGINES if g20[(tier, sp, e)])
        print(f"    {sp:<8}: {vals}")