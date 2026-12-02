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
NOISE = re.compile(r"^(open elective\s*[-\u2013\u2014]?\s*[ivx]*|multidisciplinary minor\s*[-\u2013\u2014]?\s*[ivx]*|"
                   r"pec\s*[-\u2013\u2014]?\s*\d*\s*:?|note\b.*|"
                   r"time:.*|saturday:.*|day\s+date.*|page \d+ of \d+|scoet/coe.*|date:.*|controller\s*of examination.*)$", re.I)


def page_department(text: str, semester=None):
    """The department named in the heading, i.e. the line just before 'Time:'.
    First-year time-tables (semester 1 or 2) cover every department at once: ASH."""
    if semester in (1, 2):
        return "ASH"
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
    name = re.sub(r"\s+", " ", name.replace("*", " ")).strip(" -:")
    name = re.sub(r"^PEC\s*-?\s*\d*\s*:\s*", "", name, flags=re.I)         # "PEC-1: Data Science" -> "Data Science"
    name = re.sub(r"\s*\((?:[A-Z]{2,6})\)\s*$", "", name)      # "(MIS)" at the end
    name = re.sub(r"\s*-\s*(?=[IVX]+\b)", "-", name) if re.search(r"\s-\s[IVX]+$", name) else name
    return name


def parse_page(text: str):
    """Yield (code, name, group) for every course code on a page.

    Only lines after the table heading ("Day Date Name of the Course Course Code") count.
    A course can have several codes, one per department ("BTCSES03CS1T / BTITES03IT1T"):
    codes that share one course name get the same `group` number."""
    in_table = False
    buffer: list[str] = []
    last_name, group = "", 0
    for raw in text.splitlines():
        line = DAY_DATE.sub("", raw.strip()).strip()
        if not line:
            continue
        if re.match(r"day\s+date", line, re.I):
            in_table, buffer = True, []
            continue
        if not in_table or NOISE.match(line):
            continue
        codes = CODE_RE.findall(line)
        if not codes:
            buffer.append(line)
            continue
        before = line[:line.index(codes[0])].strip()
        after = CODE_RE.sub(" ", line[line.index(codes[0]):]).replace("/", " ").strip()
        name = tidy_name(" ".join(buffer + [before, after]))
        buffer = []
        if name:
            last_name, group = name, group + 1
        else:
            name = last_name          # a code on its own line: another department's code for the same course
        for code in codes:
            yield code, name, group


def main(paths):
    catalog = {}
    if os.path.exists(OUT):
        catalog = json.load(open(OUT, encoding="utf-8"))
    names: dict[str, Counter] = {}
    for path in paths:
        for page in pypdf.PdfReader(path).pages:
            text = page.extract_text() or ""
            sem = page_semester(text)
            branch = page_department(text, sem)
            if not branch or not sem:
                print(f"  skipped a page of {os.path.basename(path)}: department or semester not found")
                continue
            groups: dict[int, list] = {}
            for code, name, group in parse_page(text):
                names.setdefault(code, Counter())[name] += 1
                entry = catalog.setdefault(code, {"name": name, "semester": sem, "branches": []})
                entry["semester"] = sem
                if branch not in entry["branches"]:
                    entry["branches"].append(branch)
                groups.setdefault(group, [])
                if code not in groups[group]:
                    groups[group].append(code)
            # codes that share one course: the first is the one papers are filed under
            for members in groups.values():
                if len(members) > 1:
                    for code in members:
                        catalog[code]["same_as"] = members[0]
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
        also = f"   (same as {e['same_as']})" if e.get("same_as") and e["same_as"] != code else ""
        print(f"  {code}  sem {e['semester']}  {','.join(e['branches']):<34} {e['name']}{also}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
