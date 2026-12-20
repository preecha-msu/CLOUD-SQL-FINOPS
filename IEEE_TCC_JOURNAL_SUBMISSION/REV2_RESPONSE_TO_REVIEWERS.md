# CLOUD-SQL-FINOPS — Revision 2 Technical Verification & Point-by-Point Summary

## 1. Corpus & Reproducibility Ledger
- **Verified Empirical Corpus**: **11,172** SHA-256-verified executions across **68** deduplicated canonical telemetry CSVs (10,102 prior verified runs across 60 CSVs + **1,070 new Revision-2 runs** across 8 new CSVs).
- **Cryptographic Integrity**: 100% of active `telemetry_*.csv` artifacts have verified `.sha256` sidecars and zero cross-engine decimal checksum drift (`0` drift on `500K..50M` M1-M7 & `Q3..RF1` TPC-H SF=10; `4.59e-15` relative floating-point precision on `60M`-row `TPCH_Q1`).

## 2. Summary of New Revision-2 Empirical & Modeling Deliverables
1. **Physics-Guided Resource-Vector Local-to-Cloud Predictor (Eq. 3, `N = 669` local resource-vector runs, `n = 223` mode-matched warm cells, `B = 10,000` spec-block bootstrap)**:
   - Calibrates parallelism-adjusted CPU user/sys time and excess cloud `pd-ssd` sequential write/read serialization via 5-repetition hardware micro-probes (`LOCAL_WSL2` vs. GCE `N2D`).
   - Cuts pooled latency MAPE on GCE `N2D` from **88.0%** `[56.7%, 134.6%]` (uncalibrated) to **45.6%** `[34.9%, 58.6%]` under **Leave-One-Scale-Out (LOSO)** and **48.7%** `[37.4%, 62.4%]` under unseen-engine **Leave-One-Engine-Out (LOEO)** (MdAPE `32.9% -> 24.3%`).
   - At `50,000,000` rows (where RDBMS spills hit GCE's `150 GiB pd-ssd` sustained write ceiling and naive scalar LOSO diverges to `302.9%` MAPE), cuts latency MAPE from `221.2%` to **92.1% (LOSO) / 93.8% (LOEO)**, slashes **60s-quantized GCE compute cost MAPE from 107.0% to 28.4%** (`29.4%` on Intel `N2`), and raises pairwise engine concordance to **96.7%**.
2. **Controlled 3-RDBMS Full-DDL vs. Fixed-Chunk (`50K / 250K / 1M` rows/tx) & InnoDB DDL-Thread Forensics (`N = 48` GCE `N2D` runs, Table 5A)**:
   - Proves transaction chunk-size invariance on PostgreSQL 17.12 (`CTAS+PK+Idx+ANALYZE+Swap` = `5.26 s`, `327 MiB` WAL vs. `20.70 / 20.03 / 19.51 s`, `874 MiB` WAL across `50K / 250K / 1M` chunks -> **3.71x-3.94x speedup, -62.7% WAL**).
   - Resolves MySQL 8.4.9 vs. MariaDB 12.3.4 cloud DDL divergence: MySQL 8.4.9 (`4`-thread `innodb_ddl_threads`) completes Full-DDL CTAS in `12.94 s` (`293 MiB` redo), beating all fixed chunk sizes (`14.41-14.72 s`, `470 MiB` redo) by **1.11x-1.14x**, whereas MariaDB 12.3.4 (`20.88 s`, single-threaded online index sort) trails `50K` chunked DML (`11.02 s`) despite generating **75.8% less redo** (`275 vs. 1,137 MiB`).
3. **Live GCE TPC-H-Derived `SF=10` (`60M` `lineitem` rows) Across 6 Configurations Including Fairly Tuned ClickHouse (`N = 216` runs, Table 7A)**:
   - Tuning ClickHouse 24.8.14 with composite date/join `ORDER BY` keys and `minmax` skipping indexes (`207.0 s` load+sort) speeds `Q6` by **2.17x** (`0.31 -> 0.14 s` warm), `RF1` by **1.50x** (`0.155 -> 0.103 s`), and `Q1` by **13%** (`0.75 -> 0.66 s`).
   - Confirms structural B+Tree join selectivity crossover: composite B+Tree-indexed PostgreSQL 17.12 still beats *both* default and key-tuned ClickHouse on multi-table joins `Q3` (`2.13 s` vs. `3.79 / 7.89 s`), `Q5` (`2.84 s` vs. `5.70 / 12.95 s`), and `RF1` (`0.011 s`), while vectorized DuckDB 2.0.0 leads all six queries (`0.002-0.22 s` warm; `0.003-1.78 s` cold).
4. **DuckDB 3-Mode Harness Ablation (`N = 117` runs, Fig. 7c) & `e2-standard-8` 5-Spawn Heterogeneity Probe (`N = 5` fresh VM lifecycles)**:
   - Native Python in-process execution (`2.65-6.14 ms` at `500K`) matches persistent daemon inner query time within `0.7-1.8 ms`, isolating the `0.45-0.69 s` (`65.9x-189.8x`) overhead strictly to cold CLI container startup.
   - Across 5 independent `e2-standard-8` VM allocations across `zone-b` and `zone-c`, single-core CPU throughput varied by **35.3%** (`1,098.7-1,486.5 kops/s`, `CV = 11.1%`) with a **49.7 s** median create-to-SSH provisioning delay (`110.3 s` lifecycle).
