"""The list of known subjects, built from the college's exam time-table PDFs.

subject_catalog.json is made by `python tools/make_catalog.py <pdf>`. Each entry looks like
    "BTITPC05IT3T": {"name": "Object Oriented Programming", "semester": 3, "branches": ["IT"]}
`branches` = the departments whose time-table lists the subject. Shared electives (code
starts with BTAL) are listed under many departments; rules.py then uses the code letters.
"""
from __future__ import annotations

import json
import os
import threading

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "subject_catalog.json")
_LOCK = threading.Lock()
_CACHE: dict = {}


class Catalog:
    def __init__(self, entries: dict | None = None):
        self.entries = entries or {}

    def find(self, code):
        return self.entries.get(code) if code else None

    def __len__(self):
        return len(self.entries)


def load(path: str = PATH) -> Catalog:
    """Read the catalog once per process. A missing or broken file means an empty catalog:
    uploads then rely on the course-code letters alone, they never fail."""
    with _LOCK:
        if path not in _CACHE:
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
                _CACHE[path] = Catalog({k: v for k, v in data.items()
                                        if isinstance(v, dict) and isinstance(v.get("branches"), list)
                                        and isinstance(v.get("semester"), int)})
            except (OSError, ValueError):
                _CACHE[path] = Catalog()
        return _CACHE[path]
