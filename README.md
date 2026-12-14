# PLSQL-FINOPS: Multi-Scale Cost–Performance & Cross-Architecture Database Benchmark

[![Verified Runs](https://img.shields.io/badge/Verified%20Executions-4%2C872%20Real%20Runs-2ea44f)](SHA256-Manifest.txt)
[![Scale](https://img.shields.io/badge/Scale%20Tiers-100K%20to%20100M%20Rows%20%28On--Prem%20%26%20Cloud%29-orange)](08_analysis_and_manuscript_v2/summary_disjoint_finops_100m_sensitivity.csv)
[![TPC-H](https://img.shields.io/badge/TPC--H-SF%3D1%20%286M%29%20%26%20SF%3D10%20%2860M%29-2563EB)](07_experiments_v2/raw_logs_5engines_oss/telemetry_onprem_tpch_sf10_90runs.csv)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Reproducible empirical benchmark and disjoint Cloud FinOps evaluation of **five open-source database engines** (**PostgreSQL 17.12**, **MySQL 8.4.9**, **MariaDB 12.3 `ORACLE` mode**, **ClickHouse 24.8**, and **DuckDB 2.0**) across **On-Premise PCIe Gen4 NVMe** (`Intel Core i5-13420H`, `64 GB RAM`, `WSL2 6.18.33.2`) and **Google Compute Engine** (`n2-standard-8` Intel Cascade Lake & `n2d-standard-8` AMD EPYC Milan with `500 GB pd-ssd` in `asia-southeast1-b`).

## Verified 4,872-Run Empirical Corpus (17 Raw Telemetry CSVs + SHA-256)

| Campaign Suite | Platforms Covered | Scale / Configuration | Verified Runs |
| :--- | :--- | :--- | :---: |
| **Core 500K Randomized Blocks** | On-Premise, GCE Intel N2, GCE AMD N2D | `500K` rows, `N=10` paired blocks/cell | **2,160** |
| **Multi-Scale & Live Cloud 100M** | On-Prem (`1M–100M`), Dual-Cloud (`1M–10M`), Live GCE N2 (`10M–100M`) | Up to **`100,000,000` rows** On-Prem & Cloud | **1,464** |
| **Out-of-Sample TPC-H (`SF=1` & `SF=10`)** | 3 Platforms (`SF=1`, `6M` rows) + On-Prem (`SF=10`, `60M` rows Cold/Warm) | `Q1`, `Q3`, `Q5`, `Q6`, `Q12`, `RF1` | **540** |
| **Multi-Client Concurrency** | On-Premise, GCE Intel N2, GCE AMD N2D | `C in {1, 4, 8}`, Analytic & Mixed RW | **450** |
| **Hard-Cgroup Memory Sensitivity** | On-Premise (`--memory=4g / 8g / 16g`, `65%` proportional buffer rule) | `2M` rows, all 5 engines | **180** |
| **Smoke Parity & Kernel Diagnostics** | On-Premise (`100K` smoke + `2M` WAL/Redo/Buffer counter audit) | Checksum & write-amplification proof | **78** |
| **Total Verified Corpus** | **Zero Estimation / 100% Real Execution** | [`MASTER_4872_SHA256_MANIFEST.json`](08_analysis_and_manuscript_v2/MASTER_4872_SHA256_MANIFEST.json) | **4,872** |

## Reproduce All Statistical Tests, Disjoint FinOps Tables & Figures

```bash
python 07_experiments_v2/scripts/reviewer_task3_rigorous_stats_and_finops.py
python 07_experiments_v2/scripts/reviewer_task4_rebuild_figures_tables_and_manuscript.py
```

## Declarations & Funding

Supported by Mahasarakham University. All code, raw CSV logs, and manuscript sources are released under the MIT License.
