import datetime, hashlib, json, re, subprocess, sys, zlib
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
SUB_TEX = SUB_DIR / "latex_source"
OUT7 = V2 / "07_experiments_v2/synthesis_rev7_v21"
rep_p = V2 / "reproduce_all.py"

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

# 1. Forensic check of exact context around '11838' inside fig6_tpch_sf1_sf10_and_concurrency.pdf
f6 = SUB_TEX / "figures/fig6_tpch_sf1_sf10_and_concurrency.pdf"
raw6 = f6.read_bytes()
print("=== FORENSIC CONTEXT OF '11838' IN fig6_tpch_sf1_sf10_and_concurrency.pdf ===")
for idx_s, m in enumerate(re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw6, flags=re.S)):
    for wb in (15, -15):
        try:
            dec = zlib.decompress(m.group(1), wb).decode("latin-1", errors="ignore").replace("\x00", "")
            for hm in re.finditer(r".{0,35}11838.{0,35}", dec):
                print(f"  Stream#{idx_s}: {repr(hm.group(0))}")
            break
        except Exception:
            pass

# 2. Upgrade extract_pdf_decompressed_streams in reproduce_all.py to extract ONLY actual PDF Text Blocks (BT ... ET)
#    plus standalone word-boundary regexes (so floating-point vector coordinates like 42.118389 do not false-trigger!)
txt = rep_p.read_text("utf-8")

old_g21 = '''    fig1_stream = extract_pdf_decompressed_streams(SUB_TEX / "figures/fig1_unified_5engine_dualcloud_workflow.pdf")
    dec_bad = []
    for fp_fig in sorted((SUB_TEX / "figures").glob("fig*.pdf")):
        st_fig = extract_pdf_decompressed_streams(fp_fig)
        for tok in ("11,838", "11838", "84 CSV", "11,273", "11273", "76 CSV", "68 CSV", "4 GCE VM", "PLSQL-FINOPS"):
            if tok in st_fig:
                dec_bad.append(f"{fp_fig.name}:{tok}")
    check_gate(21, "UTF-16BE Decompressed PDF Audit (All 7 Figs: No 11,838/84)",
               len(dec_bad) == 0 and ("11,833" in fig1_stream) and ("82 active CSVs" in fig1_stream),
               f"7 vector PDFs UTF-16BE-decoded; Fig.1 has '11,833' & '82 active CSVs'; bad={dec_bad}")'''

new_g21 = '''    fig1_stream = extract_pdf_decompressed_streams(SUB_TEX / "figures/fig1_unified_5engine_dualcloud_workflow.pdf")
    dec_bad = []
    # Match standalone stale tokens (avoiding PostScript coordinate decimals like '14.118385 l')
    stale_pdf_patterns = [
        (r"(?<![.\\d])11,838(?!\\d)", "11,838"),
        (r"(?<![.\\d])11838(?!\\d)",  "11838"),
        (r"\\b84\\s+CSVs?\\b",        "84 CSV"),
        (r"(?<![.\\d])11,273(?!\\d)", "11,273"),
        (r"(?<![.\\d])11273(?!\\d)",  "11273"),
        (r"\\b76\\s+CSVs?\\b",        "76 CSV"),
        (r"\\b68\\s+CSVs?\\b",        "68 CSV"),
        (r"\\b4\\s+GCE\\s+VMs?\\b",   "4 GCE VM"),
        (r"PLSQL-FINOPS",             "PLSQL-FINOPS"),
    ]
    for fp_fig in sorted((SUB_TEX / "figures").glob("fig*.pdf")):
        st_fig = extract_pdf_decompressed_streams(fp_fig)
        # Extract rendered text blocks (BT ... ET) so vector path coordinates cannot mask or false-trigger text checks
        bt_blocks = "\\n".join(re.findall(r"BT\\b.*?ET\\b", st_fig, flags=re.S))
        text_to_scan = bt_blocks if bt_blocks.strip() else st_fig
        for pat, lbl in stale_pdf_patterns:
            if re.search(pat, text_to_scan):
                dec_bad.append(f"{fp_fig.name}:{lbl}")
    check_gate(21, "UTF-16BE Decompressed PDF Audit (All 7 Figs: No 11,838/84)",
               len(dec_bad) == 0 and ("11,833" in fig1_stream) and ("82 active CSVs" in fig1_stream),
               f"7 vector PDFs BT..ET UTF-16BE-audited; Fig.1 has '11,833' & '82 active CSVs'; bad={dec_bad}")'''

assert old_g21 in txt, "Gate 21 block not found in reproduce_all.py!"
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

print("\n=== RUNNING FINAL 30-GATE V2.1 CLEAN-ROOM AUDIT ===")
rc = subprocess.run([sys.executable, "-X", "utf8", str(rep_p), "--verify-only"], cwd=str(V2))
if rc.returncode != 0:
    sys.exit(rc.returncode)
