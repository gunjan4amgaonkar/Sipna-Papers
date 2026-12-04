import os
import threading
import unittest
from unittest import mock

import helpers
import pdfutil
import service
import store
from db import IntegrityViolation
from helpers import AIUnavailable, Cfg, fake_ai, good_meta, make_photo, temp_db


def upload(db, ai_fn, photo=None, cfg=None, ip="ip1"):
    files = [("p.jpg", photo or make_photo(seed=id(ai_fn) % 200))]
    return service.process_upload(db, cfg or Cfg(), files, ip, ai_extract=ai_fn)


def counts(db):
    with db.session() as c:
        return store.total_papers(c)


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.db, self.path = temp_db()

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    # ---- the scenarios from the brief
    def test_seed_loaded_18_papers(self):
        self.assertEqual(counts(self.db), 18)

    def test_new_paper_is_published_and_visible(self):
        ai_fn = fake_ai(good_meta(code="BTITPC02IT3T", name="Discrete Structures & Graph Theory", exam="ESE (W-2026)", term="ESE (W-2026)"))
        o = upload(self.db, ai_fn)
        self.assertEqual(o.kind, "published", o.message)
        self.assertEqual(counts(self.db), 19)
        with self.db.session() as c:
            p = store.paper_by_key(c, "BTITPC02IT3T", "ESE", "WINTER", 2026)
            self.assertIsNotNone(p)
            self.assertTrue(store.paper_file(c, p["id"]).startswith(b"%PDF-"))

    def test_exam_is_read_from_the_paper_and_filed_under_it(self):
        ai_fn = fake_ai(good_meta(code="BTITPC02IT3T", name="Discrete Structures & Graph Theory", exam="MSE-I",
                                  term="SY-BTECH(SEM-III) MSE-I W-26 WINTER - 2026"))
        o = upload(self.db, ai_fn)
        self.assertEqual(o.kind, "published", o.message)
        self.assertIn("Information Technology", o.message)
        with self.db.session() as c:
            p = store.paper_by_key(c, "BTITPC02IT3T", "MSE1", "WINTER", 2026)
        self.assertIsNotNone(p)
        self.assertEqual(counts(self.db), 19)

    def test_same_paper_again_is_rejected_with_a_link(self):
        # CAO MSE-II W2026 already exists (seeded). A different photo of it must be caught by the key.
        ai_fn = fake_ai(good_meta())
        o = upload(self.db, ai_fn, photo=make_photo("a different photo", seed=77))
        self.assertEqual(o.kind, "rejected")
        self.assertIn("already", o.message.lower())
        self.assertEqual(o.link, "/subject/BTITPC07IT3T")
        self.assertEqual(counts(self.db), 18)

    def test_a_second_copy_is_kept_for_comparison_but_never_shown(self):
        ai_fn = fake_ai(good_meta())
        o = upload(self.db, ai_fn, photo=make_photo("a different photo", seed=77), ip="student-a")
        self.assertIn("comparing it", o.message)
        o2 = upload(self.db, ai_fn, photo=make_photo("another photo", seed=78), ip="student-a")
        self.assertNotIn("comparing it", o2.message)          # the same student again: nothing new to compare
        with self.db.session() as c:
            self.assertEqual(len(store.versions_queued(c)), 1)
            self.assertEqual(store.total_papers(c), 18)

    def test_misread_code_that_is_a_duplicate_with_ocr_noise_is_still_caught(self):
        ai_fn = fake_ai(good_meta(code="BTITPCO7IT3T"))  # letter O instead of zero
        o = upload(self.db, ai_fn, photo=make_photo(seed=55))
        self.assertEqual(o.kind, "rejected")
        self.assertEqual(counts(self.db), 18)

    def test_identical_file_twice_second_is_rejected_before_ai(self):
        meta = good_meta(code="BTITPC02IT3T", name="Discrete Structures & Graph Theory", exam="ESE (W-2026)", term="ESE (W-2026)")
        photo = make_photo(seed=123)
        a1 = fake_ai(meta)
        self.assertEqual(upload(self.db, a1, photo=photo).kind, "published")
        a2 = fake_ai(meta)
        o = upload(self.db, a2, photo=photo)
        self.assertEqual(o.kind, "rejected")
        self.assertEqual(a2.calls, [], "the AI must not be called for an exact duplicate")

    def test_paper_goes_to_the_department_in_its_course_code(self):
        ai_fn = fake_ai(good_meta(code="BTCSPC04CS3T", name="Object Oriented Programming", exam="MSE-I",
                                  term="SY-BTECH(SEM-III) MSE-I W-26 WINTER - 2026"))
        self.assertEqual(upload(self.db, ai_fn).kind, "published")
        with self.db.session() as c:
            self.assertEqual([r["subject_code"] for r in store.branch_papers(c, "CSE")], ["BTCSPC04CS3T"])

    def test_engineering_maths_goes_to_the_department_that_takes_it_not_the_sh_letters(self):
        ai_fn = fake_ai(good_meta(code="BTADBS07SH3T", name="Engineering Mathematics-III", exam="MSE-I",
                                  term="SY-BTECH(SEM-III) MSE-I W-26 WINTER - 2026"))
        self.assertEqual(upload(self.db, ai_fn).kind, "published")
        with self.db.session() as c:
            self.assertIn("BTADBS07SH3T", [r["subject_code"] for r in store.branch_papers(c, "AIDS")])

    def test_first_year_paper_goes_to_ash_and_the_other_codes_of_it_are_duplicates(self):
        base = dict(name="Basics of Python", exam="MSE-I", semester_text="SEM-I",
                    term="FY-BTECH(SEM-I) MSE-I W-26 WINTER - 2026")
        first = upload(self.db, fake_ai(good_meta(code="BTCSES03CS1T", **base)), photo=make_photo(seed=71))
        self.assertEqual(first.kind, "published", first.message)
        self.assertIn("Applied Science", first.message)
        # the same paper, photographed by an IT student whose header carries the IT code
        again = upload(self.db, fake_ai(good_meta(code="BTITES03IT1T", **base)), photo=make_photo(seed=72))
        self.assertEqual(again.kind, "rejected")
        self.assertEqual(counts(self.db), 19)
        with self.db.session() as c:
            self.assertEqual([r["subject_code"] for r in store.branch_papers(c, "ASH")], ["BTCSES03CS1T"])

    def test_department_bracket_that_disagrees_with_the_code_is_not_filed(self):
        ai_fn = fake_ai(good_meta(code="BTITPC02IT3T", name="Discrete Structures & Graph Theory", exam="MSE-I",
                                  term="SY-BTECH(SEM-III) MSE-I W-26 WINTER - 2026", branch_text="CE"))
        o = upload(self.db, ai_fn)
        self.assertEqual(o.kind, "manual")
        self.assertEqual(counts(self.db), 18)

    def test_not_a_paper_is_rejected(self):
        o = upload(self.db, fake_ai({"is_question_paper": False}))
        self.assertEqual(o.kind, "rejected")
        self.assertEqual(counts(self.db), 18)

    def test_other_college_is_rejected_with_generic_message_and_not_stored(self):
        o = upload(self.db, fake_ai(good_meta(code="BTITPC77IT3T", name="Cloud Computing",
                                                           college_text="Indian Institute of Technology Bombay")))
        self.assertEqual(o.kind, "rejected")
        self.assertEqual(o.message, "This photograph is not valid.")
        self.assertEqual(counts(self.db), 18)

    def test_junk_file_is_rejected_without_calling_ai(self):
        ai_fn = fake_ai(good_meta())
        o = service.process_upload(self.db, Cfg(), [("x.pdf", b"not a pdf")], "ip", ai_extract=ai_fn)
        self.assertEqual(o.kind, "rejected")
        self.assertEqual(ai_fn.calls, [])

    # ---- when the AI cannot help, nothing is published unchecked and nothing breaks
    def _assert_try_later(self, o):
        """The app could not read the paper: it asks the student for the details, nothing is published yet."""
        self.assertEqual(o.kind, "manual")
        self.assertTrue(o.token)
        self.assertEqual(counts(self.db), 18)

    def test_ai_down_asks_to_try_again_later(self):
        self._assert_try_later(upload(self.db, fake_ai(error=AIUnavailable("quota"))))

    def test_unexpected_ai_crash_asks_to_try_again_later(self):
        self._assert_try_later(upload(self.db, fake_ai(error=RuntimeError("boom"))))

    def test_no_api_key_asks_to_try_again_later(self):
        self._assert_try_later(upload(self.db, fake_ai(good_meta(code="BTITPC41IT4T", name="Operating Systems")),
                                      cfg=Cfg(GEMINI_API_KEY="")))

    def test_daily_ai_limit_asks_to_try_again_later(self):
        self._assert_try_later(upload(self.db, fake_ai(good_meta(code="BTITPC41IT4T", name="Operating Systems")),
                                      cfg=Cfg(AI_CALLS_PER_DAY=0)))

    def test_ai_returns_garbage(self):
        for bad in ("text", [], 5):
            o = upload(self.db, fake_ai(bad), photo=make_photo(seed=hash(str(bad)) % 100))
            self.assertEqual(o.kind, "manual", bad)
            self.assertEqual(counts(self.db), 18)

    def test_unreadable_course_code_asks_for_a_clearer_photo(self):
        o = upload(self.db, fake_ai(good_meta(code=None, name="A Subject Nobody Listed")), photo=make_photo(seed=33))
        self.assertEqual(o.kind, "manual")
        self.assertIn("could not read", o.message)
        self.assertEqual(o.values.get("subject_name"), "A Subject Nobody Listed")   # what was read is already in the form
        self.assertEqual(o.values.get("year"), "2")
        self.assertEqual(counts(self.db), 18)

    def test_missing_code_is_found_from_the_printed_name_when_the_list_has_it(self):
        # "Computer Architecture & Organization" is in the subject list: its code is not needed from the paper
        meta = good_meta(code=None, exam="MSE-I", term="SY-BTECH(SEM-III) MSE-I W-25 WINTER - 2025", year=2025)
        o = upload(self.db, fake_ai(meta), photo=make_photo(seed=34))
        self.assertEqual(o.kind, "published", o.message)
        with self.db.session() as c:
            self.assertIsNotNone(store.paper_by_key(c, "BTITPC07IT3T", "MSE1", "WINTER", 2025))

    def test_second_look_at_the_header_fills_what_the_first_read_missed(self):
        first = good_meta(code=None, name="Cloud Computing Basics", exam="MSE-I", term="SY-BTECH(SEM-VI) MSE-I W-26 WINTER - 2026",
                          semester_text="SEM-VI")
        second = dict(first, course_code="BTITPC41IT6T")
        calls = []

        def ai_fn(pages):
            calls.append(len(pages))
            return first if len(calls) == 1 else second
        o = upload(self.db, ai_fn, photo=make_photo(seed=35))
        self.assertEqual(o.kind, "published")
        self.assertEqual(len(calls), 2)                                 # one more look, only because something was missing
        with self.db.session() as c:
            self.assertIsNotNone(store.paper_by_key(c, "BTITPC41IT6T", "MSE1", "WINTER", 2026))

    def test_no_second_look_when_everything_was_read(self):
        calls = []

        def ai_fn(pages):
            calls.append(1)
            return good_meta(code="BTITPC41IT6T", name="Cloud Computing Basics", exam="MSE-I",
                             term="SY-BTECH(SEM-VI) MSE-I W-26 WINTER - 2026", semester_text="SEM-VI")
        upload(self.db, ai_fn, photo=make_photo(seed=36))
        self.assertEqual(len(calls), 1)

    # ---- suspicious readings are never guessed
    def test_code_one_character_off_with_a_similar_name_is_treated_as_a_misread(self):
        # not in the catalog, one digit away from the stored Data Structures & Algorithm
        ai_fn = fake_ai(good_meta(code="BTITPC08IT3T", name="Data Structures & Algorithms", exam="ESE", term="ESE (W-2026)"))
        o = upload(self.db, ai_fn, photo=make_photo(seed=61))
        self.assertEqual(o.kind, "manual")
        self.assertEqual(counts(self.db), 18)

    def test_neighbouring_real_subjects_with_different_names_are_fine(self):
        ai_fn = fake_ai(good_meta(code="BTITPC08IT3T", name="Something Quite Different", exam="ESE", term="ESE (W-2026)"))
        o = upload(self.db, ai_fn, photo=make_photo(seed=61))
        self.assertEqual(o.kind, "published", o.message)

    def test_known_code_with_a_different_name_is_not_filed(self):
        ai_fn = fake_ai(good_meta(code="BTITPC02IT3T", name="Quantum Basket Weaving", exam="ESE", term="ESE (W-2026)"))
        # BTITPC02IT3T has MSE2 only, so ESE is new; but the name must still match the stored one
        o = upload(self.db, ai_fn, photo=make_photo(seed=62))
        self.assertEqual(o.kind, "manual")
        self.assertEqual(counts(self.db), 18)

    def test_catalog_subjects_one_digit_apart_never_block_each_other(self):
        # Programming with Python (21) is one digit away from Fundamentals of AI (11), already stored
        ai_fn = fake_ai(good_meta(code="BTALMD21AD3T", name="Programming with Python", exam="ESE (W-2026)",
                                  term="ESE (W-2026)", branch_text="AD"))
        o = upload(self.db, ai_fn, photo=make_photo(seed=64))
        self.assertEqual(o.kind, "published", o.message)
        self.assertIn("Multidisciplinary Minor (MDM)", o.message)

    def test_completely_new_subject_is_published(self):
        ai_fn = fake_ai(good_meta(code="BTITPC41IT4T", name="Operating Systems", exam="MSE-I",
                                  term="SY-BTECH(SEM-IV) MSE-I W-26 WINTER - 2026", semester_text="SEM-IV"))
        o = upload(self.db, ai_fn, photo=make_photo(seed=63))
        self.assertEqual(o.kind, "published", o.message)
        with self.db.session() as c:
            rows = store.branch_papers(c, "IT")
        self.assertIn(4, {r["semester"] for r in rows})

    # ---- abuse limits
    def test_per_ip_limit(self):
        cfg = Cfg(UPLOADS_PER_HOUR_PER_IP=2)
        ai_fn = fake_ai({"is_question_paper": False})
        kinds = [upload(self.db, ai_fn, cfg=cfg, ip="same").title for _ in range(3)]
        self.assertEqual(kinds[2], "Too many uploads right now")
        self.assertNotEqual(upload(self.db, ai_fn, cfg=cfg, ip="other").title, "Too many uploads right now")

    def test_global_limit(self):
        cfg = Cfg(UPLOADS_PER_HOUR_TOTAL=1)
        ai_fn = fake_ai({"is_question_paper": False})
        upload(self.db, ai_fn, cfg=cfg, ip="a")
        self.assertEqual(upload(self.db, ai_fn, cfg=cfg, ip="b").title, "Too many uploads right now")

    # ---- the race: two students upload the same new paper at the same instant
    def test_simultaneous_uploads_of_same_paper_publish_exactly_one(self):
        meta = good_meta(code="BTITPC41IT4T", name="Operating Systems", exam="MSE-I",
                         term="SY-BTECH(SEM-IV) MSE-I W-26 WINTER - 2026", semester_text="SEM-IV")
        results, barrier = [], threading.Barrier(6)

        def worker(i):
            barrier.wait()
            ai_fn = fake_ai(meta)
            o = service.process_upload(self.db, Cfg(), [("p.jpg", make_photo(seed=100 + i))], f"ip{i}", ai_extract=ai_fn)
            results.append(o.kind)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(results), 6)
        self.assertEqual(results.count("published"), 1, results)
        self.assertEqual(results.count("rejected"), 5, results)
        with self.db.session() as c:
            n = c.one("SELECT COUNT(*) AS n FROM papers WHERE subject_code = 'BTITPC41IT4T'")["n"]
        self.assertEqual(n, 1)

    # ---- the database itself refuses duplicates, whatever the app does
    def test_database_constraints_are_the_last_line_of_defence(self):
        with self.db.session() as c:
            p = c.one("SELECT * FROM papers WHERE subject_code = 'BTITPC07IT3T' AND exam_type = 'MSE2'")
        f = {k: p[k] for k in ("branch", "semester", "subject_code", "subject_name", "exam_type", "season", "exam_year", "pages")}
        with self.assertRaises(IntegrityViolation):
            with self.db.session() as c:
                store.insert_paper(c, f, b"%PDF-x", "hash-that-is-new-1")      # same key
        f2 = dict(f, exam_type="ESE", exam_year=2030)
        with self.assertRaises(IntegrityViolation):
            with self.db.session() as c:
                store.insert_paper(c, f2, b"%PDF-x", p["file_hash"])           # same file hash
        for bad in (dict(f, exam_type="MSE3", exam_year=2031), dict(f, semester=9, exam_year=2032),
                    dict(f, branch="NOPE", exam_year=2033), dict(f, season="AUTUMN", exam_year=2034)):
            with self.assertRaises(IntegrityViolation):
                with self.db.session() as c:
                    store.insert_paper(c, bad, b"%PDF-x", "h-" + str(bad["exam_year"]))
        self.assertEqual(counts(self.db), 18)

    def test_failed_transaction_leaves_no_half_written_paper(self):
        with self.db.session() as c:
            p = c.one("SELECT * FROM papers WHERE subject_code = 'BTITPC07IT3T' AND exam_type = 'MSE2'")
        f = {k: p[k] for k in ("branch", "semester", "subject_code", "subject_name", "exam_type", "season", "exam_year", "pages")}
        f = dict(f, exam_year=2040)
        with self.assertRaises(RuntimeError):
            with self.db.session() as c:
                store.insert_paper(c, f, b"%PDF-x", "tmp-hash")
                raise RuntimeError("crash after insert")
        with self.db.session() as c:
            self.assertEqual(c.one("SELECT COUNT(*) AS n FROM papers")["n"], 18)
            self.assertEqual(c.one("SELECT COUNT(*) AS n FROM paper_files")["n"], 18)

    def test_every_paper_has_exactly_one_file(self):
        with self.db.session() as c:
            n = c.one("SELECT COUNT(*) AS n FROM papers p JOIN paper_files f ON f.paper_id = p.id")["n"]
        self.assertEqual(n, 18)

    def test_seed_runs_only_once(self):
        from seed import seed_if_needed
        self.assertEqual(seed_if_needed(self.db, log=lambda *_: None), 0)
        with self.db.session() as c:
            store.delete_paper(c, store.latest_papers(c, 1)[0]["id"])
        self.assertEqual(seed_if_needed(self.db, log=lambda *_: None), 0)  # does not resurrect deleted papers
        self.assertEqual(counts(self.db), 17)


class AdminForm(unittest.TestCase):
    def test_validate(self):
        ok, err = service.validate_fields({"branch": "IT", "exam_type": "ESE", "season": "WINTER", "subject_code": "btitpco7it3t",
                                           "subject_name": " OE-I  Soft Skills ", "semester": "3", "exam_year": "2026"})
        self.assertIsNone(err)
        self.assertEqual(ok["subject_code"], "BTITPC07IT3T")
        self.assertEqual(ok["subject_name"], "Soft Skills")
        for patch in [{"branch": "X"}, {"exam_type": "X"}, {"season": "X"}, {"semester": "9"}, {"semester": "a"},
                      {"exam_year": "1999"}, {"subject_code": "!"}, {"subject_name": ""}]:
            form = {"branch": "IT", "exam_type": "ESE", "season": "WINTER", "subject_code": "BTITPC07IT3T",
                    "subject_name": "CAO", "semester": "3", "exam_year": "2026", **patch}
            self.assertIsNotNone(service.validate_fields(form)[1], patch)


if __name__ == "__main__":
    unittest.main()


class ManualDetails(unittest.TestCase):
    """When the paper cannot be read, the student chooses year, department, exam, season and subject."""

    def setUp(self):
        self.db, self.path = temp_db()
        self.held = upload(self.db, fake_ai(error=AIUnavailable("quota")), photo=make_photo(seed=71))
        self.assertEqual(self.held.kind, "manual")

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def form(self, **over):
        base = {"year": "2", "branch": "IT", "exam_type": "MSE1", "season": "WINTER", "exam_year": "2024",
                "subject_name": "Object Oriented Programming"}
        base.update(over)
        return base

    def test_known_subject_uses_the_catalog_code(self):
        o, err, _ = service.finish_manual(self.db, self.held.token, self.form(exam_type="MSE2"))
        self.assertIsNone(err)
        self.assertEqual(o.kind, "published", o.message)
        self.assertIn("Information Technology", o.message)
        self.assertEqual(counts(self.db), 19)
        self.assertIn("BTITPC05IT3T", o.link)

    def test_unknown_subject_gets_a_made_up_code_and_is_filed(self):
        o, err, _ = service.finish_manual(self.db, self.held.token, self.form(subject_name="Quantum Basket Weaving"))
        self.assertEqual(o.kind, "published", o.message)
        self.assertIn("/subject/MANIT3QUANTUMBASKETWEAVING", o.link)

    def test_summer_means_an_even_semester(self):
        o, _err, _ = service.finish_manual(self.db, self.held.token,
                                           self.form(season="SUMMER", subject_name="Operating Systems"))
        with self.db.session() as c:
            row = c.one("SELECT semester FROM papers WHERE subject_name = 'Operating Systems' AND season = 'SUMMER'")
        self.assertEqual(row["semester"], 4)

    def test_first_year_must_be_applied_science(self):
        _o, err, _ = service.finish_manual(self.db, self.held.token, self.form(year="1", branch="IT"))
        self.assertIn("First year", err)
        _o, err, _ = service.finish_manual(self.db, self.held.token,
                                           self.form(year="1", branch="ASH", subject_name="Engineering Physics"))
        self.assertIn("group", err.lower())      # first year also needs the Chemistry / Physics group
        o, err, _ = service.finish_manual(self.db, self.held.token,
                                          self.form(year="1", branch="ASH", group="PHYSICS",
                                                    subject_name="Engineering Physics"))
        self.assertEqual(o.kind, "published", err)
        self.assertIn("/subject/BTCSBS05SH2T", o.link)

    def test_first_year_group_decides_the_semester_not_the_season(self):
        # Winter exam of a Chemistry group subject: still group 1 (Winter would have meant an odd semester anyway);
        # a SUMMER exam of a Chemistry group subject must also stay in group 1.
        o, err, _ = service.finish_manual(self.db, self.held.token,
                                          self.form(year="1", branch="ASH", group="CHEMISTRY", season="SUMMER",
                                                    subject_name="Engineering Chemistry"))
        self.assertEqual(o.kind, "published", err)
        with self.db.session() as c:
            row = c.one("SELECT semester, subject_code FROM papers WHERE subject_name = 'Engineering Chemistry' "
                        "AND season = 'SUMMER' AND exam_year = 2024")
        self.assertEqual((row["semester"], row["subject_code"]), (1, "BTALBS02SH1T"))

    def test_second_year_cannot_pick_first_year_department(self):
        _o, err, _ = service.finish_manual(self.db, self.held.token, self.form(kind="", branch="ASH"))
        self.assertTrue(err)
        self.assertEqual(counts(self.db), 18)

    def test_missing_or_bad_fields_are_explained(self):
        for over in ({"year": ""}, {"exam_type": "X"}, {"season": ""}, {"exam_year": "abc"}, {"subject_name": " "}):
            _o, err, _ = service.finish_manual(self.db, self.held.token, self.form(**over))
            self.assertTrue(err, over)
        self.assertEqual(counts(self.db), 18)

    def test_the_same_paper_cannot_be_filed_twice(self):
        service.finish_manual(self.db, self.held.token, self.form())
        again = upload(self.db, fake_ai(error=AIUnavailable("quota")), photo=make_photo(seed=72))
        o, _err, _ = service.finish_manual(self.db, again.token, self.form())
        self.assertEqual(o.title, "Already in the app")
        self.assertEqual(counts(self.db), 19)

    def test_unknown_or_used_token_is_refused(self):
        o, _err, _ = service.finish_manual(self.db, "nope", self.form())
        self.assertEqual(o.kind, "rejected")
        service.finish_manual(self.db, self.held.token, self.form())
        o, _err, _ = service.finish_manual(self.db, self.held.token, self.form(exam_type="ESE"))
        self.assertEqual(o.kind, "rejected")
        self.assertEqual(counts(self.db), 19)


class FirstYearGroups(unittest.TestCase):
    """The two first-year groups swap every term, so the printed semester can be the other one."""

    def setUp(self):
        self.db, self.path = temp_db()

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def test_chemistry_group_paper_printed_as_semester_two_is_still_filed(self):
        ai_fn = fake_ai(good_meta(code="BTALBS02SH1T", name="Engineering Chemistry", exam="MSE-I",
                                  term="FY-BTECH(SEM-II) MSE-I S-26 SUMMER - 2026", branch_text="FY"))
        meta_fn = lambda pages: {**ai_fn(pages), "semester_text": "SEM-II"}
        o = upload(self.db, meta_fn, photo=make_photo(seed=81))
        self.assertEqual(o.kind, "published", o.message)
        with self.db.session() as c:
            row = c.one("SELECT semester, branch FROM papers WHERE subject_code = 'BTALBS02SH1T'")
        self.assertEqual((row["semester"], row["branch"]), (1, "ASH"))

    def test_physics_group_paper_printed_as_semester_one_is_still_filed(self):
        ai_fn = fake_ai(good_meta(code="BTALBS04SH2T", name="Engineering Maths-II", exam="MSE-II",
                                  term="FY-BTECH-MSE II-S2026 SUMMER 2026", branch_text="FY"))
        meta_fn = lambda pages: {**ai_fn(pages), "semester_text": "SEM-I"}
        o = upload(self.db, meta_fn, photo=make_photo(seed=82))
        self.assertEqual(o.kind, "published", o.message)
        with self.db.session() as c:
            row = c.one("SELECT semester FROM papers WHERE subject_code = 'BTALBS04SH2T'")
        self.assertEqual(row["semester"], 2)

    def test_same_subject_winter_and_summer_are_two_different_papers(self):
        w = fake_ai(good_meta(code="BTALBS02SH1T", name="Engineering Chemistry", exam="MSE-I",
                              term="MSE-I W-25 WINTER - 2025", branch_text="FY"))
        sm = fake_ai(good_meta(code="BTALBS02SH1T", name="Engineering Chemistry", exam="MSE-I",
                               term="MSE-I S-26 SUMMER - 2026", branch_text="FY"))
        self.assertEqual(upload(self.db, w, photo=make_photo(seed=83)).kind, "published")
        self.assertEqual(upload(self.db, sm, photo=make_photo(seed=84)).kind, "published")
        with self.db.session() as c:
            rows = c.run("SELECT semester, season, exam_year FROM papers WHERE subject_code = 'BTALBS02SH1T' "
                         "ORDER BY exam_year")
        self.assertEqual([(r["semester"], r["season"], r["exam_year"]) for r in rows],
                         [(1, "WINTER", 2025), (1, "SUMMER", 2026)])

    def test_manual_first_year_keeps_season_and_group_apart(self):
        import service
        from helpers import make_photo as mp
        o = upload(self.db, None, photo=mp(seed=85))
        self.assertEqual(o.kind, "manual")
        form = {"year": "1", "branch": "ASH", "group": "PHYSICS", "exam_type": "ESE", "season": "SUMMER",
                "exam_year": "2026", "subject_name": "Engineering Physics"}
        out, err, _ = service.finish_manual(self.db, o.token, form)
        self.assertIsNone(err)
        self.assertEqual(out.kind, "published", out.message)
        with self.db.session() as c:
            row = c.one("SELECT semester, season FROM papers WHERE subject_name = 'Engineering Physics'")
        self.assertEqual((row["semester"], row["season"]), (2, "SUMMER"))

    def test_labels(self):
        import rules
        self.assertEqual(rules.semester_label(1), "Chemistry Group")
        self.assertEqual(rules.semester_label(2), "Physics Group")
        self.assertEqual(rules.semester_label(3), "Semester III")
        self.assertEqual((rules.semester_short(1), rules.semester_short(4)), ("Chemistry", "Sem 4"))


class BundleUpload(unittest.TestCase):
    """One PDF holding several papers: skip the ones already in the app, file the rest."""

    def setUp(self):
        self.db, self.path = temp_db(seed=False)
        self.files = [("p%d.jpg" % i, make_photo(seed=i + 40)) for i in range(7)]   # 7 pages

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def run_bundle(self, papers, files=None):
        split = lambda jpegs: {"papers": papers}
        return service.process_upload(self.db, Cfg(), files or self.files, "ipx",
                                      ai_extract=fake_ai(good_meta()), ai_split=split)

    def paper(self, start, exam, code="BTITPC07IT3T", name="Computer Architecture & Organization", **kw):
        return {"start_page": start, **good_meta(code=code, name=name, exam=exam,
                term=f"SY-BTECH(SEM-III) {exam} W-26 WINTER - 2026", **kw)}

    def test_three_papers_in_one_file_are_filed_separately(self):
        o = self.run_bundle([self.paper(1, "MSE-I"), self.paper(3, "MSE-II"), self.paper(5, "ESE")])
        self.assertEqual(o.kind, "published", o.message)
        with self.db.session() as c:
            rows = c.run("SELECT exam_type, pages FROM papers WHERE subject_code = 'BTITPC07IT3T' ORDER BY exam_type")
        self.assertEqual([(r["exam_type"], r["pages"]) for r in rows], [("ESE", 3), ("MSE1", 2), ("MSE2", 2)])
        self.assertEqual([i["status"] for i in o.items], ["added"] * 3)

    def test_a_paper_already_present_is_skipped_and_the_others_continue(self):
        separate = [("s%d.jpg" % i, make_photo(seed=i + 120)) for i in range(2)]      # a different scan of MSE 2
        first = self.run_bundle([self.paper(1, "MSE-II")], files=separate)           # filed on its own earlier
        self.assertEqual(first.kind, "published", first.message)
        before = counts(self.db)
        o = self.run_bundle([self.paper(1, "MSE-I"), self.paper(3, "MSE-II"), self.paper(5, "ESE")])
        self.assertEqual(counts(self.db), before + 2)        # MSE1 and ESE added, MSE2 skipped
        self.assertEqual([i["status"] for i in o.items], ["added", "duplicate", "added"])

    def test_a_paper_that_cannot_be_read_is_held_for_details_and_the_rest_still_file(self):
        bad = self.paper(3, "MSE-II", code=None, name=None)
        o = self.run_bundle([self.paper(1, "MSE-I"), bad, self.paper(5, "ESE")])
        self.assertEqual([i["status"] for i in o.items], ["added", "needs_details", "added"])
        link = o.items[1]["link"]
        self.assertTrue(link.startswith("/upload/details/"))
        with self.db.session() as c:
            held = store.hold_get(c, link.rsplit("/", 1)[1])
        self.assertEqual(held["pages"], 2)

    def test_everything_already_present_says_so(self):
        papers = [self.paper(1, "MSE-I"), self.paper(4, "ESE")]
        self.run_bundle(papers)
        o = self.run_bundle(papers, files=[("q%d.jpg" % i, make_photo(seed=i + 90)) for i in range(7)])
        self.assertEqual(o.kind, "rejected")
        self.assertEqual({i["status"] for i in o.items}, {"duplicate"})

    def test_pages_before_the_first_header_and_other_colleges_are_skipped(self):
        other = self.paper(5, "ESE", college_text="Some Other College")
        o = self.run_bundle([self.paper(3, "MSE-I"), other])
        self.assertEqual([i["status"] for i in o.items], ["skipped", "added", "skipped"])
        with self.db.session() as c:
            self.assertEqual(c.one("SELECT COUNT(*) AS n FROM papers")["n"], 1)
            self.assertEqual(c.one("SELECT exam_type FROM papers")["exam_type"], "MSE1")

    def test_one_paper_in_a_long_file_is_filed_whole(self):
        o = self.run_bundle([self.paper(1, "MSE-II")])
        self.assertEqual(o.kind, "published", o.message)
        with self.db.session() as c:
            self.assertEqual(c.one("SELECT pages FROM papers WHERE exam_type = 'MSE2'")["pages"], 7)

    def test_ai_down_on_a_long_file_asks_the_student(self):
        def down(_):
            raise AIUnavailable("quota")
        o = service.process_upload(self.db, Cfg(), self.files, "ipy", ai_extract=fake_ai(good_meta()), ai_split=down)
        self.assertEqual(o.kind, "manual")

    def test_even_a_two_page_file_is_split_when_it_holds_two_papers(self):
        o = self.run_bundle([self.paper(1, "MSE-I"), self.paper(2, "MSE-II")], files=self.files[:2])
        self.assertEqual([i["status"] for i in o.items], ["added", "added"])
        with self.db.session() as c:
            rows = c.run("SELECT exam_type, pages FROM papers ORDER BY exam_type")
        self.assertEqual([(r["exam_type"], r["pages"]) for r in rows], [("MSE1", 1), ("MSE2", 1)])

    def test_per_page_answer_shape_is_understood(self):
        m1, m2, m3 = (good_meta(exam=e, term=f"SY-BTECH(SEM-III) {e} W-26 WINTER - 2026") for e in ("MSE-I", "MSE-II", "ESE"))
        blank = {"starts_paper": False, "is_question_paper": True, "header_visible": False}
        answer = {"pages": [{"page": 1, "starts_paper": True, **m1}, {"page": 2, **blank},
                            {"page": 3, "starts_paper": "true", **m2}, {"page": 4, **blank},
                            {"page": 5, "starts_paper": True, **m3}, {"page": 6, **blank}, {"page": 7, **blank}]}
        o = service.process_upload(self.db, Cfg(), self.files, "ipz", ai_extract=fake_ai(good_meta()),
                                   ai_split=lambda j: answer)
        self.assertEqual([i["status"] for i in o.items], ["added"] * 3)
        with self.db.session() as c:
            rows = c.run("SELECT exam_type, pages FROM papers ORDER BY exam_type")
        self.assertEqual([(r["exam_type"], r["pages"]) for r in rows], [("ESE", 3), ("MSE1", 2), ("MSE2", 2)])

    def test_a_long_file_already_stored_as_one_paper_is_replaced_by_the_papers_inside_it(self):
        files = self.files                                  # 7 pages
        norm = __import__("pdfutil").normalize_files(files)
        with self.db.session() as c:                        # the old behaviour: the whole file filed as one paper
            store.insert_paper(c, {"branch": "IT", "semester": 3, "subject_code": "BTITPC07IT3T",
                                   "subject_name": "Computer Architecture & Organization", "exam_type": "MSE2",
                                   "season": "WINTER", "exam_year": 2026, "pages": 7}, norm.pdf, norm.sha256)
        o = self.run_bundle([self.paper(1, "MSE-II"), self.paper(3, "MSE-I"), self.paper(5, "ESE")], files=files)
        self.assertEqual([i["status"] for i in o.items], ["added"] * 3, [i["text"] for i in o.items])
        with self.db.session() as c:
            rows = c.run("SELECT exam_type, pages FROM papers ORDER BY exam_type")
        self.assertEqual([(r["exam_type"], r["pages"]) for r in rows], [("ESE", 3), ("MSE1", 2), ("MSE2", 2)])

    def test_a_real_copy_of_a_stored_long_paper_is_still_refused(self):
        files = self.files
        norm = __import__("pdfutil").normalize_files(files)
        with self.db.session() as c:
            store.insert_paper(c, {"branch": "IT", "semester": 3, "subject_code": "BTITPC07IT3T",
                                   "subject_name": "Computer Architecture & Organization", "exam_type": "MSE2",
                                   "season": "WINTER", "exam_year": 2026, "pages": 7}, norm.pdf, norm.sha256)
        o = self.run_bundle([self.paper(1, "MSE-II")], files=files)      # the AI sees just one paper
        self.assertEqual(o.title, "Already in the app")
        self.assertEqual(counts(self.db), 1)

    def test_an_old_long_entry_with_the_same_exam_is_replaced_even_if_the_file_bytes_differ(self):
        long_files = [("L%d.jpg" % i, make_photo(seed=i + 150)) for i in range(7)]
        with self.db.session() as c:        # filed as one 15-page "paper" by an old version, different bytes
            store.insert_paper(c, {"branch": "IT", "semester": 3, "subject_code": "BTITPC07IT3T",
                                   "subject_name": "Computer Architecture & Organization", "exam_type": "MSE2",
                                   "season": "WINTER", "exam_year": 2026, "pages": 15}, b"%PDF old", "oldhash")
        o = self.run_bundle([self.paper(1, "MSE-II"), self.paper(3, "MSE-I"), self.paper(5, "ESE")], files=long_files)
        self.assertEqual([i["status"] for i in o.items], ["added"] * 3)
        with self.db.session() as c:
            rows = c.run("SELECT exam_type, pages FROM papers ORDER BY exam_type")
        self.assertEqual([(r["exam_type"], r["pages"]) for r in rows], [("ESE", 3), ("MSE1", 2), ("MSE2", 2)])


class ElectiveManual(unittest.TestCase):
    def setUp(self):
        self.db, self.path = temp_db(seed=False)

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def hold(self, seed):
        o = upload(self.db, None, photo=make_photo(seed=seed))
        self.assertEqual(o.kind, "manual")
        return o.token

    def form(self, **kw):
        base = {"year": "2", "branch": "IT", "kind": "OE", "exam_type": "MSE1", "season": "WINTER", "exam_year": "2026",
                "subject_name": "Soft Skills and Presentation Skills"}
        base.update(kw)
        return base

    def test_oe_and_mdm_can_be_chosen_for_years_two_to_four(self):
        for n, (kind, dept, name) in enumerate([("OE", "IT", "Soft Skills and Presentation Skills"),
                                                ("MDM", "AIDS", "Fundamentals of Artificial Intelligence")]):
            out, err, _ = service.finish_manual(self.db, self.hold(170 + n), self.form(kind=kind, branch=dept, subject_name=name))
            self.assertIsNone(err)
            self.assertEqual(out.kind, "published", out.message)
        with self.db.session() as c:
            rows = c.run("SELECT branch, semester, subject_code FROM papers ORDER BY id")
        self.assertEqual([(r["branch"], r["semester"]) for r in rows], [("OE", 3), ("MDM", 3)])
        self.assertTrue(rows[0]["subject_code"].startswith("BTALOE"))      # the catalog code, not a made-up one

    def test_unknown_elective_gets_a_code_without_a_hyphen(self):
        out, err, _ = service.finish_manual(self.db, self.hold(176), self.form(
            kind="OE", branch="CIVIL", subject_name="A Very Long Open Elective Subject Name Here"))
        self.assertIsNone(err)
        with self.db.session() as c:
            r = c.run("SELECT branch, subject_code FROM papers")[0]
        self.assertEqual(r["branch"], "OE")
        self.assertRegex(r["subject_code"], r"^[A-Z0-9]{6,40}$")

    def test_regular_subject_cannot_use_ash_after_first_year(self):
        out, err, _ = service.finish_manual(self.db, self.hold(177), self.form(kind="", branch="ASH"))
        self.assertIsNone(out)
        self.assertIn("department", err)

    def test_first_year_cannot_be_an_elective(self):
        out, err, _ = service.finish_manual(self.db, self.hold(175), self.form(year="1", group="CHEMISTRY"))
        self.assertIsNone(out)
        self.assertIn("First year", err)


class ConnectionPool(unittest.TestCase):
    def test_finished_connections_are_reused_and_dead_ones_are_dropped(self):
        import db as dbm

        class Raw:
            def __init__(self, dead=False): self.dead, self.closed = dead, False
            def rollback(self): pass
            def execute(self, sql):
                if self.dead: raise RuntimeError("closed by the server")
            def close(self): self.closed = True

        pool = dbm._Pool()
        a, b = dbm.Conn(Raw(), True, pool), dbm.Conn(Raw(), True, pool)
        a.close(); b.close()
        self.assertIs(pool.take(), b.raw)               # last one back is the first one out
        bad = Raw(dead=True)
        pool.idle.append((bad, 0.0))                    # idle for a long time and now dead
        got = pool.take()
        self.assertTrue(bad.closed)                     # the dead one was thrown away
        self.assertIs(got, a.raw)
        full = dbm._Pool()
        for _ in range(5):
            dbm.Conn(Raw(), True, full).close()
        self.assertEqual(len(full.idle), dbm._Pool.MAX_IDLE)


class SeveralFilesAtOnce(unittest.TestCase):
    def setUp(self):
        self.db, self.path = temp_db(seed=False)

    def tearDown(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def pdf(self, seed):
        return ("paper%d.pdf" % seed, pdfutil.normalize_files([("a.jpg", make_photo(seed=seed))]).pdf)

    def reader(self):
        exams = iter(["MSE-I", "MSE-II", "ESE"])
        return lambda jpegs: good_meta(exam=next(exams), term="SY-BTECH(SEM-III) X W-26 WINTER - 2026")

    def test_each_pdf_is_its_own_paper(self):
        o = service.process_many(self.db, Cfg(), [self.pdf(301), self.pdf(302), self.pdf(303)], "ip", ai_extract=self.reader())
        self.assertEqual(o.kind, "published", o.message)
        self.assertEqual([i["status"] for i in o.items], ["added"] * 3)
        self.assertEqual(counts(self.db), 3)

    def test_one_bad_file_does_not_stop_the_others(self):
        bad = ("broken.pdf", b"%PDF-1.4 this is not a real pdf")
        o = service.process_many(self.db, Cfg(), [bad, self.pdf(311), self.pdf(312)], "ip", ai_extract=self.reader())
        self.assertEqual([i["status"] for i in o.items], ["skipped", "added", "added"])
        self.assertEqual(counts(self.db), 2)

    def test_a_single_file_behaves_as_before(self):
        o = service.process_many(self.db, Cfg(), [self.pdf(321)], "ip", ai_extract=self.reader())
        self.assertEqual(o.kind, "published")
        self.assertIsNone(o.items)

    def test_photos_together_are_pages_of_one_upload(self):
        seen = []
        def reader(jpegs):
            seen.append(len(jpegs)); return good_meta()
        photos = [("p1.jpg", make_photo(seed=331)), ("p2.jpg", make_photo(seed=332))]
        o = service.process_many(self.db, Cfg(), photos, "ip", ai_extract=reader,
                                 ai_split=lambda jp: {"papers": [{"start_page": 1, **good_meta()}]})
        self.assertEqual(o.kind, "published", o.message)
        self.assertEqual(counts(self.db), 1)


class InstantAdd(unittest.TestCase):
    """The student chose every detail: the paper is filed at once, the AI only checks it afterwards."""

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

    def photos(self, seed):
        return [("p.jpg", make_photo(seed=seed))]

    def boom(self, jpegs):
        raise AssertionError("the AI must not be needed to file the paper")

    def test_a_complete_form_files_the_paper_without_the_ai(self):
        out, check = service.quick_add(self.db, Cfg(), self.photos(401), "ip", self.FORM)
        self.assertEqual(out.kind, "published", out.message)
        self.assertEqual(counts(self.db), 1)
        self.assertIsNotNone(check)

    def test_an_incomplete_form_leaves_the_work_to_the_reader(self):
        self.assertIsNone(service.quick_add(self.db, Cfg(), self.photos(402), "ip", {**self.FORM, "subject_name": ""}))
        self.assertIsNone(service.quick_add(self.db, Cfg(), self.photos(402), "ip", {**self.FORM, "season": ""}))
        self.assertEqual(counts(self.db), 0)

    def test_details_that_do_not_fit_fall_back_to_the_reader(self):
        bad = {**self.FORM, "year": "1", "branch": "IT"}          # first year must be Applied Science
        self.assertIsNone(service.quick_add(self.db, Cfg(), self.photos(403), "ip", bad))
        self.assertEqual(counts(self.db), 0)

    def test_a_long_file_is_left_to_the_reader_to_split(self):
        files = [("p%d.jpg" % i, make_photo(seed=410 + i)) for i in range(3)]
        with mock.patch.object(service, "QUICK_MAX_PAGES", 2):
            self.assertIsNone(service.quick_add(self.db, Cfg(), files, "ip", self.FORM))

    def test_the_printed_header_corrects_a_wrong_choice(self):
        out, check = service.quick_add(self.db, Cfg(), self.photos(404), "ip", self.FORM)
        wrong_exam = good_meta(exam="MSE-II", term="SY-BTECH(SEM-III) MSE-II W-26 WINTER - 2026")
        with self.db.session() as c:
            pid = c.run("SELECT id FROM papers")[0]["id"]
        result = service.verify_filed(self.db, Cfg(), pid, b"x", ai_extract=lambda j: wrong_exam)
        self.assertEqual(result, "corrected")
        with self.db.session() as c:
            self.assertEqual(c.run("SELECT exam_type FROM papers")[0]["exam_type"], "MSE2")

    def test_a_matching_header_changes_nothing_and_an_unclear_one_is_ignored(self):
        out, _ = service.quick_add(self.db, Cfg(), self.photos(405), "ip", self.FORM)
        with self.db.session() as c:
            pid = c.run("SELECT id FROM papers")[0]["id"]
        same = good_meta(exam="MSE-I", term="SY-BTECH(SEM-III) MSE-I W-26 WINTER - 2026")
        self.assertEqual(service.verify_filed(self.db, Cfg(), pid, b"x", ai_extract=lambda j: same), "confirmed")
        self.assertEqual(service.verify_filed(self.db, Cfg(), pid, b"x", ai_extract=lambda j: {"legible": False}), "unchecked")
        self.assertEqual(service.verify_filed(self.db, Cfg(), pid, b"x", ai_extract=self.boom), "unchecked")
        with self.db.session() as c:
            self.assertEqual(c.run("SELECT exam_type FROM papers")[0]["exam_type"], "MSE1")


class AiMadePictures(unittest.TestCase):
    def setUp(self):
        import io
        self.io = io
        self.db, self.path = temp_db()
        self.cfg = Cfg()

    def _png(self, **text):
        from PIL import Image
        from PIL.PngImagePlugin import PngInfo
        info = PngInfo()
        for k, v in text.items():
            info.add_text(k, v)
        buf = self.io.BytesIO()
        Image.new("RGB", (900, 1200), "white").save(buf, "PNG", pnginfo=info)
        return buf.getvalue()

    def test_a_file_that_names_its_generator_is_refused(self):
        import aicheck
        self.assertIsNotNone(aicheck.hard_evidence([("a.png", self._png(parameters="Steps: 20, Model: Stable Diffusion XL"))]))
        out = service.process_upload(self.db, self.cfg, [("a.png", self._png(Software="Midjourney"))], "ip",
                             ai_extract=fake_ai(helpers.good_meta()))
        self.assertEqual(out.kind, "rejected")
        self.assertIn("made by AI", out.message)

    def test_ordinary_photos_scans_and_camera_c2pa_are_never_refused(self):
        import aicheck
        self.assertIsNone(aicheck.hard_evidence([("p.jpg", make_photo())]))
        self.assertIsNone(aicheck.hard_evidence([("p.png", self._png(Software="CamScanner"))]))
        self.assertIsNone(aicheck.hard_evidence([("p.pdf", helpers.make_pdf_bytes())]))
        marked = b"\xff\xd8\xff\xe1 c2pa captured with camera " + b"\0" * 20
        self.assertIsNone(aicheck.hard_evidence([("p.jpg", marked)]))

    def test_one_signal_alone_never_rejects_two_must_agree(self):
        import aicheck
        sure = lambda data, url: 0.97
        unsure = lambda data, url: 0.4
        self.assertTrue(aicheck.two_signals({"looks_generated": True}, b"x", "http://d", 0.9, ask=sure))
        self.assertFalse(aicheck.two_signals({"looks_generated": True}, b"x", "http://d", 0.9, ask=unsure))
        self.assertFalse(aicheck.two_signals({"looks_generated": False}, b"x", "http://d", 0.9, ask=sure))
        self.assertFalse(aicheck.two_signals({"looks_generated": True}, b"x", "", 0.9, ask=sure))      # no detector set
        self.assertFalse(aicheck.two_signals({"looks_generated": True}, b"x", "http://d", 0.9, ask=lambda d, u: None))

    def test_an_honest_paper_the_reader_calls_generated_is_still_added_without_a_detector(self):
        out = service.process_upload(self.db, self.cfg, [("a.jpg", make_photo())], "ip",
                             ai_extract=fake_ai(helpers.good_meta(code="BTITPC02IT3T", name="Discrete Structures & Graph Theory",
                                                      exam="ESE (W-2026)", term="ESE (W-2026)", looks_generated=True)))
        self.assertEqual(out.kind, "published", out.message)


class UnverifiedTag(AiMadePictures):
    def _publish(self, **extra):
        meta = helpers.good_meta(code="BTITPC02IT3T", name="Discrete Structures & Graph Theory",
                                 exam="ESE (W-2026)", term="ESE (W-2026)", **extra)
        return service.process_upload(self.db, self.cfg, [("a.jpg", make_photo())], "ip", ai_extract=fake_ai(meta))

    def test_a_paper_the_reader_doubts_is_kept_and_tagged(self):
        self.assertEqual(self._publish(looks_generated=True).kind, "published")
        with self.db.session() as c:
            p = store.paper_by_key(c, "BTITPC02IT3T", "ESE", "WINTER", 2026)
            self.assertIn(p["id"], store.unverified_ids(c))
            store.delete_paper(c, p["id"])
            self.assertNotIn(p["id"], store.unverified_ids(c))

    def test_an_ordinary_paper_gets_no_tag(self):
        self.assertEqual(self._publish(looks_generated=False).kind, "published")
        with self.db.session() as c:
            self.assertEqual(store.unverified_ids(c), set())


class SecondCopyCompare(unittest.TestCase):
    """A second copy of a paper that is already here is compared, in the background, by its questions."""
    Q1 = ["Define a stack and list two applications of it in detail.", "Explain the working of a binary search tree with an example.",
          "Write an algorithm to reverse a linked list of 25 nodes.", "Differentiate between BFS and DFS traversal of a graph.",
          "What is hashing? Explain collision handling with 3 methods."]
    Q2 = ["Define a queue and list two applications of it in detail.", "Explain the working of an AVL tree with an example.",
          "Write an algorithm to sort a linked list of 90 nodes.", "Differentiate between Prim and Kruskal algorithms for a graph.",
          "What is recursion? Explain tail recursion with 7 examples."]

    def test_compare_same_changed_and_too_short(self):
        import compare
        noisy = [q.replace("e", "c", 1) for q in self.Q1]          # a scan with a few misread letters
        self.assertEqual(compare.compare(self.Q1, noisy)[0], "match")
        self.assertEqual(compare.compare(self.Q1, self.Q2)[0], "differ")
        numbers = [q.replace("25", "52") for q in self.Q1]          # same words, other numbers
        self.assertIn(compare.compare(self.Q1, numbers)[0], ("match", "differ"))
        self.assertEqual(compare.compare(self.Q1[:2], self.Q1[:2])[0], "unclear")
        self.assertEqual(compare.compare(self.Q1, self.Q1[:3])[0], "match")     # a partial copy is not a conflict

    def setUp(self):
        import helpers
        self.db, self.path = helpers.temp_db(seed=False)

    def paper(self, pdf=b"%PDF-first"):
        import store
        with self.db.session() as c:
            pid = store.insert_paper(c, {"branch": "IT", "semester": 3, "subject_code": "BTITPC07IT3T", "subject_name": "DSA",
                                         "exam_type": "MSE1", "season": "WINTER", "exam_year": 2026, "pages": 1}, pdf, "h0")
        return pid

    def run_queue(self, answers):
        import compare, store
        calls = iter(answers)
        compare_pdf = lambda pdf, extract: extract(None)
        orig = compare._questions_of
        compare._questions_of = lambda pdf, extract: next(calls)
        try:
            return compare.run_pending(self.db, lambda j: None)
        finally:
            compare._questions_of = orig

    def queue(self, pid, who, sha):
        import store
        with self.db.session() as c:
            return store.version_queue(c, pid, who, b"%PDF-" + sha.encode(), sha, 1)

    def test_matching_copy_confirms_and_is_deleted(self):
        import store
        pid = self.paper()
        self.assertTrue(self.queue(pid, "a", "s1"))
        self.assertFalse(self.queue(pid, "a", "s2"))               # the same person twice: nothing more to compare
        self.run_queue([self.Q1, self.Q1])                        # stored paper first (cached), then the copy
        with self.db.session() as c:
            self.assertEqual(store.confirm_counts(c), {pid: 2})
            self.assertEqual(store.disputed_ids(c), set())
            self.assertEqual(store.versions_queued(c), [])

    def test_different_copy_waits_and_two_agreeing_copies_replace_the_first(self):
        import store
        pid = self.paper()
        self.queue(pid, "a", "s1")
        self.run_queue([self.Q1, self.Q2])
        with self.db.session() as c:
            self.assertEqual(store.disputed_ids(c), {pid})
            self.assertEqual(store.paper_file(c, pid), b"%PDF-first")      # the stored paper never changed
        self.queue(pid, "b", "s2")
        self.run_queue([self.Q2])                                           # agrees with the waiting copy
        with self.db.session() as c:
            self.assertEqual(store.paper_file(c, pid), b"%PDF-s1")          # the version two people agree on is now shown
            self.assertEqual(store.confirm_counts(c), {pid: 2})
            self.assertEqual(store.disputed_ids(c), {pid})                  # the old first copy waits, nothing is lost

    def test_ai_down_keeps_the_copy_queued(self):
        import ai, compare, store
        pid = self.paper()
        self.queue(pid, "a", "s1")
        def boom(jpegs):
            raise ai.AIUnavailable("busy")
        orig = compare._questions_of
        compare._questions_of = lambda pdf, extract: boom(None)
        try:
            compare.run_pending(self.db, lambda j: None)
        finally:
            compare._questions_of = orig
        with self.db.session() as c:
            self.assertEqual(len(store.versions_queued(c)), 1)
