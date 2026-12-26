import datetime, hashlib, json, subprocess, sys
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
OUT7 = V2 / "07_experiments_v2/synthesis_rev7_v21"
rep_p = V2 / "reproduce_all.py"

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

txt = rep_p.read_text("utf-8")
target_ret = '    return full_raw_dec + "\\n" + "\\n".join(reconstructed)'
replacement_ret = '''    # Strip UTF-16BE null bytes (\\x00) used by Matplotlib pdf.fonttype=42 Identity-UCS strings!
    utf16_ascii = full_raw_dec.replace("\\x00", "").replace("\\\\(", "(").replace("\\\\)", ")")
    reconstructed_clean = "\\n".join(reconstructed).replace("\\x00", "")
    return full_raw_dec + "\\n" + utf16_ascii + "\\n" + reconstructed_clean'''

assert target_ret in txt, "Target return line not found in reproduce_all.py!"
txt = txt.replace(target_ret, replacement_ret, 1)

# Also strengthen Gate 21 to audit ALL 7 vector figures (fig1..fig7) after stripping UTF-16BE \x00!
old_g21 = '''    fig1_stream = extract_pdf_decompressed_streams(SUB_TEX / "figures/fig1_unified_5engine_dualcloud_workflow.pdf")
    dec_bad = []
    for tok in ("11,838", "11838", "84 CSV", "11,273", "76 CSV", "PLSQL-FINOPS"):
        if tok in fig1_stream:
            dec_bad.append(f"fig1:{tok}")
    check_gate(21, "Decompressed Fig. 1 Stream Clean of 11,838/84 & Legacy",
               len(dec_bad) == 0 and ("11,833" in fig1_stream) and ("82 active CSVs" in fig1_stream),
               f"11,833 & 82 active CSVs verified in Fig.1 stream, bad={dec_bad}")'''

new_g21 = '''    fig1_stream = extract_pdf_decompressed_streams(SUB_TEX / "figures/fig1_unified_5engine_dualcloud_workflow.pdf")
    dec_bad = []
    for fp_fig in sorted((SUB_TEX / "figures").glob("fig*.pdf")):
        st_fig = extract_pdf_decompressed_streams(fp_fig)
        for tok in ("11,838", "11838", "84 CSV", "11,273", "11273", "76 CSV", "68 CSV", "4 GCE VM", "PLSQL-FINOPS"):
            if tok in st_fig:
                dec_bad.append(f"{fp_fig.name}:{tok}")
    check_gate(21, "UTF-16BE Decompressed PDF Audit (All 7 Figs: No 11,838/84)",
               len(dec_bad) == 0 and ("11,833" in fig1_stream) and ("82 active CSVs" in fig1_stream),
               f"7 vector PDFs UTF-16BE-decoded; Fig.1 has '11,833' & '82 active CSVs'; bad={dec_bad}")'''

assert old_g21 in txt, "Gate 21 block not found!"
txt = txt.replace(old_g21, new_g21, 1)
rep_p.write_text(txt, encoding="utf-8", newline="\n")

# Reseal manifests & checksums
man_json = SUB_DIR / "artifact_verification_manifest.json"
if man_json.exists():
    m_obj = json.loads(man_json.read_text("utf-8"))
    m_obj["sealed_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    m_obj["reproduce_entrypoint_sha256"] = sha256_file(rep_p)
    man_json.write_text(json.dumps(m_obj, indent=2), encoding="utf-8", newline="\n")

sums_lines = [
    f"{sha256_file(fp)}  {fp.name}"
    for fp in sorted(SUB_DIR.glob("*"))
    if fp.is_file() and fp.name != "SHA256SUMS.txt"
]
(SUB_DIR / "SHA256SUMS.txt").write_text("\n".join(sums_lines) + "\n", encoding="utf-8", newline="\n")

root_man = V2 / "SHA256-Manifest.txt"
existing_map = {}
if root_man.exists():
    for ln in root_man.read_text("utf-8").splitlines():
        parts = ln.strip().split(None, 1)
        if len(parts) == 2:
            rel_f = parts[1].strip()
            fp = V2 / rel_f
            if fp.exists() and fp.is_file():
                existing_map[rel_f] = sha256_file(fp)
for fp in sorted(OUT7.glob("*.csv")) + [rep_p] + sorted(SUB_DIR.glob("*")):
    if fp.is_file():
        existing_map[fp.relative_to(V2).as_posix()] = sha256_file(fp)
root_man.write_text("\n".join(f"{dg}  {rf}" for rf, dg in sorted(existing_map.items())) + "\n", encoding="utf-8", newline="\n")

rc = subprocess.run([sys.executable, "-X", "utf8", str(rep_p), "--verify-only"], cwd=str(V2))
if rc.returncode != 0:
    sys.exit(rc.returncode)
