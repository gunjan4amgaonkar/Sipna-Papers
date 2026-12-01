"""Every database query the app makes, in one place. `c` is a db.Conn."""
from __future__ import annotations

import re
import time

from db import IntegrityViolation  # noqa: F401  (re-exported for callers)
from rules import BRANCH_NAMES, year_of_semester

# Columns of a paper WITHOUT the PDF itself (the PDF lives in paper_files).
PAPER_COLS = ("p.id, p.branch, p.semester, p.subject_code, p.subject_name, p.exam_type, "
              "p.season, p.exam_year, p.pages, p.created_at")


def now() -> int:
    return int(time.time())


# ----------------------------------------------------------------------------- reading
def branch_counts(c) -> dict:
    return {r["branch"]: r["n"] for r in c.run("SELECT branch, COUNT(*) AS n FROM papers GROUP BY branch")}


def total_papers(c) -> int:
    return c.one("SELECT COUNT(*) AS n FROM papers")["n"]


def branch_papers(c, branch: str) -> list[dict]:
    return c.run(f"SELECT {PAPER_COLS} FROM papers p WHERE p.branch = ? "
                 "ORDER BY p.semester, p.subject_name, p.subject_code, p.exam_type, p.exam_year DESC, p.season", (branch,))


def subject_papers(c, code: str) -> list[dict]:
    return c.run(f"SELECT {PAPER_COLS} FROM papers p WHERE p.subject_code = ? "
                 "ORDER BY p.exam_type, p.exam_year DESC, p.season", (code,))


def latest_papers(c, n: int = 8) -> list[dict]:
    return c.run(f"SELECT {PAPER_COLS} FROM papers p ORDER BY p.id DESC LIMIT ?", (n,))


def get_paper(c, paper_id: int) -> dict | None:
    return c.one(f"SELECT {PAPER_COLS} FROM papers p WHERE p.id = ?", (paper_id,))


def paper_by_hash(c, file_hash: str) -> dict | None:
    return c.one(f"SELECT {PAPER_COLS} FROM papers p WHERE p.file_hash = ?", (file_hash,))


def paper_by_key(c, code: str, exam: str, season: str, year: int) -> dict | None:
    return c.one(f"SELECT {PAPER_COLS} FROM papers p WHERE p.subject_code = ? AND p.exam_type = ? "
                 "AND p.season = ? AND p.exam_year = ?", (code, exam, season, year))


def paper_file(c, paper_id: int) -> bytes | None:
    row = c.one("SELECT data FROM paper_files WHERE paper_id = ?", (paper_id,))
    return bytes(row["data"]) if row else None


def known_subjects(c) -> list[dict]:
    return c.run("SELECT subject_code, MAX(subject_name) AS subject_name, MAX(semester) AS semester, "
                 "MAX(branch) AS branch FROM papers GROUP BY subject_code")


def search_papers(c, query: str, limit: int = 200) -> list[dict]:
    """Free-text search: subject words plus an optional exam, season, year and department."""
    import rules
    q = rules.parse_search(query)
    if not (q["words"] or q["exam"] or q["season"] or q["year"] or q["branch"]):
        return []
    where, params = [], []
    for column, key in (("exam_type", "exam"), ("season", "season"), ("exam_year", "year"), ("branch", "branch")):
        if q[key] and column == "branch" and q[key] == "OE":
            where.append("p.branch LIKE ?")
            params.append(q[key] + "-%")
        elif q[key]:
            where.append(f"p.{column} = ?")
            params.append(q[key])
    sql = f"SELECT {PAPER_COLS} FROM papers p" + (" WHERE " + " AND ".join(where) if where else "")
    rows = c.run(sql + " ORDER BY p.branch, p.semester, p.subject_name, p.exam_type, p.exam_year DESC LIMIT ?",
                 params + [2000])
    if q["words"]:
        rows = [r for r in rows if rules.name_matches(r["subject_name"], q["words"])]
    return rows[:limit]


# ----------------------------------------------------------------------------- grouping
def group_subjects(rows: list[dict]) -> list[dict]:
    """Turn paper rows into subjects: [{code, name, semester, branch, exams:{MSE1:[papers],...}}]."""
    subjects: dict[str, dict] = {}
    for r in rows:
        s = subjects.setdefault(r["subject_code"], {
            "code": r["subject_code"], "name": r["subject_name"], "semester": r["semester"],
            "branch": r["branch"], "exams": {"MSE1": [], "MSE2": [], "ESE": []}, "count": 0,
        })
        s["exams"][r["exam_type"]].append(r)
        s["count"] += 1
    return sorted(subjects.values(), key=lambda s: (s["semester"], s["name"].lower(), s["code"]))


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower().replace("&", "and"))


def with_listed_subjects(subjects: list[dict], listed: dict, branch: str) -> list[dict]:
    """Add the subjects of a fixed list ({semester: [names]}) that have no paper yet, as cards with every exam
    still empty and no code. A listed name that matches an uploaded subject of that semester is not added twice."""
    out = list(subjects)
    for sem, names in listed.items():
        have = [_plain(s["name"]) for s in subjects if s["semester"] == sem]
        for name in names:
            want = _plain(name)
            if any(h == want or (min(len(h), len(want)) >= 8 and (h.startswith(want) or want.startswith(h))) for h in have):
                continue
            out.append({"code": None, "name": name, "semester": sem, "branch": branch,
                        "exams": {"MSE1": [], "MSE2": [], "ESE": []}, "count": 0})
    return sorted(out, key=lambda s: (s["semester"], s["name"].lower(), s["code"] or ""))


def semesters_for_branch(branch: str) -> list[int]:
    """Semesters to always show on a department page (empty ones show a friendly message)."""
    return [1, 2] if branch == "ASH" else [3, 4, 5, 6, 7, 8]


def year_title(sem: int) -> str:
    from rules import YEAR_NAMES
    return YEAR_NAMES.get(year_of_semester(sem), "")


# ----------------------------------------------------------------------------- writing
def insert_paper(c, f: dict, pdf: bytes, file_hash: str) -> int:
    row = c.one(
        "INSERT INTO papers (branch, semester, subject_code, subject_name, exam_type, season, exam_year, "
        "pages, file_hash, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
        (f["branch"], f["semester"], f["subject_code"], f["subject_name"], f["exam_type"], f["season"],
         f["exam_year"], f["pages"], file_hash, now()))
    c.run("INSERT INTO paper_files (paper_id, data) VALUES (?, ?)", (row["id"], pdf))
    return row["id"]


def update_paper(c, paper_id: int, f: dict) -> None:
    c.run("UPDATE papers SET branch = ?, semester = ?, subject_code = ?, subject_name = ?, exam_type = ?, "
          "season = ?, exam_year = ? WHERE id = ?",
          (f["branch"], f["semester"], f["subject_code"], f["subject_name"], f["exam_type"], f["season"],
           f["exam_year"], paper_id))


def delete_paper(c, paper_id: int) -> None:
    c.run("DELETE FROM paper_reports WHERE paper_id = ?", (paper_id,))
    c.run("DELETE FROM paper_files WHERE paper_id = ?", (paper_id,))
    c.run("DELETE FROM papers WHERE id = ?", (paper_id,))


REPORTS_TO_REMOVE = 3     # this many different students must report a paper before it is taken down


def report_paper(c, paper_id: int, who: str, limit: int = REPORTS_TO_REMOVE) -> str:
    """A student says a paper is wrong or unreadable. Returns 'missing', 'reported' or 'removed'.
    Each student counts once per paper. Enough different reports remove the paper, so the right
    one can be uploaded again. Nobody has to review anything."""
    if not c.one("SELECT id FROM papers WHERE id = ?", (paper_id,)):
        return "missing"
    c.run("INSERT INTO paper_reports (paper_id, who, created_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
          (paper_id, who, now()))
    n = c.one("SELECT COUNT(*) AS n FROM paper_reports WHERE paper_id = ?", (paper_id,))["n"]
    if n >= limit:
        delete_paper(c, paper_id)
        return "removed"
    return "reported"


# ----------------------------------------------------------------------------- abuse limits
def log_event(c, ip_hash: str, kind: str) -> None:
    c.run("INSERT INTO upload_log (ip_hash, kind, ts) VALUES (?, ?, ?)", (ip_hash, kind, now()))


def count_events(c, kind: str, since_seconds: int, ip_hash: str | None = None) -> int:
    since = now() - since_seconds
    if ip_hash is None:
        return c.one("SELECT COUNT(*) AS n FROM upload_log WHERE kind = ? AND ts >= ?", (kind, since))["n"]
    return c.one("SELECT COUNT(*) AS n FROM upload_log WHERE kind = ? AND ts >= ? AND ip_hash = ?",
                 (kind, since, ip_hash))["n"]


# ----------------------------------------------------------------------------- held uploads
# When the app cannot read a paper, the file waits here (2 hours) while the student fills in the details.
HOLD_SECONDS = 2 * 3600


def hold_put(c, token: str, pdf: bytes, sha: str, pages: int) -> None:
    c.run("DELETE FROM upload_holds WHERE created_at < ?", (now() - HOLD_SECONDS,))
    c.run("INSERT INTO upload_holds (token, data, sha, pages, created_at) VALUES (?, ?, ?, ?, ?)",
          (token, pdf, sha, pages, now()))


def hold_get(c, token: str) -> dict | None:
    row = c.one("SELECT token, data, sha, pages, created_at FROM upload_holds WHERE token = ?", (token,))
    if not row or row["created_at"] < now() - HOLD_SECONDS:
        return None
    row["data"] = bytes(row["data"])
    return row


def hold_delete(c, token: str) -> None:
    c.run("DELETE FROM upload_holds WHERE token = ?", (token,))


def prune_log(c) -> None:
    c.run("DELETE FROM upload_log WHERE ts < ?", (now() - 3 * 86400,))


def get_state(c, key: str) -> str | None:
    row = c.one("SELECT value FROM app_state WHERE key = ?", (key,))
    return row["value"] if row else None


def set_state(c, key: str, value: str) -> None:
    c.run("INSERT INTO app_state (key, value) VALUES (?, ?) "
          "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


def regroup_electives(c) -> int:
    """File every open-elective paper (course code letters OE, semester 3+) in the page of the department that
    offers it ('OE-IT' ...) and every MDM paper (letters MD) in the single MDM section. Papers already in the right place are left alone, so
    this is safe to run on every start."""
    import rules
    moved = 0
    rows = c.run("SELECT id, subject_code, branch FROM papers WHERE length(subject_code) = 12 "
                 "AND subject_code LIKE 'BT%' AND semester >= 3 AND substr(subject_code, 5, 2) IN ('OE', 'MD')")
    for r in rows:
        target = rules.elective_branch(r["subject_code"])
        if target and r["branch"] != target:
            c.run("UPDATE papers SET branch = ? WHERE id = ?", (target, r["id"]))
            moved += 1
    # MDM used to have a page per department ('MDM-IT'); it is now one list per semester
    old = c.run("SELECT id FROM papers WHERE branch LIKE 'MDM-%'")
    for r in old:
        c.run("UPDATE papers SET branch = 'MDM' WHERE id = ?", (r["id"],))
        moved += 1
    return moved + file_mdm_named(c)


def file_mdm_named(c) -> int:
    """A paper whose subject says it is an MDM subject ('Fundamentals of Artificial Intelligence - MDM'), or is a
    subject of the MDM list for its own semester, belongs in MDM even if it was uploaded under a department."""
    import rules
    moved = 0
    listed = {sem: [_plain(n) for n in names] for sem, names in rules.MDM_SUBJECTS.items()}
    rows = c.run("SELECT id, subject_name, semester, branch FROM papers WHERE semester >= 3 "
                 "AND branch <> 'MDM' AND branch <> 'ASH' AND branch NOT LIKE 'OE-%'")
    for r in rows:
        name = r["subject_name"] or ""
        marked = rules.printed_elective(name) == "MDM"
        clean = rules.clean_mdm_name(name)
        p = _plain(clean)
        in_list = any(len(p) >= 8 and (p == w or p.startswith(w)) for w in listed.get(r["semester"], []))
        if marked or in_list or rules.is_mdm_only(clean):
            c.run("UPDATE papers SET branch = 'MDM', subject_name = ? WHERE id = ?", (clean, r["id"]))
            moved += 1
    return moved + one_code_per_mdm_subject(c)


def one_code_per_mdm_subject(c) -> int:
    """Papers of one MDM subject share one code (whatever code each paper printed), so the subject is one row."""
    import rules
    n = 0
    for r in c.run("SELECT id, subject_code, subject_name, semester, exam_type, season, exam_year FROM papers "
                   "WHERE branch = 'MDM'"):
        m = rules.match_mdm_subject(r["subject_name"], r["semester"])
        if not m or m[0] != r["semester"]:
            continue
        code = rules.mdm_code(m[0], m[1])
        if r["subject_code"] == code:
            continue
        if c.run("SELECT id FROM papers WHERE subject_code = ? AND exam_type = ? AND season = ? AND exam_year = ?",
                 (code, r["exam_type"], r["season"], r["exam_year"])):
            continue            # that exam is already there under the shared code
        c.run("UPDATE papers SET subject_code = ?, subject_name = ? WHERE id = ?", (code, m[1], r["id"]))
        n += 1
    return n


# Papers filed under the wrong section, found by the founders: (from section, semester, exam types, subject, to section).
# The fix runs at every start and does nothing once the papers have moved.
MISFILED = [
    ("AIDS", 3, ("MSE1", "MSE2", "ESE"), "Fundamentals of Artificial Intelligence", "MDM"),
]


def fix_misfiled(c) -> int:
    moved = 0
    for src, sem, exams, name, dest in MISFILED:
        want = _plain(name)
        rows = c.run("SELECT id, subject_name, exam_type FROM papers WHERE branch = ? AND semester = ?", (src, sem))
        for r in rows:
            if r["exam_type"] in exams and _plain(r["subject_name"]).startswith(want):
                c.run("UPDATE papers SET branch = ? WHERE id = ?", (dest, r["id"]))
                moved += 1
    return moved


def section_counts(counts: dict) -> dict:
    """branch_counts plus a total for the OE and MDM pages (the sum of their department pages)."""
    out = dict(counts)
    for kind in ("OE",):
        out[kind] = sum(n for code, n in counts.items() if code.startswith(kind + "-"))
    return out


def branch_name(code: str) -> str:
    return BRANCH_NAMES.get(code, code)
