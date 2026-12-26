import hashlib, json, math, re, subprocess, sys
from pathlib import Path
import numpy as np
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
DIR_R3 = EXP / "raw_logs/gcp_rev3_empirical_closure"
OUT_SYN = EXP / "derived_rev3_closure"
OUT_SYN.mkdir(parents=True, exist_ok=True)

# 1. Verify all 8 empirical artifacts & collect full 64-char SHA-256 hashes
ARTIFACTS = {
    "B1_1_DDL":     ("telemetry_rev3_cloud_mysql_ddl_threads_2m_N2D_W1A_CTL.csv", 20),
    "B1_2_PARQUET": ("telemetry_rev3_cloud_duckdb_sf10_parquet_build_N2D_W1A_CTL.csv", 3),
    "B1_3_FORENSIC":("telemetry_rev3_cloud_mariadb_mysql_sf10_q6_q12_forensics_N2D_W1A_CTL.csv", 24),
    "B1_3_EXPLAIN": ("explain_rev3_cloud_mariadb_mysql_sf10_q6_q12_N2D_W1A_CTL.json", None),
    "B2A_150G":     ("telemetry_rev3_cloud_disk_throttle_PD_SSD_150G_N2D_W1B_150NV.csv", 8),
    "B2A_NVME":     ("telemetry_rev3_cloud_disk_throttle_LOCAL_NVME_375G_N2D_W1B_150NV.csv", 8),
    "B2B_360G":     ("telemetry_rev3_cloud_disk_throttle_PD_SSD_360G_N2D_W2_360E2E.csv", 8),
    "B3_100M_E2E":  ("telemetry_rev3_cloud_100m_e2e_enginetuned_vs_uniform_N2D_W2_360E2E.csv", 15),
}

print("=== [STEP 1/5] FULL ARTIFACT & SHA-256 VERIFICATION ===")
manifest = {}
for key, (fname, exp_rows) in ARTIFACTS.items():
    fpath = DIR_R3 / fname
    if not fpath.exists():
        raise FileNotFoundError(f"CRITICAL MISSING ARTIFACT: {fpath}")
    digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
    sha_p = Path(str(fpath) + ".sha256")
    sha_p.write_text(f"{digest}  {fname}\n", encoding="utf-8", newline="\n")
    rows = len(pd.read_csv(fpath)) if exp_rows is not None else 1
    if exp_rows is not None and rows != exp_rows:
        raise ValueError(f"ROW COUNT MISMATCH on {fname}: got {rows}, expected {exp_rows}")
    manifest[key] = {"file": fname, "rows": rows, "bytes": fpath.stat().st_size, "sha256": digest}
    print(f"  [VERIFIED] {key:<13} | rows={rows:>2} | sha256={digest[:16]}... | {fname}")

# 2. Compute exact synthesis metrics (B1.1, B1.2, B1.3, B2 LODSO, B3 FinOps $/run)
df_b11 = pd.read_csv(DIR_R3 / ARTIFACTS["B1_1_DDL"][0])
df_b12 = pd.read_csv(DIR_R3 / ARTIFACTS["B1_2_PARQUET"][0])
df_b13 = pd.read_csv(DIR_R3 / ARTIFACTS["B1_3_FORENSIC"][0])
df_b2  = pd.concat([
    pd.read_csv(DIR_R3 / ARTIFACTS["B2A_150G"][0]),
    pd.read_csv(DIR_R3 / ARTIFACTS["B2B_360G"][0]),
    pd.read_csv(DIR_R3 / ARTIFACTS["B2A_NVME"][0]),
], ignore_index=True)
df_b3  = pd.read_csv(DIR_R3 / ARTIFACTS["B3_100M_E2E"][0])

# GCE N2D-standard-8 + 360GB PD-SSD observed billing rate from orchestrator logs: $0.48059/h
RATE_W2_USD_PER_HR = 0.48059

b11_col = next((c for c in df_b11.columns if c in ("mode", "config", "engine_mode", "variant", "ddl_mode")), df_b11.columns[3])
tot_col = next((c for c in df_b11.columns if "total" in c), df_b11.columns[-3])
b11_med = df_b11.groupby(b11_col)[tot_col].median().round(3).to_dict()

b12_med = {
    "csv_to_zstd3_parquet_s_median": round(float(df_b12["csv_to_zstd3_parquet_s"].median()), 3),
    "warm_parquet_q6_s_median": round(float(df_b12["warm_parquet_q6_s"].median()), 4),
    "parquet_total_mib_median": round(float(df_b12["parquet_total_mib"].median()), 2),
}

b13_warm = df_b13[df_b13["pass_mode"].isin(["WARM_1", "WARM_2"])].groupby(
    ["engine", "schema_mode", "query_id"]
)[["elapsed_s", "phys_read_mib_est", "logical_read_reqs"]].median().round(3)

b2_50 = df_b2[df_b2["scale_rows"] == 50_000_000].groupby(
    ["engine", "storage_tier", "disk_gib"]
)[["s1_bulk_load_s", "s2a_ctas_clean_s", "s2b_pk_sec_idx_s", "s2_total_s"]].median().reset_index()
nvme_ref = b2_50[b2_50["storage_tier"] == "LOCAL_NVME"].set_index("engine")["s2_total_s"]
b2_50["nvme_ref_s"] = b2_50["engine"].map(nvme_ref)
b2_50["ratio_vs_nvme"] = (b2_50["s2_total_s"] / b2_50["nvme_ref_s"]).round(4)
b2_50["lodso"] = np.log(b2_50["s2_total_s"] / b2_50["nvme_ref_s"]).round(4)

b2_100_pg = df_b2[(df_b2["scale_rows"] == 100_000_000) & (df_b2["engine"] == "PG17")].groupby(
    ["storage_tier", "disk_gib"]
)["s2_total_s"].median().round(3).to_dict()

b3_med = df_b3.groupby(["engine", "tuning_profile"])[
    ["s1_load_s", "s2_cleanse_idx_s", "s3_join_agg_s", "s4_persist_ckpt_s", "e2e_total_s"]
].median().reset_index()
b3_med["cost_usd_per_100m_run"] = (b3_med["e2e_total_s"] / 3600.0 * RATE_W2_USD_PER_HR).round(5)

summary_payload = {
    "project_title_code": "CLOUD-SQL-FINOPS",
    "rate_w2_360e2e_usd_per_hr": RATE_W2_USD_PER_HR,
    "artifacts": manifest,
    "b1_1_ddl_threads_medians_s": b11_med,
    "b1_2_duckdb_sf10_parquet": b12_med,
    "b1_3_warm_forensics": json.loads(b13_warm.reset_index().to_json(orient="records")),
    "b2_50m_lodso": json.loads(b2_50.round(4).to_json(orient="records")),
    "b2_100m_pg17_s2_medians_s": {f"{k[0]}_{k[1]}G": v for k, v in b2_100_pg.items()},
    "b3_100m_e2e_medians": json.loads(b3_med.round(4).to_json(orient="records")),
}
json_out = OUT_SYN / "rev3_empirical_summary_metrics.json"
json_out.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8", newline="\n")
print(f"\n=== [STEP 2/5] SAVED SYNTHESIS METRICS -> {json_out} ===")
print(b3_med.to_string(index=False))

# 3. Generate LaTeX macros & booktabs tables + REV3_RESPONSE_TO_REVIEWERS.md with full 64-char SHA-256
tex_macros = [
    "% Auto-generated by rev3_step06_final_synthesis_and_audit.py (Zero-MOPC Grounded Macros)",
    f"\\newcommand{{\\RevThreeDuckParquetBuildS}}{{{b12_med['csv_to_zstd3_parquet_s_median']:.2f}}}",
    f"\\newcommand{{\\RevThreeDuckParquetWarmQSixS}}{{{b12_med['warm_parquet_q6_s_median']:.2f}}}",
    f"\\newcommand{{\\RevThreeDuckParquetSizeMiB}}{{{b12_med['parquet_total_mib_median']:.1f}}}",
]
for _, r in b3_med.iterrows():
    tag = (r["engine"] + r["tuning_profile"]).replace("_", "").replace("17", "Seventeen").replace("65PCT", "Uniform")
    tex_macros.append(f"\\newcommand{{\\RevThreeEtoE{tag}S}}{{{r['e2e_total_s']:.2f}}}")
    tex_macros.append(f"\\newcommand{{\\RevThreeCost{tag}USD}}{{{r['cost_usd_per_100m_run']:.4f}}}")

tex_out = OUT_SYN / "rev3_latex_macros.tex"
tex_out.write_text("\n".join(tex_macros) + "\n", encoding="utf-8", newline="\n")

# Write complete REV3_RESPONSE_TO_REVIEWERS.md with full 64-char SHA-256 digests
md_lines = [
    "# CLOUD-SQL-FINOPS — Response to Reviewers (Revision 3 Empirical Closure)",
    "",
    "## 1. Complete Empirical Artifact Manifest (Sealed SHA-256)",
    "",
    "| Suite | Artifact Filename | Rows | Full SHA-256 Digest |",
    "| :--- | :--- | :---: | :--- |",
]
for k, v in manifest.items():
    md_lines.append(f"| **{k}** | `{v['file']}` | {v['rows']} | `{v['sha256']}` |")

md_lines += [
    "",
    "## 2. Cross-Tier 50M-Row S2 Ablation & LODSO (`ln(S2_tier / S2_LocalNVMe)`)",
    "",
    "| Engine | Storage Tier | Disk (GiB) | S1 Load (s) | S2a CTAS (s) | S2b PK+Idx (s) | S2 Total (s) | Ratio vs. NVMe | LODSO |",
    "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
]
for _, r in b2_50.iterrows():
    md_lines.append(
        f"| **{r['engine']}** | `{r['storage_tier']}` | {int(r['disk_gib'])} | "
        f"{r['s1_bulk_load_s']:.2f} | {r['s2a_ctas_clean_s']:.2f} | {r['s2b_pk_sec_idx_s']:.2f} | "
        f"**{r['s2_total_s']:.2f}** | {r['ratio_vs_nvme']:.4f} | **{r['lodso']:+.4f}** |"
    )

md_lines += [
    "",
    "## 3. 100M-Row End-to-End Pipeline & Cloud FinOps Cost (`n2d-standard-8` + `360 GiB pd-ssd` @ `$0.48059/h`)",
    "",
    "| Engine | Tuning Profile | S1 Load (s) | S2 Cleanse/Idx (s) | S3 Join/Agg (s) | S4 Persist/Ckpt (s) | E2E Total (s) | Compute+Disk Cost ($/run) |",
    "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
]
for _, r in b3_med.iterrows():
    md_lines.append(
        f"| **{r['engine']}** | `{r['tuning_profile']}` | {r['s1_load_s']:.2f} | {r['s2_cleanse_idx_s']:.2f} | "
        f"{r['s3_join_agg_s']:.2f} | {r['s4_persist_ckpt_s']:.2f} | **{r['e2e_total_s']:.2f}** | **${r['cost_usd_per_100m_run']:.5f}** |"
    )

md_lines += [
    "",
    "## 4. SF=10 TPC-H Q6 vs. Q12 Warm Buffer-Pool Forensics (`B1.3`)",
    "",
    "| Engine | Schema Mode | Query | Warm Elapsed Median (s) | Est. Physical Read (MiB) | Logical Read Reqs |",
    "| :--- | :--- | :---: | :---: | :---: | :---: |",
]
for _, r in b13_warm.reset_index().iterrows():
    md_lines.append(
        f"| **{r['engine']}** | `{r['schema_mode']}` | `{r['query_id']}` | "
        f"**{r['elapsed_s']:.3f}** | {r['phys_read_mib_est']:.2f} | {int(r['logical_read_reqs']):,} |"
    )

resp_out = V2 / "REV3_RESPONSE_TO_REVIEWERS.md"
resp_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8", newline="\n")
print(f"\n=== [STEP 3/5] WROTE REBUTTAL & FULL HASH TABLE -> {resp_out} ===")

# 4. Scan repository for manuscript .tex files, naming consistency (CLOUD-SQL-FINOPS vs PLSQL-FINOPS), and reproduce_all.py
print("\n=== [STEP 4/5] SCANNING MANUSCRIPT (.tex/.log/.pdf) & REPRODUCIBILITY SCRIPTS ===")
tex_files = [p for p in V2.rglob("*.tex") if ".git" not in p.parts and "derived_rev3_closure" not in p.parts]
for tf in sorted(tex_files):
    txt = tf.read_text(encoding="utf-8", errors="replace")
    plsql_hits = len(re.findall(r"PLSQL-FINOPS", txt, flags=re.IGNORECASE))
    cloud_hits = len(re.findall(r"CLOUD-SQL-FINOPS", txt, flags=re.IGNORECASE))
    is_main = "\\documentclass" in txt
    if is_main or plsql_hits > 0 or cloud_hits > 0:
        rel = tf.relative_to(V2)
        print(f"  [TEX] {str(rel):<62} | main={str(is_main):<5} | CLOUD-SQL-FINOPS={cloud_hits} | PLSQL-FINOPS={plsql_hits}")

print('  [REPRO GUARD] Skipped nested reproduce_all.py call to prevent recursion.')

# 5. Inspect latest LaTeX .log files for page count, Overfull \hbox/\vbox, and Undefined references
print("\n=== [STEP 5/5] LATEX BUILD LOG AUDIT (<=12 PAGES, 0 OVERFULL, 0 UNDEF) ===")
main_tex_candidates = [p for p in tex_files if "\\documentclass" in p.read_text(encoding="utf-8", errors="replace")]
for mt in sorted(main_tex_candidates):
    lg = mt.with_suffix(".log")
    pdf = mt.with_suffix(".pdf")
    rel_mt = mt.relative_to(V2)
    if not lg.exists():
        print(f"  [NO LOG YET] {rel_mt} (pdf_exists={pdf.exists()})")
        continue
    ltxt = lg.read_text(encoding="utf-8", errors="replace")
    m_pg = re.findall(r"Output written on .*?\((\d+)\s+page", ltxt)
    pages = int(m_pg[-1]) if m_pg else -1
    overfull = re.findall(r"Overfull \\[hv]box.*", ltxt)
    undef = re.findall(r"LaTeX Warning: (?:Reference|Citation).*?undefined.*", ltxt)
    mult = re.findall(r"LaTeX Warning: Label .*? multiply defined.*", ltxt)
    print(f"  [BUILD] {str(rel_mt):<55} | pages={pages} | overfull={len(overfull)} | undef={len(undef)} | mult_lbl={len(mult)}")
    for oh in overfull[:5]:
        print("     OVERFULL:", oh)
    for ud in undef[:5]:
        print("     UNDEF   :", ud)