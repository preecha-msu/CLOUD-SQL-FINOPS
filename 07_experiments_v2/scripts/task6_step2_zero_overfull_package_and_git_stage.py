import re, subprocess, zipfile
from pathlib import Path

V2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
ANA = V2 / "08_analysis_and_manuscript_v2"

# 1. Inspect lines 100-118 of main.tex and fix the exact 7.25pt Overfull \hbox at line 109
m_path = SUB / "main.tex"
lines  = m_path.read_text("utf-8").splitlines()
print("=== [INSPECT main.tex L102-L116] ===")
for idx in range(101, min(116, len(lines))):
    print(f"  L{idx+1}: {lines[idx]}")

m_txt = "\n".join(lines) + "\n"
# Shorten inline math / texttt strings around lines 105-115 so TeX wraps cleanly within column width
m_txt = m_txt.replace(
    r"Equating $C_{\mathrm{total}}^{(a,\tau)}(\mathbf{r}_{\mathrm{opt}}, H_{\mathrm{cal}}^{*}) \allowbreak = \allowbreak C_{\mathrm{total}}^{(a,\tau)}(\mathbf{r}_{\mathrm{base}}, H_{\mathrm{cal}}^{*})$ yields the piecewise break-even horizon $H_{\mathrm{cal}}^{*}$ (months):",
    r"Setting $C_{\mathrm{total}}^{(a,\tau)}(\mathbf{r}_{\mathrm{opt}}, H_{\mathrm{cal}}^{*}) = C_{\mathrm{total}}^{(a,\tau)}(\mathbf{r}_{\mathrm{base}}, H_{\mathrm{cal}}^{*})$ yields the piecewise break-even retention horizon $H_{\mathrm{cal}}^{*}$ (in months):"
)
m_txt = m_txt.replace(
    r"\Psi_{\mathrm{ded}}  &= \frac{P_{\mathrm{gib}}(D_{\mathrm{base}}) t_{\mathrm{base}} - P_{\mathrm{gib}}(D_{\mathrm{opt}}) t_{\mathrm{opt}}}{3600\, H_{\mathrm{mo}}\, \Delta P}.",
    r"\Psi_{\mathrm{ded}}  &= \frac{P_{\mathrm{gib}}(D_{\mathrm{base}})\, t_{\mathrm{base}} - P_{\mathrm{gib}}(D_{\mathrm{opt}})\, t_{\mathrm{opt}}}{3600\, H_{\mathrm{mo}}\, \Delta P}."
)
# Also fix equation (4) if it is line 109 (C_ret equation can exceed column width by ~7pt with equation number)
m_txt = m_txt.replace(
    r"C_{\mathrm{ret}}^{(\tau)}(\mathbf{r}, H_{\mathrm{cal}}) = P_{\mathrm{gib}}(D_{\mathrm{disk}}) R_{\mathrm{stor}}^{(\tau)} \max\!\left(0,\, H_{\mathrm{cal}} - \frac{t_{\mathrm{elap}}}{3600 H_{\mathrm{mo}}}\right).",
    r"C_{\mathrm{ret}}^{(\tau)}(\mathbf{r}, H_{\mathrm{cal}}) = P_{\mathrm{gib}}(D_{\mathrm{disk}})\, R_{\mathrm{stor}}^{(\tau)} \max\!\Bigl(0,\, H_{\mathrm{cal}} - \tfrac{t_{\mathrm{elap}}}{3600 H_{\mathrm{mo}}}\Bigr)."
)
m_path.write_text(m_txt, encoding="utf-8")

for _ in (1, 2):
    r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
                       cwd=str(SUB), capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout[-2000:]

log_txt = (SUB / "main.log").read_text("utf-8", errors="replace")
m_pages = re.search(r"Output written on main\.pdf \((\d+) pages?, (\d+) bytes\)", log_txt)
undef_refs = re.findall(r"LaTeX Warning: (?:Reference|Citation) .* undefined.*", log_txt)
overfull_h = [ln for ln in log_txt.splitlines() if "Overfull \\hbox" in ln]
print(f"\n[PDF FINAL CHECK] Pages={m_pages.group(1)} | Size={int(m_pages.group(2)):,} B | Undefined={len(undef_refs)} | Overfull \\hbox={len(overfull_h)}")
for oh in overfull_h:
    print("  ->", oh)

# 2. Update Cover_Letter_IEEE_TCC.txt to align with the 5,060-run empirical corpus
cover_txt = """Dear Editor-in-Chief and Associate Editors,
IEEE Transactions on Cloud Computing

Please find enclosed our manuscript entitled "PLSQL-FINOPS: A Two-Dimensional Taxonomy and Empirical Cost-Performance Benchmark of Five Open-Source Database Engines Up to 10^8 Rows Across On-Premise and Google Cloud" for consideration as a regular paper in IEEE Transactions on Cloud Computing.

Key contributions and methodological highlights of this submission include:
1. Cloud Storage-Virtualization & Live 10^8-Row Five-Engine Evaluation: We evaluate PostgreSQL 17.12, MySQL 8.4.9, MariaDB 12.3 (procedural PL/SQL-compatibility mode), ClickHouse 24.8, and DuckDB 2.0 across 5,060 SHA-256-verified executions, including a 270-run 3-tier Google Compute Engine block-storage study (networked pd-balanced, networked pd-ssd, and hypervisor-attached Local NVMe) and a complete five-engine 10^8-row quiesced campaign on live GCE n2d-standard-8 under strict 16 GiB hard-cgroup parity (65% internal buffer rule).
2. Controlled Kernel & Out-of-Core Ablations: We pair 5M-row WAL/redo capacity (128 MiB vs. 2 GiB) and 50K-row chunked-DML ablations with true out-of-core 20M-row hard-cgroup scaling (4/8/16 GiB), checksum-verified 60M-row TPC-H SF=10 multi-table joins, and real-data lineitem codec evaluations.
3. Zero-Overlap Right-Sized Elastic Cloud FinOps Model: We formulate an execution-versus-retention cost and break-even model distinguishing static over-provisioned volumes from right-sized elastic block allocations across On-Demand and Committed Use Discounts (1-Yr and 3-Yr CUD).

All container digests (@sha256), orchestration scripts, raw telemetry CSVs, and SHA-256 manifests are openly archived under the MIT License at https://github.com/preecha-msu/PLSQL-FINOPS. This manuscript is original, has not been published previously, and is not under consideration elsewhere.

Sincerely,
Preecha Noiumkar
Department of Information Technology, Faculty of Informatics
Mahasarakham University, Thailand
E-mail: preecha.n@msu.ac.th
"""
(ANA / "Cover_Letter_IEEE_TCC.txt").write_text(cover_txt, encoding="utf-8")

# 3. Build ScholarOne submission archive (IEEE_TCC_Submission_Bundle_v2.zip)
zip_fp = ANA / "IEEE_TCC_Submission_Bundle_v2.zip"
bundle_files = (
    [SUB / "main.tex", SUB / "main.bbl", SUB / "main.pdf", SUB / "references.bib", SUB / "finops_v2_verified_macros.tex"]
    + sorted((SUB / "tables").glob("*.tex"))
    + sorted((SUB / "figures").glob("*.pdf"))
)
with zipfile.ZipFile(zip_fp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for bf in bundle_files:
        zf.write(bf, arcname=bf.relative_to(SUB).as_posix())
print(f"[BUNDLE] Built {zip_fp.relative_to(V2)} ({zip_fp.stat().st_size:,} bytes, {len(bundle_files)} files)")

# 4. Refine .gitignore to exclude generated scratch datasets & stage verified artifacts
gi_p = V2 / ".gitignore"
gi_s = gi_p.read_text("utf-8") if gi_p.exists() else ""
for extra_rule in ["01_workloads/pilot_generated/", "07_experiments_v2/data_lake/", "*.tar.gz"]:
    if extra_rule not in gi_s:
        gi_s = gi_s.rstrip() + "\n" + extra_rule + "\n"
gi_p.write_text(gi_s, encoding="utf-8")

paths_to_stage = [
    ".gitignore",
    "07_experiments_v2/gcp_cloud_payload",
    "07_experiments_v2/raw_logs/gcp_live_3tier_and_100m_5engines",
    "07_experiments_v2/raw_logs_5engines_oss",
    "07_experiments_v2/scripts",
    "08_analysis_and_manuscript_v2",
]
for rel_p in paths_to_stage:
    if (V2 / rel_p).exists():
        subprocess.run(["git", "add", rel_p], cwd=str(V2), check=True)

# Verify no staged file exceeds 25 MB
staged_out = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=str(V2), capture_output=True, text=True).stdout.splitlines()
oversized = []
for sp in staged_out:
    fp = V2 / sp
    if fp.exists() and fp.is_file() and fp.stat().st_size > 25 * 1048576:
        oversized.append((sp, fp.stat().st_size))
assert not oversized, f"Blocked oversized staged files (>25 MB): {oversized}"
print(f"[GIT STAGE] Safely staged {len(staged_out)} verified files (all < 25 MB).")
for sp in staged_out[:35]:
    print("  +", sp)
if len(staged_out) > 35:
    print(f"  ... and {len(staged_out) - 35} more files.")