from pathlib import Path

p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\task5_step3_generate_macros_tables_figures.py")
s = p.read_text(encoding="utf-8")

old_block = """# (c) Concurrency C=1,4,8 Analytic QPS on GCE AMD N2D vs On-Prem
c_onp_qps = med_lookup([r for r in conc_onp if r["workload_mode"] == "CONC_ANALYTIC"], lambda r: (int(r["concurrency"]), r["engine"]), "throughput_qps") if (conc_onp and "throughput_qps" in conc_onp[0]) else None
if c_onp_qps is None:
    q_col = [k for k in conc_onp[0].keys() if "qps" in k.lower()][0]
    c_col = [k for k in conc_onp[0].keys() if "conc" in k.lower() or "client" in k.lower() or "thread" in k.lower()][0]
    c_onp_qps = med_lookup([r for r in conc_onp if r["workload_mode"] == "CONC_ANALYTIC"], lambda r: (int(r[c_col]), r["engine"]), q_col)
    c_nd_qps  = med_lookup([r for r in conc_nd  if r["workload_mode"] == "CONC_ANALYTIC"], lambda r: (int(r[c_col]), r["engine"]), q_col)
else:
    c_nd_qps  = med_lookup([r for r in conc_nd  if r["workload_mode"] == "CONC_ANALYTIC"], lambda r: (int(r["concurrency"]), r["engine"]), "throughput_qps")"""

new_block = """# (c) Concurrency C=1,4,8 Analytic QPS on GCE AMD N2D vs On-Prem
hdr_keys = list(conc_onp[0].keys())
q_col = next(k for k in hdr_keys if "qps" in k.lower())
c_candidates = [k for k in hdr_keys if any(w in k.lower() for w in ("conc", "client", "thread", "workers", "c_level"))]
if c_candidates:
    c_col = c_candidates[0]
else:
    # Fallback: locate the column whose distinct integer values match {1, 4, 8}
    c_col = next(k for k in hdr_keys if {str(r[k]).strip() for r in conc_onp} == {"1", "4", "8"})
print(f"[CONC COLS] Detected client_col='{c_col}', qps_col='{q_col}'")
c_onp_qps = med_lookup([r for r in conc_onp if r["workload_mode"] == "CONC_ANALYTIC"], lambda r: (int(r[c_col]), r["engine"]), q_col)
c_nd_qps  = med_lookup([r for r in conc_nd  if r["workload_mode"] == "CONC_ANALYTIC"], lambda r: (int(r[c_col]), r["engine"]), q_col)"""

assert old_block in s, "Target concurrency block not found"
p.write_text(s.replace(old_block, new_block), encoding="utf-8")
print("[PATCHED] Dynamic concurrency header detection applied.")