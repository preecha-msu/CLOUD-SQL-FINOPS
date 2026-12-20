#!/usr/bin/env python3
"""Read-only inventory & summary of synced Phase 4 cloud CSVs, manifests, and SHA-256 sidecars."""
import csv, hashlib, json
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
P4 = V2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"
LOC = V2 / "07_experiments_v2/raw_logs_5engines_oss"

print("=== [1] PHASE 4 SYNCED CSVs & SHA-256 CHECK ===")
for fp in sorted(P4.glob("*.csv")):
    rows = list(csv.DictReader(fp.open("r", encoding="utf-8", errors="replace")))
    sha_actual = hashlib.sha256(fp.read_bytes()).hexdigest()
    sha_sidecar = fp.with_suffix(fp.suffix + ".sha256")
    sha_ok = "NO_SIDECAR"
    if sha_sidecar.exists():
        exp_hash = sha_sidecar.read_text("utf-8", errors="replace").strip().split()[0]
        sha_ok = "MATCH" if exp_hash == sha_actual else "MISMATCH"
    engines = sorted({r.get("engine", "") for r in rows if r.get("engine")})
    print(f"  {fp.name:<54} | rows={len(rows):>3} | sha256={sha_ok:<10} | engines={engines}")

print("\n=== [2] HARDWARE MANIFESTS ===")
for mp in sorted(P4.glob("vm_hardware_manifest_*.json")):
    d = json.loads(mp.read_text("utf-8"))
    print(f"  {d.get('vm_tag'):<10} | {d.get('machine_type'):<15} | {d.get('zone'):<18} | vCPUs={d.get('vcpu_count')} | {d.get('cpu_model')}")

print("\n=== [3] LOCAL RAW LOGS IN 07_experiments_v2/raw_logs_5engines_oss ===")
for fp in sorted(LOC.glob("*.csv")):
    rows = list(csv.DictReader(fp.open("r", encoding="utf-8", errors="replace")))
    print(f"  {fp.name:<54} | rows={len(rows):>4}")