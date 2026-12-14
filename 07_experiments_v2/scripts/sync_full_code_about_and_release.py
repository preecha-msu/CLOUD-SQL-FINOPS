import datetime, hashlib, json, os, shutil, subprocess, sys, urllib.request, urllib.error
from pathlib import Path

OWNER   = "preecha-msu"
REPO    = "PLSQL-FINOPS"
TAG     = "v2.0.0-ieee-tcc"
V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ANA_DIR = V2 / "08_analysis_and_manuscript_v2"
BT3     = "`" * 3

# --- 1. Acquire GitHub Token Automatically (gh CLI or Windows Git Credential Manager) ---
def get_github_token():
    if shutil.which("gh"):
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip(), "gh_cli"
    p = subprocess.run(
        ["git", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True, text=True, cwd=str(V2)
    )
    if p.returncode == 0:
        for ln in p.stdout.splitlines():
            if ln.startswith("password="):
                tok = ln.split("=", 1)[1].strip()
                if tok:
                    return tok, "git_credential_manager"
    return "", "none"

gh_token, tok_src = get_github_token()
print(f"=== [1/5] Auditing Live GitHub Repository ({OWNER}/{REPO}) | Token Source: {tok_src} ===", flush=True)

def gh_api(method, url, body=None, content_type="application/json"):
    data = None
    if body is not None:
        data = body if isinstance(body, (bytes, bytearray)) else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "PLSQL-FINOPS-V2-Sync")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if gh_token:
        req.add_header("Authorization", f"Bearer {gh_token}")
    if body is not None:
        req.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw.decode("utf-8")) if raw else {})
    except urllib.error.HTTPError as e:
        err_txt = e.read().decode("utf-8", errors="replace")
        return e.code, (json.loads(err_txt) if err_txt.strip().startswith("{") else {"raw": err_txt})

c_info, r_info = gh_api("GET", f"https://api.github.com/repos/{OWNER}/{REPO}")
if c_info == 200:
    print(f"  Live About (Before) : {r_info.get('description')!r}")
    print(f"  Live Topics (Before): {r_info.get('topics', [])}")

# --- 2. Generate Updated README.md, CITATION.cff, LICENSE & Master Checklists ---
print("\n=== [2/5] Writing Complete README.md, CITATION.cff, LICENSE & Checklists ===", flush=True)

readme_lines = [
    "# PLSQL-FINOPS (v2.0 — IEEE Transactions on Cloud Computing Reproducible Artifact)",
    "",
    "[![Venue](https://img.shields.io/badge/Target%20Venue-IEEE%20Transactions%20on%20Cloud%20Computing-00629B)](https://ieeexplore.ieee.org/xpl/RecentIssue.jsp?punumber=6245519)",
    "[![Verified Runs](https://img.shields.io/badge/Verified%20Executions-4%2C380%20Runs-2ea44f)](SHA256-Manifest.txt)",
    "[![Scale](https://img.shields.io/badge/Scale%20Tiers-100K%20to%20100M%20Rows-orange)](08_analysis_and_manuscript_v2/summary_100m_5engines_finops_pareto.csv)",
    "[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)",
    "",
    "**Empirical Cost–Performance and Cross-Architecture Benchmarking of Five Open-Source Database Engines Across On-Premise and Dual-Architecture Google Cloud**",
    "",
    "- **Author:** Preecha Noiumkar (Department of Information Technology, Faculty of Informatics, Mahasarakham University, Thailand — `preecha.n@msu.ac.th`)",
    f"- **Official Release:** [`{TAG}`](https://github.com/{OWNER}/{REPO}/releases/tag/{TAG})",
    "- **Manuscript PDF (8 Pages, IEEEtran compsoc):** [`PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf`](08_analysis_and_manuscript_v2/PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf)",
    "- **Overleaf Source Bundle:** [`PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip`](08_analysis_and_manuscript_v2/PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip)",
    "- **Cryptographic Checksums:** [`SHA256-Manifest.txt`](SHA256-Manifest.txt) & [`MASTER_4380_SHA256_MANIFEST.json`](08_analysis_and_manuscript_v2/MASTER_4380_SHA256_MANIFEST.json)",
    "",
    "---",
    "",
    "## 1. Verified 4,380-Run Benchmark Corpus (5 Open-Source Engines x 3 Architectures)",
    "",
    "All experiments enforce digest-pinned Docker images (`@sha256`), locked **16.0 GiB** internal memory pools, **8 vCPUs**, isolated single-container execution, and durable `fsync=on`:",
    "",
    "1. **PostgreSQL 17.12** (`PL/pgSQL` procedural vs. set-oriented execution)",
    "2. **MySQL 8.4.9** (InnoDB stored procedures vs. batched set DML)",
    "3. **MariaDB 12.3** (`sql_mode='ORACLE'` native PL/SQL compatibility)",
    "4. **ClickHouse 24.8** (`MergeTree` vectorized columnar OLAP with `ZSTD`)",
    "5. **DuckDB 2.0** (Embeddable vectorized columnar analytical engine)",
    "",
    "| Environment | Hardware / Cloud Instance (`asia-southeast1-b`) | Core 500K (10x) | Multi-Scale (`1M`–`100M`) | TPC-H (`SF=1`) | Concurrency (`C=1,4,8`) | Smoke `100K` | **Total Runs** |",
    "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    "| **On-Premise (`LOCAL_NVME`)** | Dedicated NVMe + WSL2 `ext4` (16 GiB cap) | 720 | 624 (`1M/10M/50M/100M`) | 150 | 150 | 72 | **1,716** |",
    "| **Google Cloud Intel (`N2`)** | GCE `n2-standard-8` (Cascade Lake) + `500 GB pd-ssd` | 720 | 312 (`1M/10M`) | 150 | 150 | — | **1,332** |",
    "| **Google Cloud AMD (`N2D`)** | GCE `n2d-standard-8` (EPYC Milan) + `500 GB pd-ssd` | 720 | 312 (`1M/10M`) | 150 | 150 | — | **1,332** |",
    "| **Grand Total** | **3 Hardware Architectures x 5 Open-Source Engines** | **2,160** | **1,248** | **450** | **450** | **72** | **4,380** |",
    "",
    "---",
    "",
    "## 2. Key Empirical Findings",
    "",
    "- **Core 500K Refactoring Gains:** Paired Wilcoxon signed-rank tests with Holm–Bonferroni correction confirm speedups up to **103.7x** (DuckDB `M1`), **16.0x** (MySQL `M2`), and **11.4x** (ClickHouse `M1`), with **21/35** cells significant globally across the 3-architecture pooled test ($N=30$ pairs/cell, $p_{\\text{Holm}} < 0.05$).",
    "- **100,000,000-Row Dirty-Data & PII Transformation (`M4`):** Replacing two-pass in-place `UPDATE/DELETE` (InnoDB buffer-pool eviction thrashing) with single-pass set routing + SHA-256 accelerates MariaDB 12.3 by **20.91x** (`7,507.8s` -> `358.98s`), PostgreSQL 17 by **3.34x** (`670.32s` -> `200.65s`), and DuckDB 2.0 to **40.20s** (`$0.0058`/batch).",
    "- **100,000,000-Row Physical Compression (`M7`):** ClickHouse `ZSTD` reduces persistent footprint from `5,342.8 MB` to **`297.0 MB` (-94.4%)**, and DuckDB to **`1,679.5 MB` (-71.6%)**.",
    "- **Cross-Architecture Rank Stability ($N = 236$ Paired Cells):** Spearman $\\rho = 0.8330$ (On-Premise vs. Intel N2), $\\rho = 0.7303$ (On-Premise vs. AMD N2D), and $\\rho = 0.9156$ (Intel N2 vs. AMD N2D). GCE `n2d-standard-8` achieves `0.991x` median latency at a `10.0%` lower all-in hourly rate than `n2-standard-8`.",
    "",
    "---",
    "",
    "## 3. Complete Code & Data Layout",
    "",
    "- `07_experiments_v2/scripts/` — All Python benchmark runners (`step_c1_1`–`step_c1_4`), statistical synthesis (`step_d1`), figure/table builders, and cloud orchestrators",
    "- `07_experiments_v2/raw_logs_5engines_oss/` — On-Premise NVMe raw telemetry CSVs (`1,644` main runs + `72` smoke runs in `09_docker_5engines_parity/`)",
    "- `07_experiments_v2/raw_logs/gcp_dual_arch/` — Live Google Cloud `GCE_N2_INTEL_PDSSD` (`1,332` runs) and `GCE_N2D_AMD_PDSSD` (`1,332` runs) raw CSVs",
    "- `08_analysis_and_manuscript_v2/` — Synthesized CSV summaries, auto-generated LaTeX macros, `ieee_tcc_submission/` source tree, compiled PDF, and Overleaf `.zip`",
    "- `09_docker_5engines_parity/` — Digest-pinned `docker-compose.locked.yml` and fair `16.0 GiB` configurations for all 5 engines",
    "- `10_gcp_cloud_parity/` — Terraform dual-architecture GCE testbed (`main.tf`), portable cloud runner (`portable_runner/`), and BigQuery billing reconciler",
    "",
    "## 4. Reproduce Statistical Synthesis & Manuscript Build",
    "",
    f"{BT3}bash",
    "python 07_experiments_v2/scripts/step_d1_synthesize_4380_and_bq_billing.py",
    "python 07_experiments_v2/scripts/build_full_8section_ieee_tcc_4380.py",
    f"{BT3}",
    "",
    "## Acknowledgments",
    "",
    "This research project was financially supported by Mahasarakham University.",
]
(V2 / "README.md").write_text("\n".join(readme_lines) + "\n", encoding="utf-8", newline="\n")

citation_cff = """cff-version: 1.2.0
message: "If you use PLSQL-FINOPS datasets, benchmark scripts, or FinOps models, please cite this work."
title: "PLSQL-FINOPS: Empirical Cost-Performance and Cross-Architecture Benchmarking of Five Open-Source Database Engines Across On-Premise and Dual-Architecture Google Cloud"
version: "2.0.0"
date-released: "2026-12-14"
url: "https://github.com/preecha-msu/PLSQL-FINOPS"
repository-code: "https://github.com/preecha-msu/PLSQL-FINOPS"
license: MIT
authors:
  - family-names: "Noiumkar"
    given-names: "Preecha"
    affiliation: "Department of Information Technology, Faculty of Informatics, Mahasarakham University, Thailand"
    email: "preecha.n@msu.ac.th"
keywords:
  - cloud-finops
  - database-benchmark
  - postgresql
  - mysql
  - mariadb
  - clickhouse
  - duckdb
  - google-cloud
"""
(V2 / "CITATION.cff").write_text(citation_cff, encoding="utf-8", newline="\n")

license_mit = """MIT License

Copyright (c) 2026 Preecha Noiumkar (Mahasarakham University)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software, benchmark harness, and associated documentation files (the "Software"),
to deal in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
(V2 / "LICENSE").write_text(license_mit, encoding="utf-8", newline="\n")

# --- 3. Stage ALL Missing Code Directories (Scripts, Docker Parity, Cloud Runner) Safely (< 25 MB per file) ---
print("\n=== [3/5] Staging All Missing Benchmark Scripts, Docker Configs & Portable Cloud Code ===", flush=True)

src_pdf  = ANA_DIR / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
src_zip  = ANA_DIR / "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip"
root_pdf = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
root_zip = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
try:
    shutil.copy2(src_pdf, root_pdf)
except PermissionError:
    pass
shutil.copy2(src_zip, root_zip)

# Remove obsolete V1 root bundles if present so root page shows only V2 deliverables
for old_f in ["PLSQL-FINOPS-Overleaf-Q1.zip", "PLSQL-FINOPS-Workspace.zip", "PLSQL-FINOPS-IEEE-TCC-Manuscript.pdf"]:
    if (V2 / old_f).exists():
        subprocess.run(["git", "rm", "-f", old_f], cwd=str(V2), capture_output=True)

code_dirs_to_sync = [
    V2 / "07_experiments_v2/scripts",
    V2 / "09_docker_5engines_parity",
    V2 / "10_gcp_cloud_parity",
    V2 / "08_analysis_and_manuscript_v2",
]
SKIP_NAMES = {"dirty_src.csv", "fact_tx.csv", "master_accounts.csv"}
SKIP_EXTS  = {".duckdb", ".wal", ".vhdx", ".dmp", ".tar.gz"}
MAX_SIZE   = 25 * 1024 * 1024

staged_files = []
for cdir in code_dirs_to_sync:
    if not cdir.exists():
        continue
    for fp in sorted(cdir.rglob("*")):
        if not fp.is_file():
            continue
        if any(part in {"__pycache__", ".terraform", ".git", ".venv"} for part in fp.parts):
            continue
        if fp.name in SKIP_NAMES or any(str(fp).endswith(ext) for ext in SKIP_EXTS):
            continue
        if fp.stat().st_size > MAX_SIZE:
            continue
        rel = fp.relative_to(V2).as_posix()
        subprocess.run(["git", "add", "-f", rel], cwd=str(V2), check=False)
        staged_files.append(rel)

# Also stage portable_runner tarball (< 50 KB) & root metadata files
if (V2 / "10_gcp_cloud_parity/finops_gcp_bundle.tar.gz").exists():
    subprocess.run(["git", "add", "-f", "10_gcp_cloud_parity/finops_gcp_bundle.tar.gz"], cwd=str(V2), check=False)

root_docs = ["README.md", "CITATION.cff", "LICENSE", "SHA256-Manifest.txt", "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"]
if root_pdf.exists():
    root_docs.append("PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf")
for rd in root_docs:
    if (V2 / rd).exists():
        subprocess.run(["git", "add", "-f", rd], cwd=str(V2), check=False)

st_out = subprocess.run(["git", "status", "-s"], cwd=str(V2), capture_output=True, text=True).stdout.splitlines()
print(f"  Staged/Modified files ready to commit: {len(st_out)}")
for ln in st_out[:30]:
    print("   ", ln)

if st_out:
    c_res = subprocess.run([
        "git", "commit", "-m",
        "feat(v2.0.0-complete): sync all 5-engine benchmark scripts, Docker/GCP harnesses, updated README, CITATION.cff & MIT LICENSE"
    ], cwd=str(V2), capture_output=True, text=True)
    print("  Commit:", (c_res.stdout.strip() or c_res.stderr.strip()).splitlines()[0])

p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print("  Push main:", (p_res.stdout.strip() or p_res.stderr.strip()))

subprocess.run(["git", "tag", "-f", "-a", TAG, "-m", "PLSQL-FINOPS v2.0.0 — 4,380-Run 5-Engine IEEE TCC Reproducible Artifact"], cwd=str(V2), check=False)
t_res = subprocess.run(["git", "push", "-f", "origin", TAG], cwd=str(V2), capture_output=True, text=True)
print("  Push tag :", (t_res.stdout.strip() or t_res.stderr.strip()))

# --- 4. Update GitHub "About" Box & Topics via GitHub REST API ---
print("\n=== [4/5] Updating GitHub 'About' Description, Homepage & Topics ===", flush=True)
if not gh_token:
    print("  [WARN] ไม่พบ GitHub API Token ในเครื่อง จึงอัปเดตเฉพาะไฟล์โค้ดและ Tag ผ่าน Git สำเร็จแล้ว")
    sys.exit(0)

about_desc = (
    "PLSQL-FINOPS v2.0: 4,380-Run Empirical Cost-Performance & Cross-Architecture Cloud FinOps Benchmark "
    "of 5 Open-Source DB Engines (PG17, MySQL 8.4, MariaDB 12.3, ClickHouse 24.8, DuckDB 2.0) up to 100M Rows "
    "Across On-Premise NVMe & Google Cloud (Intel N2 & AMD N2D) — IEEE TCC"
)
c_patch, r_patch = gh_api("PATCH", f"https://api.github.com/repos/{OWNER}/{REPO}", {
    "description": about_desc,
    "homepage": f"https://github.com/{OWNER}/{REPO}/releases/tag/{TAG}",
    "has_issues": True,
})
print(f"  PATCH About Description : HTTP {c_patch}")

topics_list = [
    "cloud-finops", "database-benchmark", "postgresql", "mysql", "mariadb",
    "clickhouse", "duckdb", "google-cloud", "ieee-transactions",
    "reproducible-research", "olap", "storage-compression", "cross-architecture"
]
c_top, _ = gh_api("PUT", f"https://api.github.com/repos/{OWNER}/{REPO}/topics", {"names": topics_list})
print(f"  PUT Repository Topics   : HTTP {c_top} ({len(topics_list)} topics)")

# --- 5. Publish Official GitHub Release v2.0.0-ieee-tcc & Attach PDF / Overleaf ZIP / SHA-256 ---
print(f"\n=== [5/5] Creating/Updating Official GitHub Release '{TAG}' ===", flush=True)
release_notes = """## PLSQL-FINOPS v2.0.0 — IEEE Transactions on Cloud Computing Reproducible Artifact

Complete **4,380-run** empirical dataset, Docker/Terraform harnesses, Python benchmark & statistical synthesis scripts, and 8-page `IEEEtran` (`compsoc`) regular paper evaluating **five open-source database engines** up to **100,000,000 rows**:
- **Engines (`16.0 GiB` buffer, `8 vCPUs`, `fsync=on`, `@sha256` pinned):** PostgreSQL 17.12, MySQL 8.4.9, MariaDB 12.3 (`sql_mode=ORACLE`), ClickHouse 24.8, and DuckDB 2.0
- **Environments:** On-Premise NVMe (`1,716` runs up to `100M` rows), GCE `n2-standard-8` Intel Cascade Lake (`1,332` runs), and GCE `n2d-standard-8` AMD EPYC Milan (`1,332` runs) in `asia-southeast1-b` (`500 GB pd-ssd`)
- **Cross-Architecture Spearman Rank Stability (`N = 236` paired cells):** `rho = 0.8330` (On-Premise vs. Intel N2), `rho = 0.7303` (On-Premise vs. AMD N2D), and `rho = 0.9156` (Intel N2 vs. AMD N2D)

### Downloadable Release Assets
- `PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf` — Compiled 8-page *IEEE Transactions on Cloud Computing* manuscript (`0` warnings)
- `PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip` — Self-contained Overleaf LaTeX source archive (7 vector PDF figures + 7 LaTeX tables + verified macros)
- `SHA256-Manifest.txt` & `MASTER_4380_SHA256_MANIFEST.json` — Cryptographic SHA-256 verification manifests
"""

c_ex, r_ex = gh_api("GET", f"https://api.github.com/repos/{OWNER}/{REPO}/releases/tags/{TAG}")
if c_ex == 200 and "id" in r_ex:
    rel_id = r_ex["id"]
    c_up, r_up = gh_api("PATCH", f"https://api.github.com/repos/{OWNER}/{REPO}/releases/{rel_id}", {
        "name": "PLSQL-FINOPS v2.0.0 — 4,380-Run 5-Engine Dual-Cloud Benchmark (IEEE TCC)",
        "body": release_notes,
        "draft": False,
        "prerelease": False,
    })
    upload_base = r_up["upload_url"].split("{")[0]
    existing_assets = {a["name"]: a["id"] for a in r_up.get("assets", [])}
    print(f"  Updated Release id={rel_id} -> HTTP {c_up}")
else:
    c_cr, r_cr = gh_api("POST", f"https://api.github.com/repos/{OWNER}/{REPO}/releases", {
        "tag_name": TAG,
        "target_commitish": "main",
        "name": "PLSQL-FINOPS v2.0.0 — 4,380-Run 5-Engine Dual-Cloud Benchmark (IEEE TCC)",
        "body": release_notes,
        "draft": False,
        "prerelease": False,
    })
    if c_cr not in (200, 201):
        print(f"  [API INFO] Create Release returned HTTP {c_cr}: {r_cr}")
        sys.exit(0)
    upload_base = r_cr["upload_url"].split("{")[0]
    existing_assets = {}
    print(f"  Created Release '{TAG}' -> HTTP {c_cr}")

assets = [
    (src_pdf, "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf", "application/pdf"),
    (src_zip, "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip", "application/zip"),
    (V2 / "SHA256-Manifest.txt", "SHA256-Manifest.txt", "text/plain"),
    (ANA_DIR / "MASTER_4380_SHA256_MANIFEST.json", "MASTER_4380_SHA256_MANIFEST.json", "application/json"),
]
for fp, aname, ctype in assets:
    if not fp.exists():
        continue
    if aname in existing_assets:
        gh_api("DELETE", f"https://api.github.com/repos/{OWNER}/{REPO}/releases/assets/{existing_assets[aname]}")
    ca, _ = gh_api("POST", f"{upload_base}?name={aname}", body=fp.read_bytes(), content_type=ctype)
    print(f"  -> Attached Asset: {aname:<44} ({fp.stat().st_size:>9,} bytes) -> HTTP {ca}")

print(f"\n=== [DONE! REFRESH GITHUB PAGE (Ctrl+F5)] ===")
print(f"  Repository : https://github.com/{OWNER}/{REPO}")
print(f"  Release    : https://github.com/{OWNER}/{REPO}/releases/tag/{TAG}")