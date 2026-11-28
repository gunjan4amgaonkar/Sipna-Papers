"""Every database query the app makes, in one place. `c` is a db.Conn."""
from __future__ import annotations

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
        if q[key]:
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
    c.run("DELETE FROM paper_files WHERE paper_id = ?", (paper_id,))
    c.run("DELETE FROM papers WHERE id = ?", (paper_id,))


# ----------------------------------------------------------------------------- review queue
def insert_pending(c, branch: str, exam: str, meta_json: str, reason: str, pages: int, file_hash: str, pdf: bytes) -> int:
    row = c.one("INSERT INTO pending (branch, exam_type, meta_json, reason, pages, file_hash, data, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                (branch, exam, meta_json, reason, pages, file_hash, pdf, now()))
    return row["id"]


def pending_by_hash(c, file_hash: str) -> dict | None:
    return c.one("SELECT id FROM pending WHERE file_hash = ?", (file_hash,))


def list_pending(c) -> list[dict]:
    return c.run("SELECT id, branch, exam_type, meta_json, reason, pages, created_at FROM pending ORDER BY id")


def get_pending(c, pending_id: int) -> dict | None:
    return c.one("SELECT id, branch, exam_type, meta_json, reason, pages, file_hash, created_at FROM pending WHERE id = ?",
                 (pending_id,))


def pending_file(c, pending_id: int) -> bytes | None:
    row = c.one("SELECT data FROM pending WHERE id = ?", (pending_id,))
    return bytes(row["data"]) if row else None


def pending_data_and_hash(c, pending_id: int) -> dict | None:
    return c.one("SELECT data, file_hash, pages FROM pending WHERE id = ?", (pending_id,))


def delete_pending(c, pending_id: int) -> None:
    c.run("DELETE FROM pending WHERE id = ?", (pending_id,))


def pending_count(c) -> int:
    return c.one("SELECT COUNT(*) AS n FROM pending")["n"]


# ----------------------------------------------------------------------------- abuse limits
def log_event(c, ip_hash: str, kind: str) -> None:
    c.run("INSERT INTO upload_log (ip_hash, kind, ts) VALUES (?, ?, ?)", (ip_hash, kind, now()))


def count_events(c, kind: str, since_seconds: int, ip_hash: str | None = None) -> int:
    since = now() - since_seconds
    if ip_hash is None:
        return c.one("SELECT COUNT(*) AS n FROM upload_log WHERE kind = ? AND ts >= ?", (kind, since))["n"]
    return c.one("SELECT COUNT(*) AS n FROM upload_log WHERE kind = ? AND ts >= ? AND ip_hash = ?",
                 (kind, since, ip_hash))["n"]


def prune_log(c) -> None:
    c.run("DELETE FROM upload_log WHERE ts < ?", (now() - 3 * 86400,))


def get_state(c, key: str) -> str | None:
    row = c.one("SELECT value FROM app_state WHERE key = ?", (key,))
    return row["value"] if row else None


def set_state(c, key: str, value: str) -> None:
    c.run("INSERT INTO app_state (key, value) VALUES (?, ?) "
          "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


def branch_name(code: str) -> str:
    return BRANCH_NAMES.get(code, code)
