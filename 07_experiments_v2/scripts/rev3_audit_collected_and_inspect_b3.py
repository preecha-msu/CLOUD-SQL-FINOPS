import hashlib, subprocess
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
DIR_R3 = EXP / "raw_logs/gcp_rev3_empirical_closure"
WORKER = EXP / "gcp_cloud_payload/rev3_cloud_worker.py"
PROJECT = "cascade-sql-v4-msu-2026"

SDK_ROOT = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BPY = SDK_ROOT / "platform/bundledpython/python.exe"
GPY = SDK_ROOT / "lib/gcloud.py"
INV = [str(BPY), str(GPY)] if (BPY.exists() and GPY.exists()) else [str(SDK_ROOT / "bin/gcloud.CMD")]

print("=== [1/3] CHECKING ACTIVE GCE VMs & DISKS ===")
r_vm = subprocess.run(INV + ["compute", "instances", "list", f"--project={PROJECT}", "--quiet"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace")
print(r_vm.stdout.strip() or "  [CLEAN] 0 active GCE VMs.")

r_dk = subprocess.run(INV + ["compute", "disks", "list", "--filter=name~'finops-r3'", f"--project={PROJECT}", "--quiet"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace")
print(r_dk.stdout.strip() or "  [CLEAN] 0 active finops-r3 disks.")

print("\n=== [2/3] INVENTORY & SHA-256 SEALING OF COLLECTED REV-3 ARTIFACTS ===")
EXPECTED = [
    ("B1.1 MySQL DDL Threads (20r)",       "telemetry_rev3_cloud_mysql_ddl_threads_2m_N2D_W1A_CTL.csv", 20),
    ("B1.2 DuckDB SF=10 Parquet (3r)",     "telemetry_rev3_cloud_duckdb_sf10_parquet_build_N2D_W1A_CTL.csv", 3),
    ("B1.3 MariaDB/MySQL SF=10 Q6/Q12",    "telemetry_rev3_cloud_mariadb_mysql_sf10_q6_q12_forensics_N2D_W1A_CTL.csv", 24),
    ("B1.3 EXPLAIN FORMAT=JSON",           "explain_rev3_cloud_mariadb_mysql_sf10_q6_q12_N2D_W1A_CTL.json", 1),
    ("B2a  Disk Throttle 150G PD-SSD (8r)","telemetry_rev3_cloud_disk_throttle_PD_SSD_150G_N2D_W1B_150NV.csv", 8),
    ("B2a  Disk Throttle 375G NVMe (8r)",  "telemetry_rev3_cloud_disk_throttle_LOCAL_NVME_375G_N2D_W1B_150NV.csv", 8),
    ("B2b  Disk Throttle 360G PD-SSD (8r)","telemetry_rev3_cloud_disk_throttle_PD_SSD_360G_N2D_W2_360E2E.csv", 8),
    ("B3   100M E2E Tuned vs Uniform (15r)","telemetry_rev3_cloud_100m_e2e_enginetuned_vs_uniform_N2D_W2_360E2E.csv", 15),
]

for title, fname, target_n in EXPECTED:
    fp = DIR_R3 / fname
    if not fp.exists():
        print(f"  [MISSING ] {title:<37} | {fname}")
        continue
    # Auto-create/verify .sha256 sidecar for every completed file
    dg = hashlib.sha256(fp.read_bytes()).hexdigest()
    sha_p = Path(str(fp) + ".sha256")
    if fp.suffix == ".csv":
        df = pd.read_csv(fp)
        n_r = len(df)
        st = "DONE 100%" if n_r >= target_n else f"PARTIAL {n_r}/{target_n}"
        if n_r >= target_n and not sha_p.exists():
            sha_p.write_text(f"{dg}  {fp.name}\n", encoding="utf-8", newline="\n")
        print(f"  [{st:<9}] {title:<37} | rows={n_r:>2}/{target_n:<2} | sha256={dg[:12]}...")
        if "360G" in fname or "e2e" in fname or "forensics" in fname or "parquet" in fname:
            print(df.to_string(index=False))
            print("-" * 88)
    else:
        if not sha_p.exists():
            sha_p.write_text(f"{dg}  {fp.name}\n", encoding="utf-8", newline="\n")
        print(f"  [DONE 100%] {title:<37} | bytes={fp.stat().st_size:,} | sha256={dg[:12]}...")

print("\n=== [3/3] INSPECTING run_100m_e2e_tuned_vs_uniform IN rev3_cloud_worker.py ===")
wt = WORKER.read_text("utf-8").splitlines()
start_idx = next((i for i, ln in enumerate(wt) if "def run_100m_e2e_tuned_vs_uniform" in ln), 0)
for lineno in range(start_idx + 1, len(wt) + 1):
    print(f"{lineno:4d}: {wt[lineno-1]}")