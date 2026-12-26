import hashlib, re, subprocess, sys
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
SYN6 = V2 / "07_experiments_v2/synthesis_rev6_tcc85"
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
ledger_p = SYN6 / "master_experiment_ledger_82csvs.csv"
rep_p = V2 / "reproduce_all.py"

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

df = pd.read_csv(ledger_p)
assert len(df) == 82, f"Expected 82 rows, got {len(df)}"
assert int(df["analyzed_runs"].sum()) == 11833
assert int(df["excluded_runs"].sum()) == 0

# Map each CSV to S1..S10 using explicit suite column if present, else deterministic filename/path rules
expected_runs = {
    "S1": 5379, "S2": 2543, "S3": 1050, "S4": 480, "S5": 270,
    "S6": 360, "S7": 15, "S8": 1070, "S9": 106, "S10": 560,
}
expected_csvs = {
    "S1": 34, "S2": 5, "S3": 7, "S4": 3, "S5": 3,
    "S6": 3, "S7": 3, "S8": 8, "S9": 10, "S10": 6,
}

def infer_suite(row) -> str:
    for col in ("suite", "corpus_suite"):
        if col in row and pd.notna(row[col]) and str(row[col]).strip():
            return str(row[col]).strip()
    key = f"{row.get('rel_path', '')} {row.get('file_name', '')}".lower()
    if "s10" in key or "cloud_anchor" in key or "360g" in key or "isolation" in key:
        return "S10"
    if "s9" in key or "lodso" in key or "q6" in key or "q12" in key:
        return "S9"
    if "s8" in key or "chunk_ddl" in key or "3mode" in key or "sf10_tuned" in key:
        return "S8"
    if "s7" in key or "parquet" in key or "gcs" in key:
        return "S7"
    if "s6" in key or "tpch_sf1" in key or "sf=1" in key:
        return "S6"
    if "s5" in key or "concur" in key:
        return "S5"
    if "s4" in key or "uniform" in key or "enginetuned" in key:
        return "S4"
    if "s3" in key or "clickbench" in key:
        return "S3"
    if "s2" in key or "warm_daemon" in key or "fullddl_m4" in key:
        return "S2"
    return "S1"

df["suite"] = df.apply(infer_suite, axis=1)

grp_csv = df.groupby("suite").size().to_dict()
grp_runs = df.groupby("suite")["analyzed_runs"].sum().to_dict()

# Verify exact 10-suite match before writing; stop if any CSV needs manual suite tagging
if grp_csv != expected_csvs or grp_runs != expected_runs:
    print("CSV counts:", grp_csv)
    print("Run counts:", grp_runs)
    raise RuntimeError("Suite mapping did not match exact S1..S10 ledger; inspect/tag 'suite' column manually.")

df.to_csv(ledger_p, index=False, lineterminator="\n")
ledger_sha = sha256_file(ledger_p)
Path(str(ledger_p) + ".sha256").write_text(f"{ledger_sha}  {ledger_p.name}\n", encoding="utf-8")

# Update Gate 13 in reproduce_all.py to require all 10 suites from groupby("suite")
rep_txt = rep_p.read_text("utf-8")
start_tag = "    t2_raw = (SUB_TEX / \"tables/tab2_hardware_taxonomy_parity.tex\").read_text(\"utf-8\")"
end_tag = "    check_gate(13, \"Table 2 Exact 10-Suite Additive Sum (82 CSVs = 11,833)\","
i0, i1 = rep_txt.find(start_tag), rep_txt.find(end_tag)
assert i0 != -1 and i1 != -1

new_g13 = '''    t2_raw = (SUB_TEX / "tables/tab2_hardware_taxonomy_parity.tex").read_text("utf-8")
    t2_ex = expand(t2_raw)
    has_macros = ("\\\\FinOpsGrandTotalRuns{}" in t2_raw) and ("\\\\FinOpsActiveCsvCount{}" in t2_raw)
    assert "suite" in df_led.columns, "Missing suite column in master_experiment_ledger_82csvs.csv"
    grp = df_led.groupby("suite")["analyzed_runs"].agg(["count", "sum"])
    n_suites = len(grp)
    csv_sum = int(grp["count"].sum())
    run_sum = int(grp["sum"].sum())
    macro_ok = has_macros and ("11,833" in t2_ex) and ("82" in t2_ex) and (n_suites == 10)
    s_counts = grp["sum"].tolist() if macro_ok else []
    c_counts = grp["count"].tolist() if macro_ok else []
'''
rep_txt = rep_txt[:i0] + new_g13 + rep_txt[i1:]
rep_txt = rep_txt.replace(
    "macro_ok and csv_sum == 82 and run_sum == 11833,",
    "macro_ok and n_suites == 10 and csv_sum == 82 and run_sum == 11833,",
)
rep_p.write_text(rep_txt, encoding="utf-8", newline="\n")

# Refresh SHA256SUMS.txt in IEEE_TCC_JOURNAL_SUBMISSION
sums_lines = [
    f"{sha256_file(fp)}  {fp.name}"
    for fp in sorted(SUB_DIR.glob("*"))
    if fp.is_file() and fp.name != "SHA256SUMS.txt"
]
(SUB_DIR / "SHA256SUMS.txt").write_text("\n".join(sums_lines) + "\n", encoding="utf-8", newline="\n")

# Refresh root SHA256-Manifest.txt entry for master_experiment_ledger_82csvs.csv if present
root_man = V2 / "SHA256-Manifest.txt"
if root_man.exists():
    rel_key = "07_experiments_v2/synthesis_rev6_tcc85/master_experiment_ledger_82csvs.csv"
    lines = root_man.read_text("utf-8").splitlines()
    lines = [
        (f"{ledger_sha}  {rel_key}" if ln.endswith(rel_key) else ln)
        for ln in lines
    ]
    root_man.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

rc = subprocess.run([sys.executable, "-X", "utf8", str(rep_p), "--verify-only"], cwd=str(V2))
if rc.returncode != 0:
    sys.exit(rc.returncode)