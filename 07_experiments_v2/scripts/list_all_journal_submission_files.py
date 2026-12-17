import csv, datetime, hashlib, json, re, zipfile
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ANA_DIR = V2 / "08_analysis_and_manuscript_v2"
SUB_DIR = ANA_DIR / "ieee_tcc_submission"
FIG_DIR = SUB_DIR / "figures"
TBL_DIR = SUB_DIR / "tables"

# บันทึกไฟล์ Cover_Letter_IEEE_TCC.txt ไว้คู่กับ PDF และ ZIP หากยังไม่มีบนดิสก์
cover_fp = ANA_DIR / "Cover_Letter_IEEE_TCC.txt"
if not cover_fp.exists():
    cover_txt = """Dear Editor-in-Chief,
IEEE Transactions on Cloud Computing,

Please find enclosed our original regular paper manuscript entitled "PLSQL-FINOPS: Empirical Cost-Performance and Cross-Architecture Benchmarking of Five Open-Source Database Engines Across On-Premise and Dual-Architecture Google Cloud" for consideration for publication in IEEE Transactions on Cloud Computing.

All benchmark harnesses, Terraform configurations, raw telemetry CSVs (4,380 verified executions across PostgreSQL 17.12, MySQL 8.4.9, MariaDB 12.3, ClickHouse 24.8, and DuckDB 2.0), synthesized statistical macros, and SHA-256 manifests are publicly archived at:
https://github.com/preecha-msu/PLSQL-FINOPS (release tag v2.0.0-ieee-tcc, commit d86700e).

We confirm that this manuscript is original, has not been published previously, and is not under consideration elsewhere. This research was financially supported by Mahasarakham University, and the author declares no conflicts of interest.

Sincerely,
Preecha Noiumkar
Department of Information Technology, Faculty of Informatics, Mahasarakham University, Thailand
E-mail: preecha.n@msu.ac.th
"""
    cover_fp.write_text(cover_txt, encoding="utf-8", newline="\n")

def pdf_pages(fp: Path) -> str:
    if not fp.exists():
        return "-"
    raw = fp.read_bytes()
    cnts = [int(x) for x in re.findall(rb"/Count\s+(\d+)", raw)]
    return f"{max(cnts)} pages" if cnts else "PDF"

def csv_rows(fp: Path) -> str:
    if not fp.exists():
        return "-"
    n = max(0, sum(1 for ln in fp.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()) - 1)
    return f"{n:,} rows"

def zip_count(fp: Path) -> str:
    if not fp.exists():
        return "-"
    with zipfile.ZipFile(fp, "r") as zf:
        return f"{len(zf.namelist())} files"

def print_group(title, items):
    print(f"\n{'=' * 112}")
    print(f" {title}")
    print(f"{'=' * 112}")
    print(f"{'Status':<8} | {'Role / Description':<28} | {'Relative Path':<44} | {'Size (KB)':>9} | {'Detail':<11} | {'SHA-256'}")
    print(f"{'-' * 112}")
    ok_cnt = 0
    for role, fp, detail_fn in items:
        exists = fp.exists() and fp.is_file()
        rel = fp.relative_to(V2).as_posix() if str(fp).startswith(str(V2)) else str(fp)
        if len(rel) > 44:
            rel_disp = "..." + rel[-41:]
        else:
            rel_disp = rel
        if exists:
            ok_cnt += 1
            sz_kb = f"{fp.stat().st_size / 1024.0:,.1f}"
            sha10 = hashlib.sha256(fp.read_bytes()).hexdigest()[:10]
            det   = detail_fn(fp) if detail_fn else datetime.datetime.fromtimestamp(fp.stat().st_mtime).strftime("%m-%d %H:%M")
            st    = "[OK]"
        else:
            sz_kb, sha10, det, st = "-", "-", "MISSING", "[MISS]"
        print(f"{st:<8} | {role:<28} | {rel_disp:<44} | {sz_kb:>9} | {det:<11} | {sha10}")
    return ok_cnt, len(items)

# หมวด 1: ไฟล์หลักสำหรับอัปโหลดส่งวารสาร (ScholarOne / IEEE Author Portal & Overleaf)
g1 = [
    ("Manuscript PDF (Primary)",    ANA_DIR / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf", pdf_pages),
    ("LaTeX Source ZIP (ScholarOne)",ANA_DIR / "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip", zip_count),
    ("Cover Letter (Editor)",       ANA_DIR / "Cover_Letter_IEEE_TCC.txt", None),
    ("Root Copy: Manuscript PDF",   V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf", pdf_pages),
    ("Root Copy: Overleaf ZIP",     V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip", zip_count),
]

# หมวด 2: ต้นฉบับ LaTeX, มาโครตัวเลข, รูป Vector PDF (7 รูป) และตาราง (7 ตาราง)
g2 = [
    ("Main LaTeX Manuscript",       SUB_DIR / "main.tex", None),
    ("BibTeX References (20 refs)", SUB_DIR / "references.bib", None),
    ("Auto-Verified LaTeX Macros",  SUB_DIR / "finops_v2_verified_macros.tex", None),
]
for idx, fp in enumerate(sorted(FIG_DIR.glob("*.pdf")), 1):
    g2.append((f"Vector Figure #{idx} ({fp.stem[:11]})", fp, pdf_pages))
for idx, fp in enumerate(sorted(TBL_DIR.glob("*.tex")), 1):
    g2.append((f"LaTeX Table #{idx} ({fp.stem[:13]})", fp, None))

# หมวด 3: ไฟล์สังเคราะห์สถิติ, ใบรับรอง SHA-256 และ Metadata ของ GitHub Artifact
g3 = [
    ("Master 4,380-Run JSON Hash",  ANA_DIR / "MASTER_4380_SHA256_MANIFEST.json", None),
    ("Root SHA-256 Audit Manifest", V2 / "SHA256-Manifest.txt", None),
    ("Core 500K Wilcoxon Summary",  ANA_DIR / "summary_core500k_3envs_2160runs.csv", csv_rows),
    ("100M FinOps Pareto Summary",  ANA_DIR / "summary_100m_5engines_finops_pareto.csv", csv_rows),
    ("Concurrency 3-Env Summary",   ANA_DIR / "summary_concurrency_3envs_450runs.csv", csv_rows),
    ("GCP Billing & Spearman JSON", ANA_DIR / "gcp_billing_reconciliation.json", None),
    ("GitHub Citation Metadata",    V2 / "CITATION.cff", None),
    ("Repository Documentation",    V2 / "README.md", None),
    ("Open-Source MIT License",     V2 / "LICENSE", None),
]

# หมวด 4: ชุดข้อมูลดิบทั้ง 13 ไฟล์ (4,380 รอบรันจริง: On-Premise + Intel N2 + AMD N2D)
ONP = V2 / "07_experiments_v2/raw_logs_5engines_oss"
CLD = V2 / "07_experiments_v2/raw_logs/gcp_dual_arch"
g4 = [
    ("ONPREM | Smoke 100K",         V2 / "09_docker_5engines_parity/telemetry_smoke_5engines_72runs.csv", csv_rows),
    ("ONPREM | Core 500K",          ONP / "telemetry_onprem_core500k_5engines_720runs.csv", csv_rows),
    ("ONPREM | Multi-Scale 1M-100M",ONP / "telemetry_onprem_multiscale_5engines.csv", csv_rows),
    ("ONPREM | TPC-H SF=1",         ONP / "telemetry_onprem_tpch_sf1_5engines_150runs.csv", csv_rows),
    ("ONPREM | Concurrency C=1,4,8",ONP / "telemetry_onprem_concurrency_5engines_150runs.csv", csv_rows),
    ("GCP N2 Intel | Core 500K",    CLD / "GCE_N2_INTEL_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv", csv_rows),
    ("GCP N2 Intel | Multi-Scale",  CLD / "GCE_N2_INTEL_PDSSD/telemetry_onprem_multiscale_5engines.csv", csv_rows),
    ("GCP N2 Intel | TPC-H SF=1",   CLD / "GCE_N2_INTEL_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv", csv_rows),
    ("GCP N2 Intel | Concurrency",  CLD / "GCE_N2_INTEL_PDSSD/telemetry_onprem_concurrency_5engines_150runs.csv", csv_rows),
    ("GCP N2D AMD  | Core 500K",    CLD / "GCE_N2D_AMD_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv", csv_rows),
    ("GCP N2D AMD  | Multi-Scale",  CLD / "GCE_N2D_AMD_PDSSD/telemetry_onprem_multiscale_5engines.csv", csv_rows),
    ("GCP N2D AMD  | TPC-H SF=1",   CLD / "GCE_N2D_AMD_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv", csv_rows),
    ("GCP N2D AMD  | Concurrency",  CLD / "GCE_N2D_AMD_PDSSD/telemetry_onprem_concurrency_5engines_150runs.csv", csv_rows),
]

c1, t1 = print_group("1. PRIMARY SUBMISSION PACKAGES (UPLOAD TO IEEE SCHOLARONE / AUTHOR PORTAL)", g1)
c2, t2 = print_group("2. LATEX MANUSCRIPT SOURCE, VECTOR PDF FIGURES (7) & TABLES (7)", g2)
c3, t3 = print_group("3. STATISTICAL SUMMARIES, SHA-256 MANIFESTS & REPOSITORY METADATA", g3)
c4, t4 = print_group("4. VERIFIED RAW EMPIRICAL TELEMETRY DATASETS (13 CSVs = 4,380 RUNS)", g4)

# แสดงรายชื่อไฟล์ที่บรรจุอยู่ภายใน PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip
sub_zip = ANA_DIR / "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip"
if sub_zip.exists():
    print(f"\n{'=' * 112}")
    print(f" 5. INTERNAL ARCHIVE CONTENTS OF: {sub_zip.name}")
    print(f"{'=' * 112}")
    with zipfile.ZipFile(sub_zip, "r") as zf:
        for zi in zf.infolist():
            print(f"  -> {zi.filename:<56} ({zi.file_size:>9,} bytes)")

tot_ok  = c1 + c2 + c3 + c4
tot_all = t1 + t2 + t3 + t4
print(f"\n{'=' * 112}")
print(f" FINAL SUBMISSION READINESS: {tot_ok}/{tot_all} FILES VERIFIED ({tot_ok/tot_all*100:.1f}%)")
print(f" Primary Upload Folder     : {ANA_DIR}")
print(f" Public Artifact Release   : https://github.com/preecha-msu/PLSQL-FINOPS/releases/tag/v2.0.0-ieee-tcc")
print(f"{'=' * 112}")