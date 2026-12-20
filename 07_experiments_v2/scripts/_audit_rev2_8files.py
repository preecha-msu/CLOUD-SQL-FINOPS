import csv, hashlib
from collections import Counter
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
DIRS = [
    ("LOCAL", V2 / "07_experiments_v2/raw_logs_5engines_oss"),
    ("CLOUD", V2 / "07_experiments_v2/raw_logs/gcp_rev2_controlled_campaigns"),
]

files = [
    ("LOCAL", "telemetry_rev2_hw_microprobe_local.csv", ["env", "machine_type"]),
    ("LOCAL", "telemetry_rev2_local_duckdb_3mode_harness_ablation.csv", ["tier_rows", "harness_mode", "query_spec"]),
    ("LOCAL", "telemetry_rev2_local_warm_resource_vectors.csv", ["scale_rows", "engine", "module"]),
    ("CLOUD", "telemetry_rev2_cloud_3rdbms_fullddl_fixedchunk_N2D_ZB_M4CTL.csv", ["engine", "scale_rows", "pattern", "chunk_size"]),
    ("CLOUD", "telemetry_rev2_cloud_e2_5spawn_cpu_heterogeneity.csv", ["zone", "cpu_model"]),
    ("CLOUD", "telemetry_rev2_cloud_hw_microprobe_N2D_ZB_M4CTL.csv", ["env", "ssd_gb"]),
    ("CLOUD", "telemetry_rev2_cloud_hw_microprobe_N2D_ZC_TPCH10.csv", ["env", "ssd_gb"]),
    ("CLOUD", "telemetry_rev2_cloud_tpch_sf10_6configs_N2D_ZC_TPCH10.csv", ["engine_config", "query_id", "cache_mode"]),
]

dir_map = dict(DIRS)
for side, fname, key_cols in files:
    fp = dir_map[side] / fname
    print(f"\n=== [{side}] {fname} ===")
    if not fp.exists():
        print("  MISSING")
        continue
    raw_bytes = fp.read_bytes()
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    sha_fp = fp.with_suffix(".csv.sha256")
    sha_status = "NO_SIDECAR"
    if sha_fp.exists():
        expected_sha = sha_fp.read_text("utf-8", errors="replace").strip().split()[0].lower()
        sha_status = "MATCH" if expected_sha == actual_sha else f"MISMATCH({expected_sha[:12]}!={actual_sha[:12]})"

    with fp.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    print(f"  rows={len(rows)} | sha256={actual_sha[:16]} | sidecar={sha_status}")
    if not rows:
        continue
    avail = [c for c in key_cols if c in rows[0]]
    if avail:
        cnt = Counter(tuple(r.get(c, "") for c in avail) for r in rows)
        for k, v in sorted(cnt.items()):
            print(f"    {dict(zip(avail, k))} -> n={v}")