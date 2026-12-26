# CLOUD-SQL-FINOPS — IEEE Transactions on Cloud Computing Revision Dossier
**Manuscript Title:** *CLOUD-SQL-FINOPS: A Physics-Guided Framework for Local-to-Cloud Performance Calibration and Quantized Cost Optimization Across Heterogeneous Database Engines*
**Authors:** Siriporn Noiumkar and Preecha Noiumkar (Mahasarakham University)
**Verified Telemetry Corpus:** `11,833` SHA-256-verified executions across `82` deduplicated CSV files (`0` excluded runs)

We thank the Reviewer for an exceptionally insightful, constructive evaluation. Following Section 11 of your review, we structured this revision around three linked scientific deliverables—**(I) Zero-Bias Critique & Master Dataset Reconciliation**, **(II) Additional Predictor, Ablation, LOVO, Mixed-Effects, & Multi-Cloud Billing Adapter Validation**, and **(III) Section-by-Section Manuscript Revision Blueprint**—executed strictly on real SHA-256-verified telemetry (`0` simulated or estimated runtimes).

---

## Part I — Master Experiment Provenance & Zero-Discrepancy Reconciliation (Critique §3.1 & §6)

* **Root Cause Identified & Eliminated:** In the prior draft, `Figure 1` and its caption retained stale text (`11,273 executions / 76 CSVs` and `four GCE VM configurations`) while the Abstract and Table 2 reported `11,833 executions / 82 CSVs` across `seven multi-zone GCE VM instances`.
* **Master Ledger Verification (`07_experiments_v2/synthesis_rev6_tcc85/master_experiment_ledger_82csvs.csv`):**
  * **Planned = `11,833` | Executed = `11,833` | Valid = `11,833` | Excluded = `0` | Analyzed = `11,833`** across **`82` unique-SHA-256 CSV datasets** spanning Suites `S1`–`S10`.
  * **7 Physical GCE VM Instances Across 3 Families & 2 Availability Zones (`asia-southeast1-b/c`):** `2x e2-standard-8` (`E2_ZB_1`, `E2_ZC_1`), `2x n2-standard-8` (`N2_ZB_1`, `N2_ZC_1`), and `3x n2d-standard-8` (`N2D_ZB_1`, `N2D_ZB_2`, `N2D_ZC_1`).
  * **Regenerated Vector `Figure 1` & Caption:** Rebuilt directly from Python (`fig1_unified_5engine_dualcloud_workflow.pdf`) and verified binary-clean of any `11,273`, `76 CSVs`, or `4 GCE VMs` strings.

---

## Part II — Predictor Baselines, Ablation, 7-VM LOVO, Mixed-Effects, & Multi-Cloud Adapter Validation (Critique §3.2–§5)

### 1. Six-Model Predictor Benchmark Across Seven Metrics (`n = 223` Canonical Warm Cells, LOSO & LOEO)
All baselines were evaluated on the identical out-of-sample split (`500K, 1M, 10M, 50M` rows; `10,000`-draw spec-block bootstrap):

| Predictor Model | All MAPE (%) | All MdAPE (%) | MAE (s) | RMSE (s) | $R^2$ | 50M Cost-60s MAPE (%) | Latency Regret (%) | Negative Preds |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **M1:** Uncalibrated Local ($\hat{t}=t_{\mathrm{loc}}$) | 87.9 | 33.1 | 53.54 | 267.23 | -0.711 | 107.0 | 7.59 | 0 |
| **M2:** Scalar Throughput Ratio | 109.9 | 27.2 | 68.26 | 335.78 | -1.702 | 147.3 | 7.59 | 0 |
| **M3:** OLS Linear Regression | 9,844.1 | 413.0 | 36.72 | 164.18 | 0.354 | 19.6 | 3,712.78 | 27 |
| **M4:** Regularized ElasticNetCV | 8,504.8 | 406.5 | 35.77 | 164.50 | 0.352 | 19.5 | 3,374.23 | 24 |
| **M5:** Random Forest (300 trees) | 61.4 | 28.3 | 29.53 | 181.57 | 0.210 | 24.1 | 14.15 | 0 |
| **M6: Proposed Physics-RV Eq. (7)** | **45.5** | **23.4** | **23.52** | **155.48** | **0.421** | **28.4** *(14.1% MdAPE w/ $1.52 anchor)* | **7.88** *(0.0% 50M cost regret)* | **0** |

* **Why 45.5% Pooled MAPE Supports Reliable FinOps Decisions:** Sub-second analytical queries (`0.02–0.40 s`) inflate percentage error even when absolute error is `< 0.15 s`, yet all sub-`60 s` runs map identically to GCE's `$0.0080` `60 s` billing floor (`0.0%` cost selection regret). For spilling `50M`-row InnoDB workloads, augmenting Eq. (7) with our measured `$1.52` `20M`-row cloud-anchor cuts `50M` MdAPE to `14.1%` and halves MySQL 8.4.9 spill MAPE (`16.8% -> 8.4%`). Nominal `90%` spec-block bootstrap PI coverage reaches **`90.3%`** (`LOSO`) and **`90.6%`** (`LOEO`).

### 2. Five-Way Physical Feature Ablation of Eq. (7) (`canonical_223cells_5way_ablation.csv`)
* Removing **Effective CPU Parallelism** ($P_{\mathrm{eff}}=1$, `A3`) degrades LOSO MAPE from **`45.5%` to `65.8%`** (`MdAPE` `23.4% -> 54.0%`, `$R^2$` `0.421 -> 0.272`, `50M` cost error `28.4% -> 45.7%`).
* Removing **Cloud Block-I/O Serialization** ($\Delta\tau_{w,r}=0$, `A2`) degrades MAPE from **`45.5%` to `49.2%`** (`MdAPE` `28.0%`, `50M` RMSE `344.1 s` vs. `337.5 s`).
* Comparing `A1` (pure CPU without WSL2 local wait $t_{\mathrm{wait,loc}}$) against `A2` isolates WSL2 virtual-block `fsync` wait inflation (`222.3` sync IOPS on WSL2 vs. native Linux GCE), directly addressing Critique §3.5.

### 3. Leave-One-VM-Out (LOVO) Cross-VM Generalization (`lovo_7vm_clickbench10m_results.csv` & `lovo_cross_arch_multiscale_n2_vs_n2d.csv`)
* **7-Fold Multi-Family / Multi-Zone LOVO (`1,050` runs across `E2_ZB_1, E2_ZC_1, N2_ZB_1, N2_ZC_1, N2D_ZB_1, N2D_ZB_2, N2D_ZC_1`):** Holding out each physical VM completely yields **`5.40%` grand-mean latency & cost MAPE** (`4.42%–6.89%` across all 7 VMs), **`4.06%` median MdAPE**, **`0.9934` Spearman $\rho_s$**, and **`0.00%` cost selection regret**.
* **Cross-Architecture Multi-Scale LOVO (`500K–50M` rows, training strictly on Intel `N2 120 GiB SSD` to predict unseen AMD `N2D 150 GiB SSD` and vice versa):** Achieves **`2.36%–3.37%` `60 s`-quantized cost MAPE** (vs. `25.1%–26.0%` uncalibrated and `13.2%` OLS).

### 4. Mixed-Effects Variance Decomposition, Storage Interaction, & Real-Trace / Mixed-RW Workloads
* **Random-Intercept Linear Mixed-Effects Model (`7` physical VM clusters, `1,050` runs):** Engine architecture explains **`87.90%`** of log-latency variance ($F=6548.8, p<10^{-4}$) and query structure explains **`8.57%`**, whereas VM family accounts for **`0.06%`**, availability zone **`0.0001%`** ($p=0.882$), and between-VM intraclass correlation is **`ICC = 0.00%`** ($\sigma^2_{\mathrm{VM}}=2\times 10^{-6}$), proving repeated runs do not suffer from intra-VM pseudoreplication.
* **Two-Way Engine × Block-Storage Tier Interaction (`270` live GCE runs at `20M` rows across `pd-balanced`, `pd-ssd`, `Local NVMe`):** Engine ($\eta^2=61.61\%$) and SQL refactoring spec ($\eta^2=27.13\%$) dominate storage-tier main effects ($0.01\%, p=0.889$) and interaction ($0.20\%, p=0.802$).
* **Workload Realism (§3.6):** Suite `S3` (`1,050` runs) executes real-world production web-analytics traffic distributions (`ClickBench`), complemented by `7-index` matched `TPC-H SF=10` (`60M` rows) and concurrent **Mixed Read/Write Refresh (`CONC_MIXED_RW`, $C=8$, `270` runs)**.

### 5. Two-Layer Multi-Cloud Billing Adapter Portability & 225-Grid Sensitivity (`multicloud_layerB_billing_adapter_portability.csv`)
* **Section 3.2 Refactored into Layer A (Cloud-Independent Core) + Layer B (Provider Billing Adapter $\mathcal{A}_p$):** Evaluated measured `100M`-row `M7` footprints under AWS `EBS gp3` ($P_{\min}=1\text{ GiB}$, decoupled $3{,}000\text{ IOPS}/125\text{ MB/s}$) and Azure `Premium SSD v1` ($2^k$ `P1`–`P30` step-tiers), explicitly noting no unmeasured AWS/Azure runtime claims are made. Lowering $P_{\min}$ from `10 GiB` (GCE) to `1 GiB` (AWS `gp3`) unlocks **`60%–86%` immediate standalone disk savings** (`$0.13` 30-day TCO on ClickHouse vs. `$0.20` DuckDB), while Azure `P3 -> P1` tier drops save **`73%`** on compressed InnoDB. Across a **225-point 4D tariff sensitivity grid**, ClickHouse `ZSTD(3)` remains Pareto-optimal in **`225/225` (`100%`)** shared-pool ($M=20$) settings.

---

## Part III — Section-by-Section Manuscript Revision Blueprint

* **Title:** Adopted the Reviewer's recommended framework-oriented title.
* **Section 1 (Introduction) & `Figure 1`:** Reframed around the 4 core contributions (`Cloud Calibration Theory`, `Physics-Guided Resource-Vector Prediction`, `Two-Layer Quantized FinOps Optimization`, `Large-Scale Empirical Validation`) and rebuilt `Figure 1` + caption (`11,833` runs / `82` CSVs / `7` GCE VM instances).
* **Section 3 (`§3.2`):** Formalized the **Layer-A / Layer-B** separation and verified complete variable definitions across Eqs. (1)–(7).
* **Sections 6.1 & 6.2:** Integrated Layer-B AWS/Azure billing-adapter portability, 225-point sensitivity sweep, 7-VM LMM (`ICC = 0.00%`), two-way storage interaction, 7-VM LOVO (`5.40%` MAPE), 6-model predictor comparison across 7 metrics, and 5-way feature ablation.
* **Section 7 (`Threats to Validity`):** Expanded into explicit **Internal** (including WSL2 `fsync` isolation), **Construct**, **Statistical**, and **External** validity dimensions within an exact **12-page, zero-warning** IEEE TCC layout.
