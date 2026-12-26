import ast, re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
STEP4 = V2 / "07_experiments_v2/scripts/rev4_step04_surgical_manuscript_tables_and_fig1.py"

print("=== [1] INSPECTING EXACT LOCATION OF STALE SEC 7.1 TOKENS IN main.tex & macros ===")
for fn in ("main.tex", "finops_v2_verified_macros.tex"):
    fp = SUB / fn
    for idx, ln in enumerate(fp.read_text(encoding="utf-8").splitlines(), 1):
        if any(k in ln for k in ("0.45", "0.120", "1.44", "3.80", "20.12", "0.129", "1.55", "3.91", "20.11", "marginal pool")):
            print(f"  [{fn}:L{idx:03d}] {ln.strip()[:145]}")

# Clean macros if any macro still holds old pre-10GiB-floor pool values
mac_p = SUB / "finops_v2_verified_macros.tex"
mac_txt = mac_p.read_text(encoding="utf-8")
mac_repls = [
    ("0.45\\text{ GiB}", "0.50\\text{ GiB}"),
    ("\\$0.120", "\\$0.129"),
    ("\\$1.44", "\\$1.55"),
    ("\\$3.80", "\\$3.91"),
    ("\\$20.12", "\\$20.11"),
]
for old_v, new_v in mac_repls:
    mac_txt = mac_txt.replace(old_v, new_v)
mac_p.write_text(mac_txt, encoding="utf-8", newline="\n")

# Clean main.tex Sec 7.1 sentence flexibly via regex + direct token replacements so it matches Table 6A 100%
def unify_sec71_and_audit(text: str) -> str:
    out = text
    # Case-insensitive Issue 3 sweep
    out = re.sub(r"server-side\s+(?:GCE\s+)?cloud\s+audit\s+logs?", "server-side GCE lifecycle billing logs", out, flags=re.IGNORECASE)
    out = re.sub(r"(?:GCE\s+)?cloud\s+audit\s+(?:billing\s+)?logs?", "GCE lifecycle billing logs", out, flags=re.IGNORECASE)
    out = re.sub(r"audit[- ]log\s+billing\s+reconciliation", "GCE lifecycle billing metering", out, flags=re.IGNORECASE)
    out = re.sub(r"audit\s+logs?", "lifecycle metering logs", out, flags=re.IGNORECASE)
    out = out.replace("and Cloud Audit Controls}", "and Cloud Lifecycle Controls}")
    # Issue 5 exact Table 6A synchronization (10 GiB shared-pool floor: 9 -> 10 GiB / 20 = 0.50 GiB)
    out = re.sub(r"0\.45\\text\{\s*GiB\}", r"0.50\\text{ GiB}", out)
    out = out.replace(r"\$0.120", r"\$0.129")
    out = out.replace(r"\$1.44", r"\$1.55")
    out = out.replace(r"\$3.80", r"\$3.91")
    out = out.replace(r"\$20.12", r"\$20.11")
    return out

main_p = SUB / "main.tex"
main_p.write_text(unify_sec71_and_audit(main_p.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
for tp in sorted((SUB / "tables").glob("*.tex")):
    tp.write_text(unify_sec71_and_audit(tp.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")

# Persist into rev4_step04 cleanly using raw triple-quoted string + AST verification
s4_txt = STEP4.read_text(encoding="utf-8")
if "_unify_sec71_and_audit" not in s4_txt:
    safe_hook = r'''
def _unify_sec71_and_audit(text: str) -> str:
    out = re.sub(r"server-side\s+(?:GCE\s+)?cloud\s+audit\s+logs?", "server-side GCE lifecycle billing logs", text, flags=re.IGNORECASE)
    out = re.sub(r"(?:GCE\s+)?cloud\s+audit\s+(?:billing\s+)?logs?", "GCE lifecycle billing logs", out, flags=re.IGNORECASE)
    out = re.sub(r"audit[- ]log\s+billing\s+reconciliation", "GCE lifecycle billing metering", out, flags=re.IGNORECASE)
    out = re.sub(r"audit\s+logs?", "lifecycle metering logs", out, flags=re.IGNORECASE)
    out = out.replace("and Cloud Audit Controls}", "and Cloud Lifecycle Controls}")
    out = re.sub(r"0\.45\\text\{\s*GiB\}", r"0.50\\text{ GiB}", out)
    out = out.replace(r"\$0.120", r"\$0.129").replace(r"\$1.44", r"\$1.55").replace(r"\$3.80", r"\$3.91").replace(r"\$20.12", r"\$20.11")
    return out

mt = _unify_sec71_and_audit(mt)
for _tp in sorted((SUB / "tables").glob("*.tex")):
    _tp.write_text(_unify_sec71_and_audit(_tp.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
mac_p.write_text(_unify_sec71_and_audit(mac_p.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
'''
    target_anchor = 'main_p.write_text(mt, encoding="utf-8", newline="\\n")'
    assert target_anchor in s4_txt, "Could not locate main_p.write_text anchor in rev4_step04!"
    s4_new = s4_txt.replace(target_anchor, safe_hook + "\n" + target_anchor, 1)
    ast.parse(s4_new)
    STEP4.write_text(s4_new, encoding="utf-8", newline="\n")
    print("  [SYNCED & AST-VERIFIED] rev4_step04 updated cleanly!")