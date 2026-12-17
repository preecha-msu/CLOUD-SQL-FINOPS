import hashlib, json, re, subprocess
from pathlib import Path

V2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

# 1. Fix line 109 Overfull \hbox (7.25pt) in main.tex via \allowbreak around '='
m_path = SUB / "main.tex"
m_txt  = m_path.read_text("utf-8")
old_eq_inline = r"Equating $C_{\mathrm{total}}^{(a,\tau)}(\mathbf{r}_{\mathrm{opt}}, H_{\mathrm{cal}}^{*}) = C_{\mathrm{total}}^{(a,\tau)}(\mathbf{r}_{\mathrm{base}}, H_{\mathrm{cal}}^{*})$ yields"
new_eq_inline = r"Equating $C_{\mathrm{total}}^{(a,\tau)}(\mathbf{r}_{\mathrm{opt}}, H_{\mathrm{cal}}^{*}) \allowbreak = \allowbreak C_{\mathrm{total}}^{(a,\tau)}(\mathbf{r}_{\mathrm{base}}, H_{\mathrm{cal}}^{*})$ yields"
if old_eq_inline in m_txt:
    m_txt = m_txt.replace(old_eq_inline, new_eq_inline)
    m_path.write_text(m_txt, encoding="utf-8")
    print("[FIX 1] Applied \\allowbreak on inline break-even condition in main.tex.")

# 2. Check & update generate_fig1_v2_workflow.py if it embeds old 4,872 run count
fig1_script = V2 / "07_experiments_v2/scripts/generate_fig1_v2_workflow.py"
if fig1_script.exists():
    f1_txt = fig1_script.read_text("utf-8", errors="replace")
    if "4,872" in f1_txt or "4872" in f1_txt:
        f1_new = f1_txt.replace("4,872", "5,060").replace("4872", "5060")
        fig1_script.write_text(f1_new, encoding="utf-8")
        r_f1 = subprocess.run(["python", str(fig1_script)], cwd=str(V2), capture_output=True, text=True)
        print(f"[FIX 2] Updated Fig. 1 generator (4,872 -> 5,060) & ran script (rc={r_f1.returncode}).")
        if r_f1.returncode != 0:
            print("  Fig1 stderr:", r_f1.stderr[-500:])
    else:
        print("[CHECK 2] generate_fig1_v2_workflow.py has no hardcoded 4,872 string.")

# 3. Recompile main.pdf (2 passes) and verify 0 Overfull \hbox & 0 undefined refs
for pass_no in (1, 2):
    r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
                       cwd=str(SUB), capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout[-2000:]

log_txt = (SUB / "main.log").read_text("utf-8", errors="replace")
m_pages = re.search(r"Output written on main\.pdf \((\d+) pages?, (\d+) bytes\)", log_txt)
undef_refs = re.findall(r"LaTeX Warning: (?:Reference|Citation) .* undefined.*", log_txt)
overfull_h = [ln for ln in log_txt.splitlines() if "Overfull \\hbox" in ln]

print(f"[PDF VERIFY] Pages={m_pages.group(1)} | Size={int(m_pages.group(2)):,} B | Undefined={len(undef_refs)} | Overfull \\hbox={len(overfull_h)}")
for oh in overfull_h:
    print("  ->", oh)

# 4. Update SHA-256 manifest of all verified telemetry CSVs & manuscript artifacts
manifest_entries = []
artifact_paths = (
    sorted((V2 / "07_experiments_v2/raw_logs/gcp_live_3tier_and_100m_5engines").glob("*.*"))
    + sorted((V2 / "07_experiments_v2/raw_logs_5engines_oss").glob("*.csv"))
    + sorted((V2 / "07_experiments_v2/raw_logs/gcp_dual_arch").rglob("telemetry_*.csv"))
    + [SUB / "main.tex", SUB / "main.pdf", SUB / "finops_v2_verified_macros.tex", SUB / "references.bib"]
    + sorted((SUB / "tables").glob("*.tex"))
    + sorted((SUB / "figures").glob("*.pdf"))
)
for fp in artifact_paths:
    if fp.exists() and fp.is_file():
        manifest_entries.append({
            "relative_path": fp.relative_to(V2).as_posix(),
            "bytes": fp.stat().st_size,
            "sha256": hashlib.sha256(fp.read_bytes()).hexdigest()
        })
man_fp = V2 / "08_analysis_and_manuscript_v2/sha256_verified_corpus_5060runs.json"
man_fp.write_text(json.dumps({"verified_runs": 5060, "artifact_count": len(manifest_entries), "artifacts": manifest_entries}, indent=2), encoding="utf-8")
print(f"[MANIFEST] Wrote {len(manifest_entries)} SHA-256 entries -> {man_fp.relative_to(V2)}")

# 5. Protect .gitignore against multi-GB scratch CSV directories (>100 MB GitHub limit)
gi_path = V2 / ".gitignore"
gi_txt  = gi_path.read_text("utf-8") if gi_path.exists() else ""
ignore_rules = [
    "07_experiments_v2/tpch_sf10_verified_data/",
    "07_experiments_v2/task3_outofcore_ablation_data/",
    "07_experiments_v2/tpch_parity_gate_tmp/",
    "07_experiments_v2/data_lake/canonical_fact_1m.csv",
    "07_experiments_v2/raw_logs/gcp_dual_arch/*/fact_tx.csv",
    "07_experiments_v2/raw_logs/gcp_dual_arch/*/dirty_src.csv",
    "*.aux", "*.bbl", "*.blg", "*.log", "*.out"
]
added_gi = []
for rule in ignore_rules:
    if rule not in gi_txt:
        gi_txt = gi_txt.rstrip() + "\n" + rule + "\n"
        added_gi.append(rule)
if added_gi:
    gi_path.write_text(gi_txt, encoding="utf-8")
    print(f"[GITIGNORE] Added {len(added_gi)} scratch-data exclusions to prevent >100MB GitHub push failure.")

st = subprocess.run(["git", "status", "--short"], cwd=str(V2), capture_output=True, text=True)
print("\n=== [GIT STATUS PREFLIGHT] ===")
print(st.stdout[:3000] if st.stdout else "(Clean working tree or no git repo at root)")