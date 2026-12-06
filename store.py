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


def total_subjects(c) -> int:
    """How many different subjects have at least one paper."""
    return c.one("SELECT COUNT(DISTINCT subject_code) AS n FROM papers")["n"]


def bump_counter(c, name: str) -> None:
    c.run("INSERT INTO counters (name, n) VALUES (?, 1) ON CONFLICT (name) DO UPDATE SET n = counters.n + 1", (name,))


def get_counter(c, name: str) -> int:
    row = c.one("SELECT n FROM counters WHERE name = ?", (name,))
    return int(row["n"]) if row else 0


def branch_papers(c, branch: str) -> list[dict]:
    """The papers of a section. The OE page is one list of the papers of every OE-<department> section."""
    where, param = ("(p.branch = 'OE' OR p.branch LIKE ?)", "OE-%") if branch == "OE" else ("p.branch = ?", branch)
    return c.run(f"SELECT {PAPER_COLS} FROM papers p WHERE {where} "
                 "ORDER BY p.semester, p.subject_name, p.subject_code, p.exam_type, p.exam_year DESC, p.season", (param,))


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
            where.append("(p.branch = 'OE' OR p.branch LIKE ?)")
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


def listed_without_papers(listed: list[dict], have: list[dict]) -> list[dict]:
    """Official-list subjects that have no paper yet, minus the ones `have` already holds (same code, or same name and semester)."""
    codes = {s["code"] for s in have if s.get("code")}
    names = {(_plain(s["name"]), s["semester"]) for s in have}
    out = []
    for s in listed:
        if s["listed_code"] in codes or (_plain(s["name"]), s["semester"]) in names:
            continue
        out.append(s)
    return out


def subject_index(c) -> list[dict]:
    """Every subject that has at least one paper: what the search box suggests while someone types."""
    rows = c.run("SELECT subject_code, MAX(subject_name) AS name, MAX(semester) AS semester, MAX(branch) AS branch, "
                 "COUNT(*) AS count FROM papers GROUP BY subject_code")
    return [{"code": r["subject_code"], "name": r["name"], "semester": r["semester"], "branch": r["branch"],
             "count": r["count"]} for r in rows]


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
    """Add the subjects of a fixed list ({semester: [name or (name, code)]}) that have no paper yet, as cards with
    every exam still empty. A listed subject that matches an uploaded one of that semester (same code, or same
    name) is not added twice. A listed code is shown on the card (`listed_code`) but the card only links to
    the subject page once a paper exists."""
    out = list(subjects)
    for sem, names in listed.items():
        mine = [s for s in subjects if s["semester"] == sem]
        have = [_plain(s["name"]) for s in mine]
        have_codes = {s["code"] for s in mine if s.get("code")}
        for item in names:
            name, code = item if isinstance(item, tuple) else (item, None)
            want = _plain(name)
            if code and code in have_codes:
                continue
            if any(h == want or (min(len(h), len(want)) >= 8 and (h.startswith(want) or want.startswith(h))) for h in have):
                continue
            out.append({"code": None, "listed_code": code, "name": name, "semester": sem, "branch": branch,
                        "exams": {"MSE1": [], "MSE2": [], "ESE": []}, "count": 0})
    return sorted(out, key=lambda s: (s["semester"], s["name"].lower(), s["code"] or ""))


def semesters_for_branch(branch: str) -> list[int]:
    """Semesters to always show on a department page (empty ones show a friendly message)."""
    return [1, 2] if branch == "ASH" else [] if branch.startswith("PEC") else [3, 4, 5, 6, 7, 8]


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


def mark_unverified(c, paper_id: int) -> None:
    """The reader suspects this picture was made by an AI. The paper stays; students see a small tag."""
    set_state(c, f"unverified:{paper_id}", "1")


def unverified_ids(c) -> set:
    rows = c.run("SELECT key FROM app_state WHERE key LIKE 'unverified:%'")
    return {int(r["key"].split(":", 1)[1]) for r in rows if r["key"].split(":", 1)[1].isdigit()}


def delete_paper(c, paper_id: int) -> None:
    for table in ("paper_text", "paper_confirms", "paper_versions"):
        c.run(f"DELETE FROM {table} WHERE paper_id = ?", (paper_id,))
    c.run("DELETE FROM app_state WHERE key = ?", (f"unverified:{paper_id}",))
    c.run("DELETE FROM paper_reports WHERE paper_id = ?", (paper_id,))
    c.run("DELETE FROM paper_files WHERE paper_id = ?", (paper_id,))
    c.run("DELETE FROM papers WHERE id = ?", (paper_id,))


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
    import catalog as catalog_module
    moved = 0
    rows = c.run("SELECT id, subject_code, branch FROM papers WHERE length(subject_code) = 12 "
                 "AND subject_code LIKE 'BT%' AND semester >= 3 AND substr(subject_code, 5, 2) IN ('OE', 'MD', 'PE')")
    for r in rows:
        target = rules.elective_branch(r["subject_code"])
        if target == "PEC":
            entry = catalog_module.load().find(r["subject_code"])
            if entry and entry.get("group") in rules.PEC_GROUP_CODES:
                target = entry["group"]
        if target == "OE" and r["branch"].startswith("OE-"):
            continue        # filed by department before: left where it is, the OE page shows both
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
    import catalog as catalog_module
    known = catalog_module.load()
    rows = c.run("SELECT id, subject_name, subject_code, semester, branch FROM papers WHERE semester >= 3 "
                 "AND branch <> 'MDM' AND branch <> 'OE' AND branch NOT LIKE 'PEC%' AND branch <> 'ASH' AND branch NOT LIKE 'OE-%'")
    for r in rows:
        entry = known.find(r["subject_code"])
        own = bool(entry and not rules.elective_kind(r["subject_code"]) and r["branch"] in entry.get("branches", []))
        name = r["subject_name"] or ""
        marked = rules.printed_elective(name) == "MDM"
        clean = rules.clean_mdm_name(name)
        p = _plain(clean)
        in_list = any(len(p) >= 8 and (p == w or p.startswith(w)) for w in listed.get(r["semester"], []))
        # a department's own subject (CSE Database Management System, code BTCSPC15CS5T) is never an MDM paper
        # just because an MDM subject has the same name
        if marked or ((in_list or rules.is_mdm_only(clean)) and not own):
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
    out["OE"] = counts.get("OE", 0) + sum(n for code, n in counts.items() if code.startswith("OE-"))   # old per-department pages
    out["PEC"] = counts.get("PEC", 0) + sum(n for code, n in counts.items() if code.startswith("PEC") and code != "PEC")
    return out


def branch_name(code: str) -> str:
    return BRANCH_NAMES.get(code, code)


# ----------------------------------------------------------------------------- copies of the same paper
# A second copy of a paper that is already here is never shown to anyone. It waits in paper_versions, the AI compares
# its questions with the stored paper in the background, and then it either confirms the paper or waits for a third copy.
MAX_VERSIONS = 3


def version_queue(c, paper_id: int, who: str, pdf: bytes, sha: str, pages: int) -> bool:
    """Keep a second copy for comparison. False when there is nothing to compare (same file, same student, too many)."""
    who = who or sha[:16]
    if c.one("SELECT 1 AS x FROM papers WHERE id = ? AND file_hash = ?", (paper_id, sha)):
        return False
    if c.one("SELECT 1 AS x FROM paper_versions WHERE sha = ? OR (paper_id = ? AND who = ?)", (sha, paper_id, who)):
        return False
    if c.one("SELECT 1 AS x FROM paper_confirms WHERE paper_id = ? AND who = ?", (paper_id, who)):
        return False
    if c.one("SELECT COUNT(*) AS n FROM paper_versions WHERE paper_id = ?", (paper_id,))["n"] >= MAX_VERSIONS:
        return False
    try:
        c.run("INSERT INTO paper_versions (paper_id, who, sha, pages, data, state, tries, created_at) "
              "VALUES (?, ?, ?, ?, ?, 'queued', 0, ?)", (paper_id, who, sha, pages, pdf, now()))
    except IntegrityViolation:
        c.rollback()
        return False
    return True


def versions_queued(c) -> list[int]:
    rows = c.run("SELECT id FROM paper_versions WHERE state = 'queued' AND tries < 5 ORDER BY id")
    return [r["id"] for r in rows]


def version_get(c, version_id: int) -> dict | None:
    row = c.one("SELECT id, paper_id, who, sha, pages, data, body, state, tries FROM paper_versions WHERE id = ?", (version_id,))
    if row:
        row["data"] = bytes(row["data"])
    return row


def version_delete(c, version_id: int) -> None:
    c.run("DELETE FROM paper_versions WHERE id = ?", (version_id,))


def version_try(c, version_id: int) -> None:
    c.run("UPDATE paper_versions SET tries = tries + 1 WHERE id = ?", (version_id,))


def version_wait(c, version_id: int, body: str) -> None:
    c.run("UPDATE paper_versions SET state = 'waiting', body = ? WHERE id = ?", (body, version_id))


def waiting_versions(c, paper_id: int) -> list[dict]:
    rows = c.run("SELECT id, who, body FROM paper_versions WHERE paper_id = ? AND state = 'waiting' ORDER BY id", (paper_id,))
    return rows


def paper_body(c, paper_id: int) -> str | None:
    row = c.one("SELECT body FROM paper_text WHERE paper_id = ?", (paper_id,))
    return row["body"] if row else None


def set_paper_body(c, paper_id: int, body: str) -> None:
    c.run("INSERT INTO paper_text (paper_id, body) VALUES (?, ?) ON CONFLICT (paper_id) DO UPDATE SET body = excluded.body",
          (paper_id, body))


def confirm_add(c, paper_id: int, who: str) -> None:
    c.run("INSERT INTO paper_confirms (paper_id, who, created_at) VALUES (?, ?, ?) ON CONFLICT (paper_id, who) DO NOTHING",
          (paper_id, who, now()))


def confirm_counts(c) -> dict:
    """{paper_id: number of different people who uploaded the same paper (the first uploader counts as one)}."""
    rows = c.run("SELECT paper_id, COUNT(*) AS n FROM paper_confirms GROUP BY paper_id")
    return {r["paper_id"]: r["n"] + 1 for r in rows}


def disputed_ids(c) -> set:
    rows = c.run("SELECT DISTINCT paper_id FROM paper_versions WHERE state = 'waiting'")
    return {r["paper_id"] for r in rows}


def swap_in_version(c, paper_id: int, version_id: int) -> None:
    """The copy that two or more people agree on replaces the stored one. The old file becomes a waiting copy."""
    old = c.one("SELECT file_hash, pages FROM papers WHERE id = ?", (paper_id,))
    old_pdf = paper_file(c, paper_id)
    old_body = paper_body(c, paper_id)
    v = version_get(c, version_id)
    if not old or not v or old_pdf is None:
        return
    group = [r["id"] for r in waiting_versions(c, paper_id)]
    c.run("DELETE FROM paper_versions WHERE id = ?", (version_id,))
    c.run("UPDATE papers SET file_hash = ?, pages = ? WHERE id = ?", (v["sha"], v["pages"], paper_id))
    c.run("UPDATE paper_files SET data = ? WHERE paper_id = ?", (v["data"], paper_id))
    set_paper_body(c, paper_id, v["body"] or "")
    c.run("DELETE FROM paper_confirms WHERE paper_id = ?", (paper_id,))
    c.run("INSERT INTO paper_versions (paper_id, who, sha, pages, data, body, state, tries, created_at) "
          "VALUES (?, ?, ?, ?, ?, ?, 'waiting', 0, ?)",
          (paper_id, "first-copy", old["file_hash"], old["pages"], old_pdf, old_body or "", now()))
