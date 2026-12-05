"""A second copy of a paper that is already in the app: compare the QUESTIONS, in the background.

The student who uploaded it is told "received" at once. Here, one copy at a time (so the free AI quota is not burst):
  * the questions of the new copy and of the stored paper are read as text (the stored paper's text is kept after the first read),
  * same questions  -> the stored paper stays as it is and is "confirmed" one more time; the new file is deleted,
  * other questions -> the new copy waits (never shown). The stored paper gets a "another copy differs" tag.
    When a later copy agrees with a waiting one and so more people stand behind it than behind the stored paper,
    that version replaces the stored one (the old file waits instead, nothing is thrown away).
A copy that cannot be read yet stays queued and is tried again later (also after the server restarts).
"""
from __future__ import annotations

import logging
import re
import threading
from difflib import SequenceMatcher

import ai
import pdfutil
import store

log = logging.getLogger("sipna")

MATCH_AT = 0.85          # share of questions that must agree for "same paper"
QUESTION_AT = 0.75       # how alike two questions must be to count as the same question
MIN_QUESTIONS = 3        # fewer readable questions than this: nothing can be said
RETRY_SECONDS = 180

_STATE = {"db": None, "cfg": None, "extract": None}
_LOCK = threading.Lock()


def setup(db, cfg, extract=None) -> None:
    """Called once when the app starts. Without it (tests), nothing runs by itself."""
    _STATE.update(db=db, cfg=cfg, extract=extract)


def _alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _numbers(text: str) -> set:
    return set(re.findall(r"\d+(?:\.\d+)?", str(text)))


def _readable(questions: list[str]) -> list[str]:
    return [q for q in questions if len(_alnum(q)) >= 12 and q.strip().lower() != "[diagram]"]


def question_alike(a: str, b: str) -> float:
    na, nb = _alnum(a), _alnum(b)
    if not na or not nb:
        return 0.0
    sm = SequenceMatcher(None, na, nb, autojunk=False)
    if sm.real_quick_ratio() < QUESTION_AT * 0.8 or sm.quick_ratio() < QUESTION_AT * 0.8:
        return 0.0
    ratio = sm.ratio()
    x, y = _numbers(a), _numbers(b)
    if (x or y) and len(x & y) / max(1, len(x | y)) < 0.6:
        ratio *= 0.6        # the wording is alike but the numbers were changed: that is a different question
    return ratio


def compare(first: list[str], second: list[str]) -> tuple[str, float]:
    """('match' | 'differ' | 'unclear', share of the shorter list's questions found in the other list)."""
    a, b = _readable(first), _readable(second)
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    if len(small) < MIN_QUESTIONS:
        return "unclear", 0.0
    found = sum(1 for q in small if max(question_alike(q, r) for r in big) >= QUESTION_AT)
    score = found / len(small)
    return ("match" if score >= MATCH_AT else "differ"), score


def pack(questions: list[str]) -> str:
    return "\n".join(q.replace("\n", " ") for q in questions)


def unpack(body: str | None) -> list[str]:
    return [q for q in (body or "").split("\n") if q.strip()]


def _questions_of(pdf: bytes, extract) -> list[str]:
    jpegs = pdfutil.normalize_files([("copy.pdf", pdf)]).page_jpegs
    return extract(jpegs)


def process_one(db, version_id: int, extract) -> str:
    """Compare one waiting copy. Returns 'match' | 'differ' | 'unclear' | 'gone'. Raises ai.AIUnavailable."""
    with db.session() as c:
        v = store.version_get(c, version_id)
        if not v:
            return "gone"
        stored_pdf = store.paper_file(c, v["paper_id"])
        stored_body = store.paper_body(c, v["paper_id"])
    if stored_pdf is None:
        with db.session() as c:
            store.version_delete(c, version_id)
        return "gone"
    if stored_body is None:
        stored_qs = _questions_of(stored_pdf, extract)
        with db.session() as c:
            store.set_paper_body(c, v["paper_id"], pack(stored_qs))
    else:
        stored_qs = unpack(stored_body)
    mine = unpack(v["body"]) or _questions_of(v["data"], extract)
    verdict, score = compare(stored_qs, mine)
    log.info("Copy %s of paper %s: %s (%.0f%%)", version_id, v["paper_id"], verdict, score * 100)
    with db.session() as c:
        if verdict == "match":
            store.confirm_add(c, v["paper_id"], v["who"])
            store.version_delete(c, version_id)
        elif verdict == "unclear":
            store.version_delete(c, version_id)
        else:
            support = store.confirm_counts(c).get(v["paper_id"], 1)     # people behind the stored paper
            twin = None
            for w in store.waiting_versions(c, v["paper_id"]):
                if compare(unpack(w["body"]), mine)[0] == "match":
                    twin = w
                    break
            if twin and support < 2:
                # two different people hold the same other version and only one person stands behind the stored one
                store.swap_in_version(c, v["paper_id"], twin["id"])
                twin_who = twin["who"]
                store.confirm_add(c, v["paper_id"], v["who"])
                store.version_delete(c, version_id)
                log.info("Paper %s replaced by the version two copies agree on (%s)", v["paper_id"], twin_who)
            else:
                store.version_wait(c, version_id, pack(mine))
    return verdict


def run_pending(db, extract) -> int:
    """Work through the queue, one copy at a time. Returns how many were finished. Safe to call from many threads."""
    if not _LOCK.acquire(blocking=False):
        return 0
    done = 0
    try:
        for vid in _queue(db):
            try:
                process_one(db, vid, extract)
                done += 1
            except ai.AIUnavailable as exc:
                log.warning("Copy comparison paused: %s", exc)
                with db.session() as c:
                    store.version_try(c, vid)
                break
            except Exception:
                log.exception("Copy comparison failed")
                with db.session() as c:
                    store.version_try(c, vid)
    finally:
        _LOCK.release()
    return done


def _queue(db) -> list[int]:
    with db.session() as c:
        return store.versions_queued(c)


def kick() -> None:
    """Start the comparison in the background (production only: it needs the database URL and the AI key)."""
    db, cfg = _STATE["db"], _STATE["cfg"]
    if db is None or cfg is None:
        return
    extract = _STATE["extract"]
    if not extract:
        if not (cfg.GEMINI_API_KEY and cfg.DATABASE_URL):
            return

        def extract(jpegs):
            """A real AI call: it counts against the daily AI limit, and waits for tomorrow once that is used up."""
            with db.session() as c:
                if store.count_events(c, "ai", 86400) >= getattr(cfg, "AI_CALLS_PER_DAY", 300):
                    raise ai.AIUnavailable("the daily AI limit is used up; comparisons continue later")
                store.log_event(c, "compare", "ai")
            return ai.extract_questions(jpegs, cfg.GEMINI_API_KEY, cfg.GEMINI_MODELS)

    def work():
        try:
            run_pending(db, extract)
            if _queue(db):                         # something could not be read yet: look again in a few minutes
                t = threading.Timer(RETRY_SECONDS, kick)
                t.daemon = True
                t.start()
        except Exception:
            log.exception("Copy comparison crashed")
    threading.Thread(target=work, daemon=True).start()
