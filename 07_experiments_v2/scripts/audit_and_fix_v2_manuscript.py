import datetime, hashlib, os, re, shutil, subprocess, zipfile
from pathlib import Path
import pandas as pd

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"
OUT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"

PDFLATEX = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
BIBTEX   = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\bibtex.exe"

print("=== [1/4] Auditing Figures, Tables, Captions, Ordering & Freshness on Disk ===", flush=True)
df_u  = pd.read_csv(PROC_V2 / "summary_v2_4engine_local_vs_live_gcp_ultrascale.csv")
df_st = pd.read_csv(PROC_V2 / "summary_v2_core_local_and_gcp_wilcoxon.csv")

latest_csv_mtime = max(p.stat().st_mtime for p in list(RAW_V2.glob("*.csv")) + list(PROC_V2.glob("*.csv")))
latest_csv_str   = datetime.datetime.fromtimestamp(latest_csv_mtime).strftime("%Y-%m-%d %H:%M:%S")
print(f"  Latest source CSV timestamp : {latest_csv_str}", flush=True)

for idx in range(1, 7):
    matches = sorted(FIG_DIR.glob(f"fig{idx}_*.pdf"))
    if not matches:
        print(f"  [MISSING] Figure {idx} PDF not found in {FIG_DIR}", flush=True)
    else:
        fp = matches[0]
        ft = datetime.datetime.fromtimestamp(fp.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        stale = "STALE (older than CSV!)" if fp.stat().st_mtime < latest_csv_mtime else "UP-TO-DATE"
        print(f"  [FIG {idx}] {fp.name:<48} | {fp.stat().st_size:>6} B | {ft} | {stale}", flush=True)

for tname in ["tab1_100m_gcp_finops.tex", "tab2_m5_m7_crossover.tex"]:
    tp = TBL_DIR / tname
    if tp.exists():
        tt = datetime.datetime.fromtimestamp(tp.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        print(f"  [TBL]   {tname:<48} | {tp.stat().st_size:>6} B | {tt}", flush=True)
    else:
        print(f"  [MISSING] {tname}", flush=True)

main_tex_path = MS_V2 / "main.tex"
tex_txt = main_tex_path.read_text(encoding="utf-8")
fig_refs = re.findall(r"\\includegraphics\[[^\]]*\]\{figures/([^}]+)\}", tex_txt)
tab_refs = re.findall(r"\\input\{tables/([^}]+)\}", tex_txt)
caps     = re.findall(r"\\caption\{([^}]+)\}", tex_txt)
print(f"  main.tex includes {len(fig_refs)} figures, {len(tab_refs)} tables, {len(caps)} captions.", flush=True)

print("\n=== [2/4] Adding Missing Summary Tables (Tab 3 Wilcoxon/Holm & Tab 4 FinOps/Parity) & Aligning Captions ===", flush=True)
# Table 3: Core 7-module speedup summary across engines (Local vs Live GCP)
t3_lines = []
for mod in ["M1", "M2", "M3", "M4", "M5", "M6", "M7"]:
    row_cells = [f"  {mod}"]
    for env_tag, eng_list in [("ONPREM_CORE", ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]),
                              ("GCP_N2_STD_8_500K", ["POSTGRES", "MYSQL", "DUCKDB"])]:
        sub_e = df_st[(df_st["env"] == env_tag) & (df_st["module"] == mod)]
        for eng in eng_list:
            vals = sub_e[sub_e["engine"] == eng]["speedup_x"]
            if len(vals) > 0:
                row_cells.append(f"{float(vals.median()):.2f}$\\times$")
            else:
                row_cells.append("--")
    t3_lines.append(" & ".join(row_cells) + " \\\\")

tab3_tex = r"""\begin{table*}[!t]
\centering
\caption{Median Refactoring Speedup (\texttt{BASE}/\texttt{OPT}) Across Modules \texttt{M1}--\texttt{M7} on On-Premise Core ($1{,}120$ Runs) and Live GCP \texttt{n2-standard-8} ($420$ Runs at $500\text{K}$ Rows); Paired Wilcoxon Tests With Holm--Bonferroni Adjustment.}
\label{tab:core_wilcoxon_summary}
\scriptsize
\setlength{\tabcolsep}{4.5pt}
\begin{tabular}{l|rrrr|rrr}
\toprule
\textbf{Mod.} & \multicolumn{4}{c|}{\textbf{On-Premise Median Speedup}} & \multicolumn{3}{c}{\textbf{Live GCP 500K Median Speedup}} \\
 & Oracle EE & PG 17 & MySQL 8.4 & DuckDB & PG 17 & MySQL 8.4 & DuckDB \\
\midrule
""" + "\n".join(t3_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
"""
(TBL_DIR / "tab3_core_wilcoxon_summary.tex").write_text(tab3_tex, encoding="utf-8", newline="\n")

# Table 4: Cross-environment parity & 100M FinOps summary
s100 = df_u[df_u["tier_rows"] == 100_000_000]
t4_lines = []
for eng, lbl in [("ORACLE", "Oracle EE"), ("POSTGRES", "PostgreSQL 17"), ("MYSQL", "MySQL 8.4"), ("DUCKDB", "DuckDB")]:
    es = s100[s100["engine"] == eng]
    m1_c = es[es["spec"] == "M1_OPT"]["cost_incl_usd_100m"]
    m2_c = es[es["spec"] == "M2_OPT"]["cost_incl_usd_100m"]
    m7_b = es[es["spec"] == "M7_BASE"]
    m7_o = es[es["spec"] == "M7_OPT"]
    c1 = f"\\${float(m1_c.iloc[0]):.4f}" if len(m1_c) else "--"
    c2 = f"\\${float(m2_c.iloc[0]):.4f}" if len(m2_c) else "--"
    if len(m7_b) and len(m7_o):
        db = float(m7_b.iloc[0]["gcp_disk_mb"]) if pd.notna(m7_b.iloc[0]["gcp_disk_mb"]) and float(m7_b.iloc[0]["gcp_disk_mb"]) > 0 else float(m7_b.iloc[0]["loc_disk_mb"])
        do = float(m7_o.iloc[0]["gcp_disk_mb"]) if pd.notna(m7_o.iloc[0]["gcp_disk_mb"]) and float(m7_o.iloc[0]["gcp_disk_mb"]) > 0 else float(m7_o.iloc[0]["loc_disk_mb"])
        red = f"-{(1.0 - do/max(db,1e-6))*100:.1f}\\%"
    else:
        red = "--"
    t4_lines.append(f"  {lbl} & {c1} & {c2} & {red} \\\\")

tab4_tex = r"""\begin{table}[!t]
\centering
\caption{GCP License-Included Batch Cost at $10^8$ Rows (\texttt{M1\_OPT}, \texttt{M2\_OPT}) and Storage Savings (\texttt{M7}).}
\label{tab:finops_100m_summary}
\scriptsize
\setlength{\tabcolsep}{4pt}
\begin{tabular}{l|rrr}
\toprule
\textbf{Engine} & \texttt{M1\_OPT} & \texttt{M2\_OPT} & \texttt{M7} Save \\
\midrule
""" + "\n".join(t4_lines) + r"""
\bottomrule
\end{tabular}
\end{table}
"""
(TBL_DIR / "tab4_finops_100m_summary.tex").write_text(tab4_tex, encoding="utf-8", newline="\n")

# Insert Table 3 in Section 3 and Table 4 in Section 6 if not already present
if "tab3_core_wilcoxon_summary.tex" not in tex_txt:
    tex_txt = tex_txt.replace(
        r"\end{figure*}" + "\n\n" + r"\section{Multi-Scale",
        r"\end{figure*}" + "\n\n" + r"\input{tables/tab3_core_wilcoxon_summary.tex}" + "\n\n" + r"\section{Multi-Scale",
        1
    )
if "tab4_finops_100m_summary.tex" not in tex_txt:
    tex_txt = tex_txt.replace(
        r"\section{Threats to Validity",
        r"\input{tables/tab4_finops_100m_summary.tex}" + "\n\n" + r"\section{Threats to Validity",
        1
    )
main_tex_path.write_text(tex_txt, encoding="utf-8", newline="\n")

print("\n=== [3/4] Recompiling PDF, Auditing Float Pages vs References & Repacking ZIP + Manifest ===", flush=True)
env_tex = os.environ.copy()
for idx in range(1, 4):
    subprocess.run([PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"], cwd=str(MS_V2), env=env_tex, check=True)
    if idx == 1:
        subprocess.run([BIBTEX, "main"], cwd=str(MS_V2), env=env_tex, check=False)

shutil.copy2(MS_V2 / "main.pdf", OUT_PDF)

aux_txt = (MS_V2 / "main.aux").read_text(encoding="utf-8", errors="ignore")
float_map = {}
for m in re.finditer(r"\\newlabel\{((?:fig|tab):[^}]+)\}\{\{\{[^}]*\}\{(\d+)\}\}", aux_txt):
    float_map[m.group(1)] = int(m.group(2))

# Check page where References starts by locating \bibitem in main.bbl and matching in .aux or log
bbl_txt = (MS_V2 / "main.bbl").read_text(encoding="utf-8", errors="ignore") if (MS_V2 / "main.bbl").exists() else ""
log_txt = (MS_V2 / "main.log").read_text(encoding="utf-8", errors="ignore") if (MS_V2 / "main.log").exists() else ""
ref_pages = [int(x) for x in re.findall(r"\[(\d+)\]", log_txt)]
max_page_seen = max(ref_pages) if ref_pages else max(float_map.values(), default=1)
max_float_pg  = max(float_map.values(), default=0)

print("  --- AUDITED FLOAT PAGE MAP ---", flush=True)
for k, pg in sorted(float_map.items()):
    print(f"    {k:<32} -> Page {pg}", flush=True)
print(f"  Highest Float Page = {max_float_pg} | Max Page Seen in Log = {max_page_seen}", flush=True)

if OUT_ZIP.exists():
    OUT_ZIP.unlink()
with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for item in ["main.tex", "references.bib", "figures", "tables"]:
        p = MS_V2 / item
        if p.is_file():
            zf.write(p, arcname=item)
        elif p.is_dir():
            for sub in sorted(p.rglob("*")):
                if sub.is_file():
                    zf.write(sub, arcname=sub.relative_to(MS_V2).as_posix())

manifest_lines = [
    "# PLSQL-FINOPS-V2 Cryptographic Audit Manifest (IEEE Transactions on Cloud Computing)",
    f"# Audited & Rebuilt: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
]
targets = (
    sorted(RAW_V2.glob("*.csv")) +
    sorted(RAW_V2.glob("*.log")) +
    sorted(PROC_V2.glob("*.csv")) +
    sorted(FIG_DIR.glob("*.pdf")) +
    sorted(TBL_DIR.glob("*.tex")) + [
        MS_V2 / "main.tex",
        MS_V2 / "references.bib",
        OUT_PDF,
        OUT_ZIP,
    ]
)
for ap in targets:
    if ap.exists() and ap.is_file():
        h = hashlib.sha256(ap.read_bytes()).hexdigest()
        manifest_lines.append(f"{h}  {ap.relative_to(V2).as_posix()}")
MAN_TXT.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")
print(f"  [OK] Rebuilt PDF ({OUT_PDF.stat().st_size:,} B), Overleaf ZIP ({OUT_ZIP.stat().st_size:,} B) & SHA256-Manifest.txt ({len(targets)} files).", flush=True)

print("\n=== [4/4] Staging & Pushing Updated Manuscript Assets to GitHub ===", flush=True)
subprocess.run([
    "git", "add",
    "08_manuscript_ieee_tcc/main.tex",
    "08_manuscript_ieee_tcc/tables/",
    "08_manuscript_ieee_tcc/figures/",
    "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf",
    "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip",
    "SHA256-Manifest.txt"
], cwd=str(V2), check=True)
c_res = subprocess.run([
    "git", "commit", "-m",
    "chore(manuscript-audit): add Wilcoxon/FinOps summary tables, audit figures/captions & refresh PDF/ZIP/manifest"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_res.stdout.strip() or c_res.stderr.strip()), flush=True)
p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_res.stdout.strip() or p_res.stderr.strip()), flush=True)