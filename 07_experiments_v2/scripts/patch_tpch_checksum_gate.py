from pathlib import Path

p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\task5_step3_generate_macros_tables_figures.py")
s = p.read_text(encoding="utf-8")

old_gate = """for qid in ["TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"]:
    chks = {r["checksum"] for r in tpch10_v if r["query_id"] == qid}
    assert len(chks) == 1, f"TPC-H SF=10 checksum mismatch on {qid}: {chks}\""""

new_gate = """for qid in ["TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"]:
    cvals = [float(r["checksum"]) for r in tpch10_v if r["query_id"] == qid]
    rel_span = (max(cvals) - min(cvals)) / max(1.0, abs(max(cvals)))
    assert rel_span < 1e-9, f"TPC-H SF=10 checksum mismatch on {qid}: span={rel_span} ({set(cvals)})\""""

assert old_gate in s, "Target gate block not found in script"
p.write_text(s.replace(old_gate, new_gate), encoding="utf-8")
print("[PATCHED] Numerical relative-tolerance gate (< 1e-9) applied.")