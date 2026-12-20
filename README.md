# CLOUD-SQL-FINOPS: Multi-VM Cloud Cost Calibration & Five-Engine Empirical Benchmark

Replication package and SHA-256-verified telemetry corpus (**5,384 verified executions across 36 active CSV files**) for the manuscript:

> **CLOUD-SQL-FINOPS: Calibrating Local-to-Cloud Cost-Performance, Block-Storage Virtualization, and Quantized FinOps Across Five Open-Source Database Engines Up to $10^8$ Rows**  
> *Authors:* **Siriporn Noiumkar** (ORCID: `0009-0006-8444-7177`) and **Preecha Noiumkar** *(Corresponding Author)*, Faculty of Informatics, Mahasarakham University

## Digest-Pinned Open-Source Database Engines
- **PostgreSQL 17.12** (`postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7`)
- **MySQL 8.4.9** (`mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084`)
- **MariaDB 12.3.4** (`mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba`)
- **ClickHouse 24.8.14.39** (`clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b`)
- **DuckDB 2.0.0** (`Cyanoptera`, commit `d54cbbe3df`, container `finops/duckdb-locked:v2`)

## Single-Command Verification & Manuscript Reproduction
To recompute all LaTeX macros, rebuild all 9 tables and 7 vector PDF figures directly from the 36 raw CSV telemetry logs, run cross-engine decimal checksum assertions, and compile `main.pdf`:

```bash
python reproduce_all.py --verify-only
```

## Repository Layout
- `reproduce_all.py` - Single-command verification, statistical synthesis, and PDF build entry point.
- `07_experiments_v2/raw_logs_5engines_oss/` - Local workstation 5-engine telemetry, fair 1K-batched (`M1`) & full-DDL (`M4`) ablations, out-of-core 20M hard-cgroup scaling, and verified 60M-row `TPC-H SF=10` logs.
- `07_experiments_v2/raw_logs/gcp_dual_arch/` - GCE `n2-standard-8` (Intel Cascade Lake) and `n2d-standard-8` (AMD EPYC Milan) telemetry.
- `07_experiments_v2/raw_logs/gcp_live_3tier_and_100m_5engines/` - Live GCE 3-tier block storage (`PD_BALANCED`, `PD_SSD`, `LOCAL_NVME`) and quiesced 100M-row module telemetry.
- `07_experiments_v2/raw_logs/gcp_phaseC_multivm_calibration/` - Multi-VM (`E2`, `N2`, `N2D` across `asia-southeast1-b` & `asia-southeast1-c`) ClickBench-10M, cold-container vs. warm in-process concurrency, two-zone 100M continuous E2E pipelines, and server-side GCE Cloud Audit billing reconciliation JSON.
- `08_analysis_and_manuscript_v2/ieee_tcc_submission/` - LaTeX source (`main.tex`), auto-generated macros, 32-entry `references.bib`, 9 tables, 7 vector figures, and `artifact_verification_manifest.json`.

## License & Funding
Released under the MIT License. Financially supported by Mahasarakham University.
