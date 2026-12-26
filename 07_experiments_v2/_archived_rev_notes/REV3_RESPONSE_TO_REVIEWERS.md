# CLOUD-SQL-FINOPS — Response to Reviewers (Revision 3 Empirical Closure)

## 1. Complete Empirical Artifact Manifest (Sealed SHA-256)

| Suite | Artifact Filename | Rows | Full SHA-256 Digest |
| :--- | :--- | :---: | :--- |
| **B1_1_DDL** | `telemetry_rev3_cloud_mysql_ddl_threads_2m_N2D_W1A_CTL.csv` | 20 | `15ce6f70204844e0290507ee3166343dc00a62362ed79837203401f594407155` |
| **B1_2_PARQUET** | `telemetry_rev3_cloud_duckdb_sf10_parquet_build_N2D_W1A_CTL.csv` | 3 | `946a186795e7e30aaa095d4917240489fdd1d96b039847b7a22885620131d5cb` |
| **B1_3_FORENSIC** | `telemetry_rev3_cloud_mariadb_mysql_sf10_q6_q12_forensics_N2D_W1A_CTL.csv` | 24 | `1660b7ad56187af7fde7b49e63edce65a3c939045b43e9c5ab558a2d6e466689` |
| **B1_3_EXPLAIN** | `explain_rev3_cloud_mariadb_mysql_sf10_q6_q12_N2D_W1A_CTL.json` | 1 | `b90d696e4e1d0c10bead0680c9c39201f419c47f40e38d813c5c516c3d7e17ef` |
| **B2A_150G** | `telemetry_rev3_cloud_disk_throttle_PD_SSD_150G_N2D_W1B_150NV.csv` | 8 | `312d533713383a3c23a61506a9c21f5df68b75702bc994e3d02933e10f8bc6b5` |
| **B2A_NVME** | `telemetry_rev3_cloud_disk_throttle_LOCAL_NVME_375G_N2D_W1B_150NV.csv` | 8 | `97a209b9eb74e63ec241639d634e7a5242e351219ec05292bb4d3fbb61810151` |
| **B2B_360G** | `telemetry_rev3_cloud_disk_throttle_PD_SSD_360G_N2D_W2_360E2E.csv` | 8 | `413c4211956b1737b2c2c535ab02ef21f98b70b13ddf5ea4136fc933a793eeec` |
| **B3_100M_E2E** | `telemetry_rev3_cloud_100m_e2e_enginetuned_vs_uniform_N2D_W2_360E2E.csv` | 15 | `f18a86c62f0e1dfa0f243307e5e38eaa060193bc0604a1918638af312a713088` |

## 2. Cross-Tier 50M-Row S2 Ablation & LODSO (`ln(S2_tier / S2_LocalNVMe)`)

| Engine | Storage Tier | Disk (GiB) | S1 Load (s) | S2a CTAS (s) | S2b PK+Idx (s) | S2 Total (s) | Ratio vs. NVMe | LODSO |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **MARIADB123** | `LOCAL_NVME` | 375 | 118.98 | 3686.03 | 695.35 | **4381.38** | 1.0000 | **+0.0000** |
| **MARIADB123** | `PD_SSD` | 150 | 119.80 | 3195.27 | 414.43 | **3609.70** | 0.8239 | **-0.1937** |
| **MARIADB123** | `PD_SSD` | 360 | 120.39 | 3587.16 | 424.19 | **4011.35** | 0.9155 | **-0.0882** |
| **MYSQL84** | `LOCAL_NVME` | 375 | 139.53 | 200.98 | 157.43 | **358.41** | 1.0000 | **+0.0000** |
| **MYSQL84** | `PD_SSD` | 150 | 138.24 | 201.22 | 162.18 | **363.40** | 1.0139 | **+0.0138** |
| **MYSQL84** | `PD_SSD` | 360 | 137.32 | 199.73 | 161.20 | **360.93** | 1.0070 | **+0.0070** |
| **PG17** | `LOCAL_NVME` | 375 | 46.73 | 99.85 | 45.92 | **145.77** | 1.0000 | **+0.0000** |
| **PG17** | `PD_SSD` | 150 | 47.20 | 99.73 | 46.35 | **146.08** | 1.0021 | **+0.0021** |
| **PG17** | `PD_SSD` | 360 | 45.07 | 95.59 | 41.22 | **136.80** | 0.9385 | **-0.0635** |

## 3. 100M-Row End-to-End Pipeline & Cloud FinOps Cost (`n2d-standard-8` + `360 GiB pd-ssd` @ `$0.48059/h`)

| Engine | Tuning Profile | S1 Load (s) | S2 Cleanse/Idx (s) | S3 Join/Agg (s) | S4 Persist/Ckpt (s) | E2E Total (s) | Compute+Disk Cost ($/run) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **CLICKHOUSE** | `ENGINE_TUNED` | 19.74 | 40.74 | 1.45 | 206.69 | **268.75** | **$0.03588** |
| **CLICKHOUSE** | `UNIFORM_65PCT` | 19.83 | 40.38 | 3.63 | 216.54 | **279.61** | **$0.03733** |
| **DUCKDB** | `ENGINE_TUNED` | 15.96 | 23.99 | 0.35 | 23.91 | **64.24** | **$0.00858** |
| **PG17** | `ENGINE_TUNED` | 64.17 | 202.64 | 16.45 | 0.33 | **284.12** | **$0.03793** |
| **PG17** | `UNIFORM_65PCT` | 63.88 | 305.30 | 65.69 | 0.30 | **435.89** | **$0.05819** |

## 4. SF=10 TPC-H Q6 vs. Q12 Warm Buffer-Pool Forensics (`B1.3`)

| Engine | Schema Mode | Query | Warm Elapsed Median (s) | Est. Physical Read (MiB) | Logical Read Reqs |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **MARIADB123** | `CLUSTERED_PK_AND_RECEIPT_IDX` | `TPCH_Q12` | **123.450** | 4396.24 | 1,411,441 |
| **MARIADB123** | `CLUSTERED_PK_AND_RECEIPT_IDX` | `TPCH_Q6` | **2.812** | 0.00 | 24,926 |
| **MARIADB123** | `NO_PK_HEAP_CLUSTER` | `TPCH_Q12` | **122.878** | 3424.78 | 225,199,564 |
| **MARIADB123** | `NO_PK_HEAP_CLUSTER` | `TPCH_Q6` | **15.315** | 0.00 | 550,170 |
| **MYSQL84** | `CLUSTERED_PK_AND_RECEIPT_IDX` | `TPCH_Q12` | **68.436** | 1349.28 | 1,972,794 |
| **MYSQL84** | `CLUSTERED_PK_AND_RECEIPT_IDX` | `TPCH_Q6` | **2.637** | 0.00 | 29,852 |
| **MYSQL84** | `NO_PK_HEAP_CLUSTER` | `TPCH_Q12` | **27.127** | 0.00 | 61,392,961 |
| **MYSQL84** | `NO_PK_HEAP_CLUSTER` | `TPCH_Q6` | **22.195** | 0.00 | 60,512,378 |
