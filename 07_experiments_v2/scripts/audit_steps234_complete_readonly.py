import collections, csv, math, re, subprocess
from pathlib import Path
import numpy as np
from scipy import stats

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ONP_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
CLD_DIR = V2 / "07_experiments_v2/raw_logs/gcp_dual_arch"
RAW_V2  = V2 / "07_experiments_v2/raw_logs"
ANA_DIR = V2 / "08_analysis_and_manuscript_v2"
SUB_DIR = ANA_DIR / "ieee_tcc_submission"
ENGINES = ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]
MODULES = ["M1", "M2", "M3", "M4", "M5", "M6", "M7"]

# ==============================================================================
# STEP 2: PROSE-VS-CSV CONSISTENCY & M1_BASE / GCP-100M HARNESS FORENSICS
# ==============================================================================
print("=== [STEP 2.1] Ground-Truth 4 GiB Memory Sensitivity Values vs Prose Claims (Section 6.3) ===")
mem_rows = list(csv.DictReader((ONP_DIR / "telemetry_onprem_memory_sensitivity_180runs.csv").read_text(encoding="utf-8").splitlines()))
m_grp = collections.defaultdict(list)
for r in mem_rows:
    m_grp[(int(r["mem_gib"]), r["spec"], r["engine"])].append(float(r["elapsed_s"]))
for sp in ["M1_OPT", "M4_BASE", "M4_OPT", "M6_OPT"]:
    vals = " | ".join(f"{e}={np.median(m_grp[(4, sp, e)]):.3f}s" for e in ENGINES)
    print(f"  [CSV 4 GiB {sp:<7}] {vals}")

print("\n=== [STEP 2.2] Inspecting Live GCP 100M cache_state, specs & engines ===")
gcp_u = list(csv.DictReader((RAW_V2 / "telemetry_v2_gcp_ultrascale_3engines.csv").read_text(encoding="utf-8").splitlines()))
c_states = collections.Counter(r.get("cache_state", "") for r in gcp_u)
g_specs  = sorted({r.get("spec", "") for r in gcp_u})
g_chks   = {r["spec"]: r["checksum"] for r in gcp_u if r["tier_rows"]=="100000000" and r["engine"]=="DUCKDB"}
print(f"  cache_states={dict(c_states)} | specs={g_specs}")
print(f"  GCP 100M DuckDB checksums by spec: {g_chks}")

print("\n=== [STEP 2.3] Inspecting Exact M1_BASE Implementation in Runner Scripts ===")
for py_p in sorted((V2 / "09_docker_5engines_parity").rglob("*.py")) + sorted((V2 / "07_experiments_v2/scripts").glob("*5engines*.py")):
    txt = py_p.read_text(encoding="utf-8", errors="ignore")
    if "M1_BASE" in txt:
        idx = txt.find("M1_BASE")
        snippet = txt[max(0, idx-120):min(len(txt), idx+650)].replace("\n", "\n    ")
        print(f"  -> Found M1_BASE in {py_p.relative_to(V2)}:\n    {snippet}\n")
        break

# ==============================================================================
# STEP 3: STATISTICAL ESTIMATOR & FINOPS EQUATION EDGE-CASE AUDIT
# ==============================================================================
core_dir = list(csv.DictReader((ANA_DIR / "summary_rigorous_core500k_directional.csv").read_text(encoding="utf-8").splitlines()))
outside_ci = []
for r in core_dir:
    sp, lo, hi = float(r["speedup_x"]), float(r["speedup_ci95_lo"]), float(r["speedup_ci95_hi"])
    if sp < lo - 1e-6 or sp > hi + 1e-6:
        outside_ci.append((r["env"], r["engine"], r["module"], sp, lo, hi))
print(f"=== [STEP 3.1] Estimator Mismatch Audit (sp_point outside [sp_lo, sp_hi]): {len(outside_ci)}/105 cells violated ===")
for v in outside_ci[:10]:
    print(f"  [VIOLATION] {v[0]:<8} | {v[1]:<10} | {v[2]} : point={v[3]:.3f}x NOT IN [{v[4]:.3f}, {v[5]:.3f}]")

raw_core = {
    "ONPREM":   list(csv.DictReader((ONP_DIR / "telemetry_onprem_core500k_5engines_720runs.csv").read_text(encoding="utf-8").splitlines())),
    "N2_INTEL": list(csv.DictReader((CLD_DIR / "GCE_N2_INTEL_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv").read_text(encoding="utf-8").splitlines())),
    "N2D_AMD":  list(csv.DictReader((CLD_DIR / "GCE_N2D_AMD_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv").read_text(encoding="utf-8").splitlines())),
}
cells = {}
for ek, rows in raw_core.items():
    rep_k = "block_rep" if "block_rep" in rows[0] else "rep_no"
    sp_k  = "spec" if "spec" in rows[0] else "variant_name"
    mp = collections.defaultdict(dict)
    for r in rows: mp[(r["engine"], r[sp_k])][int(r[rep_k])] = float(r["elapsed_s"])
    cells[ek] = mp

def exact_stratified_signed_rank(block_diffs):
    dist = {0: 1.0}
    obs_total = 0
    for diffs in block_diffs:
        d = np.asarray([x for x in diffs if abs(x) > 1e-12], dtype=float)
        if len(d) == 0: continue
        ranks2 = np.round(2.0 * stats.rankdata(np.abs(d))).astype(int)
        obs_total += int(np.sum(ranks2[d > 0]))
        for r2 in ranks2:
            nxt = collections.defaultdict(float)
            for val, prob in dist.items():
                nxt[val] += prob * 0.5
                nxt[val + int(r2)] += prob * 0.5
            dist = nxt
    max_s = max(dist.keys())
    dev = abs(obs_total - (max_s / 2.0))
    p_ex = sum(prob for val, prob in dist.items() if abs(val - (max_s / 2.0)) >= dev - 1e-12)
    direc = 1 if obs_total > (max_s / 2.0) else (-1 if obs_total < (max_s / 2.0) else 0)
    r_rb = (2.0 * obs_total / max(max_s, 1)) - 1.0
    return min(1.0, p_ex), direc, r_rb

def holm(ps):
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    adj, mx = [1.0]*m, 0.0
    for idx_r, i in enumerate(order):
        mx = max(mx, min(1.0, ps[i] * (m - idx_r)))
        adj[i] = mx
    return adj

p_ex_l, dir_l, rrb_l, p_ft_l, dir_t = [], [], [], [], []
for eng in ENGINES:
    for m in MODULES:
        b_diffs, l_res, b_mns = [], [], []
        for ek in ("ONPREM", "N2_INTEL", "N2D_AMD"):
            bm, om = cells[ek][(eng, f"{m}_BASE")], cells[ek][(eng, f"{m}_OPT")]
            ks = sorted(set(bm) & set(om))
            b_diffs.append([bm[k] - om[k] for k in ks])
            lr = [math.log(max(bm[k],1e-6)/max(om[k],1e-6)) for k in ks]
            mu = float(np.mean(lr))
            b_mns.append(mu); l_res.extend([x - mu for x in lr])
        pe, de, rrb = exact_stratified_signed_rank(b_diffs)
        p_ex_l.append(pe); dir_l.append(de); rrb_l.append(rrb)
        gm = float(np.mean(b_mns))
        s2 = sum(x*x for x in l_res) / 27.0
        t_st = gm / max(math.sqrt(s2 / 30.0), 1e-12)
        p_ft_l.append(2.0 * (1.0 - stats.t.cdf(abs(t_st), df=27)))
        dir_t.append(1 if gm > 0 else -1)

adj_ex, adj_ft = holm(p_ex_l), holm(p_ft_l)
print("\n=== [STEP 3.2] Exact Convolution Stratified Signed-Rank & Fixed-Block t(df=27) (Holm m=35) ===")
print(f"  Exact Stratified Signed-Rank : Speedups={sum(1 for i in range(35) if adj_ex[i]<0.05 and dir_l[i]>0)}/35 | Slowdowns={sum(1 for i in range(35) if adj_ex[i]<0.05 and dir_l[i]<0)}/35 | Median |r_rb|={np.median(np.abs(rrb_l)):.3f}")
print(f"  Fixed-Block Paired t (df=27) : Speedups={sum(1 for i in range(35) if adj_ft[i]<0.05 and dir_t[i]>0)}/35 | Slowdowns={sum(1 for i in range(35) if adj_ft[i]<0.05 and dir_t[i]<0)}/35")

print("\n=== [STEP 3.3] Algebraic Check of Piecewise Eq. (5) Payback Horizon on 100M M7 ===")
R_EXEC = 0.38536 + (500.0*0.187 + 50.0*0.044)/730.0
fin_rows = list(csv.DictReader((ANA_DIR / "summary_disjoint_finops_100m_sensitivity.csv").read_text(encoding="utf-8").splitlines()))
f_map = {(r["spec"], r["engine"]): r for r in fin_rows}
for eng in ENGINES:
    t0, d0 = float(f_map[("M7_BASE", eng)]["med_s"]), float(f_map[("M7_BASE", eng)]["disk_mb"])
    t1, d1 = float(f_map[("M7_OPT",  eng)]["med_s"]), float(f_map[("M7_OPT",  eng)]["disk_mb"])
    dt, dd = t1 - t0, d0 - d1
    old_h = (1024.0 * R_EXEC * dt) / (3600.0 * 0.187 * dd) if abs(dd) > 1e-9 else float("inf")
    ex_h  = 0.0 if (dd >= 0 and dt <= 0) else (float("inf") if (dd <= 0 and dt > 0) else old_h + (d0*t0 - d1*t1)/(3600.0*730.0*dd))
    print(f"  [{eng:<10}] dt={dt:>+8.2f}s | dD={dd:>+7.1f} MiB | Old Eq(5)={old_h:>+9.5f} mo | Exact Piecewise={ex_h:>9.5f} mo")

# ==============================================================================
# STEP 4: LATEX OVERFULL HBOX AUDIT & MEASURED CPU VS I/O-WAIT DECOMPOSITION
# ==============================================================================
miktex_bin = Path(r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64")
pdflatex = str(miktex_bin / "pdflatex.exe") if (miktex_bin / "pdflatex.exe").exists() else "pdflatex"
subprocess.run([pdflatex, "-interaction=nonstopmode", "main.tex"], cwd=str(SUB_DIR), capture_output=True)
log_txt = (SUB_DIR / "main.log").read_text(encoding="utf-8", errors="ignore")
overfulls = [(float(p), l) for p, l in re.findall(r"Overfull \\hbox \(([0-9\.]+)pt too wide\) in paragraph at lines ([0-9\-]+)", log_txt) if float(p) > 1.0]
print(f"\n=== [STEP 4.1] LaTeX Overfull \\hbox Audit (>1pt): {len(overfulls)} instances ===")
for pts, lns in overfulls:
    print(f"  [OVERFULL] {pts:.2f}pt too wide at lines {lns}")
for ext in (".aux", ".log", ".out"):
    p = SUB_DIR / f"main{ext}"
    if p.exists(): p.unlink()

print("\n=== [STEP 4.2] Measured CPU vs. Storage I/O-Wait Decomposition (100M & Cloud TPC-H) ===")
ms_onp = list(csv.DictReader((ONP_DIR / "telemetry_onprem_multiscale_5engines.csv").read_text(encoding="utf-8").splitlines()))
for sp in ("M4_BASE", "M4_OPT", "M7_BASE", "M7_OPT"):
    parts = []
    for eng in ENGINES:
        sub = [r for r in ms_onp if r["tier_rows"]=="100000000" and r["spec"]==sp and r["engine"]==eng]
        if sub:
            el = float(np.median([float(x["elapsed_s"]) for x in sub]))
            cp = float(np.median([float(x["cgroup_cpu_s"] or 0) for x in sub]))
            parts.append(f"{eng}: elap={el:.1f}s/cpu={cp:.1f}s")
    print(f"  [100M {sp:<7}] " + " | ".join(parts))

tp_amd = list(csv.DictReader((CLD_DIR / "GCE_N2D_AMD_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv").read_text(encoding="utf-8").splitlines()))
tcpu = next((c for c in tp_amd[0].keys() if "cpu" in c.lower()), None)
qk = "query_id" if "query_id" in tp_amd[0] else "spec"
if tcpu:
    for q in ("TPCH_Q1", "TPCH_Q5", "TPCH_Q6"):
        parts = []
        for eng in ["PG17", "CLICKHOUSE", "DUCKDB"]:
            sub = [r for r in tp_amd if r[qk]==q and r["engine"]==eng]
            el = float(np.median([float(x["elapsed_s"]) for x in sub]))
            cp = float(np.median([float(x[tcpu] or 0) for x in sub]))
            parts.append(f"{eng}: wall={el:.2f}s/cpu={cp:.2f}s")
        print(f"  [AMD N2D SF=1 {q}] " + " | ".join(parts))