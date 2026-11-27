"""One-time helper (already run): splits the scanned PDF into one PDF per paper.

Usage:  python tools/make_seed.py path/to/mse12_ese.pdf
It writes seed_papers/*.pdf and seed_papers/index.json.
"""
import io
import json
import os
import sys

from pypdf import PdfReader, PdfWriter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pdfutil  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seed_papers")

CAO = ("BTITPC07IT3T", "Computer Architecture & Organization")
DSA = ("BTITPC03IT3T", "Data Structures & Algorithm")
OOP = ("BTITPC05IT3T", "Object Oriented Programming")
DSGT = ("BTITPC02IT3T", "Discrete Structures & Graph Theory")
SOFT = ("BTALOE03IT3T", "Soft Skills and Presentation Skills")
MIS = ("BTITHM01IT3T", "Management Information System")
FAI = ("BTALMD11AD3T", "Fundamentals of Artificial Intelligence")

# (first page, last page, subject, branch, exam)  - pages are 1-based, as in the scanned PDF
PAPERS = [
    (1, 2, CAO, "IT", "MSE1"), (3, 4, DSA, "IT", "MSE1"), (5, 6, OOP, "IT", "MSE1"),
    (7, 7, SOFT, "IT", "MSE1"), (8, 8, MIS, "IT", "MSE1"),
    (9, 10, CAO, "IT", "MSE2"), (11, 12, DSA, "IT", "MSE2"), (13, 13, OOP, "IT", "MSE2"),
    (14, 15, DSGT, "IT", "MSE2"), (16, 17, FAI, "AIDS", "MSE2"), (18, 18, SOFT, "IT", "MSE2"),
    (19, 19, MIS, "IT", "MSE2"),
    (20, 20, CAO, "IT", "ESE"), (21, 21, MIS, "IT", "ESE"), (22, 24, DSA, "IT", "ESE"),
    (25, 26, OOP, "IT", "ESE"), (27, 27, SOFT, "IT", "ESE"), (28, 29, FAI, "AIDS", "ESE"),
]


def main(src):
    reader = PdfReader(src)
    assert len(reader.pages) == 29, "expected the 29-page scan"
    os.makedirs(OUT, exist_ok=True)
    index = []
    covered = []
    for first, last, (code, name), branch, exam in PAPERS:
        w = PdfWriter()
        for p in range(first - 1, last):
            w.add_page(reader.pages[p])
        buf = io.BytesIO()
        w.write(buf)
        norm = pdfutil.normalize_files([("p.pdf", buf.getvalue())])
        fn = f"{code}_{exam}_W2026.pdf"
        with open(os.path.join(OUT, fn), "wb") as f:
            f.write(norm.pdf)
        index.append({
            "file": fn, "branch": branch, "semester": 3, "subject_code": code, "subject_name": name,
            "exam_type": exam, "season": "WINTER", "exam_year": 2026, "pages": norm.pages,
        })
        covered += list(range(first, last + 1))
        print(fn, norm.pages, "pages", len(norm.pdf) // 1024, "KB")
    assert sorted(covered) == list(range(1, 30)), "every page must belong to exactly one paper"
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2)
    print("OK:", len(index), "papers")


if __name__ == "__main__":
    main(sys.argv[1])
