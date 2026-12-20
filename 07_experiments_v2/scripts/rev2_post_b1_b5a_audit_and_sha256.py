import hashlib, json
from pathlib import Path
import pandas as pd

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SEARCH_DIRS = [
    V2 / "07_experiments_v2/raw_logs_5engines_oss",
    V2 / "07_experiments_v2/raw_logs",
    V2 / "07_experiments_v2/processed_csv",
]

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

print("=== [1/4] Refreshing .sha256 Sidecars for B1 & B5.a Artifacts ===")
targets = []
for d in SEARCH_DIRS:
    if d.exists():
        for pat in ("*rev2*local*", "*micro*probe*", "*warm_resource_vector*", "*duckdb*3mode*", "*ablation*"):
            for fp in sorted(d.rglob(pat)):
                if fp.is_file() and not fp.name.endswith(".sha256") and fp not in targets:
                    targets.append(fp)

for fp in targets:
    digest = sha256_file(fp)
    sidecar = Path(str(fp) + ".sha256")
    old_status = "NEW"
    if sidecar.exists():
        old_txt = sidecar.read_text("utf-8", errors="ignore").strip().split()[0]
        old_status = "MATCHED" if old_txt.lower() == digest.lower() else "FIXED_MISMATCH"
    sidecar.write_text(f"{digest}  {fp.name}\n", encoding="utf-8", newline="\n")
    print(f"  [{old_status:<14}] {fp.name:<54} | {fp.stat().st_size:>10,} B | sha256={digest[:16]}...")

# Locate main B1-RV CSV
rv_candidates = [p for p in targets if "resource_vector" in p.name.lower() and p.suffix.lower() == ".csv"]
if not rv_candidates:
    for d in SEARCH_DIRS:
        if d.exists():
            rv_candidates.extend(sorted(d.rglob("*resource_vector*.csv")))

if rv_candidates:
    rv_csv = sorted(rv_candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0]
    print(f"\n=== [2/4] Auditing Cell Completeness in {rv_csv.name} ===")
    df = pd.read_csv(rv_csv)
    print(f"  Total rows = {len(df):,} | Columns = {list(df.columns)}")

    t_col = next((c for c in ("tier_rows", "scale_rows", "rows", "tier") if c in df.columns), None)
    e_col = next((c for c in ("engine", "db_engine") if c in df.columns), None)
    s_col = next((c for c in ("spec", "module_spec", "pattern", "query_id") if c in df.columns), None)
    w_col = next((c for c in ("warm_elapsed_s", "warm_s", "elapsed_s", "median_warm_s") if c in df.columns), None)
    c_col = next((c for c in ("cpu_s", "cpu_total_s", "proc_cpu_s") if c in df.columns), None)
    r_col = next((c for c in ("read_mib", "io_read_mib", "blk_read_mib", "r_mib") if c in df.columns), None)
    wr_col = next((c for c in ("write_mib", "io_write_mib", "blk_write_mib", "w_mib") if c in df.columns), None)
    m_col = next((c for c in ("peak_rss_mib", "rss_mib", "max_rss_mib") if c in df.columns), None)
    chk_col = next((c for c in ("checksum", "result_checksum") if c in df.columns), None)

    if t_col and e_col and s_col:
        piv = df.pivot_table(index=[t_col, s_col], columns=e_col, values=w_col or s_col, aggfunc="count", fill_value=0)
        print("\n  Cell count matrix (tier x spec across engines):")
        print(piv.to_string())

        if chk_col:
            print("\n=== [3/4] Cross-Engine Checksum Parity Audit ===")
            chk_mismatches = 0
            for (tr, sp), grp in df.groupby([t_col, s_col]):
                uniq = grp[chk_col].astype(str).str.strip().unique()
                if len(uniq) > 1:
                    chk_mismatches += 1
                    print(f"  [WARN] Checksum drift at tier={tr}, spec={sp}: {dict(zip(grp[e_col], grp[chk_col]))}")
            if chk_mismatches == 0:
                print("  [PASS 100%] Zero cross-engine checksum drift across all (tier, spec) cells!")

        if w_col:
            print("\n=== [4/4] Multi-Scale Median Warm Latency & Resource Summary (500K -> 50M) ===")
            agg_map = {w_col: "median"}
            if c_col: agg_map[c_col] = "median"
            if r_col: agg_map[r_col] = "median"
            if wr_col: agg_map[wr_col] = "median"
            if m_col: agg_map[m_col] = "max"
            summ = df.groupby([t_col, e_col]).agg(
                n_specs=(s_col, "nunique"),
                sum_warm_s=(w_col, "sum"),
                med_warm_s=(w_col, "median"),
                **({ "sum_write_gib": (wr_col, lambda x: x.sum()/1024.0) } if wr_col else {}),
                **({ "peak_rss_mib": (m_col, "max") } if m_col else {}),
            ).round(3)
            print(summ.to_string())
else:
    print("\n[WARN] Could not auto-locate *resource_vector*.csv — listing recent CSVs in raw_logs_5engines_oss:")
    d0 = V2 / "07_experiments_v2/raw_logs_5engines_oss"
    if d0.exists():
        for p in sorted(d0.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True)[:15]:
            print(f"  {p.name:<55} | {p.stat().st_size:>10,} B")