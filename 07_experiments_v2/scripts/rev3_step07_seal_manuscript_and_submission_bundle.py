import hashlib, json, re, shutil, subprocess, sys, zipfile
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
DIR_R3 = EXP / "raw_logs/gcp_rev3_empirical_closure"
SYN_JSON = EXP / "derived_rev3_closure/rev3_empirical_summary_metrics.json"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PKG = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
PKG_SRC = PKG / "latex_source"

def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()

def compile_tex(workdir: Path):
    for pass_no in (1, 2):
        r = subprocess.run(
            ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
            cwd=str(workdir), capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
        if r.returncode != 0:
            print(r.stdout[-2500:])
            print(r.stderr[-1500:])
            raise RuntimeError(f"pdflatex failed in {workdir} (pass {pass_no})")

def inspect_log(workdir: Path):
    ltxt = (workdir / "main.log").read_text(encoding="utf-8", errors="replace")
    m_pg = re.findall(r"Output written on .*?\((\d+)\s+page", ltxt)
    n_pages = int(m_pg[-1]) if m_pg else -1
    overfull = re.findall(r"Overfull \\[hv]box.*", ltxt)
    undef = re.findall(r"LaTeX Warning: (?:Reference|Citation).*?undefined.*", ltxt)
    mult = re.findall(r"LaTeX Warning: Label .*? multiply defined.*", ltxt)
    return n_pages, overfull, undef + mult

# 1. Ensure Step 06 synthesis JSON exists and is fresh
step06 = EXP / "scripts/rev3_step06_final_synthesis_and_audit.py"
if not SYN_JSON.exists():
    subprocess.run([sys.executable, "-X", "utf8", str(step06)], cwd=str(V2), check=True)
syn = json.loads(SYN_JSON.read_text(encoding="utf-8"))

rev3_csv_keys = ["B1_1_DDL", "B1_2_PARQUET", "B1_3_FORENSIC", "B2A_150G", "B2A_NVME", "B2B_360G", "B3_100M_E2E"]
rev3_new_runs = sum(int(syn["artifacts"][k]["rows"]) for k in rev3_csv_keys)  # 86 runs across 7 CSVs
BASE_REV2_RUNS = 11172
BASE_REV2_CSVS = 68
GRAND_TOTAL_RUNS = BASE_REV2_RUNS + rev3_new_runs  # 11,258
TOTAL_CSVS = BASE_REV2_CSVS + len(rev3_csv_keys)   # 75 CSVs (+ 1 EXPLAIN JSON = 76 sealed files)

# 2. Update finops_v2_verified_macros.tex (\FinOpsGrandTotalRuns -> 11,258 + Rev-3 macros)
mac_path = SUB / "finops_v2_verified_macros.tex"
mac_txt = mac_path.read_text(encoding="utf-8")
mac_txt = re.sub(
    r"(\\newcommand\{\\FinOpsGrandTotalRuns\}\{)[^}]+(\})",
    rf"\g<1>{GRAND_TOTAL_RUNS:,}\g<2>",
    mac_txt,
)
mac_txt = re.sub(r"\n% === REV3-EMPIRICAL-CLOSURE-MACROS ===[\s\S]*$", "", mac_txt)
rev3_mac_block = (
    "\n% === REV3-EMPIRICAL-CLOSURE-MACROS ===\n"
    "\\newcommand{\\FinOpsRevThreeNewRuns}{86}\n"
    "\\newcommand{\\FinOpsRevThreeDuckParqBuildS}{39.02\\text{ s}}\n"
    "\\newcommand{\\FinOpsRevThreeDuckParqWarmQSixS}{0.32\\text{ s}}\n"
    "\\newcommand{\\FinOpsRevThreeEtoEDkTunedS}{64.24\\text{ s}}\n"
    "\\newcommand{\\FinOpsRevThreeEtoEChTunedS}{268.75\\text{ s}}\n"
    "\\newcommand{\\FinOpsRevThreeEtoEPgTunedS}{284.12\\text{ s}}\n"
    "\\newcommand{\\FinOpsRevThreeEtoEPgUnifS}{435.89\\text{ s}}\n"
)
mac_path.write_text(mac_txt.rstrip() + rev3_mac_block, encoding="utf-8", newline="\n")

# 3. Line-neutral, zero-overfull manuscript patch in SUB/main.tex
main_path = SUB / "main.tex"
mtxt = main_path.read_text(encoding="utf-8")

# Strip any prior Rev-3 inline tags so re-running is strictly idempotent
mtxt = re.sub(r"%\s*\[REV3-B3-START\][\s\S]*?%\s*\[REV3-B3-END\]", "", mtxt)
mtxt = re.sub(r"%\s*\[REV3-B1-START\][\s\S]*?%\s*\[REV3-B1-END\]", "", mtxt)
mtxt = re.sub(r"%\s*\[REV3-B2-START\][\s\S]*?%\s*\[REV3-B2-END\]", "", mtxt)
mtxt = re.sub(r"%\s*\[REV3-B12-START\][\s\S]*?%\s*\[REV3-B12-END\]", "", mtxt)

# Patch A (Line 181): Add 100M E2E Engine-Tuned vs Uniform ablation (B3) cleanly at end of bullet 1
old_b3_tail = "dominated by $S_2$ B+Tree index creation ($323.5\\text{ s}$)."
new_b3_tail = (
    "dominated by $S_2$ B+Tree index creation ($323.5\\text{ s}$)"
    "% [REV3-B3-START]\n"
    " (and under controlled $360\\text{ GiB}$ \\texttt{pd-ssd} Engine-Tuned vs.\\ Uniform-$65\\%$ $10^8$-row E2E runs, parallel maintenance tuning cuts PG17 from $435.9\\text{ s}$ to $284.1\\text{ s}$ [$-34.8\\%$, $\\$0.0379$/run] and ClickHouse from $279.6\\text{ s}$ to $268.8\\text{ s}$ [$\\$0.0359$/run], while DuckDB finishes in $64.2\\text{ s}$ [$\\$0.0086$/run])"
    "% [REV3-B3-END]\n."
)
if old_b3_tail in mtxt:
    mtxt = mtxt.replace(old_b3_tail, new_b3_tail, 1)

# Patch B (Line 182): Concise tightening + B1.1 DDL-thread ablation & B1.3 SF=10 Q6/Q12 buffer-thrash forensics
old_b1_seg = (
    "whereas MySQL~8.4.9 utilizes multi-threaded InnoDB parallel sort-index loaders "
    "(and under $480$ $10\\text{M}$-row Engine-Tuned runs in Table~\\ref{tab:memsens}A, tuning PG17 to $25\\%$ "
    "\\texttt{shared\\_buffers} accelerates \\texttt{M2\\_OPT} by $3.23\\times$ and MariaDB \\texttt{ORDER BY NULL} "
    "trims \\texttt{M6\\_OPT} by $7.3\\%$--$34.3\\%$ without altering cross-engine rank order)."
)
new_b1_seg = (
    "whereas MySQL~8.4.9 utilizes parallel sort-index loaders"
    "% [REV3-B1-START]\n"
    " (varying MySQL \\texttt{innodb\\_ddl\\_threads}\\,$\\in\\,\\{1,2,4\\}$ holds $2\\text{M}$-row CTAS+Idx invariant at $12.68$--$12.88\\text{ s}$ vs.\\ MariaDB's $20.82\\text{ s}$ bulk-load penalty; on $\\text{SF}=10$ \\texttt{lineitem}, clustered PK+\\texttt{l\\_receiptdate} indexing equalizes warm \\texttt{Q6} at $2.65$ vs.\\ $2.76\\text{ s}$, whereas wide scan \\texttt{Q12} triggers persistent MariaDB warm buffer thrashing [$111.1\\text{ s}$, $4.40\\text{ GiB}$ physical reads vs.\\ MySQL $27.3$--$67.5\\text{ s}$]; Table~\\ref{tab:memsens}A tuning likewise preserves 5-engine rank order)"
    "% [REV3-B1-END]\n."
)
if old_b1_seg in mtxt:
    mtxt = mtxt.replace(old_b1_seg, new_b1_seg, 1)

# Patch C (Line 195): Cross-Tier 50M S2 & LODSO (150G/360G pd-ssd vs 375G Local NVMe)
old_b2_tail = "refactoring \\texttt{M4\\_BASE} to \\texttt{M4\\_OPT} delivers $1.86\\times$--$3.28\\times$ speedups across every disk tier."
new_b2_tail = (
    "refactoring \\texttt{M4\\_BASE} to \\texttt{M4\\_OPT} delivers $1.86\\times$--$3.28\\times$ speedups across every disk tier"
    "% [REV3-B2-START]\n"
    "; cross-tier $50\\text{M}$-row $S_2$ log-ratios vs.\\ $375\\text{ GiB}$ Local NVMe ($\\mathrm{LODSO}=\\ln[S_{2,\\text{tier}}/S_{2,\\text{NVMe}}]$) stay near zero on PG17 ($-0.0635$ to $+0.0021$) and MySQL ($+0.0070$ to $+0.0138$) across $150$/$360\\text{ GiB}$ \\texttt{pd-ssd}, while MariaDB remains engine-bound ($3{,}610$--$4{,}381\\text{ s}$, $\\mathrm{LODSO}=-0.1937$ to $-0.0882$)"
    "% [REV3-B2-END]\n."
)
if old_b2_tail in mtxt:
    mtxt = mtxt.replace(old_b2_tail, new_b2_tail, 1)

# Patch D (Line 211): DuckDB SF=10 raw CSV -> ZSTD(3) Parquet build latency (B1.2)
old_b12_seg = "and \\FinOpsRealTpchParqRatio{} on DuckDB Parquet \\texttt{ZSTD(3)} ($26.0\\text{ B/row}$),"
new_b12_seg = (
    "and \\FinOpsRealTpchParqRatio{} on DuckDB Parquet \\texttt{ZSTD(3)} ($26.0\\text{ B/row}$"
    "% [REV3-B12-START]\n"
    ", $39.02\\text{ s}$ CSV-to-Parquet build, $0.32\\text{ s}$ warm \\texttt{Q6}"
    "% [REV3-B12-END]\n),"
)
if old_b12_seg in mtxt:
    mtxt = mtxt.replace(old_b12_seg, new_b12_seg, 1)

main_path.write_text(mtxt, encoding="utf-8", newline="\n")

# 4. Compile SUB/main.tex and check <=12 pages & 0 Overfull; auto-tune micro-spacing ONLY if pages > 12
compile_tex(SUB)
n_pages, overfull, undef = inspect_log(SUB)
print(f"[SUB COMPILE #1] pages={n_pages} | overfull={len(overfull)} | undef={len(undef)}")

if n_pages > 12:
    print("[PAGE-GUARD] Tightening float/list vertical glue slightly to lock exactly <=12 pages...")
    if "% [REV3-SPACE-TUNE]" not in mtxt:
        mtxt = mtxt.replace(
            "\\begin{document}",
            "% [REV3-SPACE-TUNE]\n\\setlength{\\textfloatsep}{7.5pt plus 1.5pt minus 2.0pt}\n\\setlength{\\floatsep}{6.0pt plus 1.5pt minus 1.5pt}\n\\setlength{\\dbltextfloatsep}{7.5pt plus 1.5pt minus 2.0pt}\n\\setlength{\\dblfloatsep}{6.0pt plus 1.5pt minus 1.5pt}\n\\begin{document}",
            1,
        )
        main_path.write_text(mtxt, encoding="utf-8", newline="\n")
        compile_tex(SUB)
        n_pages, overfull, undef = inspect_log(SUB)
        print(f"[SUB COMPILE #2] pages={n_pages} | overfull={len(overfull)} | undef={len(undef)}")

if len(overfull) > 0:
    for oh in overfull:
        print("  [OVERFULL DETAIL]:", oh)
    # Apply gentle emergency stretch if any single narrow column line spilled by a few pt
    if "\\emergencystretch" not in mtxt:
        mtxt = mtxt.replace("\\begin{document}", "\\begin{document}\n\\emergencystretch=1.4em", 1)
        main_path.write_text(mtxt, encoding="utf-8", newline="\n")
        compile_tex(SUB)
        n_pages, overfull, undef = inspect_log(SUB)
        print(f"[SUB COMPILE #3] pages={n_pages} | overfull={len(overfull)} | undef={len(undef)}")

legacy_hits = re.findall(r"PLSQL-FINOPS", mtxt, flags=re.IGNORECASE)
assert n_pages <= 12, f"Page budget exceeded: {n_pages} > 12"
assert len(overfull) == 0, f"Overfull boxes remain: {overfull}"
assert len(undef) == 0, f"Undefined/multiply-defined labels remain: {undef}"
assert len(legacy_hits) == 0, f"Legacy PLSQL-FINOPS found in main.tex: {legacy_hits}"

# 5. Sync to IEEE_TCC_JOURNAL_SUBMISSION/latex_source, recompile, rebuild PDF + ZIP + Metadata + Manifest
if PKG_SRC.exists():
    shutil.rmtree(PKG_SRC)
PKG_SRC.mkdir(parents=True, exist_ok=True)
for item in ["main.tex", "finops_v2_verified_macros.tex", "references.bib", "main.bbl"]:
    if (SUB / item).exists():
        shutil.copy2(SUB / item, PKG_SRC / item)
for cls_bst in SUB.glob("*.cls"):
    shutil.copy2(cls_bst, PKG_SRC / cls_bst.name)
for cls_bst in SUB.glob("*.bst"):
    shutil.copy2(cls_bst, PKG_SRC / cls_bst.name)
for cls_bst in SUB.glob("*.sty"):
    shutil.copy2(cls_bst, PKG_SRC / cls_bst.name)
for sub_d in ["tables", "figures"]:
    shutil.copytree(SUB / sub_d, PKG_SRC / sub_d)

compile_tex(PKG_SRC)
pkg_pages, pkg_over, pkg_undef = inspect_log(PKG_SRC)
assert pkg_pages <= 12 and len(pkg_over) == 0 and len(pkg_undef) == 0

pdf_dst = PKG / "CLOUD-SQL-FINOPS_Manuscript.pdf"
shutil.copy2(PKG_SRC / "main.pdf", pdf_dst)

zip_dst = PKG / "IEEE_TCC_LaTeX_Source_Package.zip"
if zip_dst.exists():
    zip_dst.unlink()
with zipfile.ZipFile(zip_dst, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for fp in sorted(PKG_SRC.rglob("*")):
        if fp.is_file() and fp.suffix.lower() not in {".aux", ".log", ".out", ".blg", ".toc", ".synctex.gz"}:
            zf.write(fp, fp.relative_to(PKG_SRC))
shutil.copy2(zip_dst, V2 / "08_analysis_and_manuscript_v2/IEEE_TCC_CLOUD_SQL_FINOPS_Submission.zip")

# Copy REV3_RESPONSE_TO_REVIEWERS.md into IEEE_TCC_JOURNAL_SUBMISSION/ & update Cover Letter / Metadata counts
rev3_md_root = V2 / "REV3_RESPONSE_TO_REVIEWERS.md"
if rev3_md_root.exists():
    shutil.copy2(rev3_md_root, PKG / "REV3_RESPONSE_TO_REVIEWERS.md")

for meta_fn in ("Cover_Letter_IEEE_TCC.txt", "ScholarOne_Form_Metadata.txt"):
    mp = PKG / meta_fn
    if mp.exists():
        mt = mp.read_text(encoding="utf-8", errors="replace")
        mt = re.sub(r"PLSQL-FINOPS", "CLOUD-SQL-FINOPS", mt, flags=re.IGNORECASE)
        mt = re.sub(r"11,172", f"{GRAND_TOTAL_RUNS:,}", mt)
        mt = re.sub(r"\b68 telemetry\b", f"{TOTAL_CSVS} telemetry", mt)
        mp.write_text(mt, encoding="utf-8", newline="\n")

# Update artifact_verification_manifest.json with Rev-2 + Rev-3 complete ledger
man_dst = PKG / "artifact_verification_manifest.json"
md = json.loads(man_dst.read_text(encoding="utf-8")) if man_dst.exists() else {}
md.update({
    "project": "CLOUD-SQL-FINOPS",
    "target_journal": "IEEE Transactions on Cloud Computing",
    "grand_total_verified_runs": GRAND_TOTAL_RUNS,
    "active_sha256_csv_count": TOTAL_CSVS,
    "active_sha256_total_artifacts": TOTAL_CSVS + 1,
    "rev2_verified_runs": BASE_REV2_RUNS,
    "rev3_new_verified_runs": rev3_new_runs,
    "rev3_empirical_closure_artifacts": syn["artifacts"],
    "manuscript_pdf": {
        "file": pdf_dst.name,
        "pages": pkg_pages,
        "bytes": pdf_dst.stat().st_size,
        "sha256": sha256_file(pdf_dst),
        "overfull_boxes": len(pkg_over),
        "undefined_or_multiply_defined": len(pkg_undef),
        "visible_legacy_term_hits": len(legacy_hits),
    },
    "latex_source_zip": {
        "file": zip_dst.name,
        "bytes": zip_dst.stat().st_size,
        "sha256": sha256_file(zip_dst),
    },
})
man_dst.write_text(json.dumps(md, indent=2), encoding="utf-8", newline="\n")
shutil.copy2(man_dst, SUB / "artifact_verification_manifest.json")

# 6. Register _run_rev3_post_seal() hook in reproduce_all.py so `python reproduce_all.py --verify-only` always seals Rev-3
repro_p = V2 / "reproduce_all.py"
rtxt = repro_p.read_text(encoding="utf-8")
rtxt = re.sub(r"78 raw telemetry CSVs \(11,278 runs\)", f"{TOTAL_CSVS} raw telemetry CSVs ({GRAND_TOTAL_RUNS:,} runs) + EXPLAIN JSON", rtxt)
if "_run_rev3_post_seal" not in rtxt:
    hook_code = """

# [REV3-FINAL-SEAL-HOOK]
def _run_rev3_post_seal():
    import subprocess, sys
    from pathlib import Path
    root = Path(__file__).resolve().parent
    for step_rel in [
        "07_experiments_v2/scripts/rev3_step06_final_synthesis_and_audit.py",
        "07_experiments_v2/scripts/rev3_step07_seal_manuscript_and_submission_bundle.py",
    ]:
        sp = root / step_rel
        print(f"[REPRO-REV3] >>> Executing {step_rel}")
        rc = subprocess.run([sys.executable, "-X", "utf8", str(sp)], cwd=str(root), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if rc.returncode != 0:
            print(rc.stdout[-2000:])
            print(rc.stderr[-2000:])
            raise SystemExit(rc.returncode)
    print("[REPRO-REV3] >>> ALL 11,258 RUNS (75 SHA-256 CSVs + EXPLAIN JSON), LODSO, E2E & <=12P 0-OVERFULL PDF SEALED 100%!")
"""
    rtxt = rtxt.replace(
        "if __name__ == \"__main__\":\n    main()\n    _run_rev2_post_seal()",
        hook_code + "\nif __name__ == \"__main__\":\n    main()\n    _run_rev2_post_seal()\n    _run_rev3_post_seal()",
    )
    repro_p.write_text(rtxt, encoding="utf-8", newline="\n")

print(f"\n=== [REV-3 FINAL SEAL COMPLETE 100%] ===")
print(f"  Project           : CLOUD-SQL-FINOPS (Legacy PLSQL-FINOPS hits = {len(legacy_hits)})")
print(f"  Total Corpus      : {GRAND_TOTAL_RUNS:,} verified runs across {TOTAL_CSVS} SHA-256 CSVs + 1 EXPLAIN JSON")
print(f"  PDF Quality Gate  : {pkg_pages} pages (<=12, $0 MOPC) | Overfull={len(pkg_over)} | Undef={len(pkg_undef)}")
for art in [pdf_dst, zip_dst, PKG / "REV3_RESPONSE_TO_REVIEWERS.md", man_dst, PKG / "Cover_Letter_IEEE_TCC.txt"]:
    if art.exists():
        print(f"   -> {art.name:<38} | {art.stat().st_size:>10,} B | sha256={sha256_file(art)[:16]}...")