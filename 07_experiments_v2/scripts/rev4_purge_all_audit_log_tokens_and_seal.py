import ast, re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
STEP4 = V2 / "07_experiments_v2/scripts/rev4_step04_surgical_manuscript_tables_and_fig1.py"
STEP5 = V2 / "07_experiments_v2/scripts/rev4_step05_fulltext_verifier_and_final_seal.py"

print("=== [1] LOCATING EVERY REMAINING 'audit log' TOKEN IN main.tex & tables/*.tex ===")
target_files = [SUB / "main.tex", SUB / "finops_v2_verified_macros.tex"] + sorted((SUB / "tables").glob("*.tex"))
for tf in target_files:
    lines = tf.read_text(encoding="utf-8").splitlines()
    for idx, ln in enumerate(lines, 1):
        if re.search(r"audit\s+log", ln, flags=re.IGNORECASE):
            print(f"  [FOUND] {tf.name}:L{idx:03d} -> {ln.strip()[:140]}")

# Clean every case-variant of "Cloud Audit Log(s)" / "audit log(s)" across main.tex, macros, and all tables
def clean_audit_log_phrases(text: str) -> str:
    out = text
    out = re.sub(r"server-side\s+(?:GCE\s+)?cloud\s+audit\s+logs?", "server-side GCE lifecycle billing logs", out, flags=re.IGNORECASE)
    out = re.sub(r"(?:GCE\s+)?cloud\s+audit\s+(?:billing\s+)?logs?", "GCE lifecycle billing logs", out, flags=re.IGNORECASE)
    out = re.sub(r"audit[- ]log\s+billing\s+reconciliation", "GCE lifecycle billing metering", out, flags=re.IGNORECASE)
    out = re.sub(r"audit\s+logs?", "lifecycle metering logs", out, flags=re.IGNORECASE)
    out = out.replace("and Cloud Audit Controls}", "and Cloud Lifecycle Controls}")
    return out

for tf in target_files:
    orig = tf.read_text(encoding="utf-8")
    cleaned = clean_audit_log_phrases(orig)
    if cleaned != orig:
        tf.write_text(cleaned, encoding="utf-8", newline="\n")
        print(f"  [CLEANED] {tf.name}")

# Persist the same case-insensitive sweep into rev4_step04 so reproduce_all.py stays 100% deterministic
s4_txt = STEP4.read_text(encoding="utf-8")
if "clean_audit_log_phrases" not in s4_txt:
    inject_hook = '''
# Case-insensitive sweep across main.tex and tables/*.tex to guarantee zero residual "Audit Log" tokens (Issue 3)
def _clean_audit_log_phrases(text: str) -> str:
    out = re.sub(r"server-side\\s+(?:GCE\\s+)?cloud\\s+audit\\s+logs?", "server-side GCE lifecycle billing logs", text, flags=re.IGNORECASE)
    out = re.sub(r"(?:GCE\\s+)?cloud\\s+audit\\s+(?:billing\\s+)?logs?", "GCE lifecycle billing logs", out, flags=re.IGNORECASE)
    out = re.sub(r"audit[- ]log\\s+billing\\s+reconciliation", "GCE lifecycle billing metering", out, flags=re.IGNORECASE)
    out = re.sub(r"audit\\s+logs?", "lifecycle metering logs", out, flags=re.IGNORECASE)
    return out.replace("and Cloud Audit Controls}", "and Cloud Lifecycle Controls}")

mt = _clean_audit_log_phrases(mt)
for _tp in sorted((SUB / "tables").glob("*.tex")):
    _tt = _tp.read_text(encoding="utf-8")
    _tc = _clean_audit_log_phrases(_tt)
    if _tc != _tt:
        _tp.write_text(_tc, encoding="utf-8", newline="\n")
'''
    s4_txt = s4_txt.replace("main_p.write_text(mt, encoding=\"utf-8\", newline=\"\\n\")", inject_hook + "\nmain_p.write_text(mt, encoding=\"utf-8\", newline=\"\\n\")", 1)
    ast.parse(s4_txt)
    STEP4.write_text(s4_txt, encoding="utf-8", newline="\n")
    print("  [SYNCED] Persisted case-insensitive Issue-3 sweep into rev4_step04!")