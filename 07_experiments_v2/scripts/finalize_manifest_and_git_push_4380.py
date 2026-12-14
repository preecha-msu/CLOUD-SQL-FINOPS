import datetime, hashlib, shutil, subprocess
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ANA_DIR = V2 / "08_analysis_and_manuscript_v2"
SUB_DIR = ANA_DIR / "ieee_tcc_submission"

# 1. Sync final PDF & Overleaf ZIP to project root for clean GitHub release visibility
src_pdf  = ANA_DIR / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
src_zip  = ANA_DIR / "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip"
root_pdf = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
root_zip = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"

try:
    shutil.copy2(src_pdf, root_pdf)
except PermissionError:
    print("  [NOTE] Root PDF currently open in viewer; keeping 08_analysis_and_manuscript_v2 copy canonical.")
shutil.copy2(src_zip, root_zip)

# 2. Compute comprehensive SHA-256 audit manifest across all 4,380-run CSVs + manuscript deliverables
targets = (
    sorted((V2 / "09_docker_5engines_parity").glob("telemetry_*.csv")) +
    sorted((V2 / "07_experiments_v2/raw_logs_5engines_oss").glob("telemetry_*.csv")) +
    sorted((V2 / "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2_INTEL_PDSSD").glob("telemetry_*.csv")) +
    sorted((V2 / "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2D_AMD_PDSSD").glob("telemetry_*.csv")) +
    sorted(ANA_DIR.glob("*.csv")) +
    sorted(ANA_DIR.glob("*.json")) +
    sorted((SUB_DIR / "figures").glob("*.pdf")) +
    sorted((SUB_DIR / "tables").glob("*.tex")) + [
        ANA_DIR / "finops_v2_verified_macros.tex",
        SUB_DIR / "main.tex",
        SUB_DIR / "references.bib",
        src_pdf,
        src_zip,
        root_zip,
    ]
)

lines = [
    "# PLSQL-FINOPS-V2 Cryptographic Audit Manifest (4,380 Verified 5-Engine Executions - IEEE Transactions on Cloud Computing)",
    f"# Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} (+07:00)",
    "# Environments: On-Premise NVMe (1,716 runs) + GCE n2-standard-8 Intel (1,332 runs) + GCE n2d-standard-8 AMD (1,332 runs)",
    "# Repository: https://github.com/preecha-msu/PLSQL-FINOPS",
]

seen = set()
for fp in targets:
    if fp.exists() and fp.is_file():
        rel = fp.relative_to(V2).as_posix()
        if rel not in seen:
            seen.add(rel)
            sha = hashlib.sha256(fp.read_bytes()).hexdigest()
            lines.append(f"{sha}  {rel}")

man_path = V2 / "SHA256-Manifest.txt"
man_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
print(f"[1/2] Wrote {man_path} ({len(seen)} verified artifacts hashed).")

# 3. Stage key artifacts, commit, and push to GitHub origin/main
stage_paths = [
    "08_analysis_and_manuscript_v2/",
    "10_gcp_cloud_parity/terraform_gce_dual_arch/main.tf",
    "09_docker_5engines_parity/telemetry_smoke_5engines_72runs.csv",
    "07_experiments_v2/raw_logs_5engines_oss/",
    "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv",
    "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_multiscale_5engines.csv",
    "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv",
    "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2_INTEL_PDSSD/telemetry_onprem_concurrency_5engines_150runs.csv",
    "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv",
    "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_multiscale_5engines.csv",
    "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv",
    "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_concurrency_5engines_150runs.csv",
    "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip",
    "SHA256-Manifest.txt",
]
if root_pdf.exists():
    stage_paths.append("PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf")

for sp in stage_paths:
    if (V2 / sp).exists():
        subprocess.run(["git", "add", sp], cwd=str(V2), check=False)

st = subprocess.run(["git", "status", "-s"], cwd=str(V2), capture_output=True, text=True)
print("[2/2] Staged Git Changes:\n" + "\n".join("  " + x for x in st.stdout.splitlines()[:25]))

c_res = subprocess.run([
    "git", "commit", "-m",
    "feat(ieee-tcc-5engines): finalize 4,380-run On-Premise & Dual-Arch GCP (Intel N2 + AMD N2D) benchmark, 8-page IEEEtran PDF, Overleaf ZIP & SHA-256 manifest"
], cwd=str(V2), capture_output=True, text=True)
print("  Commit:", (c_res.stdout.strip() or c_res.stderr.strip()))

p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print("  Push  :", (p_res.stdout.strip() or p_res.stderr.strip()))