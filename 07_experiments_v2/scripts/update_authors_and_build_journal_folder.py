#!/usr/bin/env python3
"""
Updates CLOUD-SQL-FINOPS authorship (Siriporn Noiumkar as 1st author, Preecha Noiumkar as 2nd/corresponding author),
adds IEEEbiographynophoto blocks, recompiles via reproduce_all.py --verify-only, and assembles a clean, standalone
journal submission directory: IEEE_TCC_JOURNAL_SUBMISSION/.
"""
import ast
import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SYNTH_P  = V2 / "07_experiments_v2/scripts/phaseE_master_synthesis_and_verifier.py"
SUB_SRC  = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PKG_DIR  = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
LTX_DIR  = PKG_DIR / "latex_source"

txt = SYNTH_P.read_text("utf-8")

# 1. Update \markboth running author header
old_mark = "{Noiumkar: CLOUD-SQL-FINOPS Multi-VM Cloud Cost Calibration and Five-Engine Empirical Benchmark}"
new_mark = "{Noiumkar and Noiumkar: CLOUD-SQL-FINOPS Multi-VM Cloud Cost Calibration and Five-Engine Empirical Benchmark}"
if old_mark in txt:
    txt = txt.replace(old_mark, new_mark)

# 2. Update \author block with Siriporn Noiumkar (1st) and Preecha Noiumkar (2nd / Corresponding)
old_author = r"""\author{Preecha~Noiumkar%
\IEEEcompsocitemizethanks{\IEEEcompsocthanksitem P. Noiumkar is with the Department of Information Technology, Faculty of Informatics, Mahasarakham University, Kham Riang, Kantharawichai, Maha Sarakham 44150, Thailand. E-mail: preecha.n@msu.ac.th.}%"""

new_author = r"""\author{Siriporn~Noiumkar and Preecha~Noiumkar%
\IEEEcompsocitemizethanks{\IEEEcompsocthanksitem S.~Noiumkar is with the Department of New Media, Faculty of Informatics, Mahasarakham University, Kham Riang, Kantharawichai, Maha Sarakham 44150, Thailand. E-mail: siriporn.p@msu.ac.th (ORCID: 0009-0006-8444-7177).%
\IEEEcompsocthanksitem P.~Noiumkar (Corresponding author) is with the Department of Information Technology, Faculty of Informatics, Mahasarakham University, Kham Riang, Kantharawichai, Maha Sarakham 44150, Thailand. E-mail: preecha.n@msu.ac.th.}%"""

if old_author in txt:
    txt = txt.replace(old_author, new_author)
elif "Siriporn~Noiumkar and Preecha~Noiumkar" not in txt:
    raise AssertionError("Could not match \\author block in phaseE_master_synthesis_and_verifier.py")

# 3. Update Declarations & append IEEEbiographynophoto blocks
old_tail = r"""\textbf{Competing Interests:} The author declares no competing financial or non-financial interests.\\
\textbf{Funding:} This research project was financially supported by Mahasarakham University.\\
\textbf{Author Contributions:} P.~Noiumkar conceived the taxonomy and quantized FinOps model, executed the local and multi-VM cloud experiments, performed the statistical and audit analyses, and wrote the manuscript.\\
\textbf{Acknowledgments:} The author thanks the Faculty of Informatics, Mahasarakham University, for laboratory and cloud computing support.

\bibliographystyle{IEEEtran}
\bibliography{references}

\end{document}"""

new_tail = r"""\textbf{Competing Interests:} The authors declare no competing financial or non-financial interests.\\
\textbf{Funding:} This research project was financially supported by Mahasarakham University.\\
\textbf{Author Contributions:} S.~Noiumkar contributed to conceptualizing the analytical evaluation framework, visual communication synthesis, statistical validation design, and manuscript drafting and revision. P.~Noiumkar conceived the two-dimensional taxonomy and quantized FinOps model, executed the local and multi-VM cloud experiments, performed server-side billing audit reconciliation, and co-wrote the manuscript. Both authors read and approved the final manuscript.\\
\textbf{Acknowledgments:} The authors thank the Faculty of Informatics, Mahasarakham University, for laboratory and cloud computing support.

\bibliographystyle{IEEEtran}
\bibliography{references}

\begin{IEEEbiographynophoto}{Siriporn Noiumkar}
is an Assistant Professor in the Department of New Media, Faculty of Informatics, Mahasarakham University, Maha Sarakham, Thailand. Her research interests include 3D character animation and retargeting, optical and markerless motion capture systems, spatio-temporal graph neural networks for 3D skeletal restoration and gesture recognition, visual communication, and real-time virtual/\allowbreak extended reality (VR/XR) interactive media (ORCID: 0009-\allowbreak 0006-\allowbreak 8444-\allowbreak 7177).
\end{IEEEbiographynophoto}

\begin{IEEEbiographynophoto}{Preecha Noiumkar}
is a faculty member in the Department of Information Technology, Faculty of Informatics, Mahasarakham University, Maha Sarakham, Thailand. His research interests include cloud computing, Cloud FinOps, database management systems, high-volume analytical data engineering, virtualized block-storage systems, and reproducible cloud benchmarking.
\end{IEEEbiographynophoto}

\end{document}"""

if old_tail in txt:
    txt = txt.replace(old_tail, new_tail)
elif r"\begin{IEEEbiographynophoto}{Siriporn Noiumkar}" not in txt:
    raise AssertionError("Could not match Declarations/end-of-document block in phaseE_master_synthesis_and_verifier.py")

ast.parse(txt, filename=str(SYNTH_P))
SYNTH_P.write_text(txt, encoding="utf-8", newline="\n")
print("[1/4] Updated phaseE_master_synthesis_and_verifier.py with 2 authors & IEEE biographies.")

# Re-run full verification and LaTeX compilation
r_rep = subprocess.run([sys.executable, str(V2 / "reproduce_all.py"), "--verify-only"], cwd=str(V2))
if r_rep.returncode != 0:
    sys.exit(r_rep.returncode)

# Update CITATION.cff and README.md author attribution
cff_txt = """cff-version: 1.2.0
message: "If you use CLOUD-SQL-FINOPS datasets, orchestration scripts, or FinOps models, please cite this work."
title: "CLOUD-SQL-FINOPS: Calibrating Local-to-Cloud Cost-Performance, Block-Storage Virtualization, and Quantized FinOps Across Five Open-Source Database Engines Up to 10^8 Rows"
version: "2.1.0"
date-released: "2026-12-17"
url: "https://github.com/preecha-msu/CLOUD-SQL-FINOPS"
repository-code: "https://github.com/preecha-msu/CLOUD-SQL-FINOPS"
license: MIT
authors:
  - family-names: "Noiumkar"
    given-names: "Siriporn"
    affiliation: "Department of New Media, Faculty of Informatics, Mahasarakham University, Thailand"
    email: "siriporn.p@msu.ac.th"
    orcid: "https://orcid.org/0009-0006-8444-7177"
  - family-names: "Noiumkar"
    given-names: "Preecha"
    affiliation: "Department of Information Technology, Faculty of Informatics, Mahasarakham University, Thailand"
    email: "preecha.n@msu.ac.th"
keywords:
  - cloud-finops
  - cloud-database-benchmark
  - postgresql
  - mysql
  - mariadb
  - clickhouse
  - duckdb
  - google-compute-engine
"""
(V2 / "CITATION.cff").write_text(cff_txt, encoding="utf-8", newline="\n")

readme_p = V2 / "README.md"
rm_txt = readme_p.read_text("utf-8")
if "Siriporn Noiumkar" not in rm_txt:
    rm_txt = rm_txt.replace(
        "> **CLOUD-SQL-FINOPS: Calibrating Local-to-Cloud Cost-Performance, Block-Storage Virtualization, and Quantized FinOps Across Five Open-Source Database Engines Up to $10^8$ Rows**",
        "> **CLOUD-SQL-FINOPS: Calibrating Local-to-Cloud Cost-Performance, Block-Storage Virtualization, and Quantized FinOps Across Five Open-Source Database Engines Up to $10^8$ Rows**  \n"
        "> *Authors:* **Siriporn Noiumkar** (ORCID: `0009-0006-8444-7177`) and **Preecha Noiumkar** *(Corresponding Author)*, Faculty of Informatics, Mahasarakham University"
    )
    readme_p.write_text(rm_txt, encoding="utf-8", newline="\n")

# Ensure IEEE_TCC_JOURNAL_SUBMISSION/ is listed in .gitignore so private submission forms stay local
gi_p = V2 / ".gitignore"
gi_txt = gi_p.read_text("utf-8")
if "IEEE_TCC_JOURNAL_SUBMISSION/" not in gi_txt:
    gi_p.write_text(gi_txt.rstrip() + "\n\n# Dedicated local journal submission folder\nIEEE_TCC_JOURNAL_SUBMISSION/\n", encoding="utf-8", newline="\n")

# 4. Build clean standalone journal submission folder: IEEE_TCC_JOURNAL_SUBMISSION
if PKG_DIR.exists():
    shutil.rmtree(PKG_DIR)
(LTX_DIR / "tables").mkdir(parents=True, exist_ok=True)
(LTX_DIR / "figures").mkdir(parents=True, exist_ok=True)

# Copy compiled PDF and verification manifest
shutil.copy2(SUB_SRC / "main.pdf", PKG_DIR / "CLOUD-SQL-FINOPS_Manuscript.pdf")
shutil.copy2(SUB_SRC / "artifact_verification_manifest.json", PKG_DIR / "artifact_verification_manifest.json")

# Copy clean LaTeX sources (zero .aux/.log/.out/.blg clutter)
core_ltx_files = ["main.tex", "finops_v2_verified_macros.tex", "references.bib", "main.bbl"]
for fname in core_ltx_files:
    shutil.copy2(SUB_SRC / fname, LTX_DIR / fname)
for tp in sorted((SUB_SRC / "tables").glob("tab*.tex")):
    shutil.copy2(tp, LTX_DIR / "tables" / tp.name)
for fp in sorted((SUB_SRC / "figures").glob("fig*.pdf")):
    shutil.copy2(fp, LTX_DIR / "figures" / fp.name)

# Build clean LaTeX source ZIP inside IEEE_TCC_JOURNAL_SUBMISSION (for ScholarOne / Overleaf upload)
zip_ltx = PKG_DIR / "IEEE_TCC_LaTeX_Source_Package.zip"
with zipfile.ZipFile(zip_ltx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for p in sorted(LTX_DIR.rglob("*")):
        if p.is_file():
            zf.write(p, p.relative_to(LTX_DIR))

# Write updated 2-author Cover Letter
cover_2auth = """Dear Editor-in-Chief and Associate Editors,
IEEE Transactions on Cloud Computing

Please consider our manuscript titled "CLOUD-SQL-FINOPS: Calibrating Local-to-Cloud Cost-Performance, Block-Storage Virtualization, and Quantized FinOps Across Five Open-Source Database Engines Up to 10^8 Rows" by Siriporn Noiumkar and Preecha Noiumkar for publication as a Regular Paper in the IEEE Transactions on Cloud Computing.

Grounded in 5,384 SHA-256-verified executions across 36 telemetry datasets reconciled against server-side Google Compute Engine (GCE) Cloud Audit Logs, this manuscript contributes:
1. A two-dimensional refactoring-to-FinOps taxonomy coupled with a dimensionally consistent, quantized GCE billing model (60s VM floor, 10-GiB standalone Persistent Disk floor vs. M-table shared pools, resize migration cost C_mig, archival break-even horizon H_arch*, and critical monthly overwrite frequency f_crit*).
2. Empirical local-to-cloud calibration thresholds demonstrating that separating cold-container startup overhead from warm in-process execution reduces median speedup-calibration error from 14.9%-23.6% at 500K rows to 5.9%-7.6% (within-scale Spearman rho_s > 0.97) at 10M rows.
3. Multi-VM (e2-standard-8, n2-standard-8, n2d-standard-8), two-zone (asia-southeast1-b and asia-southeast1-c), and three-tier cloud block-storage (pd-balanced, pd-ssd, Local NVMe) evaluations across PostgreSQL 17.12, MySQL 8.4.9, MariaDB 12.3.4, ClickHouse 24.8.14.39, and DuckDB 2.0.0 up to 10^8 continuous end-to-end rows, alongside checksum-verified 60M-row TPC-H SF=10 and 10M-row ClickBench-derived workloads.
4. Fair 1,000-row batched (M1) and full-DDL (M4) baselines, EXPLAIN optimizer forensics, and a single-command reproducibility suite (reproduce_all.py) released under the MIT License at https://github.com/preecha-msu/CLOUD-SQL-FINOPS.

This manuscript is original, has not been published previously, and is not under consideration elsewhere. Both authors have approved the manuscript and declare no competing interests.

Sincerely,
Siriporn Noiumkar (First Author)
Assistant Professor, Department of New Media, Faculty of Informatics
Mahasarakham University, Maha Sarakham 44150, Thailand
E-mail: siriporn.p@msu.ac.th | ORCID: 0009-0006-8444-7177

Preecha Noiumkar (Corresponding Author)
Department of Information Technology, Faculty of Informatics
Mahasarakham University, Maha Sarakham 44150, Thailand
E-mail: preecha.n@msu.ac.th
"""
(PKG_DIR / "Cover_Letter_IEEE_TCC.txt").write_text(cover_2auth, encoding="utf-8", newline="\n")
(V2 / "08_analysis_and_manuscript_v2/Cover_Letter_IEEE_TCC.txt").write_text(cover_2auth, encoding="utf-8", newline="\n")

# Write ready-to-paste ScholarOne Metadata Cheat Sheet (Plain-Text Title, Abstract, Keywords, Authors, Artifact Note)
meta_txt = """================================================================================
IEEE TRANSACTIONS ON CLOUD COMPUTING (SCHOLARONE MANUSCRIPTS) SUBMISSION SHEET
================================================================================

[1. MANUSCRIPT TITLE]
CLOUD-SQL-FINOPS: Calibrating Local-to-Cloud Cost-Performance, Block-Storage Virtualization, and Quantized FinOps Across Five Open-Source Database Engines Up to 10^8 Rows

[2. AUTHORS & AFFILIATIONS (IN ORDER)]
Author 1 (First Author):
  - Prefix / Title : Asst. Prof. (or Dr.)
  - First Name     : Siriporn
  - Last Name      : Noiumkar
  - E-mail         : siriporn.p@msu.ac.th
  - ORCID          : 0009-0006-8444-7177
  - Department     : Department of New Media, Faculty of Informatics
  - Institution    : Mahasarakham University
  - City / Postcode: Kham Riang, Kantharawichai, Maha Sarakham 44150
  - Country        : Thailand

Author 2 (Corresponding Author):
  - First Name     : Preecha
  - Last Name      : Noiumkar
  - E-mail         : preecha.n@msu.ac.th
  - Corresponding  : YES
  - Department     : Department of Information Technology, Faculty of Informatics
  - Institution    : Mahasarakham University
  - City / Postcode: Kham Riang, Kantharawichai, Maha Sarakham 44150
  - Country        : Thailand

[3. PLAIN-TEXT ABSTRACT (Ready to paste into ScholarOne Abstract box — LaTeX macros stripped)]
Migrating enterprise relational and analytical data pipelines (10^5 to 10^8 rows) onto public Infrastructure-as-a-Service (IaaS) clouds requires calibrating how procedural-to-set SQL refactorings interact with virtualized block-storage IOPS, multi-family virtual machine (VM) pricing, availability-zone variance, and quantized cloud billing floors. Although open-source database engines eliminate per-core software licensing fees, local workstation benchmarks often mispredict cloud operational expenditure (FinOps) because container cold starts, hypervisor I/O translation, per-volume 10 GiB persistent-disk minimums, and 60 s VM billing floors distort small-scale extrapolations. Following Design Science Research and Nickerson et al.'s iterative taxonomy methodology, we present CLOUD-SQL-FINOPS, a two-dimensional empirical framework evaluating 5 digest-pinned open-source engines—PostgreSQL 17.12, MySQL 8.4.9, MariaDB 12.3.4, ClickHouse 24.8.14.39, and DuckDB 2.0.0—across seven refactoring modules (M1-M7), continuous four-stage end-to-end pipelines up to 10^8 rows, checksum-verified TPC-H (SF=1 and SF=10, 60M rows), ClickBench-derived 10M-row web analytics, and multi-client concurrency (C in {1, 4, 8}) across a local workstation and four Google Compute Engine (GCE) VM configurations (e2-standard-8, n2-standard-8, and n2d-standard-8 across two availability zones and three storage tiers: pd-balanced, pd-ssd, Local NVMe). Across 5,384 SHA-256-verified executions reconciled against server-side GCE Cloud Audit Logs, within-scale rank correlation between local and cloud testbeds rises from rho_s = 0.6290-0.6531 at 500K rows (median speedup calibration error E_cal = 14.9%-23.6%) to rho_s = 0.9711-0.9739 at 10M rows (E_cal = 5.9%-7.6%). Fair full-DDL ablations (including primary/secondary index rebuilds and ANALYZE against 50K/tx chunked DML under stock and 4 GiB logs) reveal that CTAS accelerates PostgreSQL 17.12 by 4.22x-4.65x across 1%-20% dirty rates, whereas MySQL 8.4.9 clustered B+Tree rebuilds cross over only above 5% dirty rows. Across two-zone 10^8-row continuous end-to-end runs, DuckDB (60.13 s) and ClickHouse (262.66 s) substantially reduce cloud compute duration relative to PostgreSQL (427.67 s), MySQL (1,787.48 s), and MariaDB (10,275.33 s), while quantized FinOps modeling shows that standalone 10 GiB disk floors mask single-table compression until M >= 20 tables share an elastic warehouse pool (4.06x-5.61x compression on 60M-row TPC-H lineitem).

[4. KEYWORDS]
Cloud FinOps, cloud database benchmarking, local-to-cloud cost calibration, IaaS performance variability, block-storage virtualization, write amplification, vectorized columnar vs. row-store execution

[5. FUNDING & OPEN ARTIFACT STATEMENT]
Funding Agency : Mahasarakham University
Repository URL : https://github.com/preecha-msu/CLOUD-SQL-FINOPS
Artifact Note  : Publicly archived under the MIT License containing all @sha256-pinned container manifests, 36 verified raw telemetry CSV files (5,384 executions), server-side GCE Cloud Audit billing logs, and a single-command reproduction entry point (python reproduce_all.py --verify-only).

[6. FILES INCLUDED IN THIS SUBMISSION FOLDER]
1. CLOUD-SQL-FINOPS_Manuscript.pdf      -> Compiled main manuscript PDF (with both authors & biographies)
2. IEEE_TCC_LaTeX_Source_Package.zip    -> Complete LaTeX source archive (preserving tables/ & figures/ folders)
3. latex_source/                        -> Unpacked clean LaTeX source files (main.tex, .bib, .bbl, tables/, figures/)
4. Cover_Letter_IEEE_TCC.txt            -> Editorial cover letter signed by both authors
5. artifact_verification_manifest.json  -> SHA-256 dataset & artifact verification manifest
"""
(PKG_DIR / "ScholarOne_Form_Metadata.txt").write_text(meta_txt, encoding="utf-8", newline="\n")

print("\n======================================================================")
print(f"[DEDICATED JOURNAL FOLDER CREATED] {PKG_DIR}")
for item in sorted(PKG_DIR.rglob("*")):
    if item.is_file():
        rel_p = item.relative_to(PKG_DIR)
        kb = item.stat().st_size / 1024.0
        sha = hashlib.sha256(item.read_bytes()).hexdigest()[:12]
        print(f"  {str(rel_p):<55} | {kb:8.1f} KB | sha256:{sha}")
print("======================================================================")