"""The list of known subjects, built from the college's exam time-table PDFs.

subject_catalog.json is made by `python tools/make_catalog.py <pdf>`. Each entry looks like
    "BTITPC05IT3T": {"name": "Object Oriented Programming", "semester": 3, "branches": ["IT"]}
`branches` = the departments whose time-table lists the subject. Shared electives (code
starts with BTAL) are listed under many departments; rules.py then uses the code letters.
First-year time-tables give one code per department for the same course ("same_as" names
the code the whole group is filed under), so one paper is never stored once per department.
"""
from __future__ import annotations

import json
import os
import threading

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "subject_catalog.json")
_LOCK = threading.Lock()
_CACHE: dict = {}


def _norm(text) -> str:
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())


class Catalog:
    def __init__(self, entries: dict | None = None):
        self.entries = entries or {}

    def find(self, code):
        return self.entries.get(code) if code else None

    def all_listed(self) -> list[dict]:
        """Every subject of the official list as a card with no paper yet: {code: None, listed_code, name, semester, branch}.
        A first-year course with a code per department is listed once, under its first code."""
        import rules
        out = []
        for code, e in self.entries.items():
            if e.get("same_as"):
                continue
            kind = rules.elective_kind(code)
            if e["semester"] in (1, 2):
                branch = "ASH"
            elif kind == "PEC":
                branch = e.get("group") if e.get("group") in rules.PEC_GROUP_CODES else "PEC"
            elif kind:
                branch = rules.elective_branch(code)
            else:
                branch = rules.branch_for_entry(code, e)
            if not branch:
                continue
            out.append({"code": None, "listed_code": code, "name": e["name"], "semester": e["semester"], "branch": branch,
                        "branches": e.get("branches", []), "exams": {"MSE1": [], "MSE2": [], "ESE": []}, "count": 0})
        return out

    def code_by_name(self, name, semester=None):
        """The code of the only listed subject with this name (and semester when known). None when it is not listed or
        when two different subjects share the name: nothing is guessed."""
        want = _norm(name)
        if not want:
            return None
        found = {e.get("same_as") or code for code, e in self.entries.items()
                 if _norm(e.get("name")) == want and (semester is None or e.get("semester") == semester)}
        return found.pop() if len(found) == 1 else None

    def code_for(self, name, branch, semester):
        """The code a paper is filed under when a student types the subject name (same name, same
        semester, listed for that department). None when the subject is not in the catalog.
        For an open elective / MDM section ('OE-IT') the code letters must name that elective type and
        department; any department's code of that name is used when none matches exactly."""
        import rules
        want = _norm(name)
        kind = rules.elective_kind_of_section(branch)
        fallback = None
        for code, e in self.entries.items():
            if e.get("semester") != semester or _norm(e.get("name")) != want:
                continue
            if kind:
                if rules.elective_kind(code) != kind:
                    continue
                if rules.elective_branch(code) == branch:
                    return e.get("same_as") or code
                fallback = fallback or (e.get("same_as") or code)
            elif branch in e.get("branches", []):
                return e.get("same_as") or code
        return fallback

    def listed_for(self, section: str) -> dict:
        """{semester: [(name, code), ...]} of the subjects a page should show even before any paper exists:
        a department page lists that department's own subjects (compulsory and professional electives),
        an open-elective page (OE-IT) lists the electives that department offers (letters of the code).
        One course that has several codes is listed once."""
        import rules
        kind = rules.elective_kind_of_section(section)
        out: dict = {}
        seen = set()
        for code, e in self.entries.items():
            sem = e.get("semester")
            if not isinstance(sem, int) or sem < 3:
                continue
            if kind == "OE":
                if section != "OE" or rules.elective_kind(code) != "OE":
                    continue        # OE lists every such subject of the time-table, whichever department offers it
            elif kind == "PEC":
                if section not in rules.PEC_GROUP_CODES or e.get("group") != section:
                    continue        # a PEC group lists the subjects the time-table put under that label
            elif kind:
                continue            # MDM has its own fixed list in rules.MDM_SUBJECTS
            else:
                if rules.elective_kind(code) or section not in e.get("branches", []):
                    continue
            shared = e.get("same_as") or code
            if (sem, shared) in seen:
                continue
            seen.add((sem, shared))
            out.setdefault(sem, []).append((e["name"], shared))
        return out

    def semesters(self) -> set:
        """The semesters that have at least one subject (a time-table was read for them)."""
        return {e["semester"] for e in self.entries.values() if isinstance(e.get("semester"), int)}

    def has_semester(self, semester) -> bool:
        return semester in self.semesters()

    def groups(self) -> set:
        """Professional-elective groups ('PEC1', 'PEC2' ...) that some time-table has created."""
        return {e["group"] for e in self.entries.values() if e.get("group")}

    def names(self):
        """Subject names for the suggestion list on the manual form."""
        return sorted({e["name"] for e in self.entries.values() if e.get("name")})

    def __len__(self):
        return len(self.entries)


_EXTRA: dict = {}      # subjects read from time-tables uploaded through the website (kept in the database)


def set_extra(entries: dict) -> None:
    """Replace the website-uploaded subjects and forget the cached catalog, so the next load() includes them."""
    with _LOCK:
        _EXTRA.clear()
        _EXTRA.update({k: v for k, v in (entries or {}).items() if _valid(v)})
        _CACHE.clear()


def _valid(v) -> bool:
    return (isinstance(v, dict) and isinstance(v.get("branches"), list) and isinstance(v.get("semester"), int)
            and isinstance(v.get("same_as", ""), str) and isinstance(v.get("name"), str))


def load(path: str = PATH) -> Catalog:
    """Read the catalog once per process. A missing or broken file means an empty catalog:
    uploads then rely on the course-code letters alone, they never fail."""
    with _LOCK:
        if path not in _CACHE:
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
                merged = {k: v for k, v in data.items()
                          if isinstance(v, dict) and isinstance(v.get("branches"), list)
                          and isinstance(v.get("semester"), int)
                          and isinstance(v.get("same_as", ""), str)}
            except (OSError, ValueError):
                merged = {}
            if path == PATH:
                merged.update(_EXTRA)     # the website's own time-table uploads add to the file, they never remove from it
            _CACHE[path] = Catalog(merged)
        return _CACHE[path]
