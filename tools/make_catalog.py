"""Builds subject_catalog.json from the college's exam time-table PDFs.

Usage (from the project folder):
    python tools/make_catalog.py path/to/SY-timetable.pdf [more.pdf ...]

Each page of such a PDF is one department's time-table: a heading with the department
name, a "Semester-III" line, and rows of "<course name> <course code>". Running the tool
again with another PDF (first year, third year ...) ADDS to the existing catalog; it never
removes anything. Review the printed list before you commit the new subject_catalog.json.
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter

import pypdf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "subject_catalog.json")

CODE_RE = re.compile(r"\bBT[A-Z]{2}[A-Z]{2}\d{2}[A-Z]{2}\d[A-Z]\b")
DEPT_WORDS = [  # checked in this order against the heading line only
    ("Computer Science", "CSE"),
    ("Information Technology", "IT"),
    ("Artificial Intelligence & Data Science", "AIDS"),
    ("Electronics & Telecommunication", "ENTC"),
    ("Civil Engineering", "CIVIL"),
    ("Mechanical Engineering", "MECH"),
    ("Applied Science", "ASH"),
    ("Science & Humanities", "ASH"),
]
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}
DAY_DATE = re.compile(r"^(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+\d{1,2}-\d{1,2}-\d{4}\s*", re.I)
NOISE = re.compile(r"^(open elective\s*-?\s*[ivx]*|multidisciplinary minor\s*-?\s*[ivx]*|"
                   r"time:.*|saturday:.*|day\s+date.*|page \d+ of \d+|scoet/coe.*|date:.*|controller of examination.*)$", re.I)


def page_department(text: str):
    """The department named in the heading, i.e. the line just before 'Time:'."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for i, line in enumerate(lines):
        if line.lower().startswith("time:") and i > 0:
            heading = lines[i - 1]
            for word, branch in DEPT_WORDS:
                if word.lower() in heading.lower():
                    return branch
    return None


def page_semester(text: str):
    m = re.search(r"Semester\s*-?\s*(VIII|VII|VI|IV|V|III|II|I)\b", text, re.I)
    return ROMAN.get(m.group(1).upper()) if m else None


def tidy_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name).strip(" -:")
    name = re.sub(r"\s*\((?:[A-Z]{2,6})\)\s*$", "", name)      # "(MIS)" at the end
    name = re.sub(r"\s*-\s*(?=[IVX]+\b)", "-", name) if re.search(r"\s-\s[IVX]+$", name) else name
    return name


def parse_page(text: str):
    """Yield (code, name) for every course row on a page."""
    buffer: list[str] = []
    for raw in text.splitlines():
        line = DAY_DATE.sub("", raw.strip()).strip()
        if not line or NOISE.match(line):
            continue
        codes = CODE_RE.findall(line)
        if not codes:
            if not re.match(r"^(SY|TY|FY|B\.?\s*TECH|Examination|Computer|Information|Artificial Intelligence & Data|Electronics|Civil|Mechanical)", line, re.I) \
                    or line.lower().startswith("artificial intelligence &"):
                buffer.append(line)
            continue
        code = codes[0]
        before, _, after = line.partition(code)
        name = " ".join(buffer + [before.strip(), after.strip()])
        buffer = []
        yield code, tidy_name(name)


def main(paths):
    catalog = {}
    if os.path.exists(OUT):
        catalog = json.load(open(OUT, encoding="utf-8"))
    names: dict[str, Counter] = {}
    for path in paths:
        for page in pypdf.PdfReader(path).pages:
            text = page.extract_text() or ""
            branch, sem = page_department(text), page_semester(text)
            if not branch or not sem:
                print(f"  skipped a page of {os.path.basename(path)}: department or semester not found")
                continue
            for code, name in parse_page(text):
                names.setdefault(code, Counter())[name] += 1
                entry = catalog.setdefault(code, {"name": name, "semester": sem, "branches": []})
                entry["semester"] = sem
                if branch not in entry["branches"]:
                    entry["branches"].append(branch)
    for code, counter in names.items():
        catalog[code]["name"] = counter.most_common(1)[0][0]
    for entry in catalog.values():
        entry["branches"].sort()
    ordered = dict(sorted(catalog.items(), key=lambda kv: (kv[1]["semester"], kv[0])))
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(ordered, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print(f"{len(ordered)} subjects saved to {OUT}")
    for code, e in ordered.items():
        print(f"  {code}  sem {e['semester']}  {','.join(e['branches']):<34} {e['name']}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
