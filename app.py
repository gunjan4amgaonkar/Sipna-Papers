"""Sipna Papers - find and share previous year question papers (MSE 1, MSE 2, ESE)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from types import SimpleNamespace

from flask import (Flask, Response, abort, flash, g, redirect, render_template, request, session,
                   url_for)
from werkzeug.middleware.proxy_fix import ProxyFix

import rules
import service
import store
from config import Config
from db import Database, IntegrityViolation
from seed import seed_if_needed

HERE = os.path.dirname(os.path.abspath(__file__))
CODE_RE = re.compile(r"^[A-Z0-9]{6,20}$")


def create_app(overrides: dict | None = None) -> Flask:
    cfg = SimpleNamespace(**{k: getattr(Config, k) for k in dir(Config) if k.isupper()})
    for k, v in (overrides or {}).items():
        setattr(cfg, k, v)

    app = Flask(__name__, static_folder=os.path.join(HERE, "static"), template_folder=os.path.join(HERE, "templates"))
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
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
    db = Database(cfg.DATABASE_URL, cfg.SQLITE_PATH)
    db.init_schema()
    if cfg.SEED_ON_START:
        seed_if_needed(db)
    app.extensions["db"] = db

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

    def admin_required():
        if not session.get("admin"):
            abort(redirect(url_for("admin_login")))

    @app.context_processor
    def inject():
        return {
            "EXAM_LABEL": rules.EXAM_LABEL, "SEASON_LABEL": rules.SEASON_LABEL, "EXAMS": rules.EXAMS,
            "SEASONS": rules.SEASONS, "BRANCHES": rules.BRANCHES, "BRANCH_NAMES": rules.BRANCH_NAMES,
            "semester_label": rules.semester_label, "year_title": store.year_title,
            "csrf_token": csrf_token, "is_admin": bool(session.get("admin")),
        }

    @app.after_request
    def headers(resp: Response):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["X-Frame-Options"] = "DENY"
        if resp.mimetype == "text/html":
            resp.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
            resp.headers["Cache-Control"] = "no-store" if request.path.startswith("/admin") else "no-cache"
        return resp

    # ------------------------------------------------------------------ public pages
    @app.get("/")
    def home():
        with db.session() as c:
            counts = store.branch_counts(c)
            latest = store.latest_papers(c, 6)
            total = store.total_papers(c)
        return render_template("home.html", counts=counts, latest=latest, total=total)

    @app.get("/search")
    def search():
        q = (request.args.get("q") or "").strip()[:80]
        with db.session() as c:
            rows = store.search_papers(c, q) if q else []
        return render_template("search.html", q=q, subjects=store.group_subjects(rows))

    @app.get("/dept/<code>")
    def dept(code):
        code = code.upper()
        if code not in rules.BRANCH_NAMES:
            abort(404)
        with db.session() as c:
            rows = store.branch_papers(c, code)
        subjects = store.group_subjects(rows)
        shown = list(store.semesters_for_branch(code))
        for s in subjects:
            if s["semester"] not in shown:
                shown.append(s["semester"])
        by_sem = [(sem, [s for s in subjects if s["semester"] == sem]) for sem in sorted(shown)]
        return render_template("dept.html", code=code, by_sem=by_sem, total=len(rows))

    @app.get("/subject/<code>")
    def subject(code):
        code = code.upper()
        if not CODE_RE.match(code):
            abort(404)
        with db.session() as c:
            rows = store.subject_papers(c, code)
        if not rows:
            abort(404)
        return render_template("subject.html", s=store.group_subjects(rows)[0])

    def _pdf(paper_id: int, download: bool):
        with db.session() as c:
            p = store.get_paper(c, paper_id)
            data = store.paper_file(c, paper_id) if p else None
        if not p or data is None:
            abort(404)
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

    @app.route("/upload", methods=["GET", "POST"])
    def upload():
        if request.method == "GET":
            branch = (request.args.get("branch") or "").upper()
            exam = (request.args.get("exam") or "").upper()
            return render_template("upload.html", sel_branch=branch if branch in rules.BRANCH_NAMES else "",
                                   sel_exam=exam if exam in rules.EXAM_LABEL else "")
        files = [(f.filename or "", f.read()) for f in request.files.getlist("files")]
        outcome = service.process_upload(db, cfg, files, (request.form.get("branch") or "").upper(),
                                         (request.form.get("exam") or "").upper(), ip_hash())
        return render_template("result.html", o=outcome)

    @app.get("/healthz")
    def healthz():
        if request.args.get("db"):
            with db.session() as c:
                c.one("SELECT 1 AS ok")
        return {"ok": True}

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

    # ------------------------------------------------------------------ admin
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        error = None
        if request.method == "POST":
            check_csrf()
            with db.session() as c:
                failures = store.count_events(c, "adminfail", 900, ip_hash())
                if failures >= 8:
                    error = "Too many wrong attempts. Wait 15 minutes and try again."
                elif cfg.ADMIN_PASSWORD and hmac.compare_digest(
                        request.form.get("password", "").encode(), cfg.ADMIN_PASSWORD.encode()):
                    session.clear()
                    session["admin"] = True
                    csrf_token()
                    return redirect(url_for("admin"))
                else:
                    store.log_event(c, ip_hash(), "adminfail")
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
            pending = store.list_pending(c)
            rows = store.search_papers(c, q, 300) if q else store.latest_papers(c, 60)
        for p in pending:
            try:
                p["meta"] = json.loads(p["meta_json"] or "{}")
            except ValueError:
                p["meta"] = {}
            p["fields"] = (p["meta"].get("fields") or {})
        return render_template("admin.html", pending=pending, papers=rows, q=q)

    @app.get("/admin/pending/<int:pid>/file")
    def admin_pending_file(pid):
        admin_required()
        with db.session() as c:
            data = store.pending_file(c, pid)
        if data is None:
            abort(404)
        return Response(data, mimetype="application/pdf", headers={"Content-Disposition": "inline"})

    @app.post("/admin/pending/<int:pid>/approve")
    def admin_approve(pid):
        admin_required()
        check_csrf()
        fields, error = service.validate_fields(request.form)
        if error:
            flash(error, "error")
            return redirect(url_for("admin"))
        try:
            with db.session() as c:
                row = store.pending_data_and_hash(c, pid)
                if not row:
                    flash("That upload was already handled.", "error")
                    return redirect(url_for("admin"))
                f = dict(fields, pages=row["pages"])
                store.insert_paper(c, f, bytes(row["data"]), row["file_hash"])
                store.delete_pending(c, pid)
        except IntegrityViolation:
            flash("A paper with the same course code, exam, season and year (or the same file) already exists. "
                  "Reject this upload instead.", "error")
            return redirect(url_for("admin"))
        flash(f"Approved: {fields['subject_name']} ({rules.EXAM_LABEL[fields['exam_type']]}).", "ok")
        return redirect(url_for("admin"))

    @app.post("/admin/pending/<int:pid>/reject")
    def admin_reject(pid):
        admin_required()
        check_csrf()
        with db.session() as c:
            store.delete_pending(c, pid)
        flash("Upload rejected and removed.", "ok")
        return redirect(url_for("admin"))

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

    @app.errorhandler(400)
    def bad_request(_e):
        return render_template("message.html", title="Something went wrong",
                               text="That request could not be processed. Go back, reload the page and try again."), 400

    @app.errorhandler(500)
    def server_error(_e):
        return render_template("message.html", title="Something broke on our side",
                               text="Please try again in a minute. If it keeps happening, tell a club member."), 500

    return app


app = create_app() if os.environ.get("SIPNA_NO_AUTOAPP") != "1" else None

if __name__ == "__main__":
    (app or create_app()).run(debug=True, port=int(os.environ.get("PORT", 5000)))
