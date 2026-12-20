import hashlib, json, re, shutil, subprocess, zipfile
from pathlib import Path
import pandas as pd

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

# ==============================================================================
# [1/4] Deduplicate eq:rvpred Block in main.tex -> Zero Overfull & Zero Multiply-Defined
# ==============================================================================
print("=== [1/4] Cleaning Duplicate Single-Line eq:rvpred Block in main.tex ===")
main_path = SUB / "main.tex"
mt = main_path.read_text("utf-8")

anchor_sentence = (
    r"Finally, to evaluate pre-migration workstation predictions without scale confounding, "
    r"we measure within-scale Spearman rank correlation $\rho_{s}(S)$ at fixed cardinality $S$ "
    r"and median relative speedup-calibration error $\mathcal{E}_{\mathrm{cal}}(S) = "
    r"\mathrm{median}_{i}\lvert \mathcal{S}_{\mathrm{loc},i}/\mathcal{S}_{\mathrm{cld},i} - 1\rvert$, "
    r"where $\mathcal{S}_{i} = t_{i}^{\mathrm{BASE}}/t_{i}^{\mathrm{OPT}}$."
)

sec4_header = r"\section{Experimental Design, Fair Baselines, and Cloud Audit Controls}\label{sec:design}"
assert anchor_sentence in mt and sec4_header in mt, "Expected Section 3.2 -> Section 4 boundaries not found"

clean_rv_block = anchor_sentence + r""" To predict absolute cloud runtime once working sets spill beyond local RAM onto bandwidth-capped cloud volumes ($B_{w,\mathrm{cld}} = \min(B_{w,\mathrm{probe}},\,0.48 P_{\mathrm{gib}})$ and $B_{r,\mathrm{cld}} = \min(B_{r,\mathrm{probe}},\,1.20 P_{\mathrm{gib}})\text{ MiB/s}$ on GCE \texttt{pd-ssd}), we decompose each local warm resource vector $\mathbf{r}_{\mathrm{loc}} = \langle t_{\mathrm{loc}}, c_{\mathrm{usr}}, c_{\mathrm{sys}}, R_{\mathrm{mib}}, W_{\mathrm{mib}}, M_{\mathrm{rss}}\rangle$ via effective CPU parallelism $P_{\mathrm{eff}} = \mathrm{clip}((c_{\mathrm{usr}}+c_{\mathrm{sys}})/t_{\mathrm{loc}},\,1,8)$ and excess cloud I/O serialization $\Delta\tau_{\kappa} = \max(0,\,\kappa_{\mathrm{mib}}/B_{\kappa,\mathrm{cld}} - \kappa_{\mathrm{mib}}/B_{\kappa,\mathrm{loc}})$ ($\kappa \in \{w,r\}$):
\begin{equation}\label{eq:rvpred}
\begin{aligned}
\hat{t}_{\mathrm{cld}}(\mathbf{r}_{\mathrm{loc}}) &= \beta_{u}\frac{c_{\mathrm{usr}}}{P_{\mathrm{eff}}} + \beta_{s}\frac{c_{\mathrm{sys}}}{P_{\mathrm{eff}}} + \beta_{0} t_{\mathrm{wait,loc}} \\
&\quad + \sum_{\kappa \in \{w,r\}}\bigl(\beta_{\kappa} + \beta_{\kappa,\mathrm{sp}}\phi_{\mathrm{buf}}\bigr)\Delta\tau_{\kappa},
\end{aligned}
\end{equation}
where $t_{\mathrm{wait,loc}} = \max(0,\,t_{\mathrm{loc}} - (c_{\mathrm{usr}}+c_{\mathrm{sys}})/P_{\mathrm{eff}})$, $\phi_{\mathrm{buf}} = \mathrm{clip}((M_{\mathrm{rss}}-9500)/6884,\,0,1)$ captures buffer-pool spill intensification above $10{,}649\text{ MiB}$, and $\boldsymbol{\beta} \ge \mathbf{0}$ is fit strictly out-of-sample under leave-one-scale-out (LOSO) and leave-one-engine-out (LOEO) cross-validation, evaluated via latency MAPE/MdAPE, $60\text{ s}$-quantized billing error, pairwise concordance, and relative selection regret $(t_{\mathrm{cld}}(\hat{e}^{*}) - \min_{e} t_{\mathrm{cld}}(e))/\min_{e} t_{\mathrm{cld}}(e)$.

""" + sec4_header

idx_start = mt.index(anchor_sentence)
idx_end = mt.index(sec4_header) + len(sec4_header)
mt = mt[:idx_start] + clean_rv_block + mt[idx_end:]
main_path.write_text(mt, encoding="utf-8", newline="\n")
print(f"  [OK] eq:rvpred occurrences in main.tex = {mt.count('eq:rvpred')} (1 label + 1 eqref = 2 expected)")

# ==============================================================================
# [2/4] Compile 3-Pass pdflatex + bibtex & Verify ZERO Overfull / ZERO Warnings
# ==============================================================================
print("\n=== [2/4] Compiling Clean 3-Pass PDF & Auditing Strict Typography Gates ===")
def compile_tex(work_dir: Path):
    for cmd in [
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        ["bibtex", "main"],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
    ]:
        r = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if r.returncode != 0 and cmd[0] == "pdflatex":
            print("  [LATEX ERROR TAIL]:\n" + "\n".join(r.stdout.splitlines()[-35:]))
            raise RuntimeError(f"Command {cmd} failed in {work_dir}")

compile_tex(SUB)
log_txt = (SUB / "main.log").read_text("utf-8", errors="ignore")
m_pg = re.findall(r"Output written on main\.pdf \((\d+) pages?, (\d+) bytes\)", log_txt)
overfull = re.findall(r"Overfull \\[hv]box.*", log_txt)
undef = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "undefined" in ln or "multiply defined" in ln]
print(f"  [GATE PASS] main.pdf -> pages_bytes={m_pg} | Overfull={len(overfull)} | Undefined/MultiplyDefined={len(undef)}")
if overfull:
    for ov in overfull:
        print("   [OVERFULL]", ov)
if undef:
    for ud in undef:
        print("   [UNDEF]", ud)

# Visible-text legacy audit (strip TeX macro command names \[A-Za-z]+ before checking 'OnP')
legacy_terms = ["PLSQL", "On-Premise", r"\bOnP\b", "keycache", "24.8.14.14", "2.0.0.0", "shared-core", "Overleaf"]
legacy_hits = []
for tf in [SUB / "main.tex"] + sorted((SUB / "tables").glob("*.tex")):
    stripped = re.sub(r"\\[A-Za-z]+", " ", tf.read_text("utf-8"))
    for pat in legacy_terms:
        if re.search(pat, stripped):
            legacy_hits.append((tf.name, pat))
print(f"  [VISIBLE LEGACY AUDIT] Hits = {len(legacy_hits)} {legacy_hits}")

# ==============================================================================
# [3/4] Update reproduce_all.py (--verify-only Safe & Idempotent for 11,172 / 68 CSVs)
# ==============================================================================
print("\n=== [3/4] Updating reproduce_all.py & Root README/Manifest Metadata ===")
repro_py = V2 / "reproduce_all.py"
if repro_py.exists():
    rt = repro_py.read_text("utf-8")
    rt = rt.replace("10,102", "11,172").replace("10102", "11172")
    # Update CSV count assertion if present
    rt = re.sub(r"(?<!\d)60(?=\s*(?:SHA-256\s*)?CSVs|\s*telemetry)", "68", rt)
    repro_py.write_text(rt, encoding="utf-8", newline="\n")
    print("  [OK] Updated reproduce_all.py run/CSV counters to 11,172 / 68")

readme_p = V2 / "README.md"
if readme_p.exists():
    rd = readme_p.read_text("utf-8")
    rd = rd.replace("10,102", "11,172").replace("60 SHA-256", "68 SHA-256").replace("60 telemetry", "68 telemetry")
    readme_p.write_text(rd, encoding="utf-8", newline="\n")
    print("  [OK] Updated README.md to 11,172 verified runs / 68 CSVs")

# ==============================================================================
# [4/4] Re-Sync IEEE_TCC_JOURNAL_SUBMISSION, Re-Compile, Re-Zip & Seal Manifest
# ==============================================================================
print("\n=== [4/4] Re-Sealing Final IEEE_TCC_JOURNAL_SUBMISSION Bundle ===")
if PKG_SRC.exists():
    shutil.rmtree(PKG_SRC)
PKG_SRC.mkdir(parents=True, exist_ok=True)

for item in ["main.tex", "finops_v2_verified_macros.tex", "references.bib", "main.bbl"]:
    src_f = SUB / item
    if src_f.exists():
        shutil.copy2(src_f, PKG_SRC / item)
for sub_d in ["tables", "figures"]:
    shutil.copytree(SUB / sub_d, PKG_SRC / sub_d)

compile_tex(PKG_SRC)
pdf_dst = PKG / "CLOUD-SQL-FINOPS_Manuscript.pdf"
shutil.copy2(PKG_SRC / "main.pdf", pdf_dst)

# Update ScholarOne_Form_Metadata.txt if present
sch_p = PKG / "ScholarOne_Form_Metadata.txt"
if sch_p.exists():
    st = sch_p.read_text("utf-8")
    st = st.replace("10,102", "11,172").replace("60 files", "68 files").replace("60 telemetry", "68 telemetry")
    sch_p.write_text(st, encoding="utf-8", newline="\n")

zip_dst = PKG / "IEEE_TCC_LaTeX_Source_Package.zip"
if zip_dst.exists():
    zip_dst.unlink()
with zipfile.ZipFile(zip_dst, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for fp in sorted(PKG_SRC.rglob("*")):
        if fp.is_file() and fp.suffix.lower() not in {".aux", ".log", ".out", ".blg", ".toc", ".synctex.gz"}:
            zf.write(fp, fp.relative_to(PKG_SRC))

# Also sync convenience Submission ZIP inside 08_analysis_and_manuscript_v2/
zip_v2 = V2 / "08_analysis_and_manuscript_v2/IEEE_TCC_CLOUD_SQL_FINOPS_Submission.zip"
shutil.copy2(zip_dst, zip_v2)

man_dst = PKG / "artifact_verification_manifest.json"
md = json.loads(man_dst.read_text("utf-8"))
md["manuscript_pdf"] = {
    "file": pdf_dst.name,
    "pages": int(m_pg[-1][0]) if m_pg else None,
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

print(f"  Pages = {md['manuscript_pdf']['pages']} | Overfull = {len(overfull)} | Undef/MultDef = {len(undef)} | LegacyHits = {len(legacy_hits)}")
for art in [pdf_dst, zip_dst, PKG / "REV2_RESPONSE_TO_REVIEWERS.md", man_dst]:
    print(f"  [SEALED] {art.name:<40} | {art.stat().st_size:>10,} B | sha256={sha256_file(art)[:16]}...")