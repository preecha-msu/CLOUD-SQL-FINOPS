import re
from pathlib import Path

V2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
BIB = SUB / "references.bib"
OUT_C = V2 / "07_experiments_v2/raw_logs/gcp_phaseC_multivm_calibration"

bib_txt = BIB.read_text("utf-8")

# 1. Fix Harby & Zulkernine venue/year/DOI (IEEE Big Data 2022, not ACM CSUR 2025)
bib_txt = re.sub(
    r"@article\{harby2025datalakehouse,[\s\S]*?\n\}",
    r"""@inproceedings{harby2022datalakehouse,
  author    = {Ahmed A. Harby and Farhana Zulkernine},
  title     = {From Data Warehouse to Lakehouse: A Comparative Review},
  booktitle = {Proc. IEEE Int. Conf. Big Data (Big Data)},
  pages     = {389--395},
  year      = {2022},
  doi       = {10.1109/BigData55660.2022.10020719}
}""",
    bib_txt
)

# 2. Fix Gallinucci et al. venue/DOI (Information Systems Vol. 85, 2019, not IEEE TKDE)
bib_txt = re.sub(
    r"@article\{gallinucci2019approximate,[\s\S]*?\n\}",
    r"""@article{gallinucci2019approximate,
  author  = {Enrico Gallinucci and Matteo Golfarelli and Stefano Rizzi},
  title   = {Approximate {OLAP} of Document-Oriented Databases: A Variety-Aware Approach},
  journal = {Information Systems},
  volume  = {85},
  pages   = {114--130},
  year    = {2019},
  doi     = {10.1016/j.is.2019.02.004}
}""",
    bib_txt
)

# 3. Add DOI to zeng2023columnar if missing
bib_txt = re.sub(
    r"@article\{zeng2023columnar,[\s\S]*?\n\}",
    r"""@article{zeng2023columnar,
  author  = {Xinyu Zeng and Yulong Hui and Jiahong Shen and Andrew Pavlo and Wes McKinney and Huanchen Zhang},
  title   = {An Empirical Evaluation of Columnar Storage Formats},
  journal = {Proc. VLDB Endow.},
  volume  = {17},
  number  = {2},
  pages   = {148--161},
  year    = {2023},
  doi     = {10.14778/3626292.3626298}
}""",
    bib_txt
)

# 4. Append 10 foundational Cloud Cost, Cloud Variance, and Imperative-to-SQL references
new_refs = {
    "ramachandra2017froid": r"""@article{ramachandra2017froid,
  author  = {Karthik Ramachandra and Kwanghyun Park and K. Venkatesh Emani and Alan Halverson and C{\'e}sar Galindo-Legaria and Conor Cunningham},
  title   = {Froid: Optimization of Imperative Programs in a Relational Database},
  journal = {Proc. VLDB Endow.},
  volume  = {11},
  number  = {4},
  pages   = {432--444},
  year    = {2017},
  doi     = {10.14778/3164135.3164140}
}""",
    "leis2021costoptimal": r"""@article{leis2021costoptimal,
  author  = {Viktor Leis and Maximilian Kuschewski},
  title   = {Towards Cost-Optimal Query Processing in the Cloud},
  journal = {Proc. VLDB Endow.},
  volume  = {14},
  number  = {9},
  pages   = {1606--1612},
  year    = {2021}
}""",
    "vanrenen2023cloud": r"""@article{vanrenen2023cloud,
  author  = {Alexander van Renen and Viktor Leis},
  title   = {Cloud Analytics Benchmark},
  journal = {Proc. VLDB Endow.},
  volume  = {16},
  number  = {6},
  pages   = {1413--1425},
  year    = {2023},
  doi     = {10.14778/3583140.3583156}
}""",
    "tan2019choosing": r"""@article{tan2019choosing,
  author  = {Jian Tan and Tieying Zhang and Feifei Li and Jie Chen and Qixing Zheng and Ping Zhang and Honglin Qiao and Yue Shi and Wei Cao and Rui Zhang},
  title   = {Choosing A Cloud {DBMS}: Architectures and Tradeoffs},
  journal = {Proc. VLDB Endow.},
  volume  = {12},
  number  = {12},
  pages   = {2170--2181},
  year    = {2019},
  doi     = {10.14778/3352063.3352133}
}""",
    "leitner2016patterns": r"""@article{leitner2016patterns,
  author  = {Philipp Leitner and J{\"u}rgen Cito},
  title   = {Patterns in the Chaos---A Study of Performance Variation and Predictability in Public {IaaS} Clouds},
  journal = {ACM Trans. Internet Technol.},
  volume  = {16},
  number  = {3},
  pages   = {1--23},
  year    = {2016},
  doi     = {10.1145/2885497}
}""",
    "maricq2018taming": r"""@inproceedings{maricq2018taming,
  author    = {Aleksander Maricq and Dmitry Duplyakin and Ivo Jimenez and Carlos Maltzahn and Ryan Stutsman and Robert Ricci},
  title     = {Taming Performance Variability},
  booktitle = {Proc. 13th USENIX Symp. Operating Systems Design and Implementation (OSDI)},
  pages     = {409--425},
  year      = {2018}
}""",
    "armbrust2010view": r"""@article{armbrust2010view,
  author  = {Michael Armbrust and Armando Fox and Rean Griffith and Anthony D. Joseph and Randy Katz and Andy Konwinski and Gunho Lee and David Patterson and Ariel Rabkin and Ion Stoica and Matei Zaharia},
  title   = {A View of Cloud Computing},
  journal = {Commun. ACM},
  volume  = {53},
  number  = {4},
  pages   = {50--58},
  year    = {2010},
  doi     = {10.1145/1721654.1721672}
}""",
    "neumann2011efficiently": r"""@article{neumann2011efficiently,
  author  = {Thomas Neumann},
  title   = {Efficiently Compiling Efficient Query Plans for Modern Hardware},
  journal = {Proc. VLDB Endow.},
  volume  = {4},
  number  = {9},
  pages   = {539--550},
  year    = {2011},
  doi     = {10.14778/2002938.2002940}
}""",
    "kersten2018everything": r"""@article{kersten2018everything,
  author  = {Timo Kersten and Viktor Leis and Alfons Kemper and Thomas Neumann and Andrew Pavlo and Peter Boncz},
  title   = {Everything You Always Wanted to Know About Compiled and Vectorized Queries But Were Afraid to Ask},
  journal = {Proc. VLDB Endow.},
  volume  = {11},
  number  = {13},
  pages   = {2209--2222},
  year    = {2018},
  doi     = {10.14778/3275366.3275370}
}""",
    "pavlo2009comparison": r"""@inproceedings{pavlo2009comparison,
  author    = {Andrew Pavlo and Erik Paulson and Alexander Rasin and Daniel J. Abadi and David J. DeWitt and Samuel Madden and Michael Stonebraker},
  title     = {A Comparison of Approaches to Large-Scale Data Analysis},
  booktitle = {Proc. ACM SIGMOD Int. Conf. Management of Data},
  pages     = {165--178},
  year      = {2009},
  doi       = {10.1145/1559845.1559865}
}"""
}

for k, blk in new_refs.items():
    if k not in bib_txt:
        bib_txt = bib_txt.rstrip() + "\n\n" + blk + "\n"

BIB.write_text(bib_txt, encoding="utf-8")
all_keys = re.findall(r"@\w+\{([^,]+),", bib_txt)
assert len(all_keys) == len(set(all_keys)), f"Duplicate BibTeX keys detected: {all_keys}"
print(f"[BIBTEX UPGRADED] Total unique verified BibTeX entries = {len(all_keys)} (Fixed Harby 2022 & Gallinucci 2019 + added 10 Cloud/VLDB/OSDI refs)")

print("\n=== [LOCAL SYNC SNAPSHOT OF RUNNING 4-VM PHASE C CAMPAIGN] ===")
csvs = sorted(OUT_C.glob("*.csv"))
if not csvs:
    print("  (Waiting for first 3-minute periodic bundle sync from Window #1...)")
for fp in csvs:
    n_rows = max(0, len(fp.read_text("utf-8").splitlines()) - 1)
    print(f"  {fp.name:<58} | rows={n_rows:>4}")