"""The Midnight Glass redesign: home sections, About / Privacy / Contact, and the download counter."""
import os
import re
import unittest

import helpers
from app import create_app
from test_web import WebCase

BASE = {"SECRET_KEY": "s" * 40, "ADMIN_PASSWORD": "open-sesame", "GEMINI_API_KEY": "k", "SEED_ON_START": False}
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def add_paper(app, sha="hmid"):
    import store
    with app.extensions["db"].session() as c:
        return store.insert_paper(c, {"branch": "IT", "semester": 3, "subject_code": "BTITPC07IT3T",
                                      "subject_name": "Computer Architecture", "exam_type": "MSE1",
                                      "season": "WINTER", "exam_year": 2026, "pages": 1}, b"%PDF-1.4 x", sha)


class HomeLayout(WebCase):
    def setUp(self):
        super().setUp()
        from seed import seed_if_needed
        seed_if_needed(self.app.extensions["db"], log=lambda *_: None)

    def test_new_hero_numbers_and_paper_cards(self):
        html = self.c.get("/").get_data(as_text=True)
        self.assertIn("Academic", html)
        self.assertIn("Reimagined.", html)
        self.assertIn("Or browse by department", html)
        self.assertLess(html.index('role="search"'), html.index('class="stack'))   # search comes before the decoration
        self.assertIn("<span>Subjects</span>", html)
        self.assertIn("<span>Downloads</span>", html)
        self.assertIn("Counting from this update", html)       # nothing downloaded yet: no made-up number
        self.assertIn("View paper", html)
        self.assertRegex(html, r'href="/paper/\d+/download"')
        self.assertIn('id="branches"', html)

    def test_it_comes_right_after_first_year(self):
        html = self.c.get("/").get_data(as_text=True)
        order = re.findall(r'class="tile bt-([a-z]+)"', html)
        self.assertEqual(order[:2], ["ash", "it"])
        self.assertRegex(html, r'class="tile bt-cse" href="/dept/CSE" data-empty>')      # no papers yet: shown quieter
        self.assertRegex(html, r'class="tile bt-it" href="/dept/IT">')
        self.assertEqual(len(order), len(set(order)))           # every branch once

    def test_every_branch_card_has_the_same_shape(self):
        html = self.c.get("/").get_data(as_text=True)
        self.assertEqual(html.count('class="tile-wide"'), 1)          # only First year keeps its full-width card
        self.assertRegex(html, r'<li class="tile-wide">\s*<a class="tile bt-ash"')
        for code in ("oe", "mdm", "pec"):                               # OE, MDM and PEC look like the other branches
            self.assertRegex(html, r'<li>\s*<a class="tile bt-%s"' % code)
        css = open(os.path.join(os.path.dirname(__file__), "..", "static", "css", "midnight.css"), encoding="utf-8").read()
        self.assertIn(".tiles > li:not(.tile-wide) > .tile { min-height: 172px; }", css)   # one height for all of them

    def test_numbers_show_straight_away(self):
        html = self.c.get("/").get_data(as_text=True)
        self.assertRegex(html, r'<b data-count="(\d+)">\1</b><span>Papers</span>')   # the real number is in the page itself
        js = open(os.path.join(os.path.dirname(__file__), "..", "static", "js", "app.js"), encoding="utf-8").read()
        self.assertNotIn('textContent = "0"', js)                  # never reset to 0 to count up
        css = open(os.path.join(os.path.dirname(__file__), "..", "static", "css", "midnight.css"), encoding="utf-8").read()
        self.assertNotIn(".stats4, .block, .callout { animation: reveal", css)   # the numbers do not wait for scrolling

    def test_line_icons_instead_of_emoji(self):
        for path in ["/", "/dept/IT", "/dept/OE", "/search", "/search?q=zzzzzz", "/offline"]:
            body = re.sub(r'data-text="[^"]*"', "", self.c.get(path, follow_redirects=True).get_data(as_text=True))
            self.assertIsNone(EMOJI.search(body), path)        # share texts sent to WhatsApp may keep theirs

    def test_cards_glow_all_the_time_in_their_own_colours(self):
        css = open(os.path.join(os.path.dirname(__file__), "..", "static", "css", "midnight.css"), encoding="utf-8").read()
        self.assertIn("--ring-w: 2px", css)                                  # the thick gradient edge
        self.assertIn(".tile { --g1: var(--c1, #7c5cff); --g2: var(--c2, #ff4fa3); }", css)   # branch cards: the branch colours
        self.assertIn(".pcard.ex-ese", css)                                  # paper cards: the exam colour
        self.assertIn("inset 0 0 22px -8px", css)                            # the glow inside the edge
        html = self.c.get("/").get_data(as_text=True)
        self.assertIn("midnight.css", html)
        self.assertNotIn('style="', html)                                     # still no inline styles (CSP)

    def test_no_stamp_opening_but_the_still_papers_stay(self):
        html = self.c.get("/").get_data(as_text=True)
        self.assertNotIn("stamp.js", html)                      # the flying MSE 1 / MSE 2 / ESE papers with the stamp are gone
        self.assertEqual(self.c.get("/static/js/stamp.js").status_code, 404)
        self.assertIn("intro.js", html)                         # the SP logo opening stays
        self.assertIn('class="stack', html)                     # the three papers drawn in the hero stay

    def test_subject_page_has_view_and_download(self):
        html = self.c.get("/subject/BTITPC03IT3T").get_data(as_text=True)
        self.assertIn("paper-thumb", html)
        self.assertIn(">Download</a>", html.replace("\n", ""))


class InfoPages(WebCase):
    def test_pages_open_are_linked_from_the_footer_and_keep_the_csp(self):
        home = self.c.get("/").get_data(as_text=True)
        for path, text in [("/about", "View or download it"), ("/privacy", "Students get no cookies"),
                           ("/contact", "Wrong or blurry paper")]:
            self.assertIn(f'href="{path}"', home)
            r = self.c.get(path)
            self.assertEqual(r.status_code, 200, path)
            html = r.get_data(as_text=True)
            self.assertIn(text, html)
            self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)", path)
            self.assertNotRegex(html, r'\sstyle="', path)
            self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])

    def test_about_only_says_how_to_find_view_download_and_upload(self):
        text = re.sub(r"<[^>]+>", " ", self.c.get("/about").get_data(as_text=True)).split("About Sipna Papers", 1)[1]
        for part in ("Find a paper", "View or download it", "Upload a paper"):
            self.assertIn(part, text)
        for inside in ("AI", "Gemini", "How it works", "Club members", "["):
            self.assertNotIn(inside, text)


class ContactDetails(unittest.TestCase):
    def client(self, **extra):
        _db, path = helpers.temp_db(seed=False)
        self.addCleanup(lambda: [os.path.exists(path + s) and os.unlink(path + s) for s in ("", "-wal", "-shm", "-journal")])
        return create_app({**BASE, "SQLITE_PATH": path, **extra}).test_client()

    def test_email_and_whatsapp_stay_hidden_until_set(self):
        html = self.client(CONTACT_EMAIL="", CONTACT_WHATSAPP="").get("/contact").get_data(as_text=True)
        self.assertNotIn("mailto:", html)
        self.assertNotIn("Message on WhatsApp", html)
        self.assertIn("will be added here soon", html)

    def test_they_show_once_set(self):
        html = self.client(CONTACT_EMAIL="team@example.com", CONTACT_WHATSAPP="+91 98765 43210").get("/contact").get_data(as_text=True)
        self.assertIn('href="mailto:team@example.com"', html)
        self.assertIn('href="https://wa.me/919876543210"', html)
        self.assertNotIn("will be added here soon", html)

    def test_a_group_link_is_used_as_it_is_and_junk_is_ignored(self):
        html = self.client(CONTACT_WHATSAPP="https://chat.whatsapp.com/AbC123").get("/contact").get_data(as_text=True)
        self.assertIn('href="https://chat.whatsapp.com/AbC123"', html)
        html = self.client(CONTACT_EMAIL="not-an-email", CONTACT_WHATSAPP="call me").get("/contact").get_data(as_text=True)
        self.assertNotIn("mailto:", html)
        self.assertNotIn("Message on WhatsApp", html)


class DownloadCounter(WebCase):
    def count(self):
        import store
        with self.app.extensions["db"].session() as c:
            return store.get_counter(c, "downloads")

    def test_opening_or_saving_counts_but_a_head_request_or_a_missing_paper_does_not(self):
        pid = add_paper(self.app)
        self.assertEqual(self.c.head(f"/paper/{pid}/view").status_code, 200)
        self.assertEqual(self.c.get("/paper/99999/view").status_code, 404)
        self.assertEqual(self.count(), 0)
        self.c.get(f"/paper/{pid}/view")
        self.c.get(f"/paper/{pid}/download")
        self.assertEqual(self.count(), 2)
        html = self.c.get("/").get_data(as_text=True)
        self.assertIn('<b data-count="2">2</b><span>Downloads</span>', html)
        self.assertNotIn("Counting from this update", html)

    def test_the_count_never_blocks_the_pdf(self):
        pid = add_paper(self.app, "hmid2")
        from unittest import mock
        with mock.patch("store.bump_counter", side_effect=RuntimeError("db hiccup")):
            r = self.c.get(f"/paper/{pid}/view")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/pdf")


if __name__ == "__main__":
    unittest.main()
