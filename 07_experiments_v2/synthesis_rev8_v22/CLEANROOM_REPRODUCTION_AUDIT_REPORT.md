# CLOUD-SQL-FINOPS (V2.2): Clean-Room Reproduction & Numerical Difference Report

- **Verified Pinned Container Digests (5):** `clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b, mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba, mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084, postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7, python@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64`
- **Active Corpus:** 82 CSVs = 11,833 verified executions (0 excluded; max numerical diff = 0.000000).

```
                            Artifact                                     Metric  Paper_Value  Recomputed_Value  Abs_Diff                Class
    Table 2 (10-Suite Corpus Ledger)       Total Verified Active Runs (82 CSVs)    11833.000         11833.000       0.0      OFFLINE_RAW_CSV
  Table 3 & Fig. 2 (Core 500K 3-Env)         3-Env Core 500K Total Runs (3x720)     2160.000          2160.000       0.0      OFFLINE_RAW_CSV
     Table 5C & Fig. 4c (3-Tier 20M)        DuckDB 20M Pooled pd-ssd Median (s)        5.630             5.630       0.0      OFFLINE_RAW_CSV
    Table 6A & Fig. 5a (100M FinOps)    ClickHouse M=20 Pool Share Eq.(1) (GiB)        0.500             0.500       0.0          OFFLINE_EQ1
    Table 6A & Fig. 5a (100M FinOps)      DuckDB 100M Standalone 30-Day TCO ($)        1.878             1.878       0.0 TARIFF_PARAMETERIZED
Table 7B & Fig. 6b (7-VM ClickBench)               7-VM Suite S3 Raw Executions     1050.000          1050.000       0.0      OFFLINE_RAW_CSV
      Table 7B & Fig. 6b (7-VM LOVO)    Zero-Leakage In-Fold 7-VM LOVO MAPE (%)        5.630             5.630       0.0      OFFLINE_RAW_CSV
  Sec. 6.2 & Fig. 7a-b (223-Cell RV)  Physics-RV Eq.(7) Zero-Shot LOSO MAPE (%)       45.500            45.500       0.0      OFFLINE_RAW_CSV
    Sec. 6.2 & Fig. 7b (50M Billing) Physics-RV 50M 60s-Quantized Cost MAPE (%)       28.400            28.400       0.0 TARIFF_PARAMETERIZED
```
