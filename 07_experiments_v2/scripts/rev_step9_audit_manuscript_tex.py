#!/usr/bin/env python3
"""
Read-only audit of LaTeX manuscript files in PLSQL-FINOPS-V2:
1. Locates all .tex files (main manuscript, tables, macros, IEEE_TCC_JOURNAL_SUBMISSION).
2. Lists existing \label{tab:...} and \input{...} structure.
3. Scans for legacy strings/bugs (PLSQL, On-Premise, 24.8.14.14, 2.0.0.0, MyISAM, shared-core, Overleaf).
"""
import re
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")

tex_files = sorted(
    p for p in V2.rglob("*.tex")
    if "rev_synthesis_reports" not in str(p) and ".git" not in str(p)
)

print(f"=== [1] DISCOVERED .TEX FILES ({len(tex_files)}) ===")
for p in tex_files:
    rel = p.relative_to(V2)
    print(f"  {str(rel):<72} | {p.stat().st_size:>8,} B")

PATTERNS = [
    ("LEGACY_PLSQL", re.compile(r"PLSQL|PL/SQL", re.IGNORECASE)),
    ("LEGACY_ONPREM", re.compile(r"On-Premise", re.IGNORECASE)),
    ("VER_BUG_CH", re.compile(r"24\.8\.14\.14")),
    ("VER_BUG_DUCK", re.compile(r"2\.0\.0\.0")),
    ("TERM_MYISAM", re.compile(r"MyISAM", re.IGNORECASE)),
    ("TERM_SHARED_CORE", re.compile(r"shared-core|shared core", re.IGNORECASE)),
    ("LEGACY_OVERLEAF", re.compile(r"Overleaf", re.IGNORECASE)),
]

print("\n=== [2] TABLE LABELS & INPUTS IN MANUSCRIPT ===")
lbl_re = re.compile(r"\\label\{(tab:[^\}]+)\}")
inp_re = re.compile(r"\\input\{([^\}]+)\}")
for p in tex_files:
    txt = p.read_text("utf-8", errors="replace")
    lbls = lbl_re.findall(txt)
    inps = inp_re.findall(txt)
    if lbls or inps:
        rel = p.relative_to(V2)
        print(f"  [{rel}]")
        if inps:
            print(f"    inputs : {inps}")
        if lbls:
            print(f"    tables : {lbls}")

print("\n=== [3] LEGACY TERM & VERSION-BUG SCAN ===")
total_hits = 0
for p in tex_files:
    lines = p.read_text("utf-8", errors="replace").splitlines()
    rel = p.relative_to(V2)
    for idx, ln in enumerate(lines, 1):
        if ln.lstrip().startswith("%"):
            continue
        for tag, rx in PATTERNS:
            if rx.search(ln):
                total_hits += 1
                snippet = ln.strip()[:105]
                print(f"  [{tag:<16}] {rel}:L{idx:04d} -> {snippet}")

print(f"\n[AUDIT COMPLETE] Total active non-comment hits = {total_hits}")