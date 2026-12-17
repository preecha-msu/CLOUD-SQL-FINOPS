#!/usr/bin/env python3
"""
Writes COVER_LETTER_IEEE_TCC.txt, README.md, LICENSE, and a strict .gitignore
that excludes all multi-GB local engine volumes, .terraform binaries, and raw generator inputs,
while preserving all 36 verified telemetry CSVs, scripts, and IEEE TCC manuscript artifacts.
"""
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
FENCE = chr(96) * 3

# 1. COVER_LETTER_IEEE_TCC.txt
cover_txt = """Dear Editor-in-Chief and Associate Editors,
IEEE Transactions on Cloud Computing

Please consider our manuscript titled "CLOUD-SQL-FINOPS: Calibrating Local-to-Cloud Cost-Performance, Block-Storage Virtualization, and Quantized FinOps Across Five Open-Source Database Engines Up to 10^8 Rows" for publication as a Regular Paper in the IEEE Transactions on Cloud Computing.

Grounded in 5,384 SHA-256-verified executions across 36 telemetry datasets reconciled against server-side Google Compute Engine (GCE) Cloud Audit Logs, this manuscript contributes:
1. A two-dimensional refactoring-to-FinOps taxonomy coupled with a dimensionally consistent, quantized GCE billing model (60s VM floor, 10-GiB standalone Persistent Disk floor vs. M-table shared pools, resize migration cost C_mig, archival break-even horizon H_arch*, and critical monthly overwrite frequency f_crit*).
2. Empirical local-to-cloud calibration thresholds demonstrating that separating cold-container startup overhead from warm in-process execution reduces median speedup-calibration error from 14.9%-23.6% at 500K rows to 5.9%-7.6% (within-scale Spearman rho_s > 0.97) at 10M rows.
3. Multi-VM (e2-standard-8, n2-standard-8, n2d-standard-8), two-zone (asia-southeast1-b and asia-southeast1-c), and three-tier cloud block-storage (pd-balanced, pd-ssd, Local NVMe) evaluations across PostgreSQL 17.12, MySQL 8.4.9, MariaDB 12.3.4, ClickHouse 24.8.14.39, and DuckDB 2.0.0 up to 10^8 continuous end-to-end rows, alongside checksum-verified 60M-row TPC-H SF=10 and 10M-row ClickBench-derived workloads.
4. Fair 1,000-row batched (M1) and full-DDL (M4) baselines, EXPLAIN optimizer forensics, and a single-command reproducibility suite (reproduce_all.py) released under the MIT License at https://github.com/preecha-msu/CLOUD-SQL-FINOPS.

This manuscript is original, unpublished, and not under consideration elsewhere. The author declares no competing interests.

Sincerely,
Preecha Noiumkar
Department of Information Technology, Faculty of Informatics
Mahasarakham University, Maha Sarakham 44150, Thailand
E-mail: preecha.n@msu.ac.th
"""
(V2 / "08_analysis_and_manuscript_v2/COVER_LETTER_IEEE_TCC.txt").write_text(cover_txt, encoding="utf-8", newline="\n")

# 2. README.md
readme_txt = f"""# CLOUD-SQL-FINOPS: Multi-VM Cloud Cost Calibration & Five-Engine Empirical Benchmark

Replication package and SHA-256-verified telemetry corpus (**5,384 verified executions across 36 active CSV files**) for the manuscript:

> **CLOUD-SQL-FINOPS: Calibrating Local-to-Cloud Cost-Performance, Block-Storage Virtualization, and Quantized FinOps Across Five Open-Source Database Engines Up to $10^8$ Rows**

## Digest-Pinned Open-Source Database Engines
- **PostgreSQL 17.12** (`postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7`)
- **MySQL 8.4.9** (`mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084`)
- **MariaDB 12.3.4** (`mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba`)
- **ClickHouse 24.8.14.39** (`clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b`)
- **DuckDB 2.0.0** (`Cyanoptera`, commit `d54cbbe3df`, container `finops/duckdb-locked:v2`)

## Single-Command Verification & Manuscript Reproduction
To recompute all LaTeX macros, rebuild all 9 tables and 7 vector PDF figures directly from the 36 raw CSV telemetry logs, run cross-engine decimal checksum assertions, and compile `main.pdf`:

{FENCE}bash
python reproduce_all.py --verify-only
{FENCE}

## Repository Layout
- `reproduce_all.py` - Single-command verification, statistical synthesis, and PDF build entry point.
- `07_experiments_v2/raw_logs_5engines_oss/` - Local workstation 5-engine telemetry, fair 1K-batched (`M1`) & full-DDL (`M4`) ablations, out-of-core 20M hard-cgroup scaling, and verified 60M-row `TPC-H SF=10` logs.
- `07_experiments_v2/raw_logs/gcp_dual_arch/` - GCE `n2-standard-8` (Intel Cascade Lake) and `n2d-standard-8` (AMD EPYC Milan) telemetry.
- `07_experiments_v2/raw_logs/gcp_live_3tier_and_100m_5engines/` - Live GCE 3-tier block storage (`PD_BALANCED`, `PD_SSD`, `LOCAL_NVME`) and quiesced 100M-row module telemetry.
- `07_experiments_v2/raw_logs/gcp_phaseC_multivm_calibration/` - Multi-VM (`E2`, `N2`, `N2D` across `asia-southeast1-b` & `asia-southeast1-c`) ClickBench-10M, cold-container vs. warm in-process concurrency, two-zone 100M continuous E2E pipelines, and server-side GCE Cloud Audit billing reconciliation JSON.
- `08_analysis_and_manuscript_v2/ieee_tcc_submission/` - LaTeX source (`main.tex`), auto-generated macros, 32-entry `references.bib`, 9 tables, 7 vector figures, and `artifact_verification_manifest.json`.

## License & Funding
Released under the MIT License. Financially supported by Mahasarakham University.
"""
(V2 / "README.md").write_text(readme_txt, encoding="utf-8", newline="\n")

# 3. LICENSE (MIT)
lic_txt = """MIT License

Copyright (c) 2026 Preecha Noiumkar (Mahasarakham University)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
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
(V2 / "LICENSE").write_text(lic_txt, encoding="utf-8", newline="\n")

# 4. Strict .gitignore excluding all >50MB scratch data, local DB volumes, and terraform binaries
gitignore_txt = """# Local database data volumes, binlogs, and legacy scratch directories
_local_engines/
01_workloads/pilot_generated/
07_experiments_v2/data_lake/
07_experiments_v2/task3_outofcore_ablation_data/
07_experiments_v2/tpch_sf10_verified_data/

# Terraform provider binaries and state files
**/.terraform/
*.tfstate
*.tfstate.*
.terraform.lock.hcl

# Raw synthetic generator source tables & binary DB files
dirty_src.csv
fact_tx.csv
master_accounts.csv
*.duckdb
*.duckdb.wal
*.ibd
*.DBF
*.jsonl

# Python & OS temporaries
__pycache__/
*.pyc
.venv/
.DS_Store
Thumbs.db

# LaTeX build temporaries
*.aux
*.log
*.out
*.toc
*.blg
*.synctex.gz
*.fdb_latexmk
*.fls
"""
(V2 / ".gitignore").write_text(gitignore_txt, encoding="utf-8", newline="\n")

# 5. Verify zero remaining >45MB files outside ignored paths
IGNORED_PREFIXES = (
    ".git/",
    "_local_engines/",
    "01_workloads/pilot_generated/",
    "07_experiments_v2/data_lake/",
    "07_experiments_v2/task3_outofcore_ablation_data/",
    "07_experiments_v2/tpch_sf10_verified_data/",
)
IGNORED_EXTS = {".duckdb", ".wal", ".ibd", ".dbf", ".jsonl", ".aux", ".log", ".out", ".blg"}
IGNORED_NAMES = {"dirty_src.csv", "fact_tx.csv", "master_accounts.csv"}

remaining_large = []
trackable_count = 0
trackable_bytes = 0
for fp in V2.rglob("*"):
    if not fp.is_file():
        continue
    rel = str(fp.relative_to(V2)).replace("\\", "/")
    if rel.startswith(IGNORED_PREFIXES) or "/.terraform/" in rel or "/__pycache__/" in rel:
        continue
    if fp.name in IGNORED_NAMES or fp.suffix.lower() in IGNORED_EXTS:
        continue
    sz = fp.stat().st_size
    trackable_count += 1
    trackable_bytes += sz
    if sz > 45 * 1024 * 1024:
        remaining_large.append((rel, round(sz / (1024 * 1024), 1)))

print("[CREATED] COVER_LETTER_IEEE_TCC.txt, README.md, LICENSE, .gitignore")
print(f"[TRACKABLE REPO FOOTPRINT] {trackable_count} files | Total size = {trackable_bytes / (1024*1024):.1f} MB")
if remaining_large:
    print("[WARNING] Remaining files > 45 MB:", remaining_large)
else:
    print("[GITHUB SIZE GATE PASSED] Zero non-ignored files exceed 45 MB (safe for git push).")