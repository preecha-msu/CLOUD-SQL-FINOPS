import hashlib, json, subprocess, sys
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
DIR_R3 = EXP / "raw_logs/gcp_rev3_empirical_closure"
SCRIPTS = EXP / "scripts"

sys.path.insert(0, str(SCRIPTS))
import rev3_step05_gce_orchestrator as O

def seal_sha256(p: Path):
    if p.exists():
        dg = hashlib.sha256(p.read_bytes()).hexdigest()
        Path(str(p) + ".sha256").write_text(f"{dg}  {p.name}\n", encoding="utf-8", newline="\n")

b13_csv = DIR_R3 / "telemetry_rev3_cloud_mariadb_mysql_sf10_q6_q12_N2D_W1A_CTL.csv"
b13_json = DIR_R3 / "explain_rev3_cloud_mariadb_mysql_sf10_q6_q12_N2D_W1A_CTL.json"
b3_csv = DIR_R3 / "telemetry_rev3_cloud_100m_e2e_enginetuned_vs_uniform_N2D_W2_360E2E.csv"

need_b13 = (not b13_csv.exists()) or (len(pd.read_csv(b13_csv)) < 24) or (not b13_json.exists())
need_b3 = True
if b3_csv.exists():
    df_b3 = pd.read_csv(b3_csv)
    need_b3 = not ((df_b3["engine"] == "DUCKDB") & (df_b3["tuning_profile"] == "ENGINE_TUNED")).any()

print(f"need_b13={need_b13} | need_b3_duckdb={need_b3}", flush=True)

if need_b13:
    spec_w1a = {
        "tag": "N2D_W1A_CTL", "vm": "finops-r3-w1a-ctl", "disk": "finops-r3-ssd-w1a",
        "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 120,
        "local_nvme": False, "role": "w1a_ctl_tpch",
    }
    O.run_vm_slot(spec_w1a)

if need_b3:
    spec_w2 = {
        "tag": "N2D_W2_360E2E", "vm": "finops-r3-w2-360e2e", "disk": "finops-r3-ssd-w2",
        "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 360,
        "local_nvme": False, "role": "w2_disk480_e2e",
    }
    O.run_vm_slot(spec_w2)

for p in (b13_csv, b13_json, b3_csv):
    seal_sha256(p)

print("[DONE] Closure check complete.", flush=True)
