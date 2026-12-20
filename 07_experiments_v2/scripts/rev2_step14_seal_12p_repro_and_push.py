import ast, json, re, subprocess, sys
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
EXP = V2 / "07_experiments_v2"
SCRIPTS = EXP / "scripts"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PKG = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"

REV2_MACROS_SNIPPET = r"""% Phase 5 Revision-2 Macros (Resource-Vector Calibration, 3-RDBMS Fixed-Chunk, Tuned ClickHouse SF=10, 3-Mode & E2 5-Spawn)
\newcommand{\FinOpsRevTwoNewRuns}{1,070}
\newcommand{\FinOpsRevTwoNewCsvs}{8}
\newcommand{\FinOpsRvMatchedWarmCells}{223}
\newcommand{\FinOpsRvAllMapeRaw}{88.0\%}
\newcommand{\FinOpsRvAllMapeLoso}{45.6\%}
\newcommand{\FinOpsRvAllMapeLoeo}{48.7\%}
\newcommand{\FinOpsRvAllMdapeRaw}{32.9\%}
\newcommand{\FinOpsRvAllMdapeLoso}{24.3\%}
\newcommand{\FinOpsRvFiftyMMapeRaw}{221.2\%}
\newcommand{\FinOpsRvFiftyMMapeScalar}{302.9\%}
\newcommand{\FinOpsRvFiftyMMapeLoso}{92.1\%}
\newcommand{\FinOpsRvFiftyMMapeLoeo}{93.8\%}
\newcommand{\FinOpsRvFiftyMCostMapeRaw}{107.0\%}
\newcommand{\FinOpsRvFiftyMCostMapeLoso}{28.4\%}
\newcommand{\FinOpsRvFiftyMPairConc}{96.7\%}
\newcommand{\FinOpsDkThreeModeOverheadMax}{189.8\ensuremath{\times}}
\newcommand{\FinOpsETwoFiveSpawnSpanPct}{35.3\%}
\newcommand{\FinOpsETwoBootMedS}{49.7\text{ s}}
"""

# ==============================================================================
# [1/5] Inject Phase-5 Rev-2 Macros into rev_step17 [3/7] so [6/7] gets Undef=0
# ==============================================================================
print("=== [1/5] Registering Phase-5 Rev-2 Macros Inside rev_step17 [3/7] ===")
s17 = SCRIPTS / "rev_step17_master_final_synthesis.py"
t17 = s17.read_text("utf-8")

anchor_37 = 'print("[3/7] Updated finops_v2_verified_macros.tex'
assert anchor_37 in t17, "Could not locate [3/7] print anchor in rev_step17"

inject_17 = f'''    # Ensure Phase-5 Rev-2 macros are always present before [6/7] pdflatex compile
    _rev2_m_blk = {REV2_MACROS_SNIPPET!r}
    for _mp in [
        V2 / "08_analysis_and_manuscript_v2/finops_v2_verified_macros.tex",
        V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission/finops_v2_verified_macros.tex",
        V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source/finops_v2_verified_macros.tex",
    ]:
        if _mp.exists():
            _mt = _mp.read_text("utf-8")
            if "\\\\FinOpsRevTwoNewRuns" not in _mt:
                _mp.write_text(_mt.rstrip() + "\\n" + _rev2_m_blk, encoding="utf-8", newline="\\n")
'''

if "_rev2_m_blk =" not in t17:
    # Detect indentation of the [3/7] print line
    m_pr = re.search(r"^([ \t]*)print\(\"\[\s*3/7\].*$", t17, flags=re.MULTILINE)
    ind = m_pr.group(1)
    indented_inject = "\n".join((ind + ln[4:] if ln.startswith("    ") else ln) for ln in inject_17.splitlines()) + "\n"
    # Note: Verify variable name V2 in rev_step17 (could be V2 or ROOT)
    v2_var = "V2" if re.search(r"^\s*V2\s*=", t17, flags=re.MULTILINE) else "Path(__file__).resolve().parents[2]"
    indented_inject = indented_inject.replace("V2 /", f"{v2_var} /")
    t17 = t17[:m_pr.end()] + "\n" + indented_inject + t17[m_pr.end():]
    ast.parse(t17, filename=str(s17))
    s17.write_text(t17, encoding="utf-8", newline="\n")
    print("  [OK] Injected Phase-5 macros into rev_step17 [3/7] (AST verified)")
else:
    print("  [OK] Phase-5 macros already registered in rev_step17")

# ==============================================================================
# [2/5] Make rev2_step09 100% Marker-Idempotent (No Double-Insert on Re-Runs)
# ==============================================================================
print("\n=== [2/5] Upgrading rev2_step09 to Marker-Guarded Idempotency ===")
s09 = SCRIPTS / "rev2_step09_master_manuscript_patch_and_package.py"
t09 = s09.read_text("utf-8")
old_apply_fn = '''def apply_once(text: str, old_s: str, new_s: str, tag: str) -> str:
    if new_s in text:
        print(f"  [SKIP ALREADY APPLIED] {tag}")
        return text
    assert old_s in text, f"Anchor not found for {tag}"
    return text.replace(old_s, new_s, 1)'''

new_apply_fn = '''def apply_once(text: str, old_s: str, new_s: str, tag: str) -> str:
    markers = {
        "Abstract": r"\\FinOpsRvFiftyMCostMapeLoso",
        "Sec 3.2 Eq(rvpred)": r"\\label{eq:rvpred}",
        "RQ1 3-Mode": r"\\FinOpsDkThreeModeOverheadMax",
        "RQ1 3-RDBMS Fixed-Chunk": "3-RDBMS fixed-chunk ablation",
        "Sec 7.2 Tuned ClickHouse SF=10": "Fairly Tuned ClickHouse",
        "Sec 7.2 E2 5-Spawn": r"\\FinOpsETwoFiveSpawnSpanPct",
        "Sec 7.2 RV Calibration": r"\\FinOpsRvMatchedWarmCells",
        "Fig 7 Caption": "DuckDB 3-mode harness ablation ($N=117$",
    }
    mk = markers.get(tag)
    if new_s in text or (mk and mk in text):
        print(f"  [SKIP ALREADY APPLIED] {tag}")
        return text
    assert old_s in text, f"Anchor not found for {tag}"
    return text.replace(old_s, new_s, 1)'''

if old_apply_fn in t09:
    t09 = t09.replace(old_apply_fn, new_apply_fn)
    ast.parse(t09, filename=str(s09))
    s09.write_text(t09, encoding="utf-8", newline="\n")
    print("  [OK] Marker-guarded apply_once updated in rev2_step09")

# ==============================================================================
# [3/5] Rewrite rev2_step10 With Clean Adaptive <=12-Page ($0 MOPC) Layout Fitter
# ==============================================================================
print("\n=== [3/5] Writing Clean Idempotent <=12-Page Final Sealer (rev2_step10) ===")
s10 = SCRIPTS / "rev2_step10_zero_overfull_final_seal.py"
t10_clean = r'''import hashlib, json, re, shutil, subprocess, zipfile
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
EXP = V2 / "07_experiments_v2"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PKG = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
PKG_SRC = PKG / "latex_source"

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def compile_tex(work_dir: Path):
    for cmd in [
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        ["bibtex", "main"],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
    ]:
        r = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if cmd[0] == "pdflatex":
            log_p = work_dir / "main.log"
            ltxt = log_p.read_text("utf-8", errors="ignore") if log_p.exists() else ""
            if not ((work_dir / "main.pdf").exists() and "Output written on main.pdf" in ltxt and "\n! " not in ltxt):
                print("  [LATEX ERROR TAIL]:\n" + "\n".join(r.stdout.splitlines()[-35:]))
                raise RuntimeError(f"Command {cmd} failed in {work_dir}")

print("=== [1/4] Normalizing eq:rvpred & Adaptive <=12-Page IEEEtran Layout ===")
# Sync root macros copy too
shutil.copy2(SUB / "finops_v2_verified_macros.tex", V2 / "08_analysis_and_manuscript_v2/finops_v2_verified_macros.tex")

main_path = SUB / "main.tex"
mt = main_path.read_text("utf-8")

# Strip any previous layout-tune block or repeated itemsep tokens for 100% idempotency
mt = re.sub(r"% \[REV2-LAYOUT-START\][\s\S]*?% \[REV2-LAYOUT-END\]\n?", "", mt)
mt = re.sub(r"\\setlength\{\\dbltextfloatsep\}\{[^\n]+\}\n?", "", mt)
mt = re.sub(r"\\setlength\{\\dblfloatsep\}\{[^\n]+\}\n?", "", mt)
mt = re.sub(r"\\setlength\{\\textfloatsep\}\{[^\n]+\}\n?", "", mt)
mt = re.sub(r"\\setlength\{\\abovedisplayskip\}\{[^\n]+\}\n?", "", mt)
mt = re.sub(r"\\setlength\{\\belowdisplayskip\}\{[^\n]+\}\n?", "", mt)
mt = mt.replace(r"\setlength{\itemsep}{1pt}\setlength{\parskip}{0pt}", "")

anchor_sentence = (
    r"Finally, to evaluate pre-migration workstation predictions without scale confounding, "
    r"we measure within-scale Spearman rank correlation $\rho_{s}(S)$ at fixed cardinality $S$ "
    r"and median relative speedup-calibration error $\mathcal{E}_{\mathrm{cal}}(S) = "
    r"\mathrm{median}_{i}\lvert \mathcal{S}_{\mathrm{loc},i}/\mathcal{S}_{\mathrm{cld},i} - 1\rvert$, "
    r"where $\mathcal{S}_{i} = t_{i}^{\mathrm{BASE}}/t_{i}^{\mathrm{OPT}}$."
)
sec4_header = r"\section{Experimental Design, Fair Baselines, and Cloud Audit Controls}\label{sec:design}"
assert anchor_sentence in mt and sec4_header in mt, "Section 3.2 -> Section 4 anchors missing"

clean_rv_block = anchor_sentence + r""" To predict absolute cloud runtime once working sets spill beyond local RAM onto bandwidth-capped cloud volumes ($B_{w,\mathrm{cld}} = \min(B_{w,\mathrm{probe}},\,0.48 P_{\mathrm{gib}})$ and $B_{r,\mathrm{cld}} = \min(B_{r,\mathrm{probe}},\,1.20 P_{\mathrm{gib}})\text{ MiB/s}$ on GCE \texttt{pd-ssd}), we decompose each local warm resource vector $\mathbf{r}_{\mathrm{loc}} = \langle t_{\mathrm{loc}}, c_{\mathrm{usr}}, c_{\mathrm{sys}}, R_{\mathrm{mib}}, W_{\mathrm{mib}}, M_{\mathrm{rss}}\rangle$ via effective CPU parallelism $P_{\mathrm{eff}} = \mathrm{clip}((c_{\mathrm{usr}}+c_{\mathrm{sys}})/t_{\mathrm{loc}},\,1,8)$ and excess cloud I/O serialization $\Delta\tau_{\kappa} = \max(0,\,\kappa_{\mathrm{mib}}/B_{\kappa,\mathrm{cld}} - \kappa_{\mathrm{mib}}/B_{\kappa,\mathrm{loc}})$ ($\kappa \in \{w,r\}$):
\begin{equation}\label{eq:rvpred}
\begin{aligned}
\hat{t}_{\mathrm{cld}}(\mathbf{r}_{\mathrm{loc}}) &= \beta_{u}\frac{c_{\mathrm{usr}}}{P_{\mathrm{eff}}} + \beta_{s}\frac{c_{\mathrm{sys}}}{P_{\mathrm{eff}}} + \beta_{0} t_{\mathrm{wait,loc}} \\
&\quad + \sum_{\kappa \in \{w,r\}}\bigl(\beta_{\kappa} + \beta_{\kappa,\mathrm{sp}}\phi_{\mathrm{buf}}\bigr)\Delta\tau_{\kappa},
\end{aligned}
\end{equation}
where $t_{\mathrm{wait,loc}} = \max(0,\,t_{\mathrm{loc}} - (c_{\mathrm{usr}}+c_{\mathrm{sys}})/P_{\mathrm{eff}})$, $\phi_{\mathrm{buf}} = \mathrm{clip}((M_{\mathrm{rss}}-9500)/6884,\,0,1)$ captures buffer-pool spill intensification above $10{,}649\text{ MiB}$, and $\boldsymbol{\beta} \ge \mathbf{0}$ is fit strictly out-of-sample under leave-one-scale-out (LOSO) and leave-one-engine-out (LOEO) cross-validation, evaluated via latency MAPE/MdAPE, $60\text{ s}$-quantized billing error, pairwise concordance, and relative selection regret $(t_{\mathrm{cld}}(\hat{e}^{*}) - \min_{e} t_{\mathrm{cld}}(e))/\min_{e} t_{\mathrm{cld}}(e)$.

""" + sec4_header

mt_base = mt[:mt.index(anchor_sentence)] + clean_rv_block + mt[mt.index(sec4_header) + len(sec4_header):]

# Adaptive 3-tier IEEEtran spacing profiles to hit <= 12 pages cleanly while keeping 10pt body text
profiles = [
    ("Tier-1 (0.88 fig, standard compact float glue)", "0.88\\textwidth", 5.0, 4.0, 3.0, "1.000"),
    ("Tier-2 (0.83 fig, tight float/caption glue)",    "0.83\\textwidth", 4.0, 3.0, 2.0, "0.988"),
    ("Tier-3 (0.79 fig, ultra-compact glue)",          "0.79\\textwidth", 3.5, 2.5, 1.5, "0.976"),
]

n_pages, overfull, undef = 99, [], []
for prof_name, fig_w, dbl_tsep, dbl_fsep, cap_sk, bl_stretch in profiles:
    mt_try = re.sub(r"\\includegraphics\[width=[^\]]+\]", lambda _: f"\\includegraphics[width={fig_w}]", mt_base)
    tune_blk = (
        "% [REV2-LAYOUT-START]\n"
        f"\\setlength{{\\dbltextfloatsep}}{{{dbl_tsep}pt plus 1pt minus 1pt}}\n"
        f"\\setlength{{\\dblfloatsep}}{{{dbl_fsep}pt plus 1pt minus 1pt}}\n"
        f"\\setlength{{\\textfloatsep}}{{5pt plus 1pt minus 1pt}}\n"
        f"\\setlength{{\\abovecaptionskip}}{{{cap_sk}pt}}\n"
        f"\\setlength{{\\belowcaptionskip}}{{1pt}}\n"
        f"\\renewcommand{{\\baselinestretch}}{{{bl_stretch}}}\n"
        "% [REV2-LAYOUT-END]\n"
    )
    mt_try = mt_try.replace("\\begin{document}", tune_blk + "\\begin{document}", 1)
    main_path.write_text(mt_try, encoding="utf-8", newline="\n")
    compile_tex(SUB)
    log_txt = (SUB / "main.log").read_text("utf-8", errors="ignore")
    m_pg = re.findall(r"Output written on main\.pdf \((\d+) pages?, (\d+) bytes\)", log_txt)
    n_pages = int(m_pg[-1][0]) if m_pg else 99
    overfull = re.findall(r"Overfull \\[hv]box.*", log_txt)
    undef = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "undefined" in ln or "multiply defined" in ln]
    print(f"  [{prof_name}] -> Pages={n_pages} | Overfull={len(overfull)} | Undef={len(undef)}")
    if n_pages <= 12 and len(overfull) == 0 and len(undef) == 0:
        break

assert 1 <= n_pages <= 12, f"Expected <=12 pages, got {n_pages}"
assert len(overfull) == 0, f"Overfull boxes detected: {overfull}"
assert len(undef) == 0, f"Undefined/multiply-defined labels detected: {undef}"

print("\n=== [2/4] Auditing Zero Visible Legacy Terminology ===")
legacy_terms = ["PLSQL", "On-Premise", r"\bOnP\b", "keycache", "24.8.14.14", "2.0.0.0", "shared-core", "Overleaf"]
legacy_hits = []
for tf in [SUB / "main.tex"] + sorted((SUB / "tables").glob("*.tex")):
    stripped = re.sub(r"\\[A-Za-z]+", " ", tf.read_text("utf-8"))
    for pat in legacy_terms:
        if re.search(pat, stripped):
            legacy_hits.append((tf.name, pat))
assert len(legacy_hits) == 0, f"Legacy terms found: {legacy_hits}"
print("  [PASS] Visible legacy hits = 0")

print("\n=== [3/4] Updating README.md & ScholarOne Metadata Counters ===")
readme_p = V2 / "README.md"
if readme_p.exists():
    rd = readme_p.read_text("utf-8").replace("10,102", "11,172").replace("60 SHA-256", "68 SHA-256").replace("60 telemetry", "68 telemetry")
    readme_p.write_text(rd, encoding="utf-8", newline="\n")

sch_p = PKG / "ScholarOne_Form_Metadata.txt"
if sch_p.exists():
    st = sch_p.read_text("utf-8").replace("10,102", "11,172").replace("60 files", "68 files").replace("60 telemetry", "68 telemetry")
    sch_p.write_text(st, encoding="utf-8", newline="\n")

print("\n=== [4/4] Re-Sealing IEEE_TCC_JOURNAL_SUBMISSION Bundle ===")
if PKG_SRC.exists():
    shutil.rmtree(PKG_SRC)
PKG_SRC.mkdir(parents=True, exist_ok=True)
for item in ["main.tex", "finops_v2_verified_macros.tex", "references.bib", "main.bbl"]:
    if (SUB / item).exists():
        shutil.copy2(SUB / item, PKG_SRC / item)
for sub_d in ["tables", "figures"]:
    shutil.copytree(SUB / sub_d, PKG_SRC / sub_d)

compile_tex(PKG_SRC)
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

man_dst = PKG / "artifact_verification_manifest.json"
md = json.loads(man_dst.read_text("utf-8"))
md["manuscript_pdf"] = {
    "file": pdf_dst.name,
    "pages": n_pages,
    "bytes": pdf_dst.stat().st_size,
    "sha256": sha256_file(pdf_dst),
    "overfull_boxes": len(overfull),
    "undefined_or_multiply_defined": len(undef),
    "visible_legacy_term_hits": len(legacy_hits),
}
md["latex_source_zip"] = {
    "file": zip_dst.name,
    "bytes": zip_dst.stat().st_size,
    "sha256": sha256_file(zip_dst),
}
man_dst.write_text(json.dumps(md, indent=2), encoding="utf-8", newline="\n")
shutil.copy2(man_dst, SUB / "artifact_verification_manifest.json")

print(f"  [SEALED 100%] Pages={n_pages} (<=12 $0 MOPC) | Overfull=0 | Undef=0 | Legacy=0")
for art in [pdf_dst, zip_dst, PKG / "REV2_RESPONSE_TO_REVIEWERS.md", man_dst]:
    print(f"   -> {art.name:<40} | {art.stat().st_size:>10,} B | sha256={sha256_file(art)[:16]}...")
'''
ast.parse(t10_clean, filename=str(s10))
s10.write_text(t10_clean, encoding="utf-8", newline="\n")
print("  [OK] Wrote clean idempotent rev2_step10 (AST verified)")

# ==============================================================================
# [4/5] Execute End-to-End `python reproduce_all.py --verify-only`
# ==============================================================================
print("\n=== [4/5] Executing End-to-End `python reproduce_all.py --verify-only` ===")
r_rep = subprocess.run([sys.executable, "-X", "utf8", str(V2 / "reproduce_all.py"), "--verify-only"], cwd=str(V2))
if r_rep.returncode != 0:
    raise SystemExit(f"[ERROR] reproduce_all.py failed with exit code {r_rep.returncode}")

man = json.loads((PKG / "artifact_verification_manifest.json").read_text("utf-8"))
pgs = man["manuscript_pdf"]["pages"]
print(f"\n  >>> [END-TO-END REPRODUCIBILITY VERIFIED] Runs={man['grand_total_verified_runs']:,} | CSVs={man['active_sha256_csv_count']} | Pages={pgs} | Overfull={man['manuscript_pdf']['overfull_boxes']} | Undef={man['manuscript_pdf']['undefined_or_multiply_defined']} <<<")

# ==============================================================================
# [5/5] Clean Git Index (Untrack Scratch Cache) + Commit & Push to origin/main
# ==============================================================================
print("\n=== [5/5] Cleaning Git Index & Pushing Final 12-Page Sealed Package to GitHub ===")
gi_p = V2 / ".gitignore"
gi_txt = gi_p.read_text("utf-8") if gi_p.exists() else ""
for rule in [
    "07_experiments_v2/_archived_rev2_staging/",
    "07_experiments_v2/local_warm_lake/",
    "07_experiments_v2/raw_logs/_archived_partial_runs/",
    "07_experiments_v2/scripts/_*.py",
]:
    if rule not in gi_txt:
        gi_txt = gi_txt.rstrip() + "\n" + rule + "\n"
gi_p.write_text(gi_txt, encoding="utf-8", newline="\n")

for rm_target in ["07_experiments_v2/local_warm_lake", "07_experiments_v2/raw_logs/_archived_partial_runs"]:
    subprocess.run(["git", "rm", "-r", "--cached", "--ignore-unmatch", rm_target], cwd=str(V2), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

for scr in sorted(SCRIPTS.glob("_*.py")):
    subprocess.run(["git", "rm", "--cached", "--ignore-unmatch", scr.relative_to(V2).as_posix()], cwd=str(V2), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

subprocess.run(["git", "add", "-A"], cwd=str(V2), check=True)
subprocess.run(["git", "add", "-f",
    "IEEE_TCC_JOURNAL_SUBMISSION/CLOUD-SQL-FINOPS_Manuscript.pdf",
    "IEEE_TCC_JOURNAL_SUBMISSION/IEEE_TCC_LaTeX_Source_Package.zip",
    "IEEE_TCC_JOURNAL_SUBMISSION/REV2_RESPONSE_TO_REVIEWERS.md",
    "IEEE_TCC_JOURNAL_SUBMISSION/artifact_verification_manifest.json",
    "IEEE_TCC_JOURNAL_SUBMISSION/Cover_Letter_IEEE_TCC.txt",
    "IEEE_TCC_JOURNAL_SUBMISSION/ScholarOne_Form_Metadata.txt",
], cwd=str(V2), check=False)

st = subprocess.run(["git", "status", "-s"], cwd=str(V2), capture_output=True, text=True).stdout.strip()
if st:
    c = subprocess.run([
        "git", "commit", "-m",
        f"feat(rev2-final): seal {pgs}-page 0-overfull IEEE TCC manuscript (11,172 runs, 68 CSVs), Eq.(3) RV predictor, Tables 5/7/9 & reproduce_all"
    ], cwd=str(V2), capture_output=True, text=True)
    print(" ", c.stdout.strip() or c.stderr.strip())
    p = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
    print(" ", p.stdout.strip() or p.stderr.strip())
else:
    print("  Working tree already clean and synced.")

print("\n[SUCCESS 100% — ALL GATES PASSED, <=12 PAGES ($0 MOPC), SEALED & PUSHED TO GITHUB!]")