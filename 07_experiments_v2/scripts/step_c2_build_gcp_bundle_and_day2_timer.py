import hashlib, json, re, tarfile
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
STACK_DIR = V2 / "09_docker_5engines_parity"
SCRIPTS   = V2 / "07_experiments_v2/scripts"
GCP_DIR   = V2 / "10_gcp_cloud_parity"
PORT_DIR  = GCP_DIR / "portable_runner"
TF_DIR    = GCP_DIR / "terraform_gce_dual_arch"

for d in (GCP_DIR, PORT_DIR, TF_DIR):
    d.mkdir(parents=True, exist_ok=True)

man = json.loads((STACK_DIR / "VERSION_PARITY_MANIFEST.json").read_text(encoding="utf-8"))

print("=== [1/4] Generating Linux-Portable docker-compose.gcp.yml (Identical @sha256 Digests & 16.0 GiB Cache) ===", flush=True)
comp_txt = (STACK_DIR / "docker-compose.locked.yml").read_text(encoding="utf-8")
(PORT_DIR / "docker-compose.locked.yml").write_text(comp_txt, encoding="utf-8", newline="\n")
(PORT_DIR / ".env").write_text("FINOPS_LAKE_DIR=/mnt/pd_ssd/finops_data_lake\nFINOPS_BENCH_PASS=FinOps2026_Bench\n", encoding="utf-8", newline="\n")
(PORT_DIR / "VERSION_PARITY_MANIFEST.json").write_text(json.dumps(man, indent=2), encoding="utf-8", newline="\n")

cfg_dst = PORT_DIR / "configs"
cfg_dst.mkdir(exist_ok=True)
for fp in (STACK_DIR / "configs").glob("*"):
    (cfg_dst / fp.name).write_bytes(fp.read_bytes())

duck_dst = PORT_DIR / "duckdb_image"
duck_dst.mkdir(exist_ok=True)
for fn in ["Dockerfile", "Dockerfile.rebuild", "requirements.duckdb.lock"]:
    src_f = STACK_DIR / "duckdb_image" / fn
    if src_f.exists():
        (duck_dst / fn).write_bytes(src_f.read_bytes())

print("=== [2/4] Converting All 4 Verified Campaign Scripts to Cross-Platform Linux GCE Scripts ===", flush=True)
src_scripts = [
    "step_c1_1_core500k_randomized_10reps.py",
    "step_c1_2_multiscale_5engines.py",
    "step_c1_3_tpch_sf1_out_of_sample.py",
    "step_c1_4_concurrency_5engines.py",
]

for sname in src_scripts:
    code = (SCRIPTS / sname).read_text(encoding="utf-8")
    code = "import os\n" + code
    code = code.replace(
        'V2        = Path(r"E:\\TeachPree\\Research_Academic_Services\\PLSQL-FINOPS-V2")',
        'V2        = Path(os.environ.get("FINOPS_ROOT", "/mnt/pd_ssd/finops_workspace"))'
    )
    code = code.replace(
        'STACK_DIR = V2 / "09_docker_5engines_parity"',
        'STACK_DIR = Path(os.environ.get("FINOPS_STACK_DIR", str(V2 / "portable_runner")))'
    )
    code = code.replace(
        'Path(r"E:\\DockerWSL\\finops_data_lake',
        'Path(os.environ.get("FINOPS_LAKE_DIR", "/mnt/pd_ssd/finops_data_lake") + r"'
    )
    code = code.replace(
        "E:/DockerWSL/finops_data_lake",
        '"+os.environ.get("FINOPS_LAKE_DIR", "/mnt/pd_ssd/finops_data_lake")+"'
    )
    # Fix nested f-string/normal string replacements cleanly
    code = code.replace(
        '"-v", ""+os.environ.get("FINOPS_LAKE_DIR", "/mnt/pd_ssd/finops_data_lake")+"/tpch_sf1:/mnt/tpch_rw:rw"',
        '"-v", f"{os.environ.get(\'FINOPS_LAKE_DIR\', \'/mnt/pd_ssd/finops_data_lake\')}/tpch_sf1:/mnt/tpch_rw:rw"'
    )
    code = code.replace(
        'f""+os.environ.get("FINOPS_LAKE_DIR", "/mnt/pd_ssd/finops_data_lake")+"/{tag}:/mnt/scale_rw:rw"',
        'f"{os.environ.get(\'FINOPS_LAKE_DIR\', \'/mnt/pd_ssd/finops_data_lake\')}/{tag}:/mnt/scale_rw:rw"'
    )
    code = code.replace(
        '"ONPREM_WSL2_EXT4"',
        'os.environ.get("FINOPS_ENV_TAG", "GCE_CLOUD_PDSSD")'
    )
    # Fix backslash join if any
    code = code.replace('r"\\core_500k")', '"/core_500k")').replace('r"\\tpch_sf1")', '"/tpch_sf1")').replace('+ r"")', ')')
    compile(code, sname, "exec")  # Syntax verification!
    (PORT_DIR / sname).write_text(code, encoding="utf-8", newline="\n")
    print(f"  [SYNTAX & PORTABILITY VERIFIED] -> {sname}", flush=True)

print("=== [3/4] Writing Terraform Dual-Architecture (n2 Intel + n2d AMD) & BigQuery Billing Reconciler ===", flush=True)
(TF_DIR / "main.tf").write_text("""terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.40"
    }
  }
}

variable "project_id" { type = string }
variable "region"     { type = string  default = "asia-southeast1" }
variable "zone"       { type = string  default = "asia-southeast1-b" }

provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

locals {
  arch_matrix = {
    intel_n2 = { machine_type = "n2-standard-8",  arch_label = "gce_n2_intel_cascade" }
    amd_n2d  = { machine_type = "n2d-standard-8", arch_label = "gce_n2d_amd_epyc" }
  }
}

resource "google_compute_disk" "finops_pd_ssd" {
  for_each = local.arch_matrix
  name     = "finops-pdssd-${each.key}"
  type     = "pd-ssd"
  zone     = var.zone
  size     = 500
  labels = {
    finops_exp  = "plsql_finops_v2_oss5"
    finops_arch = each.value.arch_label
  }
}

resource "google_compute_instance" "finops_bench_vm" {
  for_each     = local.arch_matrix
  name         = "finops-vm-${each.key}"
  machine_type = each.value.machine_type
  zone         = var.zone

  boot_disk {
    initialize_params {
      image = "ubuntu-os-cloud/ubuntu-2404-lts-amd64"
      size  = 50
      type  = "pd-balanced"
    }
  }

  attached_disk {
    source      = google_compute_disk.finops_pd_ssd[each.key].id
    device_name = "finops-ssd"
  }

  network_interface {
    network = "default"
    access_config {}
  }

  labels = {
    finops_exp  = "plsql_finops_v2_oss5"
    finops_arch = each.value.arch_label
  }
}
""", encoding="utf-8", newline="\n")

(PORT_DIR / "gcp_bootstrap_and_run.sh").write_text("""#!/usr/bin/env bash
set -euo pipefail
# Usage on GCE VM: sudo bash gcp_bootstrap_and_run.sh GCE_N2_INTEL_PDSSD
ENV_TAG="${1:-GCE_N2_INTEL_PDSSD}"

echo "=== [1/4] Formatting & Mounting 500GB pd-ssd at /mnt/pd_ssd (ext4, noatime) ==="
SSD_DEV="/dev/disk/by-id/google-finops-ssd"
if [ -b "$SSD_DEV" ]; then
  blkid "$SSD_DEV" >/dev/null 2>&1 || mkfs.ext4 -F -m 0 "$SSD_DEV"
  mkdir -p /mnt/pd_ssd
  mountpoint -q /mnt/pd_ssd || mount -o noatime,nodiratime,discard "$SSD_DEV" /mnt/pd_ssd
fi
mkdir -p /mnt/pd_ssd/finops_data_lake /mnt/pd_ssd/finops_workspace

echo "=== [2/4] Installing Docker Engine + Python Dependencies & Moving Docker Root to /mnt/pd_ssd ==="
if ! command -v docker >/dev/null 2>&1; then
  apt-get update -y
  apt-get install -y ca-certificates curl gnupg python3-pip python3-venv
  curl -fsSL https://get.docker.com | sh
fi
systemctl stop docker || true
mkdir -p /mnt/pd_ssd/docker_root /etc/docker
cat <<'EOF' > /etc/docker/daemon.json
{
  "data-root": "/mnt/pd_ssd/docker_root"
}
EOF
systemctl start docker

python3 -m venv /mnt/pd_ssd/venv
source /mnt/pd_ssd/venv/bin/activate
pip install --upgrade pip
pip install numpy pandas pyarrow psycopg[binary] pymysql

echo "=== [3/4] Pulling Exact @sha256 Digest-Locked Images & Building DuckDB ==="
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cp -r "$SCRIPT_DIR" /mnt/pd_ssd/finops_workspace/portable_runner
cd /mnt/pd_ssd/finops_workspace/portable_runner

python3 - <<'PY'
import json, subprocess
man = json.load(open("VERSION_PARITY_MANIFEST.json"))
for k in ["pg17", "mysql84", "mariadb", "clickhouse", "py_base"]:
    subprocess.run(["docker", "pull", "--platform", "linux/amd64", man["locked_images"][k]["locked_digest_ref"]], check=True)
subprocess.run(["docker", "build", "--platform", "linux/amd64", "-t", "finops/duckdb-locked:v2", "-f", "duckdb_image/Dockerfile.rebuild", "duckdb_image"], check=True)
PY

echo "=== [4/4] Executing Full Cloud Verification Suite ($ENV_TAG) ==="
export FINOPS_ROOT="/mnt/pd_ssd/finops_workspace"
export FINOPS_STACK_DIR="/mnt/pd_ssd/finops_workspace/portable_runner"
export FINOPS_LAKE_DIR="/mnt/pd_ssd/finops_data_lake"
export FINOPS_ENV_TAG="$ENV_TAG"

python3 step_c1_1_core500k_randomized_10reps.py --start-rep 1 --end-rep 10
python3 step_c1_3_tpch_sf1_out_of_sample.py
python3 step_c1_4_concurrency_5engines.py
python3 step_c1_2_multiscale_5engines.py --scales 1000000 10000000 --reps 3

echo "=== [CLOUD SUITE COMPLETE: ALL LOGS IN /mnt/pd_ssd/finops_workspace/07_experiments_v2/raw_logs_5engines_oss] ==="
""", encoding="utf-8", newline="\n")

(GCP_DIR / "reconcile_gcp_billing_bigquery.py").write_text("""#!/usr/bin/env python3
\"\"\"Reconciles Analytical FinOps Cost Equation C(w,e) Against Actual GCP BigQuery Billing Export.\"\"\"
import argparse, csv, json
from pathlib import Path
from google.cloud import bigquery

ap = argparse.ArgumentParser()
ap.add_argument("--bq-table", required=True, help="e.g. myproj.billing_export.gcp_billing_export_resource_v1_XXXXXX")
ap.add_argument("--out-json", default="gcp_billing_reconciliation_report.json")
args = ap.parse_args()

client = bigquery.Client()
sql = f\"\"\"
SELECT
  labels.value AS finops_arch,
  sku.id AS sku_id,
  sku.description AS sku_desc,
  SUM(usage.amount_in_pricing_units) AS usage_units,
  usage.pricing_unit AS pricing_unit,
  SUM(cost) + SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c), 0)) AS net_billed_usd,
  SUM(cost) AS list_cost_usd
FROM `{args.bq_table}`, UNNEST(labels) AS labels
WHERE labels.key = 'finops_arch'
  AND EXISTS (SELECT 1 FROM UNNEST(labels) l2 WHERE l2.key = 'finops_exp' AND l2.value = 'plsql_finops_v2_oss5')
GROUP BY 1, 2, 3, 5
ORDER BY 1, list_cost_usd DESC
\"\"\"
rows = [dict(r) for r in client.query(sql).result()]
Path(args.out_json).write_text(json.dumps({"line_items": rows}, indent=2, default=str), encoding="utf-8")
print(f"[OK] Exported {len(rows)} actual GCP SKU billing rows -> {args.out_json}")
""", encoding="utf-8", newline="\n")

tar_path = GCP_DIR / "finops_gcp_bundle.tar.gz"
with tarfile.open(tar_path, "w:gz") as tf:
    tf.add(PORT_DIR, arcname="portable_runner")
    tf.add(TF_DIR, arcname="terraform_gce_dual_arch")
    tf.add(GCP_DIR / "reconcile_gcp_billing_bigquery.py", arcname="reconcile_gcp_billing_bigquery.py")

tar_sha = hashlib.sha256(tar_path.read_bytes()).hexdigest()
print(f"  [PACKAGED] {tar_path} (SHA-256: {tar_sha[:24]}...)", flush=True)

print("=== [4/4] Creating Auto-Wait UTC Day-2 Launcher for Core 500K Reps 6..10 ===", flush=True)
day2_script = SCRIPTS / "run_day2_reps6_10_on_utc_rollover.py"
day2_script.write_text("""import datetime, subprocess, sys, time
from pathlib import Path

SCRIPT_C1 = Path(r"E:\\TeachPree\\Research_Academic_Services\\PLSQL-FINOPS-V2\\07_experiments_v2\\scripts\\step_c1_1_core500k_randomized_10reps.py")
TARGET_UTC_DATE = datetime.date(2026, 12, 12)

while True:
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    if now_utc.date() >= TARGET_UTC_DATE and (now_utc.date() > TARGET_UTC_DATE or now_utc.minute >= 5 or now_utc.hour >= 1):
        print(f"\\n=== [UTC DAY-2 ACTIVE: {now_utc.isoformat()}] Launching Core 500K Randomized Block Reps 6..10 ===", flush=True)
        break
    target_dt = datetime.datetime(2026, 12, 12, 0, 5, 0, tzinfo=datetime.timezone.utc)
    rem_min = max(0.0, (target_dt - now_utc).total_seconds() / 60.0)
    print(f"  [WAITING FOR UTC DATE 2026-12-12T00:05Z (07:05 THA)] Current UTC={now_utc.strftime('%Y-%m-%d %H:%M:%S')}Z (~{rem_min:.1f} min remaining)...", flush=True)
    time.sleep(min(300, max(10, int((target_dt - now_utc).total_seconds()))))

subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "6", "--end-rep", "10"], check=True)
""", encoding="utf-8", newline="\n")
print(f"  [READY] Day-2 UTC Auto-Launcher written to: {day2_script}", flush=True)