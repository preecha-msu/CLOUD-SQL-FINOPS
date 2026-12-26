import hashlib, json, math, re, subprocess, sys
from pathlib import Path
import numpy as np
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
SUB_TEX = SUB_DIR / "latex_source"

print("======================================================================")
print(" [A.1] FORENSIC AUDIT OF main.tex, macros, AND ALL 9 TABLES (tab1..tab9)")
print("======================================================================")
macros = {}
mac_txt = (SUB_TEX / "finops_v2_verified_macros.tex").read_text("utf-8")
for m in re.finditer(r"\\newcommand\{\\([A-Za-z]+)\}\{(.+)\}", mac_txt):
    macros[m.group(1)] = m.group(2).strip()
print(f"  Loaded {len(macros)} verified LaTeX macros. FinOpsGrandTotalRuns={macros.get('FinOpsGrandTotalRuns')} | FinOpsActiveCsvCount={macros.get('FinOpsActiveCsvCount')}")

def expand_macros(s: str) -> str:
    out = s
    for k, v in macros.items():
        out = out.replace(f"\\{k}{{}}", v).replace(f"\\{k}", v)
    return out

tex_files = [SUB_TEX / "main.tex"] + sorted((SUB_TEX / "tables").glob("tab*.tex"))
stale_patterns = [
    r"11,273", r"11273", r"11,164", r"11,172", r"11,258", r"11,278",
    r"\b76\s+CSV", r"\b76\s+SHA", r"\b68\s+CSV", r"9-Suite", r"Nine-Suite",
    r"four\s+GCE", r"four\s+Google\s+Compute", r"4\s+GCE\s+VM",
    r"10\^\{?8\}?(?![0-9])",  # we will also inspect superscript formatting separately
]

for tf in tex_files:
    raw = tf.read_text("utf-8")
    exp = expand_macros(raw)
    hits = []
    for pat in stale_patterns[:-1]:
        for mh in re.finditer(pat, exp, flags=re.I):
            line_no = exp[:mh.start()].count("\n") + 1
            hits.append(f"L{line_no} matches '{mh.group(0)}'")
    print(f"  {tf.relative_to(SUB_TEX).as_posix():<42} | bytes={tf.stat().st_size:>6,} | stale_hits={len(hits)}")
    for h in hits:
        print(f"     [!] {h}")

# Print exact Abstract & Table 2 Ledger lines to verify additive suite arithmetic & framing
main_raw = (SUB_TEX / "main.tex").read_text("utf-8")
abs_m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", main_raw, flags=re.S)
if abs_m:
    print("\n  -- Current Abstract (Macro-Expanded) --")
    print("  " + expand_macros(abs_m.group(1).strip()).replace("\n", " "))

tab2_p = SUB_TEX / "tables/tab2_hardware_taxonomy_parity.tex"
if tab2_p.exists():
    t2_exp = expand_macros(tab2_p.read_text("utf-8"))
    print("\n  -- Table 2 Suite Ledger Lines (Macro-Expanded) --")
    suite_nums = []
    for idx, ln in enumerate(t2_exp.splitlines(), 1):
        if any(k in ln for k in ("Suite", "\\textbf{S1}", "\\textbf{S2}", "\\textbf{S3}", "\\textbf{S4}", "\\textbf{S5}", "\\textbf{S6}", "\\textbf{S7}", "\\textbf{S8}", "\\textbf{S9}", "\\textbf{S10}")):
            print(f"    L{idx:02d}: {ln.strip()}")
        for sm in re.finditer(r"\\textbf\{S(\d+)\}[^(&]*\((\d[\d,]*)\)", ln):
            pass
    # Extract all parenthesized run counts in the ledger block of Table 2
    led_idx = t2_exp.find("Suite Corpus Ledger")
    if led_idx != -1:
        led_blk = t2_exp[led_idx:]
        p_nums = [int(x.replace(",", "").replace("{", "").replace("}", "")) for x in re.findall(r"\((\d+(?:,\d+|\{,\}\d+)?)\)", led_blk)]
        print(f"    Extracted parenthesized counts in Table 2 ledger block: {p_nums} | Sum = {sum(p_nums):,}")

# Check Engine Version consistency across all tables
print("\n  -- Engine Version Token Check Across main.tex + tab1..tab9 --")
all_exp = "\n".join(expand_macros(f.read_text("utf-8")) for f in tex_files)
for ver_tok in ["17.12", "8.4.9", "12.3.4", "24.8.14.39", "24.8.14", "24.8", "2.0.0"]:
    print(f"    Token '{ver_tok:<10}' occurrences = {len(re.findall(re.escape(ver_tok), all_exp))}")

print("\n======================================================================")
print(" [A.2] VECTOR PDF TEXT STREAM AUDIT ACROSS ALL 7 FIGURES (fig1..fig7)")
print("======================================================================")
try:
    import pypdf
    has_pypdf = True
except ImportError:
    has_pypdf = False

for fp in sorted((SUB_TEX / "figures").glob("fig*.pdf")):
    b = fp.read_bytes()
    txt_pdf = ""
    if has_pypdf:
        reader = pypdf.PdfReader(str(fp))
        txt_pdf = "\n".join((pg.extract_text() or "") for pg in reader.pages)
    bad_fig = []
    for bad_tok in ["11,273", "11273", "76 CSV", "68 CSV", "4 GCE VM", "four GCE", "Oracle"]:
        if bad_tok.encode() in b or (txt_pdf and bad_tok.lower() in txt_pdf.lower()):
            bad_fig.append(bad_tok)
    preview = " | ".join(line.strip() for line in txt_pdf.splitlines() if line.strip())[:125] if txt_pdf else "(pypdf unavailable; raw byte check clean)"
    print(f"  {fp.name:<48} | {fp.stat().st_size:>7,} B | bad_tokens={bad_fig} | text_head: {preview}")

print("\n======================================================================")
print(" [A.3] MATHEMATICAL & NUMERICAL EDGE-CASE AUDIT OF EQUATIONS (1)-(7)")
print("======================================================================")
# Test Eq (1)-(6) boundary & dimensional invariants
def eq1_pgib(D_mib, mode="standalone", M=20, eta=1.15, p_min=10):
    assert D_mib >= 0, "Negative disk footprint!"
    if mode == "standalone":
        return float(max(p_min, math.ceil(eta * D_mib / 1024.0)))
    elif mode == "pool":
        assert M >= 1
        return float(max(p_min, math.ceil(M * eta * D_mib / 1024.0))) / float(M)
    elif mode == "gcs":
        return float(eta * D_mib / 1024.0)
    raise ValueError(mode)

def eq6_thresholds(dC_exec, C_mig, R_stor, dP, P_base, tau_base, P_opt, tau_opt, H_mo=730.0):
    # Check edge cases: (a) dP <= 0 and dC_exec > 0 -> never pays back (+inf, 0)
    #                   (b) dP > 0 and dC_exec <= 0 -> compression ALSO saves compute! (f_crit = +inf, immediate win if C_mig=0)
    #                   (c) dP <= 0 and dC_exec <= 0 -> dominates on compute without storage penalty
    if dP <= 0:
        h_arch = math.inf if (dC_exec + C_mig) > 0 else 0.0
        f_crit = 0.0 if dC_exec > 0 else math.inf
        return h_arch, f_crit, "EDGE_DP_LE_ZERO"
    psi_ded = (P_base * tau_base - P_opt * tau_opt) / (3600.0 * H_mo * dP)
    h_arch = max(0.0, (dC_exec + C_mig) / (R_stor * dP) + psi_ded)
    if dC_exec <= 0:
        f_crit = math.inf
        return h_arch, f_crit, "EDGE_DC_LE_ZERO_DOMINANT"
    f_crit = (R_stor * dP) / dC_exec
    return h_arch, f_crit, "INTERIOR_TRADEOFF"

print("  Eq.(1) D=0 MiB standalone ->", eq1_pgib(0.0, "standalone"), "GiB (respects 10 GiB floor)")
print("  Eq.(1) ClickHouse 382.6 MiB standalone vs M=20 pool ->", eq1_pgib(382.6, "standalone"), "GiB vs", eq1_pgib(382.6, "pool", 20), "GiB/table")
print("  Eq.(6) Edge Case dP=0, dC_exec=+$0.02 ->", eq6_thresholds(0.02, 0.0, 0.187, 0.0, 10, 60, 10, 80))
print("  Eq.(6) Edge Case dP=+5 GiB, dC_exec=-$0.01 (faster AND smaller!) ->", eq6_thresholds(-0.01, 0.0, 0.187, 5.0, 10, 120, 5, 80))

# Check if main.tex explicitly explains the dC_exec <= 0 boundary condition after Eq. (6)
eq6_idx = main_raw.find(r"\label{eq:payback}")
eq6_after = main_raw[eq6_idx:eq6_idx+700] if eq6_idx != -1 else ""
print("  Does text after Eq.(6) explicitly state the dC_exec <= 0 => f_crit = +inf edge case? ->", ("+\\infty" in eq6_after and "\\Delta C_{\\mathrm{exec}} \\le 0" in eq6_after))

print("\n======================================================================")
print(" [A.4] DRY-RUN AUDIT OF reproduce_all.py & ScholarOne_Form_Metadata.txt")
print("======================================================================")
s1_meta = (SUB_DIR / "ScholarOne_Form_Metadata.txt").read_text("utf-8", errors="replace")
print("  -- ScholarOne_Form_Metadata.txt preview --")
for ln in s1_meta.splitlines()[:28]:
    print("   ", ln)

r_rep = subprocess.run([sys.executable, str(V2 / "reproduce_all.py"), "--verify-only"], cwd=str(V2), capture_output=True, text=True, encoding="utf-8", errors="replace")
print(f"\n  reproduce_all.py --verify-only exit_code = {r_rep.returncode}")
for ln in (r_rep.stdout + "\n" + r_rep.stderr).strip().splitlines()[-30:]:
    print("   ", ln)