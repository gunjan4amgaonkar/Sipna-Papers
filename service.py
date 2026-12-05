"""The upload pipeline: one function, `process_upload`, decides what happens to a paper.

Order of checks (cheapest first):
  1. abuse limits            -> too many uploads from one place
  2. file is a real PDF/photo -> becomes ONE small PDF
  3. same file already here? -> reject
  3b. a file with several pages may hold several papers (MSE 1 + MSE 2 + ESE ...): the AI finds where
                                each paper starts, the file is cut, and every paper goes through the
                                same checks below on its own. Papers already in the app are skipped.
  4. AI reads the header     -> not a paper / not this college -> reject. The exam, department
                                and semester are read from the paper, nobody chooses them.
  5. same paper already here (same course code + exam + season + year)? -> reject
  6. anything unclear (unreadable, AI unavailable, looks like a misread code) -> the student is asked
     to choose year, department, exam, season and subject (finish_manual). There is no review queue.
  7. otherwise publish
The database's UNIQUE constraints are the final guard, so two uploads at the same moment
can never create a duplicate.
"""
from __future__ import annotations

import logging
import threading
import time
import secrets
from dataclasses import dataclass

import ai
import aicheck
import compare
import catalog as catalog_module
import pdfutil
import rules
import store
from db import IntegrityViolation


@dataclass
class Outcome:
    kind: str                 # 'published' | 'rejected' | 'manual' (ask the student for the details)
    title: str
    message: str
    link: str | None = None   # where the student can go next
    link_text: str | None = None
    token: str | None = None  # kind 'manual': the held file the student is describing
    items: list | None = None  # a file with several papers: one line per paper {status, text, link, link_text}
    timing: str | None = None  # a small grey line: where the seconds went (for the app's makers)
    values: dict | None = None  # kind 'manual': what the reader did find, so the student only fills what is missing


COMBINED_MIN_PAGES = 6        # an exact copy of a stored file with this many pages may be several papers filed as one
MULTI_MIN_PAGES = 2           # a one-page file is always one paper; any longer file may hold several


_ctx = threading.local()      # who is uploading right now (set where an upload starts, read where a copy is queued)


def _queue_copy(db, existing: dict, pdf: bytes, sha: str, pages: int) -> bool:
    """The paper is already here: keep this copy so its questions can be compared in the background."""
    try:
        with db.session() as c:
            queued = store.version_queue(c, existing["id"], getattr(_ctx, "who", "") or "", pdf, sha, pages)
    except Exception:
        logging.getLogger("sipna").exception("Could not keep the second copy")
        return False
    if queued:
        compare.kick()
    return queued


def _dup_outcome(existing: dict, copy_queued: bool = False) -> Outcome:
    label = f"{existing['subject_name']} - {rules.EXAM_LABEL[existing['exam_type']]} - " \
            f"{rules.SEASON_LABEL[existing['season']]} {existing['exam_year']}"
    thanks = " Thanks for sharing your copy too: we are comparing it with this one in the background." if copy_queued else ""
    return Outcome("rejected", "Already in the app",
                   f"Good news - this paper is already available: {label}. No need to upload it again.{thanks}",
                   f"/subject/{existing['subject_code']}", "Open this subject")


def _fields(a: rules.Analysis, pages: int) -> dict:
    return {"branch": a.branch, "semester": a.semester, "subject_code": a.subject_code,
            "subject_name": a.subject_name, "exam_type": a.exam_type, "season": a.season,
            "exam_year": a.exam_year, "pages": pages}


def _segments(found, n_pages: int):
    """The AI's answer -> ([(start, end, meta)], leading) with 1-based inclusive pages. `leading` is how
    many pages come before the first paper. A segment begins only on a page the AI marked as a paper start.
    Accepts {"pages": [{page, starts_paper, ...}]} (one entry per page) or {"papers": [{start_page, ...}]}."""
    starts = {}
    if isinstance(found, dict):
        for p in found.get("pages") if isinstance(found.get("pages"), list) else []:
            if isinstance(p, dict) and _truthy(p.get("starts_paper")):
                n = _as_int(p.get("page"))
                if n and 1 <= n <= n_pages and n not in starts:
                    starts[n] = p
        for p in found.get("papers") if isinstance(found.get("papers"), list) else []:
            if isinstance(p, dict):
                n = _as_int(p.get("start_page"))
                if n and 1 <= n <= n_pages and n not in starts:
                    starts[n] = p
    order = sorted(starts)
    out = []
    for i, sp in enumerate(order):
        end = (order[i + 1] - 1) if i + 1 < len(order) else n_pages
        out.append((sp, end, starts[sp]))
    return out, (order[0] - 1 if order else 0)


def _as_int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return None


def _truthy(v) -> bool:
    return v is True or (isinstance(v, str) and v.strip().lower() in ("true", "yes", "1"))


def _pages_text(start: int, end: int) -> str:
    return f"page {start}" if start == end else f"pages {start}-{end}"


def process_bundle(db, norm, segments, leading: int, catalog, known) -> Outcome:
    """One file, several papers. Each paper is checked and filed on its own; one that is already in
    the app (or cannot be read) never stops the ones after it."""
    items, added = [], 0
    if leading:
        items.append({"status": "skipped", "text": f"{_pages_text(1, leading).capitalize()} had no paper header and were skipped.",
                      "link": None, "link_text": None})
    for start, end, meta in segments:
        where = _pages_text(start, end).capitalize()
        a = rules.analyze(meta, catalog)
        if a.reject:
            items.append({"status": "skipped", "text": f"{where} were skipped: " + (a.reject if a.reject == rules.NOT_VALID
                          else "this is not a question paper."), "link": None, "link_text": None})
            continue
        pdf, sha, count = pdfutil.sub_pdf(norm.page_blobs, start, end)
        if not a.complete or a.issues:
            items.append(_hold_item(db, pdf, sha, count, where))
            continue
        label = f"{a.subject_name} - {rules.EXAM_LABEL[a.exam_type]} - {rules.SEASON_LABEL[a.season]} {a.exam_year}"
        near_miss = False
        existing = None
        with db.session() as c:
            existing = store.paper_by_hash(c, sha) or store.paper_by_key(c, a.subject_code, a.exam_type, a.season, a.exam_year)
            if existing and len(segments) >= 3 and existing["pages"] >= 8 and existing["pages"] >= 2 * count:
                # A "paper" that long, with the same exam, is this very file filed as one paper by mistake
                # (an old upload). The real, separate paper replaces it.
                store.delete_paper(c, existing["id"])
                existing = None
            if not existing:
                near_miss = bool(rules.check_against_known(a, known, in_catalog=catalog.find(a.subject_code) is not None))
        if existing:
            _queue_copy(db, existing, pdf, sha, count)
            items.append({"status": "duplicate", "text": f"Already in the app, skipped: {label}",
                          "link": f"/subject/{existing['subject_code']}", "link_text": "Open"})
            continue
        if near_miss:
            items.append(_hold_item(db, pdf, sha, count, where))
            continue
        try:
            with db.session() as c:
                store.insert_paper(c, _fields(a, count), pdf, sha)
        except IntegrityViolation:     # someone uploaded the same paper at the same moment
            items.append({"status": "duplicate", "text": f"Already in the app, skipped: {label}",
                          "link": f"/subject/{a.subject_code}", "link_text": "Open"})
            continue
        added += 1
        items.append({"status": "added", "text": f"Added: {label} ({where.lower()})",
                      "link": f"/subject/{a.subject_code}?new={a.exam_type}#{a.exam_type}", "link_text": "Open"})
    waiting = sum(1 for i in items if i["status"] == "needs_details")
    n = len(segments)
    if added:
        title = "Papers added - thank you!"
        message = f"Found {n} paper{'s' if n != 1 else ''} in your file. {added} added"
        message += f"; {waiting} need{'s' if waiting == 1 else ''} your help." if waiting else "."
        kind = "published"
    elif waiting:
        title, kind = "Almost there", "published"
        message = f"Found {n} paper{'s' if n != 1 else ''} in your file, but some could not be read clearly. Please describe them below."
    else:
        title, kind = "Already in the app", "rejected"
        message = "Nothing new here: every paper in this file is already available (or was skipped)."
    return Outcome(kind, title, message, "/", "Back to browse", items=items)


def _hold_item(db, pdf: bytes, sha: str, pages: int, where: str) -> dict:
    token = secrets.token_urlsafe(24)
    with db.session() as c:
        store.hold_put(c, token, pdf, sha, pages)
    return {"status": "needs_details", "text": f"{where} could not be read clearly.",
            "link": f"/upload/details/{token}", "link_text": "Add details"}


from collections import deque
TIMINGS = deque(maxlen=20)   # seconds spent per step of the last uploads (shown at /healthz?timing=1)


def _is_pdf(data: bytes) -> bool:
    return bytes(data[:5]) == b"%PDF-"


def process_many(db, cfg, files, ip_hash: str, **kw) -> Outcome:
    """Several files chosen at once. Every PDF is its own upload (it may hold one paper or many); all photos
    together are the pages of one upload, in the order chosen. One group behaves exactly like process_upload.
    With more groups, one line per paper is shown and one problem never stops the others."""
    files = [(n, b) for n, b in files if b]
    labels = None
    if any(pdfutil.is_marker(n) for n, _ in files):         # pages built in the browser: a marker starts each upload
        groups, labels, cur = [], [], None
        for n, b in files:
            if pdfutil.is_marker(n):
                cur = []
                groups.append(cur)
                label = b.decode("utf-8", "ignore").strip()[:80]
                labels.append(label if label != "-" else "")
            elif cur is not None:
                cur.append((n, b))
        keep = [i for i, g in enumerate(groups) if g]
        groups, labels = [groups[i] for i in keep], [labels[i] for i in keep]
    else:
        groups = [[f] for f in files if _is_pdf(f[1])]
        photos = [f for f in files if not _is_pdf(f[1])]
        if photos:
            groups.append(photos)
    if len(groups) <= 1 or len([1 for n, _ in files if pdfutil.counts_as_file(n)]) > pdfutil.MAX_FILES:
        return process_upload(db, cfg, files, ip_hash, **kw)

    items = []
    for gi, group in enumerate(groups):
        if labels is not None:
            name = labels[gi] or f"{sum(1 for n, _ in group if pdfutil._G4_NAME.match(n.lower()))} photos"
        else:
            name = group[0][0] or "file" if len(group) == 1 else f"{len(group)} photos"
        try:
            out = process_upload(db, cfg, group, ip_hash, **kw)
        except Exception:   # one file must never stop the rest
            logging.getLogger("sipna").exception("Upload of %s failed", name)
            items.append({"status": "skipped", "text": f"{name}: something went wrong, nothing was saved. Please upload it again."})
            continue
        if out.items:
            items.append({"status": "heading", "text": name})
            items.extend(out.items)
        elif out.kind == "published":
            items.append({"status": "added", "text": f"{name}: {out.message}", "link": out.link, "link_text": out.link_text})
        elif out.kind == "manual" and out.token:
            items.append({"status": "needs_details", "text": f"{name}: we could not read it clearly. Tell us what it is.",
                          "link": f"/upload/details/{out.token}", "link_text": "Add details"})
        else:
            items.append({"status": "skipped", "text": f"{name}: {out.message}"})
    added = sum(1 for i in items if i["status"] == "added")
    waiting = sum(1 for i in items if i["status"] == "needs_details")
    if added or waiting:
        title = "Papers added - thank you!" if added else "Almost done"
        message = (f"{added} added" if added else "Nothing added yet") + \
                  (f". {waiting} need a few details from you." if waiting else ".")
        kind = "published"
    else:
        title, message, kind = "Nothing was added", "None of these files could be added. Details are below.", "rejected"
    return Outcome(kind, title, message, "/", "Back to browse", items=items)


QUICK_MAX_PAGES = 8      # a longer file may hold several papers: the reader has to split it


def quick_add(db, cfg, files, ip_hash: str, form, catalog=None, ai_extract=None):
    """The student chose every detail: file the paper AT ONCE (no waiting for the AI) and let the AI check it
    afterwards. Returns None when the reader must be used instead, else (Outcome, check) where `check` is an
    optional function to run in the background."""
    need = ("year", "branch", "exam_type", "season", "exam_year", "subject_name")
    if (form.get("kind") or "") in ("OE", "MDM", "PEC"):
        need = tuple(k for k in need if k != "branch")      # OE and MDM are one list per semester: no department
    if not all((form.get(k) or "").strip() for k in need):
        return None
    if any(pdfutil.is_marker(n) for n, _ in files):
        return None                                         # several uploads in one request: the normal path splits them
    files = [(n, b) for n, b in files if b]
    if not files or (len(files) > 1 and any(_is_pdf(b) for _, b in files)):
        return None
    with db.session() as c:
        store.prune_log(c)
        if store.count_events(c, "upload", 3600, ip_hash) >= cfg.UPLOADS_PER_HOUR_PER_IP or \
                store.count_events(c, "upload", 3600) >= cfg.UPLOADS_PER_HOUR_TOTAL:
            return Outcome("rejected", "Too many uploads right now",
                           "Lots of papers are being uploaded right now. Please try again in about an hour."), None
        store.log_event(c, ip_hash, "upload")
    if aicheck.hard_evidence(files):
        return Outcome("rejected", "Paper not accepted", aicheck.MESSAGE), None
    try:
        norm = pdfutil.normalize_files(files)
    except pdfutil.UploadError as exc:
        return Outcome("rejected", "We could not use that file", str(exc)), None
    if norm.pages > QUICK_MAX_PAGES:
        return None
    token = secrets.token_urlsafe(24)
    with db.session() as c:
        store.hold_put(c, token, norm.pdf, norm.sha256, norm.pages)
    outcome, error, _values = finish_manual(db, token, form, who=ip_hash)
    if error or outcome is None:                     # something in the details did not fit: let the reader decide
        with db.session() as c:
            store.hold_delete(c, token)
        return None
    check = None
    if outcome.kind == "published":
        with db.session() as c:
            filed = store.paper_by_hash(c, norm.sha256)
            if filed and ai_extract is None:      # a real AI call: it counts against the daily AI limit like every other
                if cfg.GEMINI_API_KEY and store.count_events(c, "ai", 86400) < getattr(cfg, "AI_CALLS_PER_DAY", 300):
                    store.log_event(c, ip_hash, "ai")
                else:
                    filed = None                  # no key or no AI left today: the student's details stand unchecked
        if filed:
            first = norm.page_jpegs[0]
            check = lambda: verify_filed(db, cfg, filed["id"], first, catalog=catalog, ai_extract=ai_extract)
    return outcome, check


def verify_filed(db, cfg, paper_id: int, first_jpeg: bytes, catalog=None, ai_extract=None) -> str:
    """Read the first page of a paper the student filed by hand. If the header clearly says something else,
    the printed header wins. Returns what happened (for the log)."""
    ai_extract = ai_extract or (lambda jpegs: ai.extract(jpegs, cfg.GEMINI_API_KEY, cfg.GEMINI_MODELS))
    catalog = catalog if catalog is not None else catalog_module.load()
    try:
        meta = ai_extract([first_jpeg])
        a = rules.analyze(meta, catalog)
    except Exception:
        return "unchecked"
    if aicheck.suspected(meta):
        with db.session() as c:
            store.mark_unverified(c, paper_id)
    if aicheck.two_signals(meta, first_jpeg, getattr(cfg, "AI_DETECTOR_URL", ""), getattr(cfg, "AI_DETECTOR_MIN", 0.9)):
        with db.session() as c:
            store.delete_paper(c, paper_id)
        return "removed: looks AI-generated"
    if a.reject or not a.complete or a.issues or catalog.find(a.subject_code) is None:
        return "unchecked"                           # not clear enough to overrule the student
    with db.session() as c:
        mine = store.get_paper(c, paper_id)
        if not mine:
            return "gone"
        if (mine["subject_code"], mine["exam_type"], mine["season"], mine["exam_year"]) == \
                (a.subject_code, a.exam_type, a.season, a.exam_year):
            return "confirmed"
        other = store.paper_by_key(c, a.subject_code, a.exam_type, a.season, a.exam_year)
        try:
            if other and other["id"] != paper_id:
                store.delete_paper(c, paper_id)      # the printed paper is already in the app: drop the extra copy
                return "duplicate removed"
            store.update_paper(c, paper_id, _fields(a, mine["pages"]))
            return "corrected"
        except IntegrityViolation:
            c.rollback()
            return "unchecked"


def _first_image(files, norm) -> bytes:
    """The picture the detector looks at: the student's own first photo, else the first stored page."""
    for _name, data in files:
        if data and aicheck._is_image(data) and not pdfutil.is_meta(_name):
            return data
    return norm.page_jpegs[0]


def process_upload(db, cfg, files, ip_hash: str, ai_extract=None, catalog=None, ai_split=None) -> Outcome:
    """files = [(filename, bytes)]. `ai_extract`, `ai_split` and `catalog` can be replaced in tests."""
    _ctx.who = ip_hash
    ai_extract = ai_extract or (lambda jpegs: ai.extract(jpegs, cfg.GEMINI_API_KEY, cfg.GEMINI_MODELS))
    ai_split = ai_split or (lambda jpegs: ai.extract_many(jpegs, cfg.GEMINI_API_KEY, cfg.GEMINI_MODELS))
    catalog = catalog if catalog is not None else catalog_module.load()

    # ---- 1. abuse limits (a short database visit)
    with db.session() as c:
        store.prune_log(c)
        if store.count_events(c, "upload", 3600, ip_hash) >= cfg.UPLOADS_PER_HOUR_PER_IP or \
                store.count_events(c, "upload", 3600) >= cfg.UPLOADS_PER_HOUR_TOTAL:
            return Outcome("rejected", "Too many uploads right now",
                           "Lots of papers are being uploaded right now. Please try again in about an hour.")
        store.log_event(c, ip_hash, "upload")

    # ---- 1b. a file that says it was generated by an AI is not a photo of a paper
    why = aicheck.hard_evidence(files)
    if why:
        logging.getLogger("sipna").info("Upload refused, %s", why)
        return Outcome("rejected", "Paper not accepted", aicheck.MESSAGE)

    # ---- 2. make one small PDF
    t_start = time.time()
    try:
        norm = pdfutil.normalize_files(files)
        TIMINGS.append({"at": int(t_start), "pages": norm.pages, "prepare_secs": round(time.time() - t_start, 1)})
    except pdfutil.UploadError as exc:
        return Outcome("rejected", "We could not use that file", str(exc))

    # ---- 3. identical file already here?
    combined = None   # an earlier upload of this very file that was filed as ONE long "paper"
    with db.session() as c:
        same = store.paper_by_hash(c, norm.sha256)
        known = store.known_subjects(c)
        ai_today = store.count_events(c, "ai", 86400)
        use_ai = bool(cfg.GEMINI_API_KEY) and ai_today < cfg.AI_CALLS_PER_DAY
        if same:
            if same["pages"] < COMBINED_MIN_PAGES or not use_ai:
                return _dup_outcome(same)
            combined = same     # a real paper is 1-4 pages: this is probably several papers filed as one
        if use_ai:
            store.log_event(c, ip_hash, "ai")

    # ---- 4. AI reads the header (no database connection is held while waiting)
    meta, ai_note = None, None
    a = None
    t0 = time.time()
    if use_ai and norm.pages >= MULTI_MIN_PAGES:
        # A long file may hold several papers. One look at every page finds where each one starts.
        try:
            segments, leading = _segments(ai_split(norm.page_jpegs), norm.pages)
            logging.getLogger("sipna").info(
                "AI split %d pages into %d paper(s) starting at pages %s in %.1fs", norm.pages, len(segments),
                [sg[0] for sg in segments], time.time() - t0)
            if len(segments) > 1:
                if combined:
                    # The same file is already stored as one long paper. Replace it with the real papers in it.
                    with db.session() as c:
                        store.delete_paper(c, combined["id"])
                return process_bundle(db, norm, segments, leading, catalog, known)
            if segments:
                meta = segments[0][2]
                a = rules.analyze(meta, catalog)
        except ai.AIUnavailable as exc:
            ai_note = f"AI reader unavailable: {exc}"
        except Exception as exc:  # never let an AI problem break an upload
            ai_note = f"AI reader failed: {type(exc).__name__}"
    elif use_ai:
        pages = norm.page_jpegs[:pdfutil.AI_MAX_PAGES]
        try:
            # Fast path: the header is on the first page, so send only that (one small image = quick answer).
            meta = ai_extract(pages[:1])
            a = rules.analyze(meta, catalog)
            if len(pages) > 1 and (a.reject or not a.complete or a.issues):
                # The header was not on page 1 (pages out of order?). Look at the other pages too.
                meta = ai_extract(pages)
                a = None
        except ai.AIUnavailable as exc:
            ai_note = f"AI reader unavailable: {exc}"
        except Exception as exc:  # never let an AI problem break an upload
            ai_note = f"AI reader failed: {type(exc).__name__}"
    else:
        ai_note = "AI reader is off or today's AI limit was reached."

    if combined:
        return _dup_outcome(combined)    # the AI found only one paper (or could not say): it really is a copy
    a = a or rules.analyze(meta, catalog)
    if use_ai and not ai_note and meta is not None:
        meta, a = _second_look(norm, meta, a, ai_extract, catalog)
    logging.getLogger("sipna").info("AI read took %.1fs (%s)", time.time() - t0, ai_note or "ok")
    if TIMINGS:
        TIMINGS[-1].update(ai_secs=round(time.time() - t0, 1), ai=ai_note or "ok")
    if a.reject:
        return Outcome("rejected", "Paper not accepted", a.reject)
    if aicheck.two_signals(meta, _first_image(files, norm), getattr(cfg, "AI_DETECTOR_URL", ""), getattr(cfg, "AI_DETECTOR_MIN", 0.9)):
        return Outcome("rejected", "Paper not accepted", aicheck.MESSAGE)
    # ---- 5/6/7. unclear -> reject, duplicates -> reject, otherwise publish
    if ai_note or not a.complete or a.issues:
        return _ask_student(db, norm, bool(ai_note), a)

    near_miss = False
    with db.session() as c:
        existing = store.paper_by_key(c, a.subject_code, a.exam_type, a.season, a.exam_year)
    if existing:
        return _dup_outcome(existing, _queue_copy(db, existing, norm.pdf, norm.sha256, norm.pages))
    with db.session() as c:
        near_miss = bool(rules.check_against_known(a, known, in_catalog=catalog.find(a.subject_code) is not None))
        if not near_miss:
            try:
                new_id = store.insert_paper(c, _fields(a, norm.pages), norm.pdf, norm.sha256)
                if aicheck.suspected(meta):
                    store.mark_unverified(c, new_id)     # kept, but students see a small "Unverified" tag
            except IntegrityViolation:
                c.rollback()  # lost a race with another upload: report whoever won
                winner = store.paper_by_key(c, a.subject_code, a.exam_type, a.season, a.exam_year) \
                    or store.paper_by_hash(c, norm.sha256)
                if winner:
                    return _dup_outcome(winner)
                raise
    if near_miss:
        return _ask_student(db, norm, False)
    label = f"{a.subject_name} - {rules.EXAM_LABEL[a.exam_type]} - {rules.SEASON_LABEL[a.season]} {a.exam_year}"
    return Outcome("published", "Paper added - thank you!",
                   f"{label} is now available under {rules.BRANCH_NAMES[a.branch]}.",
                   f"/subject/{a.subject_code}?new={a.exam_type}#{a.exam_type}", "See it in the app")


def _second_look(norm, meta, a, ai_extract, catalog):
    """The first read missed something (code, name, exam, season, year, semester). Read the top of the first page again,
    larger and alone, and fill in only what was missing. Nothing the first read found is replaced."""
    if not isinstance(meta, dict) or a.reject:
        return meta, a
    if a.complete and not any("could not be read" in i for i in a.issues):
        return meta, a
    crop = pdfutil.header_crop(norm.pdf)
    if not crop:
        return meta, a
    try:
        second = ai_extract([crop])
    except Exception:
        return meta, a
    if not isinstance(second, dict):
        return meta, a
    merged = dict(meta)
    for key, value in second.items():
        if merged.get(key) in (None, "") and value not in (None, ""):
            merged[key] = value
    return merged, rules.analyze(merged, catalog)


def _found(a) -> dict:
    """What the reader did find, as the manual form's values."""
    values = {}
    if a is None:
        return values
    if a.semester:
        values["year"] = str((a.semester + 1) // 2)
    for key in ("exam_type", "season", "subject_name"):
        if getattr(a, key, None):
            values[key] = getattr(a, key)
    if a.exam_year:
        values["exam_year"] = str(a.exam_year)
    kind = rules.elective_kind(a.subject_code or "") if a.subject_code else None
    if kind:
        values["kind"] = kind
    elif a.branch and a.branch in rules.DEPARTMENT_NAMES:
        values["branch"] = a.branch
    return values


def _ask_student(db, norm, ai_was_unavailable: bool, a=None) -> Outcome:
    """The app could not read the paper by itself: keep the file for a while and ask for the details."""
    token = secrets.token_urlsafe(24)
    with db.session() as c:
        store.hold_put(c, token, norm.pdf, norm.sha256, norm.pages)
    why = ("The paper reader is busy right now." if ai_was_unavailable
           else "We could not read this paper clearly.")
    return Outcome("manual", "Tell us about this paper",
                   f"{why} Please choose the details below and we will add it.", token=token, values=_found(a) or None)


def finish_manual(db, token: str, form, who: str | None = None) -> tuple[Outcome | None, str | None, dict]:
    """The student described a held paper. Returns (outcome, error, cleaned values)."""
    year_txt, branch = (form.get("year") or "").strip(), (form.get("branch") or "").strip()
    exam, season = (form.get("exam_type") or "").strip(), (form.get("season") or "").strip()
    group = (form.get("group") or "").strip().upper()
    kind = (form.get("kind") or "").strip().upper()
    name = rules.clean_name(form.get("subject_name"))
    values = {"year": year_txt, "branch": branch, "exam_type": exam, "season": season, "group": group, "kind": kind,
              "exam_year": form.get("exam_year") or "", "subject_name": form.get("subject_name") or ""}
    try:
        year = int(year_txt)
        exam_year = int(form.get("exam_year"))
    except (TypeError, ValueError):
        return None, "Please choose the year and the exam year.", values
    if year not in (1, 2, 3, 4):
        return None, "Choose which year the paper is for.", values
    if kind not in ("", "OE", "MDM", "PEC"):
        return None, "Choose Regular subject, Open Elective, MDM or Professional Elective.", values
    if kind and year == 1:
        return None, "First year has no open electives or MDM. They start from semester 3 (2nd year).", values
    if kind in ("OE", "MDM", "PEC"):
        branch = kind       # open electives and MDM have one list per semester: the student's department does not matter
    elif branch not in rules.DEPARTMENT_NAMES or (year == 1) != (branch == "ASH"):
        return None, ("First year papers belong to Applied Science & Humanities. Choose your department."
                      if year == 1 else "Choose your department."), values
    if exam not in rules.EXAM_LABEL:
        return None, "Choose MSE 1, MSE 2 or ESE.", values
    if season not in rules.SEASON_LABEL:
        return None, "Choose Winter or Summer.", values
    if not 2000 <= exam_year <= 2100:
        return None, "Choose the exam year.", values
    if year == 1 and group not in ("CHEMISTRY", "PHYSICS"):
        return None, "Choose the Chemistry group or the Physics group.", values
    if not name:
        return None, "Type the subject name.", values
    if year == 1:
        semester = 1 if group == "CHEMISTRY" else 2     # first year: the group decides, not the season
    else:
        semester = 2 * year - 1 if season == "WINTER" else 2 * year   # winter exams are odd semesters
    code = catalog_module.load().code_for(name, branch, semester) or rules.manual_code(branch, semester, name)

    with db.session() as c:
        held = store.hold_get(c, token)
        if not held:
            return Outcome("rejected", "That took too long",
                           "Your upload expired. Please upload the paper again."), None, values
        same = store.paper_by_hash(c, held["sha"]) or store.paper_by_key(c, code, exam, season, exam_year)
        if same:
            store.hold_delete(c, token)
    if same:
        if who is not None:
            _ctx.who = who
        return _dup_outcome(same, _queue_copy(db, same, held["data"], held["sha"], held["pages"])), None, values
    with db.session() as c:
        fields = {"branch": branch, "semester": semester, "subject_code": code, "subject_name": name,
                  "exam_type": exam, "season": season, "exam_year": exam_year, "pages": held["pages"]}
        try:
            store.insert_paper(c, fields, held["data"], held["sha"])
        except IntegrityViolation:
            c.rollback()
            winner = store.paper_by_key(c, code, exam, season, exam_year) or store.paper_by_hash(c, held["sha"])
            if winner:
                return _dup_outcome(winner), None, values
            raise
        store.hold_delete(c, token)
    label = f"{name} - {rules.EXAM_LABEL[exam]} - {rules.SEASON_LABEL[season]} {exam_year}"
    return Outcome("published", "Paper added - thank you!",
                   f"{label} is now available under {rules.BRANCH_NAMES[branch]}.",
                   f"/subject/{code}?new={exam}#{exam}", "See it in the app"), None, values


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
