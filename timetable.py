"""Time-tables uploaded through the website: read the PDF, add its subjects to the subject list, and put every paper
that is already stored in the place the time-table says.

Rules that keep the list safe, because anyone can upload a time-table:
  * the PDF must be an exam time-table of the college (the college name and course codes in the usual format),
  * an upload can only ADD subjects, or add a department / group to a subject that is already known. It never deletes,
  * a CHANGE to a subject that is already known (another name, semester or group) is kept waiting until a second,
    different upload says the same thing,
  * every upload is written to the database with its date, so a mistake can be traced.
The subject list the app uses is subject_catalog.json plus these uploads (catalog.set_extra).
"""
from __future__ import annotations

import json
import re
import time

CODE_RE = re.compile(r"\bBT[A-Z]{2}[A-Z]{2}\d{2}[A-Z]{2}\d[A-Z]\b")
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}
DAY_DATE = re.compile(r"^(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+\d{1,2}-\d{1,2}-\d{4}\s*", re.I)
NOISE = re.compile(r"^(open elective\s*[-–—]?\s*[ivx]*|multidisciplinary minor\s*[-–—]?\s*[ivx]*|"
                   r"pec\s*[-–—]?\s*\d*\s*:?|note\b.*|"
                   r"time:.*|saturday:.*|day\s+date.*|page \d+ of \d+|scoet/coe.*|date:.*|controller\s*of examination.*)$", re.I)
PEC_LABEL = re.compile(r"\bPEC\s*[-–—]?\s*(\d|[IVX]{1,3})\b", re.I)
DEPT_WORDS = [
    ("Computer Science", "CSE"), ("Information Technology", "IT"), ("Artificial Intelligence & Data Science", "AIDS"),
    ("Electronics & Telecommunication", "ENTC"), ("Civil Engineering", "CIVIL"), ("Mechanical Engineering", "MECH"),
    ("Applied Science", "ASH"), ("Science & Humanities", "ASH"),
]
MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 80


class TimetableError(Exception):
    """Something the person can fix: wrong file, not a time-table, unreadable."""


def pdf_pages_text(data: bytes) -> list[str]:
    try:
        import pypdfium2 as pdfium
    except Exception as exc:  # pragma: no cover
        raise TimetableError("This server cannot read PDFs right now.") from exc
    try:
        doc = pdfium.PdfDocument(data)
    except Exception as exc:
        raise TimetableError("That file could not be opened as a PDF.") from exc
    try:
        n = len(doc)
        if n > MAX_PAGES:
            raise TimetableError(f"That PDF has {n} pages. A time-table has fewer than {MAX_PAGES}.")
        out = []
        for i in range(n):
            tp = doc[i].get_textpage()
            out.append((tp.get_text_range() or "").replace("\r\n", "\n").replace("\r", "\n"))
        return out
    finally:
        try:
            doc.close()
        except Exception:
            pass


def page_semester(text: str):
    m = re.search(r"Semester\s*-?\s*(VIII|VII|VI|IV|V|III|II|I)\b", text, re.I)
    return ROMAN.get(m.group(1).upper()) if m else None


def page_department(text: str, semester=None):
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


def tidy_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name.replace("*", " ")).strip(" -:")
    name = re.sub(r"^PEC\s*[-–—]?\s*(?:\d|[IVX]{1,3})?\s*:\s*", "", name, flags=re.I)
    name = re.sub(r"\s*\((?:[A-Z]{2,6})\)\s*$", "", name)
    name = re.sub(r"\s*-\s*(?=[IVX]+\b)", "-", name) if re.search(r"\s-\s[IVX]+$", name) else name
    return name


def _pec_group(token: str):
    token = token.upper()
    n = ROMAN.get(token) if token.isalpha() else int(token)
    return f"PEC{n}" if n and 1 <= n <= 6 else None


def parse_page(text: str):
    """Yield (code, name, same_course_group, pec_group) for every course code in the table of a page."""
    in_table = False
    buffer: list[str] = []
    last_name, course_group, label = "", 0, None
    for raw in text.splitlines():
        line = DAY_DATE.sub("", raw.strip()).strip()
        if not line:
            continue
        if re.match(r"day\s+date", line, re.I):
            in_table, buffer, label = True, [], None
            continue
        if not in_table:
            continue
        m = PEC_LABEL.search(line)
        if m and not CODE_RE.search(line):
            label = _pec_group(m.group(1)) or label     # a line that only says "PEC-2:"
        if NOISE.match(line):
            continue
        codes = CODE_RE.findall(line)
        if not codes:
            buffer.append(line)
            continue
        before = line[:line.index(codes[0])].strip()
        after = CODE_RE.sub(" ", line[line.index(codes[0]):]).replace("/", " ").strip()
        raw_name = " ".join(buffer + [before, after])
        inline = PEC_LABEL.search(raw_name)
        if inline:
            label = _pec_group(inline.group(1)) or label
        buffer = []
        name = tidy_name(raw_name)
        if name:
            last_name, course_group = name, course_group + 1
        else:
            name = last_name
        for code in codes:
            pec = label if code[4:6] == "PE" else None
            yield code, name, course_group, pec


def read_entries(pages: list[str]):
    """-> (entries, report). entries = {code: {"name", "semester", "branches", ["same_as"], ["group"]}}."""
    joined = "\n".join(pages)
    if not re.search(r"sipna|scoet", joined, re.I):
        raise TimetableError("This does not look like a Sipna College time-table: the college name was not found in it.")
    entries: dict = {}
    names: dict = {}
    skipped = 0
    for text in pages:
        sem = page_semester(text)
        branch = page_department(text, sem)
        if not sem or not branch:
            if CODE_RE.search(text):
                skipped += 1
            continue
        members: dict = {}
        for code, name, course_group, pec in parse_page(text):
            names.setdefault(code, {}).setdefault(name, 0)
            names[code][name] += 1
            e = entries.setdefault(code, {"name": name, "semester": sem, "branches": []})
            e["semester"] = sem
            if branch not in e["branches"]:
                e["branches"].append(branch)
            if pec:
                e["group"] = pec
            members.setdefault(course_group, [])
            if code not in members[course_group]:
                members[course_group].append(code)
        for group in members.values():
            if len(group) > 1:
                for code in group:
                    entries[code]["same_as"] = group[0]
    for code, counter in names.items():
        entries[code]["name"] = max(counter.items(), key=lambda kv: kv[1])[0]
    for e in entries.values():
        e["branches"].sort()
    if not entries:
        raise TimetableError("No course codes were found. Is this the exam time-table PDF (with the course codes)?")
    return entries, {"skipped_pages": skipped, "semesters": sorted({e["semester"] for e in entries.values()})}


def _plain(text) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower().replace("&", "and"))


def _changes(old: dict, new: dict) -> bool:
    """True when the new entry contradicts the known one (not when it only knows more)."""
    if _plain(old.get("name")) != _plain(new.get("name")):
        return True
    if old.get("semester") != new.get("semester"):
        return True
    if old.get("group") and new.get("group") and old["group"] != new["group"]:
        return True
    return False


def _merged(old: dict | None, new: dict) -> dict:
    out = dict(old or {})
    out.update({k: v for k, v in new.items() if k != "branches"})
    out["branches"] = sorted(set((old or {}).get("branches", [])) | set(new.get("branches", [])))
    if old and old.get("group") and not new.get("group"):
        out["group"] = old["group"]
    return out


def load_extra(c) -> dict:
    out = {}
    for r in c.run("SELECT code, data FROM timetable_entries"):
        try:
            out[r["code"]] = json.loads(r["data"])
        except ValueError:
            continue
    return out


def version(c) -> int:
    row = c.one("SELECT MAX(updated_at) AS v FROM timetable_entries")
    return int((row or {}).get("v") or 0)


def _save(c, code: str, entry: dict) -> None:
    c.run("INSERT INTO timetable_entries (code, data, updated_at) VALUES (?, ?, ?) "
          "ON CONFLICT (code) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
          (code, json.dumps(entry, ensure_ascii=False, sort_keys=True), int(time.time() * 1000)))


def apply_entries(c, entries: dict, known: dict, ip_hash: str) -> dict:
    """Add what is new, add departments/groups to known subjects, hold contradictions until a second upload agrees."""
    added = changed = waiting = same = 0
    for code, new in entries.items():
        old = known.get(code)
        if old is None:
            _save(c, code, new)
            added += 1
            continue
        if _changes(old, new):
            blob = json.dumps(new, ensure_ascii=False, sort_keys=True)
            c.run("INSERT INTO timetable_pending (code, ip_hash, data, ts) VALUES (?, ?, ?, ?) "
                  "ON CONFLICT (code, ip_hash) DO UPDATE SET data = excluded.data, ts = excluded.ts",
                  (code, ip_hash, blob, int(time.time())))
            agree = c.one("SELECT COUNT(*) AS n FROM timetable_pending WHERE code = ? AND data = ?", (code, blob))["n"]
            if agree >= 2:
                _save(c, code, _merged(old, new))
                c.run("DELETE FROM timetable_pending WHERE code = ?", (code,))
                changed += 1
            else:
                waiting += 1
            continue
        merged = _merged(old, new)
        if merged != old:
            _save(c, code, merged)
            added += 1          # learned a department or a group for a known subject
        else:
            same += 1
    return {"added": added, "changed": changed, "waiting": waiting, "same": same}


def audit_papers(c, catalog) -> dict:
    """Check every stored paper whose course code is in the subject list: department / section, semester and subject
    name must be what the list says. The time-table wins over whatever was typed or guessed when the paper was added."""
    import rules
    moved = renamed = resemestered = 0
    rows = c.run("SELECT id, branch, semester, subject_code, subject_name FROM papers "
                 "WHERE length(subject_code) = 12 AND subject_code LIKE 'BT%'")
    for r in rows:
        entry = catalog.find(r["subject_code"])
        if not entry:
            continue
        sem = entry["semester"]
        kind = rules.elective_kind(r["subject_code"])
        if sem in (1, 2):
            branch = "ASH"
        elif kind == "PEC":
            branch = entry["group"] if entry.get("group") in rules.PEC_GROUP_CODES else "PEC"
        elif kind:
            branch = rules.elective_branch(r["subject_code"])
            if branch == "OE" and r["branch"].startswith("OE-"):
                branch = r["branch"]
        else:
            branch = rules.branch_for_entry(r["subject_code"], entry) or r["branch"]
        name = entry.get("name") or r["subject_name"]
        sets, args = [], []
        if branch != r["branch"]:
            sets.append("branch = ?"); args.append(branch); moved += 1
        if sem != r["semester"]:
            sets.append("semester = ?"); args.append(sem); resemestered += 1
        if name and _plain(name) != _plain(r["subject_name"]):
            sets.append("subject_name = ?"); args.append(name); renamed += 1
        if sets:
            c.run(f"UPDATE papers SET {', '.join(sets)} WHERE id = ?", (*args, r["id"]))
    return {"moved": moved, "renamed": renamed, "resemestered": resemestered}


def log_upload(c, ip_hash: str, subjects: int, summary: dict, corrected: int) -> None:
    c.run("INSERT INTO timetable_uploads (ts, ip_hash, subjects, added, changed, waiting, corrected) VALUES (?, ?, ?, ?, ?, ?, ?)",
          (int(time.time()), ip_hash, subjects, summary["added"], summary["changed"], summary["waiting"], corrected))
