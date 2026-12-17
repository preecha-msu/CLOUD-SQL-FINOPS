import collections, csv, hashlib, json
from pathlib import Path

V2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ANA = V2 / "08_analysis_and_manuscript_v2"
man = json.loads((ANA / "MASTER_4872_SHA256_MANIFEST.json").read_text(encoding="utf-8"))

print("=== [STEP 1.1] Cryptographic & Zero-Null/Negative Latency Audit Across All 17 CSVs ===")
total_rows = 0
for item in man["files"]:
    fp = V2 / item["path"]
    raw = fp.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    assert sha == item["sha256"], f"SHA-256 MISMATCH on {item['path']}"
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    el_col = next((c for c in ("elapsed_s", "wall_elapsed_s", "wall_s") if c in rows[0]), None)
    bad = [r for r in rows if float(r[el_col]) <= 0]
    total_rows += len(rows)
    print(f"  [VERIFIED] {item['env']:<8} | {item['suite']:<15} | rows={len(rows):>4} | bad_lat={len(bad)} | cols={list(rows[0].keys())[:6]}")
print(f"  ==> TOTAL CRYPTOGRAPHICALLY VERIFIED REAL EXECUTIONS = {total_rows:,}")

print("\n=== [STEP 1.2] Forensic Check of M1_BASE Raw Rows (Checking Zero-Estimation Compliance) ===")
for env_lbl, rel_p in [
    ("ONPREM",   "07_experiments_v2/raw_logs_5engines_oss/telemetry_onprem_core500k_5engines_720runs.csv"),
    ("N2_INTEL", "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv"),
]:
    rows = list(csv.DictReader((V2 / rel_p).read_text(encoding="utf-8").splitlines()))
    sp_k = "spec" if "spec" in rows[0] else "variant_name"
    for eng in ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]:
        m1b = [r for r in rows if r["engine"] == eng and r[sp_k] == "M1_BASE"]
        sample = m1b[0]
        r_cnt = sample.get("rows_processed") or sample.get("tier_rows") or sample.get("rows_in") or "N/A"
        note  = sample.get("notes") or sample.get("status") or sample.get("checksum") or ""
        med_e = sorted(float(x["elapsed_s"]) for x in m1b)[len(m1b)//2]
        print(f"  [{env_lbl:<8} | {eng:<10} M1_BASE] n={len(m1b)} | med_elap={med_e:>8.4f}s | row_field={r_cnt} | meta={str(note)[:45]}")

print("\n=== [STEP 1.3] Cross-Suite Audit: On-Prem 100M (5-Engine) vs Live GCP 100M (3-Engine) ===")
onp_ms = list(csv.DictReader((V2 / "07_experiments_v2/raw_logs_5engines_oss/telemetry_onprem_multiscale_5engines.csv").read_text(encoding="utf-8").splitlines()))
gcp_u  = list(csv.DictReader((V2 / "07_experiments_v2/raw_logs/telemetry_v2_gcp_ultrascale_3engines.csv").read_text(encoding="utf-8").splitlines()))
print("  On-Prem 100M columns :", list(onp_ms[0].keys()))
print("  Live GCP 100M columns:", list(gcp_u[0].keys()))
onp_chk = {r["spec"]: r.get("checksum","") for r in onp_ms if r.get("tier_rows")=="100000000" and r["engine"]=="DUCKDB"}
gcp_chk = {f"{r.get('module_code','')}_{r.get('variant_name','')}": r.get("checksum","") for r in gcp_u if (r.get("scale_rows") or r.get("tier_rows"))=="100000000" and r["engine"]=="DUCKDB"}
print("  On-Prem 100M DuckDB sample checksums:", onp_chk)
print("  Live GCP 100M DuckDB sample checksums:", gcp_chk)