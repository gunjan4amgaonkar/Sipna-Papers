import io
import os
import re
import unittest
import zlib
from unittest import mock

import helpers
from helpers import good_meta, make_photo

from app import create_app



def dept_all(client, code):
    """Department landing page plus every semester (or First-year term) page, as one string."""
    out = client.get(f"/dept/{code}").get_data(as_text=True)
    pages = ["term/winter", "term/summer"] if code == "ASH" else [f"sem/{n}" for n in range(3, 9)]
    for p in pages:
        out += client.get(f"/dept/{code}/{p}").get_data(as_text=True)
    return out


class WebCase(unittest.TestCase):
    def setUp(self):
        _db, self.path = helpers.temp_db(seed=False)
        self.app = create_app({"SQLITE_PATH": self.path, "SECRET_KEY": "s" * 40, "ADMIN_PASSWORD": "open-sesame",
                               "GEMINI_API_KEY": "k", "SEED_ON_START": False})
        self.c = self.app.test_client()

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def upload(self, meta=None, error=None, photo=None, client=None):
        photo = photo or make_photo(seed=zlib.crc32(str(meta).encode()) % 150)
        fake = mock.patch("ai.extract", side_effect=error) if error else mock.patch("ai.extract", return_value=meta)
        with fake:
            return (client or self.c).post("/upload", data={"files": [(io.BytesIO(photo), "paper.jpg")]},
                                           content_type="multipart/form-data")

    def login(self, client=None):
        client = client or self.c
        page = client.get("/admin/login").get_data(as_text=True)
        token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        r = client.post("/admin/login", data={"csrf": token, "password": "open-sesame"})
        self.assertEqual(r.status_code, 302)
        return client

    def csrf(self, client=None):
        page = (client or self.c).get("/admin").get_data(as_text=True)
        return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


class Browse(WebCase):
    def test_all_pages_render(self):
        for path in ["/", "/search", "/search?q=data", "/dept/IT", "/dept/CSE", "/dept/ENTC", "/dept/CIVIL", "/dept/MECH",
                     "/dept/AIDS", "/dept/ASH", "/dept/it", "/subject/BTITPC03IT3T", "/upload", "/offline", "/healthz",
                     "/healthz?db=1", "/manifest.webmanifest", "/sw.js", "/static/css/app.css", "/static/js/app.js"]:
            r = self.c.get(path)
            self.assertEqual(r.status_code, 200 if "subject" not in path else 404, path)  # library starts empty

    def test_every_department_page_has_the_empty_message_when_it_has_no_papers(self):
        for code in ["CSE", "ENTC", "CIVIL", "MECH", "AIDS", "IT"]:
            html = dept_all(self.c, code)
            self.assertIn("Nothing here yet", html, code)
            for sem in ("Semester III", "Semester IV", "Semester VIII"):
                self.assertIn(sem, html, code)
        html = dept_all(self.c, "ASH")
        self.assertIn("Chemistry Group", html)
        self.assertIn("Physics Group", html)
        self.assertNotIn("Semester I<", html)
        self.assertNotIn("Semester II<", html)
        self.assertNotIn("Semester III<", html)
        self.assertIn("Winter", html)
        self.assertIn("Summer", html)

    def test_first_year_page_is_winter_and_summer_each_with_both_groups(self):
        from db import Database
        import store
        db = self.app.extensions["db"]
        rows = [
            ("BTALBS02SH1T", "Engineering Chemistry", 1, "WINTER", 2025),
            ("BTALBS02SH1T", "Engineering Chemistry", 1, "SUMMER", 2026),
            ("BTALBS04SH2T", "Engineering Physics", 2, "WINTER", 2025),
        ]
        with db.session() as c:
            for i, (code, name, grp, season, year) in enumerate(rows):
                store.insert_paper(c, {"branch": "ASH", "semester": grp, "subject_code": code, "subject_name": name,
                                       "exam_type": "MSE1", "season": season, "exam_year": year, "pages": 1},
                                   b"%PDF-1.4 x", f"hash{i}")
        winter = self.c.get("/dept/ASH/term/winter").get_data(as_text=True)
        summer = self.c.get("/dept/ASH/term/summer").get_data(as_text=True)
        html = winter + summer
        # Winter has the chemistry paper and the physics paper; Summer only the chemistry one.
        self.assertIn("Engineering Chemistry", winter)
        self.assertIn("Engineering Physics", winter)
        self.assertIn("Engineering Chemistry", summer)
        self.assertNotIn("Engineering Physics", summer)
        self.assertIn("Chemistry Group", summer)
        self.assertIn("Physics Group", summer)
        self.assertIn("Physics Group Summer papers are not uploaded yet", summer)
        self.assertNotIn("Semester I<", html)

    def test_upper_year_pages_are_unchanged(self):
        html = self.c.get("/dept/IT").get_data(as_text=True)
        self.assertNotIn('id="term-winter"', html)
        self.assertIn('href="/dept/IT/sem/3"', html)             # semesters are links to their own pages
        self.assertNotIn('href="#sem3"', html)
        self.assertIn("Semester III", html)

    def test_unknown_things_are_404_not_500(self):
        for path in ["/dept/NOPE", "/subject/ZZZZZZZZ", "/subject/a", "/paper/999/view", "/paper/999/download", "/nope",
                     "/subject/%27%3B%20DROP%20TABLE%20papers%3B--"]:
            self.assertEqual(self.c.get(path).status_code, 404, path)

    def test_security_headers(self):
        r = self.c.get("/")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")

    def test_no_inline_script_or_style_that_the_csp_would_block(self):
        for path in ["/", "/dept/IT", "/upload", "/search?q=x", "/admin/login"]:
            html = self.c.get(path).get_data(as_text=True)
            self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)", path)
            self.assertNotRegex(html, r'\sstyle="', path)
            self.assertNotRegex(html, r"\sonclick=|\sonsubmit=", path)

    def test_search_is_safe_with_odd_input(self):
        for q in ["%", "_", "'; DROP TABLE papers; --", "<script>alert(1)</script>", "a" * 500, "\\", "   ", "% %"]:
            r = self.c.get("/search", query_string={"q": q})
            self.assertEqual(r.status_code, 200, q)
            self.assertNotIn("<script>alert(1)</script>", r.get_data(as_text=True))

    def test_too_big_upload_is_a_friendly_error(self):
        self.app.config["MAX_CONTENT_LENGTH"] = 1000
        r = self.c.post("/upload", data={"files": [(io.BytesIO(b"x" * 5000), "a.jpg")]},
                        content_type="multipart/form-data")
        self.assertEqual(r.status_code, 413)
        self.assertIn("too large", r.get_data(as_text=True))


class Library(WebCase):
    """Uses the real starter papers."""

    def setUp(self):
        super().setUp()
        from seed import seed_if_needed
        seed_if_needed(self.app.extensions["db"], log=lambda *_: None)

    def test_starter_papers_show_up_everywhere(self):
        home = self.c.get("/").get_data(as_text=True)
        self.assertIn("16 papers", home)         # IT
        self.assertIn("2 papers", home)          # AIDS
        self.assertIn("Coming soon", home)       # CSE etc.
        it = dept_all(self.c, "IT")
        for name in ["Computer Architecture", "Data Structures", "Object Oriented", "Discrete Structures",
                     "Management Information System", "Soft Skills and Presentation Skills"]:
            self.assertIn(name, it)
        self.assertNotIn("OE-I", it)
        self.assertIn("slot-off", it)   # Discrete Structures has no MSE 1 / ESE
        aids = dept_all(self.c, "AIDS")
        self.assertIn("Fundamentals of Artificial Intelligence", aids)

    def test_search_by_name_exam_and_season_but_not_by_code(self):
        get = lambda q: self.c.get("/search", query_string={"q": q}).get_data(as_text=True)
        self.assertIn("Data Structures", get("data struct"))
        self.assertIn("Discrete", get("discrete"))
        self.assertIn("Fundamentals of Artificial", get("artificial"))
        self.assertIn("Nothing found", get("zzzzzz"))
        # exam + season typed together with the name, in any order and spelling
        self.assertIn("Discrete", get("discrete mse2 winter"))
        self.assertIn("Discrete", get("mse 2 discrete"))
        self.assertIn("Discrete", get("discrete mid sem 2"))
        self.assertIn("Nothing found", get("discrete mse1"))
        self.assertIn("Nothing found", get("discrete summer"))
        self.assertIn("Object Oriented", get("oop ese"))          # initials work
        self.assertIn("Object Oriented", get("oop mse1"))
        self.assertIn("Nothing found", get("object oriented mse1 summer"))   # only winter papers exist
        # just an exam lists every paper of that exam
        self.assertIn("Soft Skills", get("mse1"))
        # course codes are not searched
        self.assertIn("Nothing found", get("btitpc03it3t"))

    def test_subject_page_lists_each_exam(self):
        html = self.c.get("/subject/BTITPC02IT3T").get_data(as_text=True)   # Discrete Structures: MSE 2 only
        self.assertIn("MSE 1 isn’t here yet", html)
        self.assertIn("ESE isn’t here yet", html)
        self.assertIn("Winter 2026", html)
        html = self.c.get("/subject/BTITPC03IT3T").get_data(as_text=True)
        self.assertNotIn("isn’t here yet", html)

    def test_every_paper_opens_as_a_real_pdf(self):
        with self.app.extensions["db"].session() as c:
            ids = [r["id"] for r in c.run("SELECT id FROM papers")]
        self.assertEqual(len(ids), 18)
        for i in ids:
            r = self.c.get(f"/paper/{i}/view")
            self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"), i)
            self.assertTrue(r.data.startswith(b"%PDF-"))
            self.assertIn("inline", r.headers["Content-Disposition"])
            r = self.c.get(f"/paper/{i}/download")
            self.assertIn("attachment", r.headers["Content-Disposition"])
            self.assertRegex(r.headers["Content-Disposition"], r'filename="BT[A-Z0-9]+_(MSE1|MSE2|ESE)_Winter2026\.pdf"')

    def test_upload_page_has_the_file_and_only_optional_details(self):
        html = self.c.get("/upload").get_data(as_text=True)
        self.assertIn('name="files"', html)
        self.assertIn('name="branch"', html)
        self.assertNotRegex(html, r'name="(branch|year|exam_type)"[^>]*required')
        self.assertNotIn("college", html.lower().split("<main", 1)[1].split("</main>", 1)[0])

    def test_upload_flow_through_the_website(self):
        meta = good_meta(code="BTITPC02IT3T", name="Discrete Structures & Graph Theory", exam="ESE (W-2026)", term="ESE (W-2026)")
        r = self.upload(meta)
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Paper added", html)
        self.assertNotIn("not uploaded yet</strong> Have it? Upload it so the next student finds it here.</p>\n      <a class=\"btn-small\" href=\"/upload?branch=IT&amp;exam=ESE", html)
        self.assertIn("Winter 2026", self.c.get("/subject/BTITPC02IT3T").get_data(as_text=True))
        # same paper again (different photo): rejected and points to it
        r = self.upload(meta, photo=make_photo("again", seed=140))
        self.assertIn("Already in the app", r.get_data(as_text=True))
        # an MSE 1 paper is filed under MSE 1 by itself, nobody picks the exam
        r = self.upload(good_meta(code="BTITPC02IT3T", name="Discrete Structures & Graph Theory", exam="MSE-I",
                                  term="SY-BTECH(SEM-III) MSE-I W-26 WINTER - 2026"))
        self.assertIn("Paper added", r.get_data(as_text=True))
        # another college's paper: a plain message that does not say why
        r = self.upload(good_meta(code="BTITPC03IT3T", name="Data Structures & Algorithm", college_text="IIT Bombay"),
                        photo=make_photo("iit", seed=141))
        self.assertIn("This photograph is not valid.", r.get_data(as_text=True))

    def test_upload_with_no_file_or_bad_file(self):
        r = self.c.post("/upload", data={}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200)
        self.assertIn("choose a file", r.get_data(as_text=True))
        r = self.c.post("/upload", data={"files": [(io.BytesIO(b"hello"), "a.pdf")]},
                        content_type="multipart/form-data")
        self.assertIn("could not use that file", r.get_data(as_text=True))


class Admin(WebCase):
    def setUp(self):
        super().setUp()
        from seed import seed_if_needed
        seed_if_needed(self.app.extensions["db"], log=lambda *_: None)

    def test_admin_requires_login_for_everything(self):
        for method, path in [("get", "/admin"), ("get", "/admin/paper/1/edit"), ("post", "/admin/paper/1/edit"),
                             ("post", "/admin/paper/1/delete")]:
            r = getattr(self.c, method)(path)
            self.assertEqual(r.status_code, 302, path)
            self.assertIn("/admin/login", r.headers["Location"])

    def test_wrong_password_and_lockout(self):
        page = self.c.get("/admin/login").get_data(as_text=True)
        token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        for _ in range(8):
            r = self.c.post("/admin/login", data={"csrf": token, "password": "nope"})
            self.assertIn("Wrong password", r.get_data(as_text=True))
        r = self.c.post("/admin/login", data={"csrf": token, "password": "open-sesame"})
        self.assertIn("Too many wrong attempts", r.get_data(as_text=True))

    def test_login_without_csrf_is_refused(self):
        self.assertEqual(self.c.post("/admin/login", data={"password": "open-sesame"}).status_code, 400)

    def test_admin_actions_need_csrf(self):
        self.login()
        self.assertEqual(self.c.post("/admin/paper/1/delete").status_code, 400)
        self.assertEqual(self.c.post("/admin/paper/1/delete", data={"csrf": "wrong"}).status_code, 400)
        self.assertEqual(self.c.post("/admin/logout").status_code, 400)

    def test_there_is_no_review_queue_and_no_public_link_to_the_team_area(self):
        r = self.upload(error=__import__("ai").AIUnavailable("quota"))
        self.assertIn("Tell us about this paper", r.get_data(as_text=True))
        self.assertNotIn("Team sign-in", self.c.get("/").get_data(as_text=True))
        self.assertNotIn("/admin", self.c.get("/upload").get_data(as_text=True))
        self.login()
        self.assertNotIn("Waiting for a check", self.c.get("/admin").get_data(as_text=True))
        for path in ("/admin/pending/1/file", "/admin/pending/1/approve", "/admin/pending/1/reject"):
            self.assertEqual(self.c.post(path, data={"csrf": self.csrf()}).status_code, 404, path)

    def test_edit_and_delete_a_published_paper(self):
        self.login()
        with self.app.extensions["db"].session() as c:
            p = c.one("SELECT id FROM papers WHERE subject_code = 'BTITPC07IT3T' AND exam_type = 'ESE'")
        pid = p["id"]
        self.assertEqual(self.c.get(f"/admin/paper/{pid}/edit").status_code, 200)
        form = {"csrf": self.csrf(), "branch": "IT", "exam_type": "ESE", "season": "SUMMER", "exam_year": "2027",
                "subject_code": "BTITPC07IT3T", "subject_name": "Computer Architecture & Organization", "semester": "3"}
        r = self.c.post(f"/admin/paper/{pid}/edit", data=form, follow_redirects=True)
        self.assertIn("Saved", r.get_data(as_text=True))
        self.assertIn("Summer 2027", self.c.get("/subject/BTITPC07IT3T").get_data(as_text=True))
        # editing into a clash with another paper is refused, nothing changes
        clash = dict(form, exam_type="MSE2", season="WINTER", exam_year="2026")
        r = self.c.post(f"/admin/paper/{pid}/edit", data=clash)
        self.assertIn("already has that", r.get_data(as_text=True))
        # invalid values refused
        r = self.c.post(f"/admin/paper/{pid}/edit", data=dict(form, semester="12"))
        self.assertIn("between 1 and 8", r.get_data(as_text=True))
        # delete
        r = self.c.post(f"/admin/paper/{pid}/delete", data={"csrf": self.csrf()}, follow_redirects=True)
        self.assertIn("Paper deleted", r.get_data(as_text=True))
        self.assertEqual(self.c.get(f"/paper/{pid}/view").status_code, 404)
        with self.app.extensions["db"].session() as c:
            self.assertIsNone(c.one("SELECT 1 AS x FROM paper_files WHERE paper_id = ?", (pid,)))

    def test_admin_search_and_logout(self):
        self.login()
        self.assertIn("Computer Architecture", self.c.get("/admin?q=architecture").get_data(as_text=True))
        r = self.c.post("/admin/logout", data={"csrf": self.csrf()})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.c.get("/admin").status_code, 302)

    def test_no_admin_password_means_nobody_gets_in(self):
        app = create_app({"SQLITE_PATH": self.path, "SECRET_KEY": "s" * 40, "ADMIN_PASSWORD": "", "SEED_ON_START": False})
        c = app.test_client()
        self.assertEqual(c.get("/admin/login").status_code, 404)     # the team area does not exist without a password
        self.assertEqual(c.post("/admin/login", data={"password": ""}).status_code, 404)
        self.assertEqual(c.get("/admin").status_code, 404)
        self.assertEqual(c.get("/").status_code, 200)


class Startup(unittest.TestCase):
    def test_production_without_secret_key_refuses_to_start(self):
        with self.assertRaises(RuntimeError):
            create_app({"DATABASE_URL": "postgresql://u:p@localhost/db", "SECRET_KEY": "", "DEBUG": False})


if __name__ == "__main__":
    unittest.main()


class ManualForm(WebCase):
    def test_unreadable_paper_shows_the_form_and_the_details_publish_it(self):
        page = self.upload(error=__import__("ai").AIUnavailable("quota")).get_data(as_text=True)
        self.assertIn("Which year is the paper for?", page)
        token = re.search(r'name="token" value="([^"]+)"', page).group(1)
        r = self.c.post("/upload/details", data={"token": token, "year": "2", "branch": "IT", "exam_type": "MSE1",
                                                 "season": "WINTER", "exam_year": "2026",
                                                 "subject_name": "Object Oriented Programming"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("is now available", r.get_data(as_text=True))
        self.assertIn("Object Oriented Programming", self.c.get("/search?q=oop").get_data(as_text=True))

    def test_mistakes_show_the_form_again_with_the_message(self):
        page = self.upload(error=__import__("ai").AIUnavailable("quota")).get_data(as_text=True)
        token = re.search(r'name="token" value="([^"]+)"', page).group(1)
        r = self.c.post("/upload/details", data={"token": token, "year": "1", "branch": "IT", "exam_type": "MSE1",
                                                 "season": "WINTER", "exam_year": "2026", "subject_name": "Physics"})
        html = r.get_data(as_text=True)
        self.assertIn("First year papers belong to", html)
        self.assertIn("Which year is the paper for?", html)

    def test_choices_made_on_the_upload_page_are_kept_when_the_paper_cannot_be_read(self):
        self.assertIn("Optional: add the details yourself", self.c.get("/upload").get_data(as_text=True))
        with mock.patch("ai.extract", side_effect=__import__("ai").AIUnavailable("quota")):
            r = self.c.post("/upload", data={"files": [(io.BytesIO(make_photo(seed=5)), "p.jpg")],
                                             "year": "2", "branch": "IT", "exam_type": "MSE2"},
                            content_type="multipart/form-data")
        html = r.get_data(as_text=True)
        self.assertIn('<option value="IT" selected>', html)
        self.assertIn('<option value="MSE2" selected>', html)
        self.assertIn('<option value="2" selected>', html)


class BundleWeb(WebCase):
    def test_long_file_with_papers_shows_each_one_and_a_details_link(self):
        def paper(start, exam, **kw):
            return {"start_page": start, **good_meta(exam=exam, term=f"SY-BTECH(SEM-III) {exam} W-26 WINTER - 2026", **kw)}
        papers = [paper(1, "MSE-I"), paper(3, "MSE-II", course_code=None, course_name=None), paper(5, "ESE")]
        files = [(io.BytesIO(make_photo(seed=i + 5)), f"p{i}.jpg") for i in range(6)]
        with mock.patch("ai.extract_many", return_value={"papers": papers}):
            r = self.c.post("/upload", data={"files": files}, content_type="multipart/form-data")
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(html.count("Added:"), 2)
        link = re.search(r'href="(/upload/details/[^"]+)"', html).group(1)
        page = self.c.get(link)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Tell us about this paper", page.get_data(as_text=True))
        self.assertEqual(self.c.get("/upload/details/nothing-here").status_code, 410)


class AsyncUpload(unittest.TestCase):
    """The real site reads long files in the background; the student's page waits and refreshes itself."""

    def setUp(self):
        _db, self.path = helpers.temp_db(seed=False)
        self.app = create_app({"SQLITE_PATH": self.path, "SECRET_KEY": "s" * 40, "GEMINI_API_KEY": "k",
                               "SEED_ON_START": False, "ASYNC_UPLOADS": True})
        self.c = self.app.test_client()

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def wait_for_result(self, location):
        import time
        for _ in range(100):
            r = self.c.get(location)
            html = r.get_data(as_text=True)
            if "loader-card" not in html:
                return r, html
            time.sleep(0.05)
        self.fail("the background job never finished")

    def test_upload_returns_at_once_then_shows_the_papers(self):
        def paper(start, exam):
            return {"page": start, "starts_paper": True,
                    **good_meta(exam=exam, term=f"SY-BTECH(SEM-III) {exam} W-26 WINTER - 2026")}
        pages = [paper(1, "MSE-I"), {"page": 2, "starts_paper": False}, paper(3, "MSE-II"),
                 {"page": 4, "starts_paper": False}, paper(5, "ESE"), {"page": 6, "starts_paper": False}]
        files = [(io.BytesIO(make_photo(seed=i + 3)), f"p{i}.jpg") for i in range(6)]
        with mock.patch("ai.extract_many", return_value={"pages": pages}):
            r = self.c.post("/upload", data={"files": files}, content_type="multipart/form-data")
            self.assertEqual(r.status_code, 303)
            location = r.headers["Location"]
            self.assertIn("/upload/job/", location)
            r, html = self.wait_for_result(location)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(html.count("Added:"), 3, html)
        self.assertNotIn("KB received", html)   # the makers' timing line is never shown to students

    def test_waiting_page_refreshes_itself_and_unknown_jobs_are_gone(self):
        import app as app_module
        jid = "0000000001" + "a" * 24
        with self.app.extensions["db"].session() as c:
            import json, time, store
            store.set_state(c, f"job:{jid}", json.dumps({"state": "working", "t": int(time.time()), "prefill": {}}))
        page = self.c.get(f"/upload/job/{jid}").get_data(as_text=True)
        self.assertIn('http-equiv="refresh"', page)
        self.assertEqual(self.c.get("/upload/job/0000000002" + "b" * 24).status_code, 410)
        self.assertEqual(self.c.get("/upload/job/not-a-job").status_code, 404)

    def test_a_job_that_never_finishes_is_reported_as_failed(self):
        jid = "0000000003" + "c" * 24
        with self.app.extensions["db"].session() as c:
            import json, store
            store.set_state(c, f"job:{jid}", json.dumps({"state": "working", "t": 1, "prefill": {}}))
        html = self.c.get(f"/upload/job/{jid}").get_data(as_text=True)
        self.assertIn("Please try again", html)
        self.assertNotIn("loader-card", html)

    def test_unreadable_single_photo_still_asks_for_details_through_the_job_page(self):
        import time
        real_sleep = time.sleep
        with mock.patch("ai.extract", side_effect=__import__("ai").AIUnavailable("down")), \
                mock.patch("time.sleep", lambda s: real_sleep(0.01 if s >= 1 else s)):    # skip the long retry pauses
            r = self.c.post("/upload", data={"files": [(io.BytesIO(make_photo(seed=9)), "p.jpg")], "year": "2"},
                            content_type="multipart/form-data")
            r, html = self.wait_for_result(r.headers["Location"])
        self.assertIn("Tell us about this paper", html)


class ElectiveSections(WebCase):
    def add(self, code, name, branch, semester, exam="MSE1"):
        import store
        with self.app.extensions["db"].session() as c:
            store.insert_paper(c, {"branch": branch, "semester": semester, "subject_code": code, "subject_name": name,
                                   "exam_type": exam, "season": "WINTER", "exam_year": 2026, "pages": 1},
                               b"%PDF-1.4 x", f"h{code}{exam}")

    def test_oe_is_one_list_with_semesters_three_to_eight_and_no_departments(self):
        html = self.c.get("/dept/OE").get_data(as_text=True)
        self.assertIn("Open Electives (OE)", html)
        self.assertNotIn("/dept/OE-", html)
        for sem in range(3, 9):
            self.assertIn(f"/dept/OE/sem/{sem}", html)
        self.assertEqual(self.c.get("/dept/OE-IT").status_code, 302)        # old per-department links
        self.assertEqual(self.c.get("/dept/OE-IT/sem/5").status_code, 302)
        self.assertEqual(self.c.get("/dept/OE/sem/9").status_code, 404)

    def test_department_pages_show_semesters_three_to_eight_only(self):
        for sec in ("OE", "oe", "MDM"):
            html = self.c.get(f"/dept/{sec}").get_data(as_text=True)
            for sem in ("Semester III", "Semester VIII"):
                self.assertIn(sem, html)
            self.assertNotIn("Chemistry Group", html)
        self.assertEqual(self.c.get("/dept/OE-XYZ").status_code, 302)       # goes to the OE list, which has no such page

    def test_mdm_has_no_departments_but_lists_its_subjects_per_semester(self):
        landing = self.c.get("/dept/MDM").get_data(as_text=True)
        self.assertNotIn("/dept/MDM-", landing)
        self.assertIn("/dept/MDM/sem/3", landing)
        sem3 = self.c.get("/dept/MDM/sem/3").get_data(as_text=True)
        for name in ("Web Security and Mobile Security", "Data Structure", "Programming with Python"):
            self.assertIn(name, sem3)
        self.assertEqual(sem3.count('not uploaded yet"'), 11 * 3)               # MSE 1, MSE 2, ESE for each subject
        self.assertIn("Operating System", self.c.get("/dept/MDM/sem/4").get_data(as_text=True))
        self.assertNotIn("Operating System", sem3)
        self.assertEqual(self.c.get("/dept/MDM-IT").status_code, 302)  # old links go to the MDM page
        self.assertEqual(self.c.get("/dept/MDM/sem/9").status_code, 404)

    def test_an_mdm_paper_fills_its_listed_subject_instead_of_adding_another(self):
        self.add("BTALMD11AD3T", "Fundamentals of Artificial Intelligence", "MDM", 3)
        sem3 = self.c.get("/dept/MDM/sem/3").get_data(as_text=True)
        self.assertEqual(sem3.count("Fundamentals of Artificial Intelligence"), 1)
        self.assertIn("slot-on", sem3)
        self.assertEqual(sem3.count('not uploaded yet"'), 10 * 3 + 2)

    def test_existing_oe_and_mdm_papers_move_to_their_section(self):
        import store
        self.add("BTALOE03IT3T", "Soft Skills and Presentation Skills", "IT", 3)
        self.add("BTALMD11AD3T", "Fundamentals of Artificial Intelligence", "AIDS", 3)
        self.add("BTITPC07IT3T", "Computer Architecture & Organization", "IT", 3)
        with self.app.extensions["db"].session() as c:
            self.assertEqual(store.regroup_electives(c), 3)
            self.assertEqual(store.regroup_electives(c), 0)            # nothing left to move: safe on every start
        it = dept_all(self.c, "IT")
        self.assertIn("Computer Architecture", it)
        self.assertNotIn("Soft Skills", it)
        oe_it = dept_all(self.c, "OE")
        self.assertIn("Soft Skills and Presentation Skills", oe_it)
        self.assertNotIn("Fundamentals of Artificial", oe_it)
        mdm = self.c.get("/dept/MDM/sem/3").get_data(as_text=True)
        self.assertIn("slot-on", mdm)
        self.assertIn("<b>1</b> paper", self.c.get("/dept/OE").get_data(as_text=True))
        self.assertEqual(self.c.get("/subject/BTALOE03IT3T").status_code, 200)

    def test_home_page_has_a_tile_for_each_section(self):
        html = self.c.get("/").get_data(as_text=True)
        self.assertIn('href="/dept/OE"', html)
        self.assertIn('href="/dept/MDM"', html)
        self.assertIn("Semester 3 to 8", html)

    def test_uploaded_electives_land_in_their_section(self):
        meta = good_meta(code="BTALOE03IT3T", name="Soft Skills and Presentation Skills", exam="MSE-I",
                         term="SY-BTECH(SEM-III) MSE-I W-26 WINTER - 2026", branch_text="CIVIL")
        r = self.upload(meta)
        self.assertIn("Open Electives (OE)", r.get_data(as_text=True))
        self.assertIn("Soft Skills", dept_all(self.c, "OE"))


class NoReportButton(WebCase):
    def test_papers_have_no_wrong_or_unreadable_button(self):
        import store
        with self.app.extensions["db"].session() as c:
            pid = store.insert_paper(c, {"branch": "IT", "semester": 3, "subject_code": "BTITPC07IT3T",
                                         "subject_name": "Computer Architecture", "exam_type": "MSE1",
                                         "season": "WINTER", "exam_year": 2026, "pages": 1}, b"%PDF-1.4 x", "hrep")
        html = self.c.get("/subject/BTITPC07IT3T").get_data(as_text=True)
        self.assertIn(f"/paper/{pid}/view", html)
        self.assertNotIn("Wrong or unreadable", html)
        self.assertEqual(self.c.post(f"/paper/{pid}/report", data={}).status_code, 404)


class TimingPage(WebCase):
    def test_timing_page_shows_steps_and_models_without_secrets(self):
        self.assertEqual(self.c.get("/healthz?timing=1").status_code, 404)     # team only
        self.login()
        r = self.c.get("/healthz?timing=1")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(set(data), {"uploads", "ai_calls", "cooling_down"})


class ReadAheadRoute(unittest.TestCase):
    def setUp(self):
        _db, self.path = helpers.temp_db(seed=False)
        self.app = create_app({"SQLITE_PATH": self.path, "SECRET_KEY": "s" * 40, "GEMINI_API_KEY": "k", "SEED_ON_START": False})
        self.c = self.app.test_client()

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def send(self, data, name="a.jpg"):
        return self.c.post("/upload/precheck", data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")

    def test_a_picked_photo_starts_being_read_and_matches_the_later_upload(self):
        import time
        started = []
        photo = make_photo(seed=77)
        with mock.patch("ai.prefetch_page", side_effect=lambda jpeg, *a: started.append(jpeg) or True):
            self.assertEqual(self.send(photo).status_code, 204)
            for _ in range(100):
                if started:
                    break
                time.sleep(0.05)
        import pdfutil
        self.assertEqual(started, [pdfutil.normalize_files([("a.jpg", photo)]).page_jpegs[0]])   # same bytes the upload will use

    def test_pdfs_and_empty_requests_are_ignored(self):
        import time
        with mock.patch("ai.prefetch_page") as pf:
            self.assertEqual(self.send(b"%PDF-1.4 x", "a.pdf").status_code, 204)
            self.assertEqual(self.c.post("/upload/precheck").status_code, 204)
            time.sleep(0.3)
        pf.assert_not_called()


class InstantUpload(unittest.TestCase):
    def setUp(self):
        _db, self.path = helpers.temp_db(seed=False)
        self.app = create_app({"SQLITE_PATH": self.path, "SECRET_KEY": "s" * 40, "GEMINI_API_KEY": "k",
                               "SEED_ON_START": False, "ASYNC_UPLOADS": True})
        self.c = self.app.test_client()

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def test_a_full_form_shows_the_result_straight_away_without_waiting_for_the_ai(self):
        with mock.patch("ai.extract", side_effect=AssertionError("must not wait for the AI")), \
                mock.patch("service.verify_filed", return_value="confirmed"):
            r = self.c.post("/upload", data={
                "files": [(io.BytesIO(make_photo(seed=91)), "p.jpg")], "year": "2", "branch": "IT", "exam_type": "MSE1",
                "season": "WINTER", "exam_year": "2026", "subject_name": "Computer Architecture & Organization"},
                content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200)                      # no waiting page, no redirect
        self.assertIn("Paper added", r.get_data(as_text=True))
        self.assertIn("Computer Architecture", dept_all(self.c, "IT"))


class BusyReaderRetry(unittest.TestCase):
    def setUp(self):
        _db, self.path = helpers.temp_db(seed=False)
        self.app = create_app({"SQLITE_PATH": self.path, "SECRET_KEY": "s" * 40, "GEMINI_API_KEY": "k",
                               "SEED_ON_START": False, "ASYNC_UPLOADS": True})
        self.c = self.app.test_client()

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def test_a_busy_reader_is_retried_in_the_background_and_the_student_is_not_asked(self):
        import time
        calls = []

        def fake_ai(jpegs, *a, **k):
            calls.append(1)
            if len(calls) < 2:
                raise __import__("ai").AIUnavailable("quota")
            return good_meta()

        real_sleep = time.sleep
        with mock.patch("ai.extract", side_effect=fake_ai), mock.patch("time.sleep", lambda s: real_sleep(0.01 if s >= 1 else s)):
            r = self.c.post("/upload", data={"files": [(io.BytesIO(make_photo(seed=95)), "p.jpg")]},
                            content_type="multipart/form-data")
            self.assertEqual(r.status_code, 303)
            page = ""
            for _ in range(100):
                page = self.c.get(r.headers["Location"]).get_data(as_text=True)
                if "loader-card" not in page:
                    break
                time.sleep(0.05)
        self.assertEqual(len(calls), 2)                    # the second try worked
        self.assertIn("Paper added", page)



class SemesterPages(WebCase):
    def test_each_semester_has_its_own_page(self):
        import store
        with self.app.extensions["db"].session() as c:
            store.insert_paper(c, {"branch": "IT", "semester": 3, "subject_code": "BTITPC07IT3T",
                                   "subject_name": "Computer Architecture", "exam_type": "MSE1", "season": "WINTER",
                                   "exam_year": 2025, "pages": 1}, b"%PDF-1.4 x", "h1")
        landing = self.c.get("/dept/IT").get_data(as_text=True)
        self.assertNotIn("Computer Architecture", landing)           # list lives on the semester page
        for n in range(3, 9):
            self.assertIn(f'href="/dept/IT/sem/{n}"', landing)
        sem3 = self.c.get("/dept/IT/sem/3").get_data(as_text=True)
        self.assertIn("Computer Architecture", sem3)
        self.assertIn('aria-current="page"', sem3)
        self.assertIn('href="/dept/IT/sem/4"', sem3)                 # switching semester = another page
        self.assertNotIn("Computer Architecture", self.c.get("/dept/IT/sem/4").get_data(as_text=True))

    def test_bad_semester_pages_are_404(self):
        for p in ["/dept/IT/sem/1", "/dept/IT/sem/9", "/dept/NOPE/sem/3", "/dept/ASH/sem/1",
                  "/dept/ASH/term/autumn"]:
            self.assertEqual(self.c.get(p).status_code, 404, p)

    def test_elective_sections_and_first_year_pages_work(self):
        self.assertEqual(self.c.get("/dept/OE/sem/5").status_code, 200)
        self.assertIn("/dept/OE/sem/6", self.c.get("/dept/OE").get_data(as_text=True))
        self.assertEqual(self.c.get("/dept/ASH/term/winter").status_code, 200)
        self.assertIn("/dept/ASH/term/summer", self.c.get("/dept/ASH").get_data(as_text=True))


class LoaderStatus(WebCase):
    def test_status_endpoint(self):
        r = self.c.get("/upload/job/1234567890" + "a" * 24 + "/status")
        self.assertEqual(r.get_json(), {"state": "lost"})
        self.assertEqual(self.c.get("/upload/job/bad/status").status_code, 404)


class FastNavigation(WebCase):
    def test_browse_pages_can_be_prefetched_but_results_and_admin_are_not_cached(self):
        for path in ("/", "/dept/IT", "/dept/IT/sem/3", "/search", "/upload"):
            self.assertIn("max-age=10", self.c.get(path).headers["Cache-Control"], path)
        self.assertEqual(self.c.get("/admin/login").headers["Cache-Control"], "no-store")
        self.assertEqual(self.c.get("/healthz").headers.get("Cache-Control", "no-cache") != "", True)


class RememberedPages(WebCase):
    def test_a_page_is_built_once_and_rebuilt_after_a_paper_changes(self):
        import store
        real = store.branch_papers
        with mock.patch.object(store, "branch_papers", side_effect=real) as spy:
            self.c.get("/dept/IT/sem/3")
            self.c.get("/dept/IT/sem/3")
            self.assertEqual(spy.call_count, 1)                       # the second visit came from memory
            with self.app.extensions["db"].session() as c:
                store.insert_paper(c, {"branch": "IT", "semester": 3, "subject_code": "BTITPC07IT3T",
                                       "subject_name": "Computer Architecture", "exam_type": "MSE1", "season": "WINTER",
                                       "exam_year": 2025, "pages": 1}, b"%PDF-1.4 x", "hh1")
            html = self.c.get("/dept/IT/sem/3").get_data(as_text=True)
            self.assertEqual(spy.call_count, 2)
            self.assertIn("Computer Architecture", html)               # the new paper shows at once

    def test_other_pages_are_never_remembered(self):
        import store
        with mock.patch.object(store, "subject_papers", side_effect=store.subject_papers) as spy:
            self.c.get("/subject/BTITPC07IT3T")
            self.c.get("/subject/BTITPC07IT3T")
            self.assertEqual(spy.call_count, 2)


class LoaderPageScript(WebCase):
    def test_waiting_page_uses_an_external_script_because_inline_scripts_are_blocked(self):
        import os, re
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = open(os.path.join(here, "templates", "processing.html"), encoding="utf-8").read()
        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)[^>]*>", src))      # CSP: script-src 'self'
        self.assertIn("js/loader.js", src)
        self.assertEqual(self.c.get("/static/js/loader.js").status_code, 200)


class SaucerOnUploadPage(WebCase):
    def test_upload_overlay_has_the_scene_and_its_script(self):
        html = self.c.get("/upload").get_data(as_text=True)
        self.assertIn('class="scene"', html)
        self.assertIn("js/loader.js", html)


class MisfiledPapers(WebCase):
    def add(self, code, name, branch, semester, exam="MSE1"):
        import store
        with self.app.extensions["db"].session() as c:
            store.insert_paper(c, {"branch": branch, "semester": semester, "subject_code": code, "subject_name": name,
                                   "exam_type": exam, "season": "WINTER", "exam_year": 2026, "pages": 1},
                               b"%PDF-1.4 x", f"h{code}{exam}")

    def test_ai_and_mdm_papers_filed_under_aids_move_to_mdm(self):
        import store
        self.add("BTALMD11AD3T", "Fundamentals of Artificial Intelligence", "AIDS", 3, exam="MSE2")
        self.add("BTALMD11AD3T", "Fundamentals of Artificial Intelligence", "AIDS", 3, exam="ESE")
        self.add("BTALMD11AD3T", "Fundamentals of Artificial Intelligence", "AIDS", 3, exam="MSE1")
        self.add("BTAIDS304T", "Data Structures", "AIDS", 3, exam="MSE2")
        with self.app.extensions["db"].session() as c:
            self.assertEqual(store.fix_misfiled(c), 3)
            self.assertEqual(store.fix_misfiled(c), 0)
        sem3 = self.c.get("/dept/MDM/sem/3").get_data(as_text=True)
        self.assertEqual(sem3.count("Fundamentals of Artificial Intelligence"), 1)
        self.assertIn("slot-on", sem3)
        aids = self.c.get("/dept/AIDS/sem/3").get_data(as_text=True)
        self.assertIn("Data Structures", aids)
        self.assertNotIn("Fundamentals of Artificial Intelligence", aids)


class MdmNamedPapers(MisfiledPapers):
    def test_papers_named_with_mdm_suffix_move_and_merge(self):
        import store
        self.add("BTAIDS301T", "Fundamentals of Artificial Intelligence - MDM", "AIDS", 3, exam="MSE2")
        self.add("BTAIDS302T", "Fundamentals of AI (MDM-I)", "AIDS", 3, exam="ESE")
        with self.app.extensions["db"].session() as c:
            self.assertEqual(store.regroup_electives(c), 4)
        sem3 = self.c.get("/dept/MDM/sem/3").get_data(as_text=True)
        self.assertNotIn("- MDM", sem3)
        aids = self.c.get("/dept/AIDS/sem/3").get_data(as_text=True)
        self.assertNotIn("Fundamentals of Artificial", aids)


class InPlaceUploadScene(WebCase):
    def test_scene_lives_in_the_upload_box_and_file_names_are_not_shown(self):
        html = self.c.get("/upload").get_data(as_text=True)
        self.assertIn('id="dz-stage"', html)
        js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "js", "app.js"), encoding="utf-8").read()
        self.assertNotIn("name.textContent = f.name", js)
        self.assertIn("inPlaceUpload", js)


class PostgresPercentSigns(unittest.TestCase):
    def test_a_literal_percent_sign_is_escaped_for_postgres_only(self):
        from db import Conn
        pg, lite = Conn(None, True), Conn(None, False)
        sql = "SELECT 1 FROM papers WHERE subject_code LIKE 'BT%' AND id = ?"
        self.assertEqual(pg._sql(sql), "SELECT 1 FROM papers WHERE subject_code LIKE 'BT%%' AND id = %s")
        self.assertEqual(lite._sql(sql), sql)


class OpeningAnimation(unittest.TestCase):
    def test_home_opening_plays_once_per_visit_and_is_short(self):
        import os
        here = os.path.dirname(__file__)
        js = open(os.path.join(here, "..", "static", "js", "intro.js"), encoding="utf-8").read()
        self.assertIn("TOTAL = 1800", js)                                 # under two seconds
        self.assertIn('classList.contains("page-home")', js)              # the Browse page only
        self.assertIn("sessionStorage.getItem", js)                       # once each time the app is opened
        self.assertIn("prefers-reduced-motion", js)
        self.assertIn("setTimeout(release, 4000)", js)                    # the page never stays waiting under it
        self.assertIn('end("tap")', js)                                   # one tap skips it
        base = open(os.path.join(here, "..", "templates", "base.html"), encoding="utf-8").read()
        self.assertIn("js/intro.js", base)
        css = open(os.path.join(here, "..", "static", "css", "midnight.css"), encoding="utf-8").read()
        self.assertIn("@keyframes appear", css)                           # the page sharpens into view
        self.assertIn(".sp-opening .page-home .stat4 { animation-play-state: paused; }", css)


class SemesterFiveSubjects(MisfiledPapers):
    def test_every_department_lists_its_semester_5_subjects_with_codes(self):
        it = self.c.get("/dept/IT/sem/5").get_data(as_text=True)
        for name, code in [("Compiler Design", "BTITPC14IT5T"), ("Cloud Computing", "BTITPC16IT5T"),
                           ("Artificial Intelligence", "BTITPC18IT5T")]:
            self.assertIn(name, it)
            self.assertIn(code, it)
        self.assertNotIn("BTITPE01IT5T", it)                      # professional electives live in their own PEC section
        pec = self.c.get("/dept/PEC1/sem/5").get_data(as_text=True)
        for name, code in [("Data Science", "BTITPE01IT5T"), ("Advance Java Script Programming with Framework", "BTITPE05IT5T"),
                           ("Internet of Things", "BTCSPE03CS5T")]:
            self.assertIn(name, pec)
            self.assertIn(code, pec)
        self.assertEqual(self.c.get("/dept/PEC/sem/3").status_code, 404)
        self.assertNotIn("Theory of Computation", it)            # a CSE subject
        self.assertIn("Theory of Computation", self.c.get("/dept/CSE/sem/5").get_data(as_text=True))
        self.assertIn("Heat Transfer", self.c.get("/dept/MECH/sem/5").get_data(as_text=True))
        self.assertIn("Techniques of Data Mining", pec)           # AIDS professional elective, in the PEC section
        self.assertNotIn("Techniques of Data Mining", self.c.get("/dept/AIDS/sem/5").get_data(as_text=True))

    def test_every_open_elective_of_the_time_table_is_on_the_one_oe_page(self):
        html = self.c.get("/dept/OE/sem/5").get_data(as_text=True)
        for name, code in [("Fundamentals of Business Analytics", "BTALOE24CS5T"), ("Fundamentals of Stock Market", None),
                           ("Intellectual Property Rights", None), ("Product Design", None),
                           ("Teamwork and Collaboration", None), ("Drone Regulation and Application", None),
                           ("Customer Relationship Management", None), ("Total Quality Management", None),
                           ("Environmental Policies", None)]:
            self.assertIn(name, html)
            if code:
                self.assertIn(code, html)
        self.assertEqual(html.count('not uploaded yet"'), 9 * 3)

    def test_mdm_semester_5_has_exactly_the_time_table_subjects(self):
        import rules
        self.assertEqual(len(rules.MDM_SUBJECTS[5]), 7)
        html = self.c.get("/dept/MDM/sem/5").get_data(as_text=True)
        for name in rules.MDM_SUBJECTS[5]:
            self.assertIn(name.replace("&", "&amp;"), html)
        self.assertNotIn("Metrology", html)

    def test_a_department_subject_with_an_mdm_name_stays_in_its_department(self):
        import store
        self.add("BTCSPC15CS5T", "Database Management System", "CSE", 5, exam="MSE1")
        with self.app.extensions["db"].session() as c:
            store.regroup_electives(c)
        self.assertIn('<a class="slot slot-on', self.c.get("/dept/CSE/sem/5").get_data(as_text=True))
        self.assertNotIn('<a class="slot slot-on', self.c.get("/dept/MDM/sem/5").get_data(as_text=True))


class OldOpenElectivePapersStay(ElectiveSections):
    def test_a_paper_filed_by_department_before_is_not_moved_and_still_shows(self):
        import store
        self.add("BTALOE03IT3T", "Soft Skills and Presentation Skills", "OE-IT", 3)
        with self.app.extensions["db"].session() as c:
            store.regroup_electives(c)
            self.assertEqual(c.one("SELECT branch FROM papers WHERE subject_code = 'BTALOE03IT3T'")["branch"], "OE-IT")
        self.assertIn("slot-on", self.c.get("/dept/OE/sem/3").get_data(as_text=True))
        self.assertEqual(self.c.get("/subject/BTALOE03IT3T").status_code, 200)


def _tt_pdf(rows, sem="VI", dept="Information Technology", college="Sipna College of Engineering & Technology"):
    """A small one-page time-table PDF in the college layout, made with reportlab."""
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 800
    for line in [college, f"Semester - {sem} Exam Time Table", dept, "Time: 10:00 AM to 01:00 PM", "Day Date Course"] + rows:
        c.drawString(30, y, line)
        y -= 18
    c.save()
    return buf.getvalue()


class TimetableUpload(WebCase):
    def post(self, pdf):
        return self.c.post("/timetable", data={"file": (io.BytesIO(pdf), "tt.pdf")}, content_type="multipart/form-data")

    def test_page_loads(self):
        self.assertEqual(self.c.get("/timetable").status_code, 200)

    def test_rejects_non_pdf_and_foreign_pdf(self):
        self.assertEqual(self.post(b"hello").status_code, 400)
        r = self.post(_tt_pdf(["Monday 04-05-2026 Soft Skills BTITPC01IT6T"], college="Some Other School"))
        self.assertEqual(r.status_code, 400)

    def test_new_semester_creates_pec_group_and_moves_misfiled_paper(self):
        try:
            pdf = _tt_pdf(["PEC-2:", "Monday 04-05-2026 Cloud Security BTITPE07IT6T",
                           "Tuesday 05-05-2026 Compiler Lab BTITPC30IT6T"])
        except ImportError:
            self.skipTest("reportlab not installed")
        r = self.post(pdf)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        import catalog as cm
        e = cm.load().find("BTITPE07IT6T")
        self.assertTrue(e and e["semester"] == 6 and e.get("group") == "PEC2", e)
        self.assertIn("PEC2", cm.load().groups())
        self.assertTrue(cm.load().has_semester(6))

    def test_contradiction_waits_for_a_second_upload(self):
        import timetable, db as dbm
        with dbm.Database(sqlite_path=self.path).session() as c:
            known = {"BTITPC01IT6T": {"name": "Soft Skills", "semester": 6, "branches": ["IT"]}}
            new = {"BTITPC01IT6T": {"name": "Other Name", "semester": 6, "branches": ["IT"]}}
            a = timetable.apply_entries(c, new, known, "ip1")
            self.assertEqual((a["changed"], a["waiting"]), (0, 1))
            b = timetable.apply_entries(c, new, known, "ip2")
            self.assertEqual(b["changed"], 1)


class PecHub(WebCase):
    def test_hub_lists_groups_and_group_opens_its_semester(self):
        r = self.c.get("/dept/PEC")
        self.assertEqual(r.status_code, 200)
        self.assertIn("PEC-1", r.get_data(as_text=True))
        g = self.c.get("/dept/PEC1")
        self.assertEqual(g.status_code, 302)
        self.assertTrue(g.headers["Location"].endswith("/dept/PEC1/sem/5"))
        home = self.c.get("/").get_data(as_text=True)
        self.assertIn("Professional Electives", home)
        self.assertNotIn('href="/dept/PEC1"', home)


class VerifyInvite(MisfiledPapers):
    def test_single_copy_papers_invite_a_second_copy(self):
        self.add("BTITPC07IT3T", "Data Structures", "IT", 3)
        html = self.c.get("/subject/BTITPC07IT3T").get_data(as_text=True)
        self.assertIn("Upload yours to help verify it", html)
        self.assertNotIn("guarantee", html.lower())


class SearchSuggestions(MisfiledPapers):
    def test_one_letter_suggests_subjects_best_match_first(self):
        self.add("BTITPC07IT3T", "Computer Architecture & Organization", "IT", 3)
        self.add("BTITPC11IT3T", "Data Structures", "IT", 3)
        self.add("BTITPC12IT3T", "Object Oriented Programming", "IT", 3)
        r = self.c.get("/api/suggest?q=c")
        names = [i["name"] for i in r.get_json()["items"]]
        self.assertEqual(names[0], "Computer Architecture & Organization")      # starts with c
        self.assertTrue(r.get_json()["items"][0]["url"].endswith("/subject/BTITPC07IT3T"))
        # initials work too, and an empty box suggests nothing
        self.assertEqual([i["name"] for i in self.c.get("/api/suggest?q=oop").get_json()["items"]], ["Object Oriented Programming"])
        self.assertEqual(self.c.get("/api/suggest?q=").get_json()["items"], [])

    def test_search_boxes_load_the_suggestion_script(self):
        self.assertIn("js/suggest.js", self.c.get("/").get_data(as_text=True))


class SearchFindsListedSubjects(MisfiledPapers):
    def test_cao_finds_the_it_paper_and_the_cs_subject_that_has_no_paper_yet(self):
        self.add("BTITPC07IT3T", "Computer Architecture & Organization", "IT", 3)
        html = self.c.get("/search?q=cao").get_data(as_text=True)
        self.assertIn("Computer Architecture &amp; Organization", html)
        self.assertIn("Computer Organization and Architecture", html)       # CS semester 5, same subject under another name
        self.assertIn("BTCSPC17CS5T", html)
        items = self.c.get("/api/suggest?q=cao").get_json()["items"]
        self.assertEqual(len(items), 2)
        self.assertEqual(sorted(i["count"] for i in items), [0, 1])
        self.assertTrue(any(i["url"].endswith("/dept/CSE/sem/5") for i in items))

    def test_an_exam_in_the_search_hides_subjects_without_papers(self):
        html = self.c.get("/search?q=cao+mse+1").get_data(as_text=True)
        self.assertNotIn("BTCSPC17CS5T", html)
