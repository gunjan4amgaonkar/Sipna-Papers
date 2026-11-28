import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rules  # noqa: E402


def meta(**kw):
    base = dict(is_question_paper=True, header_visible=True, legible=True,
                college_text="Sipna College of Engineering and Technology, Amravati.",
                exam_text="MSE-II", term_text="SY-BTECH(SEM-III) MSE-II W-26 WINTER - 2026",
                season="WINTER", year=2026, semester_text="SEM-III",
                course_code="BTITPC07IT3T", course_name="Computer Architecture & Organization")
    base.update(kw)
    return base


class Parsing(unittest.TestCase):
    def test_codes_from_the_real_papers(self):
        for raw, want in [("BTITPC07IT3T", "BTITPC07IT3T"), ("BTITPCO7IT3T", "BTITPC07IT3T"),
                          ("bt it pc 07 it 3 t", "BTITPC07IT3T"), ("BTALMD11AD3T", "BTALMD11AD3T"),
                          ("BTALOE03IT3T", "BTALOE03IT3T"), ("BTITHM01IT3T", "BTITHM01IT3T"),
                          ("BTITPC0lIT3T", "BTITPC01IT3T"), ("BTITPC02IT3T", "BTITPC02IT3T")]:
            self.assertEqual(rules.normalize_code(raw), want, raw)
        self.assertIsNone(rules.normalize_code(None))
        self.assertIsNone(rules.normalize_code("AB"))
        self.assertIsNone(rules.normalize_code(12345))

    def test_branch_letters_rule_from_the_user(self):
        # "branch name in short at 3rd and 4th place from the last"
        self.assertEqual(rules.branch_letters("BTITPC07IT3T"), "IT")
        self.assertEqual(rules.branch_letters("BTALMD11AD3T"), "AD")

    def test_exam_names(self):
        cases = {"MSE-I": "MSE1", "MSE-II": "MSE2", "MSE - II": "MSE2", "MSE 1": "MSE1", "mse2": "MSE2",
                 "SY-BTECH(SEM-III) MSE-I W-26 WINTER - 2026": "MSE1",
                 "SY-BTECH(SEM-III)MSE-II W-26 WINTER - 2026": "MSE2",
                 "ESE (W-2026)": "ESE", "ESE": "ESE", "End Semester Examination": "ESE", "Mid Sem 2": "MSE2"}
        for text, want in cases.items():
            self.assertEqual(rules.parse_exam(text), want, text)
        for text in ["", None, "Unit test", "MSE", 5]:
            self.assertIsNone(rules.parse_exam(text), repr(text))

    def test_season_and_year(self):
        self.assertEqual(rules.parse_term("SY-BTECH(SEM-III) MSE-I W-26 WINTER - 2026"), ("WINTER", 2026))
        self.assertEqual(rules.parse_term("ESE (W-2026)"), ("WINTER", 2026))
        self.assertEqual(rules.parse_term("MSE-II (W-2026)"), ("WINTER", 2026))
        self.assertEqual(rules.parse_term("S-27"), ("SUMMER", 2027))
        self.assertEqual(rules.parse_term("Summer 2027"), ("SUMMER", 2027))
        self.assertEqual(rules.parse_term("nothing here"), (None, None))
        self.assertEqual(rules.parse_term(None), (None, None))

    def test_semester(self):
        self.assertEqual(rules.parse_semester("SY-BTECH(SEM-III) MSE-I W-26"), 3)
        self.assertEqual(rules.parse_semester("Semester-III"), 3)
        self.assertEqual(rules.parse_semester("III"), 3)
        self.assertEqual(rules.parse_semester("3"), 3)
        self.assertEqual(rules.parse_semester(None, "SEM-VIII"), 8)
        self.assertIsNone(rules.parse_semester("hello"))
        self.assertIsNone(rules.parse_semester("9"))

    def test_names(self):
        self.assertEqual(rules.clean_name("OE-I Soft Skills and Presentation Skills"), "Soft Skills and Presentation Skills")
        self.assertEqual(rules.clean_name("MDM - I- Fundamentals of Artificial Intelligence"), "Fundamentals of Artificial Intelligence")
        self.assertEqual(rules.clean_name("VLSI Design"), "VLSI Design")
        self.assertEqual(rules.clean_name("Data Structures & Algorithm"), "Data Structures & Algorithm")
        self.assertIsNone(rules.clean_name(""))
        self.assertIsNone(rules.clean_name(None))

    def test_year_of_semester(self):
        self.assertEqual([rules.year_of_semester(s) for s in range(1, 9)], [1, 1, 2, 2, 3, 3, 4, 4])

    def test_one_edit(self):
        self.assertTrue(rules.within_one_edit("BTITPC03IT3T", "BTITPC08IT3T"))
        self.assertTrue(rules.within_one_edit("ABCDEF", "ABCDEFG"))
        self.assertFalse(rules.within_one_edit("ABCDEF", "ABCDEF"))
        self.assertFalse(rules.within_one_edit("ABCDEF", "ABCXYF"))


class Analyze(unittest.TestCase):
    def test_good_paper_is_complete(self):
        a = rules.analyze(meta(), "IT", "MSE2")
        self.assertIsNone(a.reject)
        self.assertEqual(a.issues, [])
        self.assertTrue(a.complete)
        self.assertEqual((a.exam_type, a.season, a.exam_year, a.semester), ("MSE2", "WINTER", 2026, 3))

    def test_wrong_exam_is_rejected_both_ways(self):
        a = rules.analyze(meta(exam_text="MSE-I", term_text="MSE-I W-26 WINTER - 2026"), "IT", "MSE2")
        self.assertIn("MSE 1", a.reject)
        self.assertIn("MSE 2", a.reject)
        a = rules.analyze(meta(exam_text="MSE-II"), "IT", "MSE1")
        self.assertIsNotNone(a.reject)
        a = rules.analyze(meta(exam_text="ESE (W-2026)", term_text="ESE (W-2026)"), "IT", "MSE1")
        self.assertIsNotNone(a.reject)
        a = rules.analyze(meta(exam_text="MSE-I", term_text="MSE-I W-26 WINTER - 2026"), "IT", "ESE")
        self.assertIsNotNone(a.reject)

    def test_wrong_department_is_rejected(self):
        a = rules.analyze(meta(), "CSE", "MSE2")
        self.assertIn("Information Technology", a.reject)
        a = rules.analyze(meta(course_code="BTALMD11AD3T"), "IT", "MSE2")
        self.assertIn("Artificial Intelligence", a.reject)
        a = rules.analyze(meta(course_code="BTALMD11AD3T", course_name="Fundamentals of AI"), "AIDS", "MSE2")
        self.assertIsNone(a.reject)

    def test_not_a_paper(self):
        self.assertIsNotNone(rules.analyze(meta(is_question_paper=False), "IT", "MSE2").reject)
        self.assertIsNotNone(rules.analyze(meta(header_visible=False), "IT", "MSE2").reject)
        self.assertIsNotNone(rules.analyze(meta(is_question_paper="false"), "IT", "MSE2").reject)

    def test_missing_pieces_go_to_review_never_guessed(self):
        for key in ["course_code", "course_name", "term_text", "semester_text"]:
            a = rules.analyze(meta(**{key: None, **({"exam_text": "MSE-II"} if key == "term_text" else {}),
                                      **({"season": None, "year": None} if key == "term_text" else {})}),
                              "IT", "MSE2")
            if key == "semester_text":
                # the semester is also printed in term_text, so it can still be read
                continue
            self.assertIsNone(a.reject, key)
            self.assertFalse(a.complete, key)
            self.assertTrue(a.issues, key)

    def test_no_ai_means_review(self):
        a = rules.analyze(None, "IT", "MSE2")
        self.assertFalse(a.complete)
        self.assertTrue(a.issues)
        self.assertIsNone(a.reject)
        self.assertTrue(rules.analyze("garbage", "IT", "MSE2").issues)

    def test_unknown_branch_letters_need_review(self):
        a = rules.analyze(meta(course_code="BTXXPC07ZZ3T"), "IT", "MSE2")
        self.assertIsNone(a.reject)
        self.assertTrue(any("branch letters" in i for i in a.issues))

    def test_likely_letters_accept_but_never_reject(self):
        a = rules.analyze(meta(course_code="BTCSPC07CS3T", course_name="Operating Systems"), "CSE", "MSE2")
        self.assertEqual(a.issues, [])
        a = rules.analyze(meta(course_code="BTCSPC07CS3T", course_name="Operating Systems"), "IT", "MSE2")
        self.assertIsNone(a.reject)          # guess letters never cause a hard "no"
        self.assertTrue(a.issues)            # but a human looks

    def test_ocr_style_code_mistakes_are_repaired(self):
        a = rules.analyze(meta(course_code="BTITPCO7IT3T"), "IT", "MSE2")
        self.assertEqual(a.subject_code, "BTITPC07IT3T")

    def test_season_year_from_ese_header(self):
        a = rules.analyze(meta(exam_text="ESE (W-2026)", term_text="ESE (W-2026)", season=None, year=None,
                               semester_text="Semester-III"), "IT", "ESE")
        self.assertEqual((a.exam_type, a.season, a.exam_year, a.semester), ("ESE", "WINTER", 2026, 3))
        self.assertTrue(a.complete)


class KnownSubjects(unittest.TestCase):
    known = [{"subject_code": "BTITPC03IT3T", "subject_name": "Data Structures & Algorithm", "semester": 3, "branch": "IT"}]

    def a(self, **kw):
        return rules.analyze(meta(course_code=kw.get("code", "BTITPC03IT3T"),
                                  course_name=kw.get("name", "Data Structures & Algorithm")), "IT", "MSE2")

    def test_same_subject_is_fine(self):
        self.assertEqual(rules.check_against_known(self.a(), self.known), [])

    def test_known_code_with_other_name_is_flagged(self):
        self.assertTrue(rules.check_against_known(self.a(name="Thermodynamics"), self.known))

    def test_code_one_character_off_is_flagged(self):
        self.assertTrue(rules.check_against_known(self.a(code="BTITPC08IT3T", name="Whatever"), self.known))

    def test_new_far_away_code_is_fine(self):
        self.assertEqual(rules.check_against_known(self.a(code="BTITPC77IT3T", name="Cloud Computing"), self.known), [])


class CollegeCheck(unittest.TestCase):
    def test_sipna_is_accepted(self):
        for text in ("Sipna College of Engineering and Technology, Amravati.", "SIPNA COET AMRAVATI",
                     "Sipna's College", "Sipana College of Engineering"):
            self.assertIsNone(rules.analyze(meta(college_text=text), "IT", "MSE2").reject, text)

    def test_other_college_gets_generic_message(self):
        for text in ("Indian Institute of Technology Bombay", "Prof Ram Meghe Institute, Amravati", "", None):
            a = rules.analyze(meta(college_text=text), "IT", "MSE2")
            self.assertEqual(a.reject, rules.NOT_VALID, text)

    def test_message_does_not_name_the_reason(self):
        self.assertNotIn("college", rules.NOT_VALID.lower())
        self.assertNotIn("sipna", rules.NOT_VALID.lower())

    def test_blurry_scan_goes_to_review_not_reject(self):
        a = rules.analyze(meta(college_text=None, legible=False), "IT", "MSE2")
        self.assertIsNone(a.reject)
        self.assertTrue(a.issues)

    def test_other_college_checked_before_exam_mismatch(self):
        a = rules.analyze(meta(college_text="IIT Bombay", exam_text="MSE-I"), "IT", "MSE2")
        self.assertEqual(a.reject, rules.NOT_VALID)


if __name__ == "__main__":
    unittest.main()
