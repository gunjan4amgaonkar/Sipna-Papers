"""Sipna Papers - find and share previous year question papers (MSE 1, MSE 2, ESE)."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sys
import threading
import time
from collections import deque
from types import SimpleNamespace

from flask import (Flask, Response, abort, flash, g, redirect, render_template, request, session,
                   url_for, jsonify)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash

import ai
import catalog as catalog_module
import compare
import rules
import pdfutil
import service
import store
import timetable
from config import Config
import db as dbm
from db import Database, IntegrityViolation
from seed import seed_if_needed

HERE = os.path.dirname(os.path.abspath(__file__))
CODE_RE = re.compile(r"^[A-Z0-9]{6,40}$")
CACHED_PAGES = {"home", "dept", "dept_sem", "dept_term", "search"}
BROWSE_PAGES = {"home", "dept", "dept_sem", "dept_term", "upload", "search", "about", "privacy", "contact"}
JOB_RE = re.compile(r"^[0-9]{10}[A-Za-z0-9_-]{20,48}$")
JOB_LOST_AFTER = 600      # seconds: a job that has not finished by then was lost (the server restarted)


def create_app(overrides: dict | None = None) -> Flask:
    cfg = SimpleNamespace(**{k: getattr(Config, k) for k in dir(Config) if k.isupper()})
    for k, v in (overrides or {}).items():
        setattr(cfg, k, v)

    app = Flask(__name__, static_folder=os.path.join(HERE, "static"), template_folder=os.path.join(HERE, "templates"))
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 31536000      # static files carry ?v=N in their URL, so they can be kept
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    flask_wsgi = app.wsgi_app

    def safety_net(environ, start_response):
        """Last line of defence: if anything escapes Flask (even its own error page), log the full cause
        in the hosting logs and show a friendly page instead of the server's bare 'Internal Server Error'."""
        try:
            return flask_wsgi(environ, start_response)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            app.logger.error("ESCAPED FLASK: %s", exc)
            detail = f" [{type(exc).__name__}: {str(exc)[:160]}]" if os.environ.get("SHOW_ERRORS") == "1" else ""
            from markupsafe import escape
            body = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
                    "<body style='font-family:sans-serif;padding:24px'><h2>Something broke on our side</h2>"
                    f"<p>Please try again in a minute.{escape(detail)}</p><p><a href='/'>Back to Sipna Papers</a></p></body>").encode()
            start_response("500 Internal Server Error", [("Content-Type", "text/html; charset=utf-8"),
                                                          ("Content-Length", str(len(body)))])
            return [body]

    app.wsgi_app = safety_net
    if not cfg.SECRET_KEY:
        if cfg.DATABASE_URL and not cfg.DEBUG:
            raise RuntimeError("SECRET_KEY is not set. Add it in your hosting settings (any long random text).")
        cfg.SECRET_KEY = secrets.token_hex(32)  # local testing only
    app.config.update(
        SECRET_KEY=cfg.SECRET_KEY,
        MAX_CONTENT_LENGTH=cfg.MAX_UPLOAD_MB * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=bool(cfg.DATABASE_URL) and not cfg.DEBUG,
        TEMPLATES_AUTO_RELOAD=cfg.DEBUG,
    )
    app.extensions["cfg"] = cfg
    # Our own messages (how the AI read a paper, how many papers it found) must show up in Render -> Logs.
    log = logging.getLogger("sipna")
    if not log.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False
    db = Database(cfg.DATABASE_URL, cfg.SQLITE_PATH)
    db.init_schema()
    if cfg.SEED_ON_START:
        seed_if_needed(db)
    app.extensions["db"] = db
    startup = {"moved": None, "error": None}
    try:
        with db.session() as c:
            catalog_module.set_extra(timetable.load_extra(c))      # subjects from time-tables uploaded on the website
    except Exception:
        app.logger.exception("Could not load the uploaded time-table subjects")
    try:
        with db.session() as c:
            moved = store.regroup_electives(c) + store.fix_misfiled(c)
        startup["moved"] = moved
        if moved:
            logging.getLogger("sipna").info("Moved %d open-elective / MDM paper(s) into their own sections", moved)
    except Exception as exc:
        startup["error"] = (type(exc).__name__ + ": " + str(exc))[:240]
        app.logger.exception("Could not regroup the elective papers")
    compare.setup(db, cfg)
    if cfg.GEMINI_API_KEY and cfg.DATABASE_URL:      # copies of papers that were waiting for a comparison when the server stopped
        compare.kick()
    if cfg.DATABASE_URL:      # wake the hosted database now, so the first student does not wait for it
        threading.Thread(target=lambda: db.connect().close(), daemon=True).start()
    if cfg.GEMINI_API_KEY and cfg.DATABASE_URL:   # production only
        ai.warm_up(cfg.GEMINI_API_KEY, cfg.GEMINI_MODELS)

    # ------------------------------------------------------------------ helpers
    def ip_hash() -> str:
        ip = request.remote_addr or "unknown"
        return hashlib.sha256((cfg.SECRET_KEY + ip).encode()).hexdigest()[:32]

    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    def check_csrf():
        sent = request.form.get("csrf", "")
        if not sent or not hmac.compare_digest(sent.encode(), session.get("csrf", "").encode()):
            abort(400)

    def admin_stamp() -> str:
        """Changes whenever ADMIN_PASSWORD (or SECRET_KEY) changes, so every old team sign-in stops working at once."""
        return hmac.new(cfg.SECRET_KEY.encode(), ("admin:" + (cfg.ADMIN_PASSWORD or "")).encode(), hashlib.sha256).hexdigest()[:32]

    def is_admin() -> bool:
        """A team sign-in counts only if it was made with the current password and is younger than ADMIN_SESSION_HOURS."""
        if not cfg.ADMIN_PASSWORD or not session.get("admin"):
            return False
        if not hmac.compare_digest(str(session.get("admin_v", "")).encode(), admin_stamp().encode()):
            return False
        try:
            signed_in_at = float(session.get("admin_at") or 0)
        except (TypeError, ValueError):
            return False
        return 0 <= time.time() - signed_in_at < max(1, cfg.ADMIN_SESSION_HOURS) * 3600

    def password_ok(given: str) -> bool:
        """ADMIN_PASSWORD may be the password itself or (better) its hash, made with werkzeug's generate_password_hash."""
        stored = cfg.ADMIN_PASSWORD or ""
        if not stored or not given:
            return False
        if stored.startswith(("scrypt:", "pbkdf2:")):
            try:
                return check_password_hash(stored, given)
            except Exception:
                return False
        return hmac.compare_digest(given.encode(), stored.encode())

    hit_counts: dict = {}

    def over_limit(bucket: str, limit: int, window: int = 60) -> bool:
        """Small per-phone counter kept in memory (one server process), for cheap limits that need no database."""
        key = (bucket, ip_hash(), int(time.time() // window))
        n = hit_counts.get(key, 0) + 1
        if len(hit_counts) > 5000:
            hit_counts.clear()
        hit_counts[key] = n
        return n > limit

    failed_sign_ins: deque = deque(maxlen=500)      # (time, phone) - used when the database counter cannot be read

    @app.before_request
    def block_cross_site_forms():
        """Forms can only be sent from this site's own pages. A browser marks a request made by another website
        with Sec-Fetch-Site: cross-site; refusing those stops request forgery on every form, including the public
        upload and time-table forms that carry no token."""
        if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
            abort(403)

    @app.before_request
    def team_area_is_optional():
        # No ADMIN_PASSWORD set = no team area at all: the app runs on its own, with nothing to sign in to.
        if request.path.startswith("/admin") and not cfg.ADMIN_PASSWORD:
            abort(404)

    def admin_required():
        if not is_admin():
            session.pop("admin", None)
            abort(redirect(url_for("admin_login")))

    @app.context_processor
    def inject():
        return {
            "EXAM_LABEL": rules.EXAM_LABEL, "SEASON_LABEL": rules.SEASON_LABEL, "EXAMS": rules.EXAMS,
            "SEASONS": rules.SEASONS, "BRANCHES": rules.BRANCHES, "BRANCH_NAMES": rules.BRANCH_NAMES,
            "DEPARTMENTS": rules.DEPARTMENTS, "SECTIONS": rules.ALL_SECTIONS, "ELECTIVE_BRANCHES": rules.ELECTIVE_BRANCHES,
            "ELECTIVE_DEPARTMENTS": rules.ELECTIVE_DEPARTMENTS, "elective_kind_of_section": rules.elective_kind_of_section,
            "semester_label": rules.semester_label, "semester_short": rules.semester_short, "semester_badge": rules.semester_badge, "year_title": store.year_title,
            "csrf_token": csrf_token, "is_admin": is_admin(),
            "ACTIVE_GROUPS": catalog_module.load().groups(), "YEAR": time.localtime().tm_year,
        }

    # ---- remembered pages: browsing hits the (far away) database and re-renders the same page for everyone,
    # so a finished page is kept in memory until a paper changes or 5 minutes pass.
    page_cache: dict = {}

    def _cache_key():
        if request.method != "GET" or request.endpoint not in CACHED_PAGES:
            return None
        if request.endpoint == "search" and len(request.query_string) > 120:
            return None
        return request.full_path

    tt_state = {"checked": 0.0, "version": -1}

    @app.before_request
    def keep_time_tables_fresh():
        """Another worker may have saved a time-table: look at the database at most every 30 seconds."""
        if request.endpoint in (None, "static") or time.time() - tt_state["checked"] < 30:
            return
        tt_state["checked"] = time.time()
        try:
            with db.session() as c:
                v = timetable.version(c)
                if tt_state["version"] == -1:
                    tt_state["version"] = v
                elif v != tt_state["version"]:
                    tt_state["version"] = v
                    catalog_module.set_extra(timetable.load_extra(c))
                    dbm.DATA_VERSION[0] += 1
        except Exception:
            app.logger.exception("Could not check for new time-tables")

    @app.before_request
    def serve_remembered_page():
        g.page_version = dbm.DATA_VERSION[0]
        g.no_page_cache = "_flashes" in session          # a pending message must be shown, not skipped
        key = None if g.no_page_cache else _cache_key()
        hit = page_cache.get(key) if key else None
        ttl = 30 if request.endpoint == "home" else 300       # the home page numbers (downloads too) stay close to live
        if hit and hit[0] == dbm.DATA_VERSION[0] and time.time() - hit[1] < ttl:
            g.page_cached = True
            return Response(hit[2], mimetype="text/html")

    @app.after_request
    def remember_page(resp: Response):
        key = _cache_key()
        if key and not getattr(g, "no_page_cache", False) and not getattr(g, "page_cached", False) and resp.status_code == 200 and not resp.direct_passthrough:
            if len(page_cache) > 400:
                page_cache.clear()
            page_cache[key] = (getattr(g, "page_version", dbm.DATA_VERSION[0]), time.time(), resp.get_data())
        return resp

    @app.after_request
    def headers(resp: Response):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
        resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if request.is_secure:       # only over HTTPS (the real site): browsers then refuse plain http for a year
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        if resp.mimetype == "text/html":
            resp.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; "
                "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
            if request.path.startswith("/admin"):
                resp.headers["Cache-Control"] = "no-store"
            elif request.method == "GET" and resp.status_code == 200 and request.endpoint in BROWSE_PAGES:
                # a few seconds is enough for a prefetched page to open instantly; new papers show within 10 s
                resp.headers["Cache-Control"] = "private, max-age=10"
            else:
                resp.headers["Cache-Control"] = "no-cache"
        return resp

    # ------------------------------------------------------------------ public pages
    @app.get("/")
    def home():
        with db.session() as c:
            counts = store.section_counts(store.branch_counts(c))
            latest = store.latest_papers(c, 6)
            total = store.total_papers(c)
            subjects = store.total_subjects(c)
            downloads = store.get_counter(c, "downloads")
        return render_template("home.html", counts=counts, latest=latest, total=total, subjects=subjects, downloads=downloads)

    @app.route("/timetable", methods=["GET", "POST"])
    def timetable_page():
        """Anyone can add a semester's exam time-table. It gives the app every subject, its code, department and group,
        and every paper already stored is checked against it."""
        known = sorted(catalog_module.load().semesters())
        if request.method == "GET":
            return render_template("timetable.html", known=known, result=None, error=None)
        f = request.files.get("file")
        data = f.read(timetable.MAX_BYTES + 1) if f else b""
        try:
            with db.session() as c:
                if store.count_events(c, "timetable", 3600, ip_hash()) >= 6:
                    raise timetable.TimetableError("Too many time-tables from this phone in the last hour. Please try again later.")
            if not data:
                raise timetable.TimetableError("Choose the time-table PDF first.")
            if len(data) > timetable.MAX_BYTES:
                raise timetable.TimetableError("That file is too big. A time-table PDF is under 15 MB.")
            if not data.startswith(b"%PDF"):
                raise timetable.TimetableError("Please upload the time-table as a PDF file.")
            entries, report = timetable.read_entries(timetable.pdf_pages_text(data))
            with db.session() as c:
                store.log_event(c, ip_hash(), "timetable")
                summary = timetable.apply_entries(c, entries, catalog_module.load().entries, ip_hash())
                catalog_module.set_extra(timetable.load_extra(c))
                audit = timetable.audit_papers(c, catalog_module.load())
                corrected = audit["moved"] + audit["renamed"] + audit["resemestered"]
                timetable.log_upload(c, ip_hash(), len(entries), summary, corrected)
                tt_state["version"] = timetable.version(c)
            dbm.DATA_VERSION[0] += 1
            result = dict(summary, subjects=len(entries), semesters=report["semesters"], audit=audit, corrected=corrected,
                          groups=sorted({e["group"] for e in entries.values() if e.get("group")}))
            return render_template("timetable.html", known=sorted(catalog_module.load().semesters()), result=result, error=None)
        except timetable.TimetableError as exc:
            return render_template("timetable.html", known=known, result=None, error=str(exc)), 400

    suggest_cache = {"version": -1, "rows": []}

    @app.get("/api/suggest")
    def suggest():
        """Subjects that match what is typed so far, for the dropdown under the search box."""
        q = (request.args.get("q") or "").strip()[:60]
        if not q:
            return jsonify({"items": []})
        if suggest_cache["version"] != dbm.DATA_VERSION[0]:
            with db.session() as c:
                suggest_cache["rows"] = store.subject_index(c)
            suggest_cache["version"] = dbm.DATA_VERSION[0]
        pool = suggest_cache["rows"] + store.listed_without_papers(catalog_module.load().all_listed(), suggest_cache["rows"])
        items = [{"name": s["name"], "count": s["count"],
                  "url": url_for("subject", code=s["code"]) if s.get("code") else url_for("dept_sem", code=s["branch"], sem=s["semester"]),
                  "where": f"Sem {s['semester']} · {rules.BRANCH_NAMES.get(s['branch'], s['branch']).split(' (')[0]}"}
                 for s in rules.suggest_subjects(pool, q, 8)]
        resp = jsonify({"items": items})
        resp.headers["Cache-Control"] = "private, max-age=20"
        return resp

    @app.get("/search")
    def search():
        q = (request.args.get("q") or "").strip()[:80]
        if q and over_limit("search", cfg.SEARCHES_PER_MINUTE_PER_IP):
            abort(429)
        with db.session() as c:
            rows = store.search_papers(c, q) if q else []
        subjects = store.group_subjects(rows)
        parsed = rules.parse_search(q) if q else None
        if parsed and parsed["words"] and not (parsed["exam"] or parsed["season"] or parsed["year"]):
            # subjects of the official list that nobody has uploaded a paper for yet, so they can be found and added
            more = [s for s in store.listed_without_papers(catalog_module.load().all_listed(), subjects)
                    if rules.name_matches(s["name"], parsed["words"])
                    and (not parsed["branch"] or parsed["branch"] == s["branch"] or parsed["branch"] in s["branches"])]
            subjects = sorted(subjects + more, key=lambda s: (s["semester"], s["name"].lower(), s["code"] or ""))
        return render_template("search.html", q=q, subjects=subjects)

    @app.get("/dept/<code>")
    def dept(code):
        code = code.upper()
        if code.startswith("MDM-") or code.startswith("OE-"):
            return redirect(url_for("dept", code=code.split("-")[0]))     # old per-department links
        if code not in rules.BRANCH_NAMES:
            abort(404)
        if code == "PEC":
            return pec_hub()
        if code in rules.HUB_ELECTIVES:
            # the OE / MDM page: one tile per department that offers electives
            with db.session() as c:
                counts = store.section_counts(store.branch_counts(c))
            return render_template("electives.html", code=code, counts=counts, total=counts[code])
        return _dept_page(code, None)

    def pec_hub():
        """Professional Electives: one row per group (PEC-1, PEC-2 ...) that a time-table or a paper has filled."""
        cat = catalog_module.load()
        with db.session() as c:
            counts = store.section_counts(store.branch_counts(c))
            groups = []
            for g in rules.PEC_GROUP_CODES:
                listed = cat.listed_for(g)
                papers = store.branch_papers(c, g)
                sems = sorted(set(listed) | {p["semester"] for p in papers})
                if not sems:
                    continue
                subjects = sum(len(v) for v in listed.values()) or len({p["subject_code"] for p in papers})
                groups.append({"code": g, "label": g[:3] + "-" + g[3:], "sems": sems, "subjects": subjects,
                               "papers": counts.get(g, 0)})
            loose = sorted({p["semester"] for p in store.branch_papers(c, "PEC")})
        return render_template("pec_hub.html", groups=groups, loose=loose, loose_papers=counts.get("PEC", 0),
                               total=counts.get("PEC", 0) + sum(g["papers"] for g in groups))

    @app.get("/dept/<code>/sem/<int:sem>")
    def dept_sem(code, sem):
        code = code.upper()
        if code.startswith("MDM-") or code.startswith("OE-"):
            return redirect(url_for("dept_sem", code=code.split("-")[0], sem=sem))
        if code not in rules.BRANCH_NAMES or code in rules.HUB_ELECTIVES or code == "ASH":
            abort(404)
        return _dept_page(code, sem)

    @app.get("/dept/ASH/term/<season>")
    def dept_term(season):
        season = season.upper()
        if season not in rules.SEASON_LABEL:
            abort(404)
        return _dept_page("ASH", season)

    def _dept_page(code, which):
        """Department landing (which=None: one tile per semester) or one semester / term on its own page."""
        with db.session() as c:
            rows = store.branch_papers(c, code)
        if code == "ASH":
            # First year: Winter and Summer, each with the Chemistry group and the Physics group.
            terms = []
            for season, season_name in rules.SEASONS:
                groups = []
                for group in (1, 2):
                    mine = [r for r in rows if r["season"] == season and r["semester"] == group]
                    groups.append((group, store.group_subjects(mine)))
                terms.append((season, season_name, groups, sum(len(g[1]) for g in groups)))
            current = next((t for t in terms if t[0] == which), None)
            return render_template("dept.html", code=code, by_sem=[], terms=terms, total=len(rows), which=which, current=current)
        subjects = store.group_subjects(rows)
        shown = list(store.semesters_for_branch(code))
        for s in subjects:
            if s["semester"] not in shown:
                shown.append(s["semester"])
        if code == "MDM":
            subjects = store.with_listed_subjects(subjects, rules.MDM_SUBJECTS, "MDM")
        else:   # a department, or OE (every open elective of the time-table)
            subjects = store.with_listed_subjects(subjects, catalog_module.load().listed_for(code), code)
        for s in subjects:
            if s["semester"] not in shown:
                shown.append(s["semester"])
        by_sem = [(sem, [s for s in subjects if s["semester"] == sem]) for sem in sorted(shown)]
        if which is None and code in rules.PEC_GROUP_CODES and len(by_sem) == 1:
            return redirect(url_for("dept_sem", code=code, sem=by_sem[0][0]))
        current = next((t for t in by_sem if t[0] == which), None)
        if which is not None and current is None:
            abort(404)
        sem_unknown = bool(which is not None and code not in ("MDM",) and not catalog_module.load().has_semester(which))
        return render_template("dept.html", code=code, by_sem=by_sem, terms=[], total=len(rows), which=which, current=current,
                               sem_unknown=sem_unknown)

    @app.get("/subject/<code>")
    def subject(code):
        code = code.upper()
        if not CODE_RE.match(code):
            abort(404)
        with db.session() as c:
            rows = store.subject_papers(c, code)
            unverified = store.unverified_ids(c)
            confirmed = store.confirm_counts(c)
            disputed = store.disputed_ids(c)
        if not rows:
            abort(404)
        return render_template("subject.html", s=store.group_subjects(rows)[0], unverified=unverified,
                               confirmed=confirmed, disputed=disputed)

    def _pdf(paper_id: int, download: bool):
        with db.session() as c:
            p = store.get_paper(c, paper_id)
            data = store.paper_file(c, paper_id) if p else None
        if not p or data is None:
            abort(404)
        if request.method == "GET":
            try:        # the home page's download count: only a number, never anything about who
                with db.session() as c:
                    store.bump_counter(c, "downloads")
            except Exception:
                app.logger.exception("Could not count a download")
        name = f"{p['subject_code']}_{p['exam_type']}_{p['season'].title()}{p['exam_year']}.pdf"
        resp = Response(data, mimetype="application/pdf")
        resp.headers["Content-Disposition"] = f'{"attachment" if download else "inline"}; filename="{name}"'
        resp.headers["Cache-Control"] = "public, max-age=86400"
        return resp

    @app.get("/paper/<int:paper_id>/view")
    def paper_view(paper_id):
        return _pdf(paper_id, False)

    @app.get("/paper/<int:paper_id>/download")
    def paper_download(paper_id):
        return _pdf(paper_id, True)

    job_slots = threading.BoundedSemaphore(2)    # at most two long uploads are processed at the same time
    MAX_QUEUED_JOBS = 4                          # more waiting jobs would hold their files in memory: do them in the request
    queued = {"n": 0}
    queued_lock = threading.Lock()

    def job_save(jid, state, outcome=None, prefill=None):
        payload = {"state": state, "t": int(time.time()), "prefill": prefill or {}}
        if outcome is not None:
            payload["o"] = {k: getattr(outcome, k, None) for k in
                            ("kind", "title", "message", "link", "link_text", "token", "items", "timing", "values")}
        with db.session() as c:
            store.set_state(c, f"job:{jid}", json.dumps(payload))

    def job_load(jid):
        with db.session() as c:
            raw = store.get_state(c, f"job:{jid}")
        return json.loads(raw) if raw else None

    def failed_outcome(extra=""):
        return service.Outcome("rejected", "Please try again in a little while",
                               "Something went wrong while checking this paper. Nothing was saved. "
                               "Please upload it again in a minute." + extra)

    def run_job(jid, files, who, prefill):
        try:
            _run_job(jid, files, who, prefill)
        finally:
            with queued_lock:
                queued["n"] = max(0, queued["n"] - 1)

    def _run_job(jid, files, who, prefill):
        outcome = None
        try:
            started = time.time()
            with job_slots:
                waited = time.time() - started
                outcome = service.process_many(db, cfg, files, who)
            # The student has usually left already. If the reader was only busy (quota, overload), try again a
            # little later instead of asking them to come back.
            for pause in (20, 60, 120):
                if not (outcome.kind == "manual" and "busy" in (outcome.message or "")):
                    break
                time.sleep(pause)
                with job_slots:
                    outcome = service.process_many(db, cfg, files, who)
            total = time.time() - started
            logging.getLogger("sipna").info("Upload finished in %.1fs (waited %.1fs for a free slot): %s",
                                            total, waited, outcome.kind)
            step = next((t for t in reversed(service.TIMINGS) if t.get("at", 0) >= int(started) - 1), {})
            outcome.timing = (f"{sum(len(b) for _, b in files) // 1024} KB received · prepared {step.get('prepare_secs', '?')} s"
                              f" · AI {step.get('ai_secs', '?')} s · waited {waited:.1f} s · total {total:.1f} s")
        except Exception:
            app.logger.exception("UPLOAD FAILED")
            outcome = failed_outcome(_detail(sys.exc_info()[1]))
        try:
            job_save(jid, "done", outcome, prefill)
        except Exception:
            app.logger.exception("Could not save the result of upload %s", jid)

    precheck_slots = threading.BoundedSemaphore(2)

    @app.post("/upload/precheck")
    def upload_precheck():
        """The browser sends each photo here the moment it is picked, so the AI reads it while the student
        fills in the form. Nothing is saved; the answer is only kept for a few minutes."""
        f = request.files.get("file")
        data = f.read(8 * 1024 * 1024 + 1) if f else b""
        if not data or len(data) > 8 * 1024 * 1024 or data[:5] == b"%PDF-" or not cfg.GEMINI_API_KEY:
            return ("", 204)
        with db.session() as c:
            if store.count_events(c, "precheck", 3600, ip_hash()) >= 60 or \
                    store.count_events(c, "precheck", 86400) >= cfg.AI_CALLS_PER_DAY:
                return ("", 204)
            store.log_event(c, ip_hash(), "precheck")
        name = f.filename or "photo.jpg"

        def work():
            if not precheck_slots.acquire(blocking=False):      # busy: the normal path will read it
                return
            try:
                if pdfutil.is_ai_copy(name):                    # the browser's own small copy: read as it is
                    jpeg = pdfutil.check_ai_copy(data)
                else:
                    jpeg = pdfutil.normalize_files([(name, data)]).page_jpegs[0]
                ai.prefetch_page(jpeg, cfg.GEMINI_API_KEY, cfg.GEMINI_MODELS)
            except Exception:
                pass
            finally:
                precheck_slots.release()

        threading.Thread(target=work, daemon=True).start()
        return ("", 204)

    @app.route("/upload", methods=["GET", "POST"])
    def upload():
        if request.method == "GET":
            this_year = time.localtime().tm_year
            want = None
            exam = (request.args.get("exam") or "").upper()
            if exam in dict(rules.EXAMS):
                want = {"exam_label": dict(rules.EXAMS)[exam],
                        "subject": " ".join((request.args.get("subject") or "").split())[:80]}
            return render_template("upload.html", years=list(range(this_year, this_year - 8, -1)),
                                   subject_names=catalog_module.load().names(), want=want)
        try:      # over the hourly limit: say so before reading the files or starting any work
            with db.session() as c:
                over = (store.count_events(c, "upload", 3600, ip_hash()) >= cfg.UPLOADS_PER_HOUR_PER_IP or
                        store.count_events(c, "upload", 3600) >= cfg.UPLOADS_PER_HOUR_TOTAL)
        except Exception:
            over = False          # the upload itself checks again
        if over:
            return render_template("result.html", o=service.Outcome(
                "rejected", "Too many uploads right now",
                "Lots of papers are being uploaded right now. Please try again in about an hour."))
        files = [(f.filename or "", f.read()) for f in request.files.getlist("files")]
        prefill = {k: (request.form.get(k) or "").strip() for k in ("year", "branch", "exam_type")}
        if (request.form.get("subject_name") or "").strip():
            # The student chose every detail: file the paper right now; the AI only double-checks afterwards.
            try:
                quick = service.quick_add(db, cfg, files, ip_hash(), request.form)
            except Exception:
                app.logger.exception("QUICK ADD FAILED")
                quick = None
            if quick is not None:
                outcome, check = quick
                if check:
                    def run_check():
                        try:
                            app.logger.info("Check of a hand-filed paper: %s", check())
                        except Exception:
                            app.logger.exception("CHECK FAILED")
                    threading.Thread(target=run_check, daemon=True).start()
                return render_template("result.html", o=outcome)
        with queued_lock:
            use_job = cfg.ASYNC_UPLOADS and queued["n"] < MAX_QUEUED_JOBS
            if use_job:
                queued["n"] += 1
        if use_job:
            jid = f"{int(time.time()):010d}{secrets.token_urlsafe(18)}"
            try:
                with db.session() as c:     # forget finished jobs older than a day
                    c.run("DELETE FROM app_state WHERE key LIKE 'job:%' AND key < ?",
                          (f"job:{int(time.time()) - 86400:010d}",))
                job_save(jid, "working", None, prefill)
                threading.Thread(target=run_job, args=(jid, files, ip_hash(), prefill), daemon=True).start()
                return redirect(url_for("upload_job", jid=jid), code=303)
            except Exception:
                with queued_lock:
                    queued["n"] = max(0, queued["n"] - 1)
                app.logger.exception("COULD NOT START UPLOAD JOB")   # fall back to doing it right here
        try:
            outcome = service.process_many(db, cfg, files, ip_hash())
        except Exception:
            # Show the cause in the hosting logs (Render -> Logs) and give the student a calm message.
            app.logger.exception("UPLOAD FAILED")
            outcome = failed_outcome(_detail(sys.exc_info()[1]))
        if outcome.kind == "manual":
            return render_manual(outcome.token, outcome.message, {**(outcome.values or {}), **{k: v for k, v in prefill.items() if v}}, None)
        return render_template("result.html", o=outcome)

    @app.get("/upload/job/<jid>")
    def upload_job(jid):
        """The page a student waits on while a long file is read. It refreshes itself until the result is ready."""
        if not JOB_RE.match(jid):
            abort(404)
        job = job_load(jid)
        if not job:
            return render_template("result.html", o=service.Outcome(
                "rejected", "That took too long", "This upload is no longer available. Please upload the paper again.")), 410
        if job["state"] != "done":
            if time.time() - job.get("t", 0) > JOB_LOST_AFTER:
                return render_template("result.html", o=failed_outcome()), 200
            return render_template("processing.html", jid=jid)
        outcome = service.Outcome(**job["o"])
        if outcome.kind == "manual":
            return render_manual(outcome.token, outcome.message,
                                 {**(outcome.values or {}), **{k: v for k, v in (job.get("prefill") or {}).items() if v}}, None)
        return render_template("result.html", o=outcome)

    @app.get("/upload/job/<jid>/status")
    def upload_job_status(jid):
        """Polled by the loader on the waiting page: is the paper filed yet?"""
        if not JOB_RE.match(jid):
            abort(404)
        job = job_load(jid)
        if not job:
            state = "lost"
        elif job["state"] == "done":
            state = "done"
        elif time.time() - job.get("t", 0) > JOB_LOST_AFTER:
            state = "done"          # the job page itself shows the friendly "please try again" message
        else:
            state = "working"
        resp = jsonify({"state": state})
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def render_manual(token, message, values, error):
        this_year = time.localtime().tm_year
        return render_template("manual.html", token=token, message=message, v=values, error=error,
                               years=list(range(this_year, this_year - 8, -1)),
                               subject_names=catalog_module.load().names())

    @app.get("/upload/details/<token>")
    def upload_details_page(token):
        """A paper cut out of a longer file that could not be read: ask the student for its details."""
        token = token[:80]
        with db.session() as c:
            held = store.hold_get(c, token)
        if not held:
            return render_template("result.html", o=service.Outcome(
                "rejected", "That took too long", "Your upload expired. Please upload the paper again.")), 410
        return render_manual(token, "We could not read this paper clearly. Please choose the details below and we will add it.", {}, None)

    @app.post("/upload/details")
    def upload_details():
        token = (request.form.get("token") or "")[:80]
        try:
            outcome, error, values = service.finish_manual(db, token, request.form, who=ip_hash())
        except Exception:
            app.logger.exception("MANUAL FILING FAILED")
            outcome, error, values = service.Outcome(
                "rejected", "Please try again in a little while",
                "Something went wrong while adding this paper. Nothing was saved."), None, {}
        if error:
            return render_manual(token, "Please fix this and try again.", values, error)
        return render_template("result.html", o=outcome)

    @app.get("/healthz")
    def healthz():
        if request.args.get("ai") or request.args.get("timing"):
            # each ?ai=1 makes real AI calls: only for the team, so nobody can use it to burn the daily AI quota
            token = request.args.get("token") or ""
            if not (is_admin() or (cfg.HEALTH_TOKEN and hmac.compare_digest(token.encode(), cfg.HEALTH_TOKEN.encode()))):
                abort(404)
        if request.args.get("ai"):
            return ai.diagnose(cfg.GEMINI_API_KEY, cfg.GEMINI_MODELS)
        if request.args.get("timing"):       # where the time of the last uploads went (no secrets in here)
            return {"uploads": list(service.TIMINGS), "ai_calls": list(ai.RECENT),
                    "cooling_down": {m: int(t - time.time()) for m, t in ai._COOL.items() if t > time.time()}}
        if request.args.get("db"):
            with db.session() as c:
                c.one("SELECT 1 AS ok")
        if request.args.get("papers"):       # which papers sit in a section (public paper details only)
            sec = request.args.get("papers", "")[:12]
            with db.session() as c:
                rows = c.run("SELECT subject_code, subject_name, exam_type, semester, branch FROM papers "
                             "WHERE branch = ? ORDER BY semester, subject_name LIMIT 300", (sec,))
            return {"section": sec, "papers": [dict(r) for r in rows]}
        return {"ok": True, "version": "2026-12-03-oeone2", "moved_at_start": startup["moved"], "startup_error": startup["error"]}

    @app.get("/sw.js")
    def service_worker():
        resp = app.send_static_file("sw.js")
        resp.headers["Service-Worker-Allowed"] = "/"
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/manifest.webmanifest")
    def manifest():
        resp = app.send_static_file("manifest.webmanifest")
        resp.mimetype = "application/manifest+json"
        return resp

    @app.get("/offline")
    def offline():
        return render_template("offline.html")

    @app.get("/about")
    def about():
        return render_template("about.html")

    @app.get("/privacy")
    def privacy():
        return render_template("privacy.html")

    @app.get("/contact")
    def contact():
        wa = cfg.CONTACT_WHATSAPP
        if wa and not wa.lower().startswith("https://"):
            digits = "".join(ch for ch in wa if ch.isdigit())
            wa = f"https://wa.me/{digits}" if len(digits) >= 10 else ""
        return render_template("contact.html", email=cfg.CONTACT_EMAIL, whatsapp=wa)

    # ------------------------------------------------------------------ admin
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        error = None
        if request.method == "POST":
            check_csrf()
            who, now = ip_hash(), time.time()
            recent = [w for t, w in failed_sign_ins if now - t < 900]
            try:
                with db.session() as c:
                    mine, everyone = store.count_events(c, "adminfail", 900, who), store.count_events(c, "adminfail", 900)
            except Exception:
                app.logger.exception("Could not read the sign-in attempt counter; using the in-memory one")
                mine, everyone = recent.count(who), len(recent)
            if mine >= 8 or everyone >= 40:
                error = "Too many wrong attempts. Wait 15 minutes and try again."
            elif password_ok(request.form.get("password", "")):
                session.clear()
                session["admin"] = True
                session["admin_v"] = admin_stamp()
                session["admin_at"] = now
                csrf_token()
                return redirect(url_for("admin"))
            else:
                failed_sign_ins.append((now, who))
                try:
                    with db.session() as c:
                        store.log_event(c, who, "adminfail")
                except Exception:
                    app.logger.exception("Could not record a failed sign-in")
                error = "Wrong password." if cfg.ADMIN_PASSWORD else "Admin sign-in is not set up (no ADMIN_PASSWORD)."
        return render_template("admin_login.html", error=error)

    @app.post("/admin/logout")
    def admin_logout():
        check_csrf()
        session.clear()
        return redirect(url_for("home"))

    @app.get("/admin")
    def admin():
        admin_required()
        q = (request.args.get("q") or "").strip()[:80]
        with db.session() as c:
            rows = store.search_papers(c, q, 300) if q else store.latest_papers(c, 60)
        return render_template("admin.html", papers=rows, q=q)

    @app.route("/admin/paper/<int:pid>/edit", methods=["GET", "POST"])
    def admin_edit(pid):
        admin_required()
        with db.session() as c:
            p = store.get_paper(c, pid)
        if not p:
            abort(404)
        if request.method == "POST":
            check_csrf()
            fields, error = service.validate_fields(request.form)
            if error:
                flash(error, "error")
                return render_template("admin_edit.html", p=dict(p, **request.form.to_dict()))
            try:
                with db.session() as c:
                    store.update_paper(c, pid, fields)
            except IntegrityViolation:
                flash("Another paper already has that course code, exam, season and year.", "error")
                return render_template("admin_edit.html", p=dict(p, **request.form.to_dict()))
            flash("Saved.", "ok")
            return redirect(url_for("admin"))
        return render_template("admin_edit.html", p=p)

    @app.post("/admin/paper/<int:pid>/delete")
    def admin_delete(pid):
        admin_required()
        check_csrf()
        with db.session() as c:
            store.delete_paper(c, pid)
        flash("Paper deleted.", "ok")
        return redirect(url_for("admin"))

    # ------------------------------------------------------------------ errors
    @app.errorhandler(404)
    def not_found(_e):
        return render_template("message.html", title="Page not found",
                               text="That page does not exist. Use the search on the home page to find a subject."), 404

    @app.errorhandler(413)
    def too_big(_e):
        return render_template("message.html", title="Files are too large",
                               text=f"Please keep the total under {cfg.MAX_UPLOAD_MB} MB. Fewer or smaller photos work best.",
                               back="/upload"), 413

    @app.errorhandler(403)
    def forbidden(_e):
        return render_template("message.html", title="That form must be sent from Sipna Papers",
                               text="Open the page on Sipna Papers itself and try again."), 403

    @app.errorhandler(405)
    @app.errorhandler(410)
    @app.errorhandler(429)
    def other_http(e):
        return render_template("message.html", title="That did not work",
                               text="Please go back, reload the page and try again in a minute."), getattr(e, "code", 400)

    @app.errorhandler(400)
    def bad_request(_e):
        return render_template("message.html", title="Something went wrong",
                               text="That request could not be processed. Go back, reload the page and try again."), 400

    def _detail(exc) -> str:
        """Only when SHOW_ERRORS=1 is set in the hosting settings: the cause, to help fix a bug."""
        if os.environ.get("SHOW_ERRORS") != "1" or exc is None:
            return ""
        return f" [{type(exc).__name__}: {str(exc)[:160]}]"

    @app.errorhandler(500)
    def server_error(e):
        original = getattr(e, "original_exception", e)
        app.logger.error("SERVER ERROR", exc_info=original)
        text = "Please try again in a minute. If it keeps happening, tell a club member." + _detail(original)
        try:
            return render_template("message.html", title="Something broke on our side", text=text), 500
        except Exception:
            app.logger.exception("The error page itself failed")
            from markupsafe import escape
            return ("<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
                    "<body style='font-family:sans-serif;padding:24px'><h2>Something broke on our side</h2>"
                    f"<p>{escape(text)}</p><p><a href='/'>Back to Sipna Papers</a></p>"), 500

    def warm_pages():
        """Build every browse page once after a start, so the first students get them instantly."""
        try:
            time.sleep(3)
            paths = ["/", "/search", "/upload"] + [f"/dept/{c}" for c in rules.BRANCH_NAMES if "-" not in c]
            paths += [f"/dept/{c}/sem/{n}" for c in rules.BRANCH_NAMES if c != "ASH" and c not in rules.HUB_ELECTIVES
                      for n in range(3, 9)] + ["/dept/ASH/term/winter", "/dept/ASH/term/summer"]
            client = app.test_client()
            for path in paths:
                client.get(path)
                time.sleep(0.15)             # stay gentle: the free server has very little CPU
        except Exception:
            app.logger.exception("Page warm-up failed")

    if cfg.DATABASE_URL:      # production only
        threading.Thread(target=warm_pages, daemon=True).start()

    return app


app = create_app() if os.environ.get("SIPNA_NO_AUTOAPP") != "1" else None

if __name__ == "__main__":
    # The debugger can run any code from the browser: only when FLASK_DEBUG=1 is set on purpose, never on the real site.
    (app or create_app()).run(debug=Config.DEBUG, port=int(os.environ.get("PORT", 5000)))
