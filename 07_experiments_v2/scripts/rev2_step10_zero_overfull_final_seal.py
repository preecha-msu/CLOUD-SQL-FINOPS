import hashlib, json, re, shutil, subprocess, zipfile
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
    bang_nl = chr(10) + "! "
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
            if not ((work_dir / "main.pdf").exists() and "Output written on main.pdf" in ltxt and bang_nl not in ltxt):
                print("  [LATEX ERROR TAIL]:\n" + "\n".join(r.stdout.splitlines()[-35:]))
                raise RuntimeError(f"Command {cmd} failed in {work_dir}")

print("=== [1/4] Normalizing eq:rvpred & Adaptive <=12-Page IEEEtran Layout ===")
shutil.copy2(SUB / "finops_v2_verified_macros.tex", V2 / "08_analysis_and_manuscript_v2/finops_v2_verified_macros.tex")

main_path = SUB / "main.tex"
mt = main_path.read_text("utf-8")

# Strip any previous layout-tune block for 100% idempotency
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

profiles = [
    ("Tier-1 (0.88 fig, standard compact float glue)", "0.88\\textwidth", 5.0, 4.0, 3.0, "1.000"),
    ("Tier-2 (0.83 fig, tight float/caption glue)",    "0.83\\textwidth", 4.0, 3.0, 2.0, "0.988"),
    ("Tier-3 (0.79 fig, ultra-compact glue)",          "0.79\\textwidth", 3.5, 2.5, 1.5, "0.974"),
    ("Tier-4 (0.76 fig, max-compact glue)",            "0.76\\textwidth", 3.0, 2.0, 1.0, "0.958"),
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

print("=== [2/4] Auditing Zero Visible Legacy Terminology ===")
legacy_terms = ["PLSQL", "On-Premise", r"\bOnP\b", "keycache", "24.8.14.14", "2.0.0.0", "shared-core", "Overleaf"]
legacy_hits = []
for tf in [SUB / "main.tex"] + sorted((SUB / "tables").glob("*.tex")):
    stripped = re.sub(r"\\[A-Za-z]+", " ", tf.read_text("utf-8"))
    for pat in legacy_terms:
        if re.search(pat, stripped):
            legacy_hits.append((tf.name, pat))
assert len(legacy_hits) == 0, f"Legacy terms found: {legacy_hits}"
print("  [PASS] Visible legacy hits = 0")

print("=== [3/4] Updating README.md & ScholarOne Metadata Counters ===")
for doc_p in [V2 / "README.md", PKG / "ScholarOne_Form_Metadata.txt"]:
    if doc_p.exists():
        dt = doc_p.read_text("utf-8").replace("10,102", "11,172").replace("60 SHA-256", "68 SHA-256").replace("60 telemetry", "68 telemetry").replace("60 files", "68 files")
        doc_p.write_text(dt, encoding="utf-8", newline="\n")

print("=== [4/4] Re-Sealing IEEE_TCC_JOURNAL_SUBMISSION Bundle ===")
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
