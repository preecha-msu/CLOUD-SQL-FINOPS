import hashlib, subprocess, sys
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
rep_p = V2 / "reproduce_all.py"

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

txt = rep_p.read_text("utf-8")
start_tag = '    t2_raw = (SUB_TEX / "tables/tab2_hardware_taxonomy_parity.tex").read_text("utf-8")'
end_tag = '    check_gate(13, "Table 2 Exact 10-Suite Additive Sum (82 CSVs = 11,833)",'
i0, i1 = txt.find(start_tag), txt.find(end_tag)
assert i0 != -1 and i1 != -1, "Gate 13 block markers not found"

new_g13 = '''    t2_raw = (SUB_TEX / "tables/tab2_hardware_taxonomy_parity.tex").read_text("utf-8")
    t2_ex = expand(t2_raw)
    has_macros = ("\\\\FinOpsGrandTotalRuns{}" in t2_raw) and ("\\\\FinOpsActiveCsvCount{}" in t2_raw)
    assert "suite_id" in df_led.columns, "Missing suite_id column in master_experiment_ledger_82csvs.csv"
    grp = df_led.groupby("suite_id", dropna=False)["analyzed_runs"].agg(["count", "sum"])
    n_suites = len(grp)
    csv_sum = int(grp["count"].sum())
    run_sum = int(grp["sum"].sum())
    macro_ok = has_macros and ("11,833" in t2_ex) and ("82" in t2_ex) and (n_suites == 10)
    s_counts = grp["sum"].tolist() if macro_ok else []
    c_counts = grp["count"].tolist() if macro_ok else []
'''
txt = txt[:i0] + new_g13 + txt[i1:]
txt = txt.replace(
    "macro_ok and csv_sum == 82 and run_sum == 11833,",
    "macro_ok and n_suites == 10 and csv_sum == 82 and run_sum == 11833,",
)
rep_p.write_text(txt, encoding="utf-8", newline="\n")

sums_lines = [
    f"{sha256_file(fp)}  {fp.name}"
    for fp in sorted(SUB_DIR.glob("*"))
    if fp.is_file() and fp.name != "SHA256SUMS.txt"
]
(SUB_DIR / "SHA256SUMS.txt").write_text("\n".join(sums_lines) + "\n", encoding="utf-8", newline="\n")

rc = subprocess.run([sys.executable, "-X", "utf8", str(rep_p), "--verify-only"], cwd=str(V2))
if rc.returncode != 0:
    sys.exit(rc.returncode)
