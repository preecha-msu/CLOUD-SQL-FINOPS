# PLSQL-FINOPS (v2.0 — IEEE Transactions on Cloud Computing Reproducible Artifact)

[![Venue](https://img.shields.io/badge/Target%20Venue-IEEE%20Transactions%20on%20Cloud%20Computing-00629B)](https://ieeexplore.ieee.org/xpl/RecentIssue.jsp?punumber=6245519)
[![Verified Runs](https://img.shields.io/badge/Verified%20Executions-4%2C380%20Runs-2ea44f)](SHA256-Manifest.txt)
[![Scale](https://img.shields.io/badge/Scale%20Tiers-100K%20to%20100M%20Rows-orange)](08_analysis_and_manuscript_v2/summary_100m_5engines_finops_pareto.csv)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Empirical Cost–Performance and Cross-Architecture Benchmarking of Five Open-Source Database Engines Across On-Premise and Dual-Architecture Google Cloud**

- **Author:** Preecha Noiumkar (Department of Information Technology, Faculty of Informatics, Mahasarakham University, Thailand — `preecha.n@msu.ac.th`)
- **Official Release:** [`v2.0.0-ieee-tcc`](https://github.com/preecha-msu/PLSQL-FINOPS/releases/tag/v2.0.0-ieee-tcc)
- **Manuscript PDF (8 Pages, IEEEtran compsoc):** [`PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf`](08_analysis_and_manuscript_v2/PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf)
- **Overleaf Source Bundle:** [`PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip`](08_analysis_and_manuscript_v2/PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip)
- **Cryptographic Checksums:** [`SHA256-Manifest.txt`](SHA256-Manifest.txt) & [`MASTER_4380_SHA256_MANIFEST.json`](08_analysis_and_manuscript_v2/MASTER_4380_SHA256_MANIFEST.json)

---

## 1. Verified 4,380-Run Benchmark Corpus (5 Open-Source Engines x 3 Architectures)

All experiments enforce digest-pinned Docker images (`@sha256`), locked **16.0 GiB** internal memory pools, **8 vCPUs**, isolated single-container execution, and durable `fsync=on`:

1. **PostgreSQL 17.12** (`PL/pgSQL` procedural vs. set-oriented execution)
2. **MySQL 8.4.9** (InnoDB stored procedures vs. batched set DML)
3. **MariaDB 12.3** (`sql_mode='ORACLE'` native PL/SQL compatibility)
4. **ClickHouse 24.8** (`MergeTree` vectorized columnar OLAP with `ZSTD`)
5. **DuckDB 2.0** (Embeddable vectorized columnar analytical engine)

| Environment | Hardware / Cloud Instance (`asia-southeast1-b`) | Core 500K (10x) | Multi-Scale (`1M`–`100M`) | TPC-H (`SF=1`) | Concurrency (`C=1,4,8`) | Smoke `100K` | **Total Runs** |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **On-Premise (`LOCAL_NVME`)** | Dedicated NVMe + WSL2 `ext4` (16 GiB cap) | 720 | 624 (`1M/10M/50M/100M`) | 150 | 150 | 72 | **1,716** |
| **Google Cloud Intel (`N2`)** | GCE `n2-standard-8` (Cascade Lake) + `500 GB pd-ssd` | 720 | 312 (`1M/10M`) | 150 | 150 | — | **1,332** |
| **Google Cloud AMD (`N2D`)** | GCE `n2d-standard-8` (EPYC Milan) + `500 GB pd-ssd` | 720 | 312 (`1M/10M`) | 150 | 150 | — | **1,332** |
| **Grand Total** | **3 Hardware Architectures x 5 Open-Source Engines** | **2,160** | **1,248** | **450** | **450** | **72** | **4,380** |

---

## 2. Key Empirical Findings

- **Core 500K Refactoring Gains:** Paired Wilcoxon signed-rank tests with Holm–Bonferroni correction confirm speedups up to **103.7x** (DuckDB `M1`), **16.0x** (MySQL `M2`), and **11.4x** (ClickHouse `M1`), with **21/35** cells significant globally across the 3-architecture pooled test ($N=30$ pairs/cell, $p_{\text{Holm}} < 0.05$).
- **100,000,000-Row Dirty-Data & PII Transformation (`M4`):** Replacing two-pass in-place `UPDATE/DELETE` (InnoDB buffer-pool eviction thrashing) with single-pass set routing + SHA-256 accelerates MariaDB 12.3 by **20.91x** (`7,507.8s` -> `358.98s`), PostgreSQL 17 by **3.34x** (`670.32s` -> `200.65s`), and DuckDB 2.0 to **40.20s** (`$0.0058`/batch).
- **100,000,000-Row Physical Compression (`M7`):** ClickHouse `ZSTD` reduces persistent footprint from `5,342.8 MB` to **`297.0 MB` (-94.4%)**, and DuckDB to **`1,679.5 MB` (-71.6%)**.
- **Cross-Architecture Rank Stability ($N = 236$ Paired Cells):** Spearman $\rho = 0.8330$ (On-Premise vs. Intel N2), $\rho = 0.7303$ (On-Premise vs. AMD N2D), and $\rho = 0.9156$ (Intel N2 vs. AMD N2D). GCE `n2d-standard-8` achieves `0.991x` median latency at a `10.0%` lower all-in hourly rate than `n2-standard-8`.

---

## 3. Complete Code & Data Layout

- `07_experiments_v2/scripts/` — All Python benchmark runners (`step_c1_1`–`step_c1_4`), statistical synthesis (`step_d1`), figure/table builders, and cloud orchestrators
- `07_experiments_v2/raw_logs_5engines_oss/` — On-Premise NVMe raw telemetry CSVs (`1,644` main runs + `72` smoke runs in `09_docker_5engines_parity/`)
- `07_experiments_v2/raw_logs/gcp_dual_arch/` — Live Google Cloud `GCE_N2_INTEL_PDSSD` (`1,332` runs) and `GCE_N2D_AMD_PDSSD` (`1,332` runs) raw CSVs
- `08_analysis_and_manuscript_v2/` — Synthesized CSV summaries, auto-generated LaTeX macros, `ieee_tcc_submission/` source tree, compiled PDF, and Overleaf `.zip`
- `09_docker_5engines_parity/` — Digest-pinned `docker-compose.locked.yml` and fair `16.0 GiB` configurations for all 5 engines
- `10_gcp_cloud_parity/` — Terraform dual-architecture GCE testbed (`main.tf`), portable cloud runner (`portable_runner/`), and BigQuery billing reconciler

## 4. Reproduce Statistical Synthesis & Manuscript Build

```bash
python 07_experiments_v2/scripts/step_d1_synthesize_4380_and_bq_billing.py
python 07_experiments_v2/scripts/build_full_8section_ieee_tcc_4380.py
```

## Acknowledgments

This research project was financially supported by Mahasarakham University.
