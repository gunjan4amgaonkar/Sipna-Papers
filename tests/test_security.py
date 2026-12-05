"""Security checks: forged forms, team sign-in, AI quota, limits, headers, encrypted database, no debugger."""
import io
import os
import re
import sys
import threading
import time
import types
import unittest
from unittest import mock

import helpers
from helpers import Cfg, make_photo, temp_db

from app import create_app
import service
import store


class AppCase(unittest.TestCase):
    OVERRIDES = {}

    def setUp(self):
        _db, self.path = helpers.temp_db(seed=False)
        cfg = {"SQLITE_PATH": self.path, "SECRET_KEY": "s" * 40, "ADMIN_PASSWORD": "open-sesame",
               "GEMINI_API_KEY": "k", "SEED_ON_START": False}
        cfg.update(self.OVERRIDES)
        self.app = create_app(cfg)
        self.cfg = self.app.extensions["cfg"]
        self.c = self.app.test_client()

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def token(self, client=None):
        page = (client or self.c).get("/admin/login").get_data(as_text=True)
        return re.search(r'name="csrf" value="([^"]+)"', page).group(1)

    def sign_in(self, password="open-sesame", client=None, ip="10.0.0.1"):
        client = client or self.c
        return client.post("/admin/login", data={"csrf": self.token(client), "password": password},
                           environ_base={"REMOTE_ADDR": ip})


class ForgedForms(AppCase):
    def test_a_form_sent_by_another_website_is_refused(self):
        r = self.c.post("/upload", data={"files": [(io.BytesIO(b"x"), "a.jpg")]}, content_type="multipart/form-data",
                        headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)
        r = self.c.post("/timetable", data={}, headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)

    def test_forms_from_our_own_pages_still_work(self):
        r = self.c.post("/timetable", data={}, headers={"Sec-Fetch-Site": "same-origin"})
        self.assertEqual(r.status_code, 400)                       # reaches the page: "choose the PDF first"
        self.assertIn("Choose the time-table PDF first", r.get_data(as_text=True))
        self.assertEqual(self.c.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code, 200)   # links still open


class TeamSignIn(AppCase):
    def test_wrong_and_right_password(self):
        r = self.sign_in("nope")
        self.assertIn("Wrong password", r.get_data(as_text=True))
        self.assertEqual(self.c.get("/admin").status_code, 302)
        r = self.sign_in()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.c.get("/admin").status_code, 200)

    def test_a_hashed_password_works(self):
        from werkzeug.security import generate_password_hash
        self.cfg.ADMIN_PASSWORD = generate_password_hash("long passphrase 42")
        self.assertIn("Wrong password", self.sign_in(self.cfg.ADMIN_PASSWORD).get_data(as_text=True))   # the hash itself is no password
        self.assertEqual(self.sign_in("long passphrase 42").status_code, 302)
        self.assertEqual(self.c.get("/admin").status_code, 200)

    def test_changing_the_password_signs_everyone_out(self):
        self.sign_in()
        self.assertEqual(self.c.get("/admin").status_code, 200)
        self.cfg.ADMIN_PASSWORD = "a-new-password"
        self.assertEqual(self.c.get("/admin").status_code, 302)

    def test_a_sign_in_ends_after_its_hours(self):
        self.sign_in()
        with self.c.session_transaction() as s:
            s["admin_at"] = time.time() - (self.cfg.ADMIN_SESSION_HOURS * 3600 + 5)
        self.assertEqual(self.c.get("/admin").status_code, 302)

    def test_an_old_style_cookie_without_the_stamp_is_not_enough(self):
        with self.c.session_transaction() as s:
            s["admin"] = True
        self.assertEqual(self.c.get("/admin").status_code, 302)

    def test_too_many_wrong_passwords_lock_one_phone(self):
        for _ in range(8):
            self.sign_in("nope", ip="10.0.0.9")
        r = self.sign_in(ip="10.0.0.9")
        self.assertIn("Too many wrong attempts", r.get_data(as_text=True))
        self.assertEqual(self.sign_in(ip="10.0.0.10").status_code, 302)   # another phone is not locked

    def test_many_phones_guessing_together_lock_the_door_for_a_while(self):
        for i in range(40):
            self.sign_in("nope", client=self.app.test_client(), ip=f"10.1.0.{i}")
        r = self.sign_in(client=self.app.test_client(), ip="10.2.0.1")
        self.assertIn("Too many wrong attempts", r.get_data(as_text=True))

    def test_no_team_password_means_no_team_area(self):
        self.cfg.ADMIN_PASSWORD = ""
        self.assertEqual(self.c.get("/admin/login").status_code, 404)
        self.assertEqual(self.c.get("/admin").status_code, 404)


class HealthPage(AppCase):
    OVERRIDES = {"HEALTH_TOKEN": "t0ken-for-tests"}

    def test_the_basic_check_stays_public(self):
        r = self.c.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["ok"])

    def test_ai_test_calls_and_timings_need_the_team_or_the_token(self):
        with mock.patch("ai.diagnose", return_value={"ok": True}) as diag:
            self.assertEqual(self.c.get("/healthz?ai=1").status_code, 404)
            self.assertEqual(self.c.get("/healthz?ai=1&token=wrong").status_code, 404)
            self.assertEqual(self.c.get("/healthz?timing=1").status_code, 404)
            self.assertEqual(diag.call_count, 0)
            self.assertEqual(self.c.get("/healthz?ai=1&token=t0ken-for-tests").status_code, 200)
            self.sign_in()
            self.assertEqual(self.c.get("/healthz?ai=1").status_code, 200)
            self.assertEqual(diag.call_count, 2)


class Headers(AppCase):
    def test_safety_headers_on_every_page(self):
        r = self.c.get("/")
        for name in ("Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy",
                     "Permissions-Policy", "Cross-Origin-Opener-Policy"):
            self.assertIn(name, r.headers, name)
        self.assertNotIn("Strict-Transport-Security", r.headers)          # plain http (testing): no HSTS
        self.assertNotIn("Access-Control-Allow-Origin", r.headers)        # no other website may read our pages

    def test_https_turns_on_strict_transport_security(self):
        r = self.c.get("/", headers={"X-Forwarded-Proto": "https"})
        self.assertEqual(r.headers.get("Strict-Transport-Security"), "max-age=31536000")


class SearchLimit(AppCase):
    OVERRIDES = {"SEARCHES_PER_MINUTE_PER_IP": 3}

    def test_a_flood_of_new_searches_is_slowed_down(self):
        codes = [self.c.get(f"/search?q=word{i}").status_code for i in range(5)]
        self.assertEqual(codes[:3], [200, 200, 200])
        self.assertEqual(codes[4], 429)


class UploadFlood(AppCase):
    OVERRIDES = {"ASYNC_UPLOADS": True}

    def post(self):
        return self.c.post("/upload", data={"files": [(io.BytesIO(make_photo(seed=5)), "p.jpg")]},
                           content_type="multipart/form-data")

    def test_over_the_limit_is_refused_before_any_work_starts(self):
        self.cfg.UPLOADS_PER_HOUR_PER_IP = 0
        with mock.patch.object(service, "process_many") as work:
            r = self.post()
        self.assertIn("Too many uploads", r.get_data(as_text=True))
        work.assert_not_called()

    def test_only_a_few_uploads_wait_in_the_background(self):
        release = threading.Event()

        def slow(*a, **k):
            if threading.current_thread() is not threading.main_thread():
                release.wait(10)                 # a background job: keeps its slot until released
            return service.Outcome("rejected", "Done", "test")
        try:
            with mock.patch.object(service, "process_many", side_effect=slow):
                first = [self.post().status_code for _ in range(4)]
                fifth = self.post()
        finally:
            release.set()
        self.assertEqual(first, [303] * 4)
        self.assertEqual(fifth.status_code, 200)      # done right in the request instead of queueing more memory


class AIQuota(AppCase):
    def test_photo_pre_reads_stop_at_the_daily_ai_limit(self):
        self.cfg.AI_CALLS_PER_DAY = 0
        with mock.patch("ai.prefetch_page") as read:
            r = self.c.post("/upload/precheck", data={"file": (io.BytesIO(make_photo(seed=9)), "a.jpg")},
                            content_type="multipart/form-data")
            time.sleep(0.3)
        self.assertEqual(r.status_code, 204)
        read.assert_not_called()


class HandFiledCheckQuota(unittest.TestCase):
    FORM = {"year": "2", "branch": "IT", "exam_type": "MSE1", "season": "WINTER", "exam_year": "2026",
            "subject_name": "Computer Architecture & Organization", "group": "", "kind": ""}

    def setUp(self):
        self.db, self.path = temp_db(seed=False)

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def ai_events(self):
        with self.db.session() as c:
            return store.count_events(c, "ai", 86400)

    def test_the_background_check_counts_against_the_daily_limit(self):
        out, check = service.quick_add(self.db, Cfg(), [("p.jpg", make_photo(seed=501))], "ip", self.FORM)
        self.assertEqual(out.kind, "published")
        self.assertIsNotNone(check)
        self.assertEqual(self.ai_events(), 1)

    def test_no_check_when_the_daily_limit_is_used_up(self):
        out, check = service.quick_add(self.db, Cfg(AI_CALLS_PER_DAY=0), [("p.jpg", make_photo(seed=502))], "ip", self.FORM)
        self.assertEqual(out.kind, "published")          # the paper is still filed from the student's details
        self.assertIsNone(check)
        self.assertEqual(self.ai_events(), 0)


class EncryptedDatabase(unittest.TestCase):
    def fake_psycopg(self):
        def parse(url):
            m = re.match(r"postgres(?:ql)?://(?:[^@/]*@)?([^/:?]*)[^?]*(?:\?(.*))?$", url)
            info = {"host": m.group(1)}
            for part in (m.group(2) or "").split("&"):
                if "=" in part:
                    k, v = part.split("=", 1)
                    info[k] = v
            return info
        conninfo = types.SimpleNamespace(conninfo_to_dict=parse)
        pkg = types.ModuleType("psycopg")
        pkg.conninfo = conninfo
        return {"psycopg": pkg, "psycopg.conninfo": conninfo}

    def test_a_hosted_database_is_always_reached_encrypted(self):
        import db
        with mock.patch.dict(sys.modules, self.fake_psycopg()):
            self.assertEqual(db.ssl_options("postgresql://u:p@ep-x.aws.neon.tech/neondb"), {"sslmode": "require"})
            self.assertEqual(db.ssl_options("postgresql://u:p@ep-x.aws.neon.tech/neondb?sslmode=verify-full"), {})
            self.assertEqual(db.ssl_options("postgresql://u:p@localhost/test"), {})


class NoDebugger(unittest.TestCase):
    def test_debug_is_off_unless_asked_for(self):
        import config
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FLASK_DEBUG", None)
            self.assertFalse(config._flag("FLASK_DEBUG", False))
        src = open(os.path.join(os.path.dirname(__file__), "..", "app.py"), encoding="utf-8").read()
        self.assertNotIn("debug=True", src)


class SearchBoxEscaping(unittest.TestCase):
    def test_the_dropdown_escapes_quotes_too(self):
        js = open(os.path.join(os.path.dirname(__file__), "..", "static", "js", "suggest.js"), encoding="utf-8").read()
        self.assertIn('&quot;', js)


if __name__ == "__main__":
    unittest.main()
