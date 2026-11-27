"""Loads the starter papers (seed_papers/) into an empty library, exactly once."""
from __future__ import annotations

import hashlib
import json
import os

import store
from db import IntegrityViolation

SEED_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_papers")


def seed_if_needed(db, seed_dir: str = SEED_DIR, log=print) -> int:
    """Insert the starter papers the first time the app starts. Safe to call on every start."""
    index_path = os.path.join(seed_dir, "index.json")
    if not os.path.exists(index_path):
        return 0
    with db.session() as c:
        if store.get_state(c, "seeded") == "1":
            return 0
    with open(index_path, encoding="utf-8") as f:
        items = json.load(f)
    added = 0
    for item in items:
        with open(os.path.join(seed_dir, item["file"]), "rb") as f:
            pdf = f.read()
        digest = hashlib.sha256(pdf).hexdigest()
        try:
            with db.session() as c:
                if store.paper_by_hash(c, digest) or store.paper_by_key(
                        c, item["subject_code"], item["exam_type"], item["season"], item["exam_year"]):
                    continue
                store.insert_paper(c, item, pdf, digest)
                added += 1
        except IntegrityViolation:
            continue  # another worker added it first - fine
    with db.session() as c:
        store.set_state(c, "seeded", "1")
    log(f"[seed] added {added} starter papers")
    return added
