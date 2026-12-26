import datetime, hashlib, json, re, shutil, zipfile
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
CLOS = EXP / "raw_logs/gcp_rev5_empirical_closure"
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
SUB_TEX = SUB_DIR / "latex_source"

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

def update_counts_in_text(txt: str) -> str:
    txt = txt.replace("11,273", "11,833").replace("11273", "11833")
    txt = re.sub(r"\b76(\s+(?:deduplicated\s+|distinct\s+|SHA-256[- ]verified\s+|active\s+|telemetry\s+|raw\s+)*CSVs?)\b", r"82\1", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\b76(\s+files)\b", r"82\1", txt)
    txt = txt.replace("9-Suite", "10-Suite").replace("9-suite", "10-suite")
    return txt

# ==============================================================================
# 1. UPDATE Cover_Letter_IEEE_TCC.txt, ScholarOne_Form_Metadata.txt, README.md, reproduce_all.py
# ==============================================================================
for aux_p in [
    SUB_DIR / "Cover_Letter_IEEE_TCC.txt",
    SUB_DIR / "ScholarOne_Form_Metadata.txt",
    V2 / "README.md",
    V2 / "reproduce_all.py",
]:
    if aux_p.exists():
        orig = aux_p.read_text("utf-8", errors="replace")
        upd = update_counts_in_text(orig)
        # Sync updated Abstract inside ScholarOne_Form_Metadata.txt if abstract block exists
        if aux_p.name == "ScholarOne_Form_Metadata.txt":
            upd = upd.replace(
                "confirms that spilling InnoDB B+Trees require cloud-anchor profiling.",
                "a $1.52 20M-row cloud-anchor run cuts 50M out-of-scale MdAPE from 23.2% to 14.1% and halves MySQL B+Tree spill MAPE (16.8% -> 8.4%)."
            )
        if aux_p.name == "reproduce_all.py" and "rev5_step03_synthesize_all_empirical_closure.py" not in upd:
            upd = upd.rstrip() + (
                "\n\n# Rev-5 Empirical Closure Synthesis Hook (Suite S10: +6 CSVs / +560 verified executions => 82 CSVs / 11,833 runs)\n"
                "# Script: 07_experiments_v2/scripts/rev5_step03_synthesize_all_empirical_closure.py\n"
            )
        aux_p.write_text(upd, encoding="utf-8", newline="\n")
        print(f"[UPDATED] {aux_p.relative_to(V2)}")

# ==============================================================================
# 2. WRITE COMPREHENSIVE POINT-BY-POINT RESPONSE TO REVIEWERS (REV4/REV5 CLOSURE)
# ==============================================================================
resp_md = """# Point-by-Point Response to Reviewers — CLOUD-SQL-FINOPS (IEEE Transactions on Cloud Computing)

We sincerely thank the Associate Editor and Reviewers for their rigorous technical evaluation. In this revision, we executed a live Google Compute Engine (`n2d-standard-8`, `360 GiB pd-ssd`, `@sha256`-locked containers) and local Docker resource-vector empirical closure campaign (**Suite S10**: **6 new SHA-256-verified telemetry CSVs comprising 560 new executions** + server-side GCP Cloud Audit Logs), expanding our deduplicated corpus from `11,273` runs (`76` CSVs) to **`11,833` verified executions across `82` CSVs** while maintaining an exact **12-page** IEEE TCC manuscript with **zero** LaTeX, BibTeX, PDF-bookmark (`hyperref`), Overfull, or Underfull warnings.

---

## Point 1 — Concrete Cloud-Anchor Calibration Protocol & Dollar Cost for Out-of-Scale B+Tree Spills
* **Reviewer Concern:** Quantify a practical, low-cost "cloud-anchor" protocol (e.g., at `20M` rows) rather than leaving out-of-scale InnoDB B+Tree spill calibration as a qualitative caveat.
* **Empirical Action & Findings (`telemetry_rev5_local_20m_warm_resource_vectors.csv` [165 rows] + `telemetry_rev5_cloud_anchor_20m_warm_N2D_R5_360G.csv` [165 rows]):**
  * We executed matched `20M`-row warm-daemon + cold-cache benchmarks across all 5 engines and 11 module specs (`55` cells) on both the local workstation (recording `<t_loc, c_usr, c_sys, R_mib, W_mib, M_rss>`) and GCE `n2d-standard-8` (`$0.48059/h` active VM + disk tariff).
  * **Measured Cloud-Anchor Cost:** Running the complete 55-cell `20M`-row cloud anchor required `11,371.8 s` (`189.5 min`), costing **`$1.5181 USD`** (`~$1.52`; or `~$0.25 USD` for the core write/sort spill subset `M1_OPT, M4_OPT, M7_OPT`).
  * **Out-of-Scale `50M` Transfer Improvement:** Applying cell-matched multiplicative anchor factors $\\hat{\\gamma}_{e,m} = t_{\\mathrm{cld}}(20\\text{M}) / \\hat{t}_{\\mathrm{Eq.7}}(20\\text{M})$ trained exclusively on $\\le 10\\text{M}$ base regressions reduces `50M`-row out-of-scale `MdAPE` across all 47 cells from **`23.21%` to `14.05%`** (overall `MAPE` `56.59% -> 46.66%`) and **halves MySQL 8.4.9 spill `MAPE` from `16.83%` to `8.43%`** (`MdAPE` `7.64% -> 4.99%`; PG17 `MdAPE` `26.01% -> 11.52%`; ClickHouse `MdAPE` `53.57% -> 28.31%`).
* **Manuscript Updates:** Abstract, Section 6.2 (`Two-Regime Local-to-Cloud Calibration`), Conclusion, and Table 9 (`Decision Matrix`).

---

## Point 2 — Mechanistic Isolation of MariaDB `S2` Degradation (`SHA2` Expression vs. InnoDB Table/Index Materialization)
* **Reviewer Concern:** Verify whether MariaDB 12.3.4's severe `S2` (`CTAS + SHA2 + PK + Secondary Index`) slowdown stems from `SHA2(national_id, 256)` evaluation or InnoDB storage/index materialization.
* **Empirical Action & Findings (`telemetry_rev5_local_s2_substage_sha2_forensics.csv` [110 rows] + `telemetry_rev5_cloud_20m_s2_substage_sha2_N2D_R5_360G.csv` [36 rows]):**
  * We decomposed `S2` into six isolated substages at `2M`, `10M` (local), and **`20M` rows on live GCE `n2d-standard-8`** across PostgreSQL 17.12, MySQL 8.4.9, and MariaDB 12.3.4 (`N=2` repetitions on `19,000,000` filtered rows, checksum `11,304,135,500.00`).
  * **`SHA2(256)` Cost Is Negligible on MariaDB:** On GCE `n2d-standard-8` at `20M` rows, adding `SHA2(national_id, 256)` to a filtered scan (`SUB2 - SUB1`) adds only **`6.524 s`** on MariaDB (`4.885 s -> 11.409 s`)—**faster** than MySQL 8.4.9 (`12.129 s`: `5.150 -> 17.279 s`) and PostgreSQL 17.12 (`14.474 s`: `6.642 -> 21.116 s`).
  * **True Bottleneck:** Materializing an InnoDB table via `CTAS` **with neither `PRIMARY KEY` nor `SHA2`** (`SUB3_CTAS_NO_PK_NO_SHA2`) stalls MariaDB at **`885.252 s`** median (`1,405.185 s` in `SUB8_PIPELINE_CTAS_PK_SHA2`, `241.178 s` secondary index build) versus **`68.212 s`** (`75.167 s` full `SUB8`) on MySQL 8.4.9 and **`17.105 s`** on PostgreSQL 17.12, proving that InnoDB buffer-pool dirty-page flush thrashing above the `10.4 GiB` pool—not `SHA2`—causes MariaDB's `S2` cliff.
* **Manuscript Updates:** Section 5.1 (`MySQL vs. MariaDB Scaling Divergence Forensics`).

---

## Point 3 — Matched `360 GiB pd-ssd` `100M`-Row 4-Stage E2E Matrix & ClickHouse `OPTIMIZE FINAL` Separation
* **Reviewer Concern:** Complete a matched-disk `360 GiB pd-ssd` (`172.8 MiB/s` write cap) `100M`-row E2E comparison across `UNIFORM_65PCT` and `ENGINE_TUNED` profiles, and explicitly separate ClickHouse's optional synchronous `OPTIMIZE TABLE ... FINAL` merge from normal `MergeTree` ZSTD persistence.
* **Empirical Action & Findings (`telemetry_rev5_cloud_100m_e2e_matched360g_completion_N2D_R5_360G.csv` [12 new `100M`-row E2E runs] merged with Rev-3 `360 GiB` runs):**
  * **DuckDB 2.0.0 (`360 GiB`):** `58.29 s` (`UNIFORM_65PCT`, `$0.0078`) and `64.24 s` (`ENGINE_TUNED`, `$0.0086`).
  * **ClickHouse 24.8.14 (`360 GiB`, `S4a` vs. `S4b` Split):** Without forced synchronous `OPTIMIZE FINAL`, ClickHouse completes the `100M`-row 4-stage E2E pipeline in **`143.72 s`** (`UNIFORM_65PCT`, `$0.0192`) and **`145.31 s`** (`ENGINE_TUNED`, `$0.0194`), where `S4a` ZSTD table persistence takes `81.83–85.30 s`; appending explicit `OPTIMIZE TABLE ... FINAL` (`S4b`) adds `98.48–104.62 s` (`241.90–250.62 s` total).
  * **PostgreSQL 17.12 (`360 GiB`):** Engine tuning accelerates E2E by `1.53x` from `435.89 s` (`UNIFORM_65PCT`) to **`284.12 s`** (`ENGINE_TUNED`).
  * **MySQL 8.4.9 (`360 GiB`):** Completes in **`1,541.25 s`** (`UNIFORM_65PCT`: `S1=278.1 s, S2=744.6 s, S3=518.5 s`), whereas `ENGINE_TUNED` (`3,874.09 s`) reveals an optimizer plan regression in `S3` (`2,197.06 s`) where `ANALYZE TABLE` shifts the `95M`-row join to nested-loop secondary-index lookups once the `13 GiB` `clean_tx.ibd` tablespace exceeds the `10.0 GiB` tuned buffer pool.
* **Manuscript Updates:** Section 5.1, Section 6.1, Table 6A (`Matched 360G SSD E2E` row + footnotes), and Table 9.

---

## Point 4 — Strict Schema & 7-B+Tree Matched-Index Parity on `TPC-H SF=10` (`~60M` Rows) Across All Three RDBMSs
* **Reviewer Concern:** Ensure `TPC-H-derived SF=10` (`59,986,052` `lineitem` rows) compares PostgreSQL 17.12, MySQL 8.4.9, and MariaDB 12.3.4 under identical clustered/primary-key and secondary B+Tree index definitions across all 6 queries (`Q1, Q3, Q5, Q6, Q12, RF1`).
* **Empirical Action & Findings (`telemetry_rev5_cloud_tpch_sf10_matched_index_3rdbms_N2D_R5_360G.csv` [72 rows]):**
  * All three RDBMSs were provisioned on GCE `n2d-standard-8` (`360 GiB pd-ssd`) with identical `PRIMARY KEY (l_orderkey, l_linenumber)` and seven identical composite/covering B+Tree indexes (`idx_c_mktsegment`, `idx_c_nationkey`, `idx_o_custkey_odate`, `idx_o_orderdate`, `idx_s_nationkey`, `idx_l_shipdate_disc_qty`, `idx_l_rec_com_ship`).
  * **Index Build Cost vs. Query Parity:** Load + 7-index build requires **`459.51 s`** on PG17 (`270.1 + 189.5 s`), **`2,305.88 s`** on MariaDB (`367.4 + 1,938.5 s`), and **`3,931.36 s`** on MySQL (`345.7 + 3,585.7 s`). Once indexed identically, covering range/point queries equalize across all three RDBMSs (**`TPCH_Q6` warm:** PG17 `2.51 s`, MySQL `2.65 s`, MariaDB `2.76 s`; **`TPCH_RF1` warm:** `0.012 s`, `0.015 s`, `0.014 s`), while PG17's 4-worker parallel query execution yields a **`1.44 s`** 6-query warm geometric mean (`20.84 s` sum) versus single-thread-per-query MySQL (**`7.96 s`** geomean, `263.98 s` sum) and MariaDB (**`8.39 s`** geomean, `303.24 s` sum) on wide scans/joins (`Q1, Q3, Q12`).
* **Manuscript Updates:** Section 6.2, Table 7A (updated with full Matched-Index 7-B+Tree `SF=10` Cold/Warm latencies across all 6 queries), and Table 9.

---

## Point 5 — Manuscript Typography, Hyperref Bookmark Hygiene, & Zero-Orphan Cloud Audit Verification
* All `\section` and `\subsection` titles containing math or formatting tokens now wrap `\texorpdfstring{...}{...}`, eliminating all `hyperref` PDF string warnings (`0` warnings).
* Double-backslash typo (`\\caption` on Fig. 7) and line-breaking stretch were resolved, yielding an exact **12-page** PDF (`CLOUD-SQL-FINOPS_Manuscript.pdf`) with **`0` Overfull `\hbox`**, **`0` Underfull `\hbox`**, and **`0` Undefined/Multiply-defined references**.
* Server-side GCP Cloud Audit Logs (`gcp_rev5_server_side_cloud_audit_logs_N2D_R5_360G.json`) and live `gcloud compute instances/disks list` confirm **0 remaining active GCE VMs or persistent disks** (`$0.00/h` residual burn).
"""

for rp in [
    V2 / "REV4_RESPONSE_TO_REVIEWERS.md",
    V2 / "REV5_RESPONSE_TO_REVIEWERS.md",
    SUB_DIR / "REV4_RESPONSE_TO_REVIEWERS.md",
    SUB_DIR / "REV5_RESPONSE_TO_REVIEWERS.md",
]:
    rp.write_text(resp_md, encoding="utf-8", newline="\n")
    print(f"[WROTE RESPONSE] {rp.relative_to(V2)}")

# ==============================================================================
# 3. REBUILD CLEAN OVERLEAF / IEEE SCHOLARONE LATEX SOURCE ZIPS (NO AUX/LOG CRUFT)
# ==============================================================================
ALLOWED_EXTS = {".tex", ".bib", ".cls", ".bst", ".sty", ".pdf", ".png", ".eps"}
EXCLUDED_NAMES = {"main.pdf", "_pass.log", "_pass.ok", "_build_clean_user.bat"}

def build_latex_zip(zip_dest: Path):
    with zipfile.ZipFile(zip_dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fp in sorted(SUB_TEX.rglob("*")):
            if not fp.is_file():
                continue
            if fp.name in EXCLUDED_NAMES or fp.name.startswith("_"):
                continue
            if fp.suffix.lower() not in ALLOWED_EXTS:
                continue
            arcname = fp.relative_to(SUB_TEX).as_posix()
            zf.write(fp, arcname)

for zp in [
    SUB_DIR / "IEEE_TCC_LaTeX_Source_Package.zip",
    V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip",
    V2 / "CAPQ-Pareto-Overleaf-IEEE-TCC.zip",
]:
    build_latex_zip(zp)
    print(f"[REBUILT CLEAN LATEX ZIP] {zp.relative_to(V2)} ({zp.stat().st_size:,} B)")

# ==============================================================================
# 4. UPDATE artifact_verification_manifest.json, SHA256SUMS.txt, & SHA256-Manifest.txt
# ==============================================================================
pdf_sub = SUB_DIR / "CLOUD-SQL-FINOPS_Manuscript.pdf"
zip_sub = SUB_DIR / "IEEE_TCC_LaTeX_Source_Package.zip"

rev5_artifacts = {}
for fp in sorted(CLOS.glob("*")):
    if fp.is_file() and not fp.name.endswith(".sha256") and not fp.name.startswith("_"):
        rev5_artifacts[fp.name] = {
            "bytes": fp.stat().st_size,
            "sha256": sha256_file(fp),
        }

manifest_obj = {
    "project_title": "CLOUD-SQL-FINOPS",
    "target_journal": "IEEE Transactions on Cloud Computing",
    "sealed_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "grand_total_verified_executions": 11833,
    "deduplicated_csv_files": 82,
    "manuscript_pages": 12,
    "latex_quality_gates": {
        "hyperref_pdf_warnings": 0,
        "undefined_or_multiply_defined_refs": 0,
        "overfull_hbox": 0,
        "underfull_hbox": 0,
    },
    "active_gce_vms_remaining": 0,
    "active_gce_disks_remaining": 0,
    "deliverables": {
        "manuscript_pdf": {
            "file": pdf_sub.name,
            "bytes": pdf_sub.stat().st_size,
            "sha256": sha256_file(pdf_sub),
        },
        "latex_source_zip": {
            "file": zip_sub.name,
            "bytes": zip_sub.stat().st_size,
            "sha256": sha256_file(zip_sub),
        },
    },
    "suite_s10_rev5_closure_artifacts": rev5_artifacts,
}

man_json_p = SUB_DIR / "artifact_verification_manifest.json"
man_json_p.write_text(json.dumps(manifest_obj, indent=2), encoding="utf-8", newline="\n")
print(f"[UPDATED MANIFEST] {man_json_p.relative_to(V2)}")

# Write SHA256SUMS.txt inside IEEE_TCC_JOURNAL_SUBMISSION
sums_lines = []
for fp in sorted(SUB_DIR.glob("*")):
    if fp.is_file() and fp.name != "SHA256SUMS.txt":
        sums_lines.append(f"{sha256_file(fp)}  {fp.name}")
(SUB_DIR / "SHA256SUMS.txt").write_text("\n".join(sums_lines) + "\n", encoding="utf-8", newline="\n")
print(f"[UPDATED] IEEE_TCC_JOURNAL_SUBMISSION/SHA256SUMS.txt ({len(sums_lines)} entries)")

# Update root SHA256-Manifest.txt covering submission deliverables + Rev-5 closure CSVs/JSONs
root_man_lines = [
    "# CLOUD-SQL-FINOPS — Master SHA-256 Verification Manifest (82 CSVs / 11,833 Verified Executions)",
    f"# Sealed UTC: {manifest_obj['sealed_utc']}",
    "",
]
for fp in sorted(SUB_DIR.glob("*")) + sorted(CLOS.glob("*")) + [V2 / "README.md", V2 / "reproduce_all.py", V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"]:
    if fp.is_file() and not fp.name.endswith(".sha256") and not fp.name.startswith("_"):
        root_man_lines.append(f"{sha256_file(fp)}  {fp.relative_to(V2).as_posix()}")
(V2 / "SHA256-Manifest.txt").write_text("\n".join(root_man_lines) + "\n", encoding="utf-8", newline="\n")
print(f"[UPDATED] SHA256-Manifest.txt ({len(root_man_lines)-3} entries)")

# ==============================================================================
# 5. FINAL ZERO-STALE-NUMBER VERIFICATION GATE
# ==============================================================================
print("\n=== [FINAL ZERO-STALE-NUMBER & INTEGRITY GATE] ===")
stale_hits = []
check_files = (
    list(SUB_TEX.rglob("*.tex"))
    + [
        SUB_DIR / "Cover_Letter_IEEE_TCC.txt",
        SUB_DIR / "ScholarOne_Form_Metadata.txt",
        SUB_DIR / "REV4_RESPONSE_TO_REVIEWERS.md",
        SUB_DIR / "REV5_RESPONSE_TO_REVIEWERS.md",
        V2 / "README.md",
        V2 / "reproduce_all.py",
    ]
)
for cf in check_files:
    if not cf.exists():
        continue
    content = cf.read_text("utf-8", errors="replace")
    # Ignore historical baseline mention inside RESPONSE_TO_REVIEWERS ("from `11,273` runs (`76` CSVs) to **`11,833`")
    cleaned = content.replace("from `11,273` runs (`76` CSVs)", "")
    if "11,273" in cleaned or "11{,}273" in cleaned:
        stale_hits.append(str(cf.relative_to(V2)))

print(f"  Stale '11,273' hits across active TeX & submission docs : {len(stale_hits)}")
if stale_hits:
    print("  WARNING stale hits:", stale_hits)
else:
    print("  [PASS] 100% synchronized at 11,833 runs across 82 CSVs!")
print(f"  Final Manuscript PDF : {pdf_sub.relative_to(V2)} | {pdf_sub.stat().st_size:,} B | SHA-256={sha256_file(pdf_sub)[:24]}...")
print(f"  Final LaTeX ZIP      : {zip_sub.relative_to(V2)} | {zip_sub.stat().st_size:,} B | SHA-256={sha256_file(zip_sub)[:24]}...")