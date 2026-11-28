"""The upload pipeline: one function, `process_upload`, decides what happens to a paper.

Order of checks (cheapest first):
  1. abuse limits            -> too many uploads from one place
  2. file is a real PDF/photo -> becomes ONE small PDF
  3. same file already here? -> reject
  4. AI reads the header     -> not a paper / not this college -> reject. The exam, department
                                and semester are read from the paper, nobody chooses them.
  5. same paper already here (same course code + exam + season + year)? -> reject
  6. anything unclear or suspicious -> review queue (never a guess)
  7. otherwise publish
The database's UNIQUE constraints are the final guard, so two uploads at the same moment
can never create a duplicate.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import ai
import catalog as catalog_module
import pdfutil
import rules
import store
from db import IntegrityViolation


@dataclass
class Outcome:
    kind: str                 # 'published' | 'pending' | 'rejected'
    title: str
    message: str
    link: str | None = None   # where the student can go next
    link_text: str | None = None


def _dup_outcome(existing: dict) -> Outcome:
    label = f"{existing['subject_name']} - {rules.EXAM_LABEL[existing['exam_type']]} - " \
            f"{rules.SEASON_LABEL[existing['season']]} {existing['exam_year']}"
    return Outcome("rejected", "Already in the app",
                   f"Good news - this paper is already available: {label}. No need to upload it again.",
                   f"/subject/{existing['subject_code']}", "Open this subject")


def _fields(a: rules.Analysis, pages: int) -> dict:
    return {"branch": a.branch, "semester": a.semester, "subject_code": a.subject_code,
            "subject_name": a.subject_name, "exam_type": a.exam_type, "season": a.season,
            "exam_year": a.exam_year, "pages": pages}


def process_upload(db, cfg, files, ip_hash: str, ai_extract=None, catalog=None) -> Outcome:
    """files = [(filename, bytes)]. `ai_extract` and `catalog` can be replaced in tests."""
    ai_extract = ai_extract or (lambda jpegs: ai.extract(jpegs, cfg.GEMINI_API_KEY, cfg.GEMINI_MODELS))
    catalog = catalog if catalog is not None else catalog_module.load()

    # ---- 1. abuse limits (a short database visit)
    with db.session() as c:
        store.prune_log(c)
        if store.count_events(c, "upload", 3600, ip_hash) >= cfg.UPLOADS_PER_HOUR_PER_IP or \
                store.count_events(c, "upload", 3600) >= cfg.UPLOADS_PER_HOUR_TOTAL:
            return Outcome("rejected", "Too many uploads right now",
                           "Lots of papers are being uploaded right now. Please try again in about an hour.")
        store.log_event(c, ip_hash, "upload")

    # ---- 2. make one small PDF
    try:
        norm = pdfutil.normalize_files(files)
    except pdfutil.UploadError as exc:
        return Outcome("rejected", "We could not use that file", str(exc))

    # ---- 3. identical file already here?
    with db.session() as c:
        same = store.paper_by_hash(c, norm.sha256)
        if same:
            return _dup_outcome(same)
        if store.pending_by_hash(c, norm.sha256):
            return Outcome("pending", "Already received",
                           "This exact file was already uploaded and is waiting for a quick check. Thank you!")
        known = store.known_subjects(c)
        ai_today = store.count_events(c, "ai", 86400)
        use_ai = bool(cfg.GEMINI_API_KEY) and ai_today < cfg.AI_CALLS_PER_DAY
        if use_ai:
            store.log_event(c, ip_hash, "ai")

    # ---- 4. AI reads the header (no database connection is held while waiting)
    meta, ai_note = None, None
    if use_ai:
        try:
            meta = ai_extract(norm.page_jpegs[:pdfutil.AI_MAX_PAGES])
        except ai.AIUnavailable as exc:
            ai_note = f"AI reader unavailable: {exc}"
        except Exception as exc:  # never let an AI problem break an upload
            ai_note = f"AI reader failed: {type(exc).__name__}"
    else:
        ai_note = "AI reader is off or today's AI limit was reached."

    a = rules.analyze(meta, catalog)
    if a.reject:
        return Outcome("rejected", "Paper not accepted", a.reject)
    issues = list(a.issues)
    if ai_note:
        # the specific reason replaces rules.py's generic "AI not available" line
        issues = [ai_note] + [i for i in issues if not i.startswith("The AI reader was not available")]

    # ---- 5/6/7. duplicates, consistency, then publish or queue
    with db.session() as c:
        if a.complete:
            existing = store.paper_by_key(c, a.subject_code, a.exam_type, a.season, a.exam_year)
            if existing:
                return _dup_outcome(existing)
            issues += rules.check_against_known(a, known)
        if a.complete and not issues:
            try:
                paper_id = store.insert_paper(c, _fields(a, norm.pages), norm.pdf, norm.sha256)
            except IntegrityViolation:
                c.rollback()  # lost a race with another upload: report whoever won
                winner = store.paper_by_key(c, a.subject_code, a.exam_type, a.season, a.exam_year) \
                    or store.paper_by_hash(c, norm.sha256)
                if winner:
                    return _dup_outcome(winner)
                raise
            label = f"{a.subject_name} - {rules.EXAM_LABEL[a.exam_type]} - {rules.SEASON_LABEL[a.season]} {a.exam_year}"
            return Outcome("published", "Paper added - thank you!",
                           f"{label} is now available under {rules.BRANCH_NAMES[a.branch]}.",
                           f"/subject/{a.subject_code}", "See it in the app")
        meta_json = json.dumps({
            "fields": {k: v for k, v in _fields(a, norm.pages).items()},
            "issues": issues,
            "ai": meta if isinstance(meta, dict) else None,
        })
        try:
            # pending.branch / pending.exam_type are NOT NULL in the existing database, so unread
            # values get a placeholder. The admin page ignores them and shows what was read.
            store.insert_pending(c, a.branch or "ASH", a.exam_type or "ESE", meta_json, " | ".join(issues)[:900], norm.pages, norm.sha256, norm.pdf)
        except IntegrityViolation:
            c.rollback()
            return Outcome("pending", "Already received",
                           "This exact file was already uploaded and is waiting for a quick check. Thank you!")
    return Outcome("pending", "Received - waiting for a quick check",
                   "Thank you! We could not confirm every detail automatically, so a team member will "
                   "check it. It will appear in the app after that.")


# --------------------------------------------------------------------------- admin forms
def validate_fields(form) -> tuple[dict | None, str | None]:
    """Validate the admin edit/approve form. Returns (fields, None) or (None, error message)."""
    branch = (form.get("branch") or "").strip()
    exam = (form.get("exam_type") or "").strip()
    season = (form.get("season") or "").strip()
    code = rules.normalize_code(form.get("subject_code"))
    name = rules.clean_name(form.get("subject_name"))
    try:
        sem = int(form.get("semester"))
        year = int(form.get("exam_year"))
    except (TypeError, ValueError):
        return None, "Semester and year must be numbers."
    if branch not in rules.BRANCH_NAMES:
        return None, "Choose a valid department."
    if exam not in rules.EXAM_LABEL:
        return None, "Choose a valid exam."
    if season not in rules.SEASON_LABEL:
        return None, "Choose Winter or Summer."
    if not 1 <= sem <= 8:
        return None, "Semester must be between 1 and 8."
    if not 2000 <= year <= 2100:
        return None, "Year must be between 2000 and 2100."
    if not code:
        return None, "Enter the course code (letters and digits only, 6-20 characters)."
    if not name:
        return None, "Enter the course name."
    return {"branch": branch, "semester": sem, "subject_code": code, "subject_name": name,
            "exam_type": exam, "season": season, "exam_year": year}, None
