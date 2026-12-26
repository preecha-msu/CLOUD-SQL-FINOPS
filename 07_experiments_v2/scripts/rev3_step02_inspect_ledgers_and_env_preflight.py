import json, subprocess
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"

print("=== [1/4] FULL DUMP OF ALL 4 CLOUD LIFECYCLE & AUDIT JSON LEDGERS ===")
ledgers = [
    EXP / "raw_logs/gcp_phaseC_multivm_calibration/gcp_phaseC_100m_n10_ledger.json",
    EXP / "raw_logs/gcp_phaseC_multivm_calibration/gcp_phaseC_complete_audit_reconciliation.json",
    EXP / "raw_logs/gcp_rev_phase4_multivm_warm/gcp_rev_phase4_7vm_lifecycle_ledger.json",
    EXP / "raw_logs/gcp_rev2_controlled_campaigns/gcp_rev2_controlled_lifecycle_ledger.json",
]
for lf in ledgers:
    if lf.exists():
        print(f"\n--- {lf.relative_to(EXP)} ---")
        print(lf.read_text("utf-8", errors="ignore"))

print("\n=== [2/4] CHECKING EXISTING 100M E2E & ISOLATED 100M CSVs (FOR <=10M -> 100M EXTRAPOLATION) ===")
for rel in [
    "raw_logs_5engines_oss/telemetry_onprem_multiscale_5engines.csv",
    "raw_logs/gcp_live_3tier_and_100m_5engines/telemetry_gce_100m_5engines_quiesced.csv",
    "raw_logs/gcp_phaseC_multivm_calibration/telemetry_phaseC_e2e_100m_n10_N2D_100M_ZB.csv",
    "raw_logs/gcp_phaseC_multivm_calibration/telemetry_phaseC_e2e_100m_n10_N2D_100M_ZC.csv",
]:
    fp = EXP / rel
    if fp.exists():
        df = pd.read_csv(fp)
        print(f"\n  [{rel}] cols={list(df.columns)}")
        if "tier_rows" in df.columns:
            print("   tiers:", sorted(df["tier_rows"].unique().tolist()))
            sub100 = df[df["tier_rows"] == 100_000_000]
            if len(sub100) > 0:
                val_c = next((c for c in ("elapsed_s", "wall_s") if c in sub100.columns), None)
                if val_c:
                    print(sub100.groupby(["engine", "spec"])[val_c].median().unstack().round(2).to_string())
        elif "total_e2e_s" in df.columns or "s1_load_s" in df.columns:
            num_c = [c for c in df.columns if c.endswith("_s") or "mib" in c.lower()]
            print(df.groupby("engine")[num_c].median().round(2).to_string())

print("\n=== [3/4] INSPECTING REV2 ORCHESTRATOR & WORKER DISK SIZES / CLICKHOUSE SETTINGS ===")
for sf in [
    EXP / "scripts/rev2_step04_gce_controlled_orchestrator.py",
    EXP / "gcp_cloud_payload/rev2_cloud_controlled_worker.py",
    EXP / "scripts/rev_step5b_build_7vm_orchestrator.py",
]:
    if sf.exists():
        txt = sf.read_text("utf-8", errors="ignore")
        hits = [f"L{i+1}: {ln.strip()}" for i, ln in enumerate(txt.splitlines())
                if any(k in ln.lower() for k in ("disk-size", "boot-disk-size", "pd-ssd", "create-disk", "innodb_ddl_threads", "clickhouse_tuned", "order by", "join_algorithm"))]
        print(f"\n  [{sf.name}] ({len(hits)} config lines):")
        for h in hits[:30]:
            print("   ", h[:125])

print("\n=== [4/4] PRE-FLIGHT CHECK: LOCAL DOCKER + GCLOUD AUTH + BILLING / BIGQUERY ACCESS ===")
for label, cmd in [
    ("Docker Engine", ["docker", "info", "--format", "{{.ServerVersion}} | CPUs={{.NCPU}} | Mem={{.MemTotal}}"]),
    ("gcloud Project/Account", ["gcloud.cmd", "config", "list", "--format=json"]),
    ("gcloud Active VMs", ["gcloud.cmd", "compute", "instances", "list", "--format=json"]),
    ("gcloud Billing Accounts", ["gcloud.cmd", "billing", "accounts", "list", "--format=json"]),
    ("bq Datasets (Billing Export Check)", ["bq.cmd", "ls", "--format=json"]),
]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20, encoding="utf-8", errors="ignore")
        out = (r.stdout.strip() or r.stderr.strip())[:600]
        print(f"  [{label}] rc={r.returncode} -> {out}")
    except Exception as e:
        print(f"  [{label}] EXC -> {e}")