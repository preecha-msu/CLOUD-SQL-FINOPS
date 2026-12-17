#!/usr/bin/env python3
import hashlib, os, shutil, subprocess

D     = chr(36)
P     = chr(124)
FENCE = chr(96) * 3
ROOT  = "E:/TeachPree/Research_Academic_Services/PLSQL-FINOPS-V2"
ARCH  = os.path.join(ROOT, "_local_archive")

for sub in ["tools_history", "results_history", "root_notes"]:
    os.makedirs(os.path.join(ARCH, sub), exist_ok=True)

def normalize_lf(path):
    if os.path.isfile(path):
        data = open(path, "rb").read().replace(b"\r\n", b"\n")
        with open(path, "wb") as f:
            f.write(data)

# 1. Export verified PL/SQL DDL from live Oracle DB (if running) into 01..04 folders
try:
    import oracledb
    conn = None
    for pwd in ["FinOps2026#Bench", "FinOps2026_Bench"]:
        try:
            conn = oracledb.connect(user="finops_bench", password=pwd, dsn="localhost:1521/itmsu")
            break
        except Exception:
            pass
    if conn:
        cur = conn.cursor()
        ddl_map = [
            ("SP_SEED_SCALE_DATA",   "01_workloads/sp_seed_scale_data_100m.sql"),
            ("PKG_M1_ELT",           "02_plsql_taxonomy/m1_batch_elt/pkg_m1_elt.sql"),
            ("PKG_M2_GRAVITY",       "02_plsql_taxonomy/m2_data_gravity/pkg_m2_gravity.sql"),
            ("PKG_M3_JSON",          "02_plsql_taxonomy/m3_hybrid_json_gcs/pkg_m3_json.sql"),
            ("PKG_M4_GOV",           "02_plsql_taxonomy/m4_governance_errlog/pkg_m4_gov.sql"),
            ("PKG_M5_PARALLEL",      "02_plsql_taxonomy/m5_parallel_execute/pkg_m5_parallel.sql"),
            ("PKG_FINOPS_TELEMETRY", "04_telemetry_finops/sql_mystat_collectors/pkg_finops_telemetry.sql"),
        ]
        for oname, rel_out in ddl_map:
            parts = []
            for otype in ["PROCEDURE", "PACKAGE", "PACKAGE BODY"]:
                cur.execute("SELECT text FROM user_source WHERE name=:n AND type=:t ORDER BY line", n=oname, t=otype)
                rows = [r[0] for r in cur.fetchall()]
                if rows:
                    parts.append("CREATE OR REPLACE " + "".join(rows).rstrip() + "\n/\n")
            if parts:
                out_p = os.path.join(ROOT, rel_out)
                os.makedirs(os.path.dirname(out_p), exist_ok=True)
                with open(out_p, "w", encoding="utf-8", newline="\n") as f:
                    f.write("-- Verified Oracle 18c EE DDL (FINOPS_BENCH)\n\n" + "\n".join(parts))
        conn.close()
        print("[1/5] Exported live PL/SQL DDL into 01_workloads..04_telemetry_finops.")
except Exception as ex:
    print("[1/5] Skipped live Oracle DDL export:", ex)

# 2. Archive root notes & old debug scripts into _local_archive/ (nothing deleted!)
for fn in ["PLSQL-FINOPS_work.txt", "WORKFLOW_CHECKLIST.md", "push_to_github.ps1", "setup_plsql_finops-v2.ps1", "setup_plsql_finops.ps1"]:
    src = os.path.join(ROOT, fn)
    if os.path.exists(src):
        shutil.move(src, os.path.join(ARCH, "root_notes", fn))

keep_tools = {"run_ultrascale_10m_50m_100m.py", "finalize_2230runs_gcp_onprem_tcc.py", "integrate_2305runs_100m_tcc.py"}
tdir = os.path.join(ROOT, "tools")
if os.path.exists(tdir):
    for fn in os.listdir(tdir):
        fp = os.path.join(tdir, fn)
        if os.path.isfile(fp) and fn not in keep_tools:
            shutil.move(fp, os.path.join(ARCH, "tools_history", fn))

keep_raw = {
    "campaign_260runs_real.log",
    "campaign_7scales_910runs.log",
    "campaign_sensitivity_and_m5clean.log",
    "campaign_cpucap60_instance_caging.log",
    "campaign_gcp_live_930runs.log",
    "campaign_ultrascale_100m.log",
    "gcp_sha256_manifest.txt",
    "telemetry_260runs_verified.csv",
    "telemetry_1040runs_multiscale_v3.csv",
    "telemetry_gcp_930runs_raw.csv",
    "telemetry_gcp_930runs_verified.csv",
    "telemetry_ultrascale_100m.csv",
    "telemetry_ultrascale_75runs_verified.csv",
}
rdir = os.path.join(ROOT, "06_experiments_results/raw_logs")
if os.path.exists(rdir):
    for fn in os.listdir(rdir):
        fp = os.path.join(rdir, fn)
        if os.path.isfile(fp) and fn not in keep_raw:
            shutil.move(fp, os.path.join(ARCH, "results_history", fn))

dup_figs = os.path.join(ROOT, "06_experiments_results/figures_pdf")
if os.path.exists(dup_figs):
    dst_f = os.path.join(ARCH, "results_history/figures_pdf")
    if os.path.exists(dst_f):
        shutil.rmtree(dst_f)
    shutil.move(dup_figs, dst_f)

# 3. Remove dummy .gitkeep files & empty skeleton folders
for dp, dns, fns in os.walk(ROOT, topdown=False):
    if any(k in dp for k in [".git", "_local_archive", "oradata_bigfile", "07_grant_proposal", ".terraform"]):
        continue
    for fn in fns:
        if fn == ".gitkeep" or fn.endswith((".aux", ".bbl", ".blg", ".out")):
            os.remove(os.path.join(dp, fn))
    if dp != ROOT and not os.listdir(dp):
        os.rmdir(dp)

# 4. Write clean .gitignore & publication-grade README.md
gi_lines = [
    "_local_archive/",
    "07_grant_proposal/",
    "PLSQL-FINOPS-Overleaf-Q1.zip",
    "PLSQL-FINOPS-Workspace*.zip",
    "clean_github_repo.py",
    "oradata_bigfile/",
    "*.DBF",
    "*.dbf",
    "*.dmp",
    "01_workloads/pilot_generated/*.jsonl",
    "01_workloads/**/*.csv",
    "*.aux",
    "*.bbl",
    "*.blg",
    "*.out",
    "*.toc",
    "00_manuscript/*.log",
    "*.pem",
    "*.key",
    "*service-account*.json",
    ".env",
    ".terraform/",
    "*.tfstate*",
    ".terraform.lock.hcl",
    "__pycache__/",
    ".venv/",
    "venv/",
]
with open(os.path.join(ROOT, ".gitignore"), "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(gi_lines) + "\n")

readme_lines = [
    "# PLSQL-FINOPS: Multi-Scale In-Database Big Data & Cloud FinOps Benchmark",
    "",
    "Official reproducibility artifact for **PLSQL-FINOPS: A Two-Dimensional Taxonomy and Multi-Scale Cost-Performance Benchmark of In-Database Big Data Processing Across On-Premise and Cloud Infrastructures** (*IEEE Transactions on Cloud Computing*).",
    "",
    "- **Principal Investigator:** Preecha Noiumkar (Department of Information Technology, Faculty of Informatics, Mahasarakham University, Thailand)",
    "- **Total Verified Executions:** **2,305 isolated real runs** spanning five orders of magnitude (**1,000 to 100,000,000 rows**; 32.56 GB BIGFILE footprint + 25M nested JSON documents)",
    "",
    "## Repository Architecture",
    "",
    f"{P} Directory / File {P} Description {P}",
    f"{P} :--- {P} :--- {P}",
    f"{P} 00_manuscript/ {P} IEEEtran (compsoc) LaTeX source (main.tex, references.bib), Tables 1-7, and vector Figures 1-5 {P}",
    f"{P} 01_workloads/ {P} Deterministic Cartesian/Zipfian data generator up to 100M rows + 25M JSON events {P}",
    f"{P} 02_plsql_taxonomy/ {P} Baseline vs. In-Database PL/SQL packages across Modules M1-M5 {P}",
    f"{P} 03_testbed_infra/ {P} Terraform IaC for unlocked Google Cloud GCE n2-standard-8 + pd-ssd + gcsfuse GCS {P}",
    f"{P} 04_telemetry_finops/ {P} Session-isolated V{D}MYSTAT and DBMS_SCHEDULER worker CPU telemetry collectors {P}",
    f"{P} 05_advisor_cli/ {P} Parametric 3-regime FinOps & break-even decision-support CLI (plsql_finops_advisor.py) {P}",
    f"{P} 06_experiments_results/ {P} Raw kernel telemetry CSVs, execution logs, and statistical summaries for all 2,305 runs {P}",
    f"{P} configs/ {P} 3-regime FinOps rate cards (On-Premise, Google Cloud GCP, OCI-Native) {P}",
    f"{P} tools/ {P} Reproducible ultra-scale runner and non-parametric statistical pipelines {P}",
    f"{P} SHA256-Manifest.txt {P} Cryptographic SHA-256 audit manifest of all tracked artifacts {P}",
    "",
    "## Empirical Campaigns Summary (2,305 Real Runs)",
    "",
    "1. **Pilot Cold vs. Warm Baseline (260 runs):** 200K rows (13 variants x Cold/Warm x 10 repetitions).",
    "2. **Multi-Scale, Sensitivity & CPU Caging (1,040 runs):** S in {1..1000} (1K-1M rows), S=1500 crossover, Uniform vs. Zipfian skew, 15% dirty rate, Shared Pool hard-parse check, and 60% CDB Instance Caging.",
    "3. **Live Google Cloud Calibration (930 runs):** GCE n2-standard-8 (8 vCPUs, 32 GB RAM, 500 GB pd-ssd) + regional GCS via gcsfuse.",
    "4. **Ultra-Scale Operational Big Data (75 runs):** 10M, 50M, and 100M rows (32.56 GB BIGFILE) + 25M external JSON events.",
    "",
    "## Quick CLI Usage",
    "",
    FENCE + "bash",
    "python 05_advisor_cli/plsql_finops_advisor.py --rows-m 100 --sec 147.53 --cores 4 --egress-gb 0.0",
    FENCE,
]
with open(os.path.join(ROOT, "README.md"), "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(readme_lines) + "\n")

# 5. Refresh Git index, normalize LF, and rebuild SHA256-Manifest.txt
subprocess.run(["git", "rm", "-r", "--cached", "--quiet", "."], cwd=ROOT, check=True)
subprocess.run(["git", "add", "-A"], cwd=ROOT, check=True)

tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines()
for rel in tracked:
    if rel.endswith((".py", ".sql", ".csv", ".tex", ".md", ".bib", ".yaml", ".tf", ".gitignore", ".gitattributes")):
        normalize_lf(os.path.join(ROOT, rel))

def sha256_f(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for ch in iter(lambda: fh.read(65536), b""):
            h.update(ch)
    return h.hexdigest()

with open(os.path.join(ROOT, "SHA256-Manifest.txt"), "w", encoding="utf-8", newline="\n") as mf:
    mf.write("# PLSQL-FINOPS Clean Reproducibility Artifact Manifest (SHA-256)\n")
    mf.write("# Venue: IEEE Transactions on Cloud Computing - Verified Real Runs: 2,305 (1K to 100M Rows)\n")
    for rel in sorted(tracked):
        if rel != "SHA256-Manifest.txt" and os.path.exists(os.path.join(ROOT, rel)):
            mf.write(f"{sha256_f(os.path.join(ROOT, rel))}  {rel}\n")

subprocess.run(["git", "add", "-A"], cwd=ROOT, check=True)
final_list = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines()
print(f"\n=== CLEAN GITHUB TREE READY ({len(final_list)} files total) ===")
for item in final_list:
    print(" ", item)
