import json, subprocess
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
PRJ = "cascade-sql-v4-msu-2026"

print("=== [1] Existing gcp_billing_reconciliation.json Summary ===")
b_fp = V2 / "08_analysis_and_manuscript_v2/gcp_billing_reconciliation.json"
if b_fp.exists():
    bd = json.loads(b_fp.read_text(encoding="utf-8"))
    print(json.dumps({k: v for k, v in bd.items() if k != "cross_arch_spearman"}, indent=2)[:1200])

print("\n=== [2] Checking BigQuery Datasets & Billing Export Tables in", PRJ, "===")
bq_cmd = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\bq.CMD"
if Path(bq_cmd).exists():
    ds_out = subprocess.run([bq_cmd, "ls", f"--project_id={PRJ}"], capture_output=True, text=True)
    print("  bq ls output:", (ds_out.stdout.strip() or ds_out.stderr.strip()))
    for word in ds_out.stdout.split():
        if any(k in word.lower() for k in ("bill", "finops", "export")):
            tb_out = subprocess.run([bq_cmd, "ls", f"{PRJ}:{word}"], capture_output=True, text=True)
            print(f"  Tables in {word}:\n", tb_out.stdout.strip())

print("\n=== [3] Inspecting 100M Schema in step_c1_2_multiscale_5engines.py (L145-L215) ===")
ms_lines = (V2 / "07_experiments_v2/scripts/step_c1_2_multiscale_5engines.py").read_text(encoding="utf-8").splitlines()
for idx in range(144, min(215, len(ms_lines))):
    print(f"  L{idx+1:>3}: {ms_lines[idx]}")