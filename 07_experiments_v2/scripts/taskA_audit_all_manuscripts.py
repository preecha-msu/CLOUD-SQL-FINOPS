import datetime, pathlib, re, subprocess, zipfile

V2 = pathlib.Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")

print("=== [1] ALL main.tex FILES INSIDE PLSQL-FINOPS-V2 ===")
for p in sorted(V2.rglob("main.tex")):
    txt = p.read_text(encoding="utf-8", errors="replace")
    mtime = datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    ora_cnt = len(re.findall(r"oracle", txt, flags=re.I))
    figs = re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^\}]+)\}", txt)
    tbls = re.findall(r"\\input\{([^\}]+)\}", txt)
    miss_f = [f for f in figs if not (p.parent / f).exists()]
    miss_t = [t for t in tbls if not (p.parent / (t if t.endswith(".tex") else t + ".tex")).exists()]
    print(f"  -> {p.relative_to(V2)}")
    print(f"     size={p.stat().st_size:,} B | modified={mtime} | 'Oracle' mentions={ora_cnt}")
    print(f"     figures_included={len(figs)} (missing={miss_f}) | inputs_included={len(tbls)} (missing={miss_t})")

print("\n=== [2] ALL MANUSCRIPT .PDF AND OVERLEAF .ZIP FILES IN PLSQL-FINOPS-V2 ===")
for ext in ("*.pdf", "*.zip"):
    for p in sorted(V2.rglob(ext)):
        rel = p.relative_to(V2).as_posix()
        if "/figures/" in rel or "docker" in rel.lower():
            continue
        mtime = datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        locked = False
        try:
            with p.open("ab"):
                pass
        except PermissionError:
            locked = True
        extra = ""
        if p.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(p, "r") as zf:
                    names = zf.namelist()
                    m_in = zf.read("main.tex").decode("utf-8", errors="replace") if "main.tex" in names else ""
                    extra = f" | zip_files={len(names)} | 'Oracle' in zip main.tex={len(re.findall(r'oracle', m_in, re.I))}"
            except Exception as e:
                extra = f" | zip_err={e}"
        print(f"  -> {rel:<68} | {p.stat().st_size:>9,} B | {mtime} | LOCKED={locked}{extra}")

print("\n=== [3] GIT-TRACKED MANUSCRIPT / PDF / ZIP FILES ON GITHUB ===")
g = subprocess.run(["git", "ls-files"], cwd=str(V2), capture_output=True, text=True)
for ln in g.stdout.splitlines():
    if any(k in ln.lower() for k in ("manuscript", "overleaf", ".pdf", ".zip", "main.tex", "checklist")):
        if "/figures/" not in ln.lower():
            print("  [GIT]", ln)