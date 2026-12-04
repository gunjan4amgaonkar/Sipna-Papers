import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import catalog  # noqa: E402
import rules  # noqa: E402

CAT = catalog.load()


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
        a = rules.analyze(meta())
        self.assertIsNone(a.reject)
        self.assertEqual(a.issues, [])
        self.assertTrue(a.complete)
        self.assertEqual((a.exam_type, a.season, a.exam_year, a.semester), ("MSE2", "WINTER", 2026, 3))

    def test_exam_is_read_from_the_paper(self):
        for exam_text, term_text, want in [
                ("MSE-I", "MSE-I W-26 WINTER - 2026", "MSE1"),
                ("MSE-II", "MSE-II W-26 WINTER - 2026", "MSE2"),
                ("ESE (W-2026)", "ESE (W-2026)", "ESE")]:
            a = rules.analyze(meta(exam_text=exam_text, term_text=term_text), CAT)
            self.assertEqual(a.exam_type, want)

    def test_department_comes_from_the_subject_list_then_the_code_letters(self):
        self.assertEqual(rules.analyze(meta(), CAT).branch, "IT")
        # open electives and MDM subjects have their own sections, whichever department offers them
        self.assertEqual(rules.analyze(meta(course_code="BTALMD11AD3T", course_name="Fundamentals of AI"), CAT).branch, "MDM")
        self.assertEqual(rules.analyze(meta(course_code="BTALOE03IT3T", course_name="Soft Skills"), CAT).branch, "OE")
        self.assertEqual(rules.analyze(meta(course_code="BTALOE11SH3T", course_name="Quantitative Aptitude"), CAT).branch, "OE")
        # Engineering Maths III is offered by S&H but taken (and filed) by one department
        self.assertEqual(rules.analyze(meta(course_code="BTADBS07SH3T", course_name="Engineering Mathematics-III"), CAT).branch, "AIDS")
        self.assertEqual(rules.analyze(meta(course_code="BTMEBS07SH3T", course_name="Applied Mathematics"), CAT).branch, "MECH")

    def test_first_year_goes_to_ash(self):
        a = rules.analyze(meta(course_code="BTSHBS01SH1T", course_name="Engineering Physics", semester_text="SEM-I",
                               term_text="FY-BTECH(SEM-I) MSE-II W-26 WINTER - 2026"), CAT)
        self.assertEqual((a.branch, a.semester), ("ASH", 1))

    def test_first_year_codes_of_one_course_are_filed_under_one_code(self):
        base = dict(semester_text="SEM-I", term_text="FY-BTECH(SEM-I) MSE-I W-26 WINTER - 2026", exam_text="MSE-I",
                    course_name="Basics of Python")
        cs = rules.analyze(meta(course_code="BTCSES03CS1T", **base), CAT)
        it = rules.analyze(meta(course_code="BTITES03IT1T", **base), CAT)
        self.assertEqual((cs.subject_code, cs.branch, cs.semester), ("BTCSES03CS1T", "ASH", 1))
        self.assertEqual((it.subject_code, it.branch, it.semester), ("BTCSES03CS1T", "ASH", 1))
        self.assertEqual(cs.issues, [])
        self.assertEqual(it.issues, [])

    def test_first_year_shared_subject_with_other_department_letters_still_goes_to_ash(self):
        a = rules.analyze(meta(course_code="BTALES01ME1T", course_name="Engineering Graphics", semester_text="SEM-I",
                               term_text="FY-BTECH(SEM-I) MSE-I W-26 WINTER - 2026", exam_text="MSE-I"), CAT)
        self.assertEqual((a.branch, a.semester), ("ASH", 1))

    def test_semester_that_disagrees_with_the_subject_list_goes_to_review(self):
        a = rules.analyze(meta(semester_text="SEM-V", term_text="SY-BTECH(SEM-V) MSE-II W-26 WINTER - 2026"), CAT)
        self.assertTrue(any("semester" in i.lower() for i in a.issues))

    def test_department_bracket_is_cross_checked(self):
        self.assertEqual(rules.analyze(meta(branch_text="IT"), CAT).issues, [])
        self.assertTrue(rules.analyze(meta(branch_text="CE"), CAT).issues)
        self.assertEqual(rules.parse_branch_text("S.Y. B. Tech. (AD)"), "AIDS")
        self.assertIsNone(rules.parse_branch_text("Engineering"))

    def test_not_a_paper(self):
        self.assertIsNotNone(rules.analyze(meta(is_question_paper=False)).reject)
        self.assertIsNotNone(rules.analyze(meta(header_visible=False)).reject)
        self.assertIsNotNone(rules.analyze(meta(is_question_paper="false")).reject)

    def test_missing_pieces_go_to_review_never_guessed(self):
        for key in ["course_code", "course_name", "term_text", "semester_text"]:
            a = rules.analyze(meta(**{key: None, **({"exam_text": "MSE-II"} if key == "term_text" else {}),
                                      **({"season": None, "year": None} if key == "term_text" else {})}),
                              )
            if key == "semester_text":
                # the semester is also printed in term_text, so it can still be read
                continue
            self.assertIsNone(a.reject, key)
            self.assertFalse(a.complete, key)
            self.assertTrue(a.issues, key)

    def test_no_ai_means_review(self):
        a = rules.analyze(None)
        self.assertFalse(a.complete)
        self.assertTrue(a.issues)
        self.assertIsNone(a.reject)
        self.assertTrue(rules.analyze("garbage").issues)

    def test_unknown_branch_letters_need_review(self):
        a = rules.analyze(meta(course_code="BTXXPC07ZZ3T"))
        self.assertIsNone(a.reject)
        self.assertTrue(any("department letters" in i for i in a.issues))

    def test_code_not_in_the_list_is_filed_by_its_letters(self):
        a = rules.analyze(meta(course_code="BTCSPC07CS3T", course_name="Operating Systems"), CAT)
        self.assertEqual((a.branch, a.issues), ("CSE", []))

    def test_ocr_style_code_mistakes_are_repaired(self):
        a = rules.analyze(meta(course_code="BTITPCO7IT3T"))
        self.assertEqual(a.subject_code, "BTITPC07IT3T")

    def test_season_year_from_ese_header(self):
        a = rules.analyze(meta(exam_text="ESE (W-2026)", term_text="ESE (W-2026)", season=None, year=None,
                               semester_text="Semester-III"))
        self.assertEqual((a.exam_type, a.season, a.exam_year, a.semester), ("ESE", "WINTER", 2026, 3))
        self.assertTrue(a.complete)


class KnownSubjects(unittest.TestCase):
    known = [{"subject_code": "BTITPC03IT3T", "subject_name": "Data Structures & Algorithm", "semester": 3, "branch": "IT"}]

    def a(self, **kw):
        return rules.analyze(meta(course_code=kw.get("code", "BTITPC03IT3T"),
                                  course_name=kw.get("name", "Data Structures & Algorithm")))

    def test_same_subject_is_fine(self):
        self.assertEqual(rules.check_against_known(self.a(), self.known), [])

    def test_known_code_with_other_name_is_flagged(self):
        self.assertTrue(rules.check_against_known(self.a(name="Thermodynamics"), self.known))

    def test_code_one_character_off_with_a_similar_name_is_flagged(self):
        a = self.a(code="BTITPC08IT3T", name="Data Structures & Algorithms")
        self.assertTrue(rules.check_against_known(a, self.known))
        self.assertEqual(rules.check_against_known(a, self.known, in_catalog=True), [])   # catalog codes are exact

    def test_code_one_character_off_with_a_different_name_is_a_different_subject(self):
        self.assertEqual(rules.check_against_known(self.a(code="BTITPC08IT3T", name="Whatever"), self.known), [])

    def test_new_far_away_code_is_fine(self):
        self.assertEqual(rules.check_against_known(self.a(code="BTITPC77IT3T", name="Cloud Computing"), self.known), [])


class CollegeCheck(unittest.TestCase):
    def test_sipna_is_accepted(self):
        for text in ("Sipna College of Engineering and Technology, Amravati.", "SIPNA COET AMRAVATI",
                     "Sipna's College", "Sipana College of Engineering"):
            self.assertIsNone(rules.analyze(meta(college_text=text)).reject, text)

    def test_other_college_gets_generic_message(self):
        for text in ("Indian Institute of Technology Bombay", "Prof Ram Meghe Institute, Amravati", "", None):
            a = rules.analyze(meta(college_text=text))
            self.assertEqual(a.reject, rules.NOT_VALID, text)

    def test_message_does_not_name_the_reason(self):
        self.assertNotIn("college", rules.NOT_VALID.lower())
        self.assertNotIn("sipna", rules.NOT_VALID.lower())

    def test_blurry_scan_is_not_rejected_as_a_wrong_college(self):
        a = rules.analyze(meta(college_text=None, legible=False))
        self.assertIsNone(a.reject)
        self.assertTrue(a.issues)

    def test_other_college_checked_before_exam_mismatch(self):
        a = rules.analyze(meta(college_text="IIT Bombay", exam_text="MSE-I"))
        self.assertEqual(a.reject, rules.NOT_VALID)


if __name__ == "__main__":
    unittest.main()


class Electives(unittest.TestCase):
    def test_code_letters_decide_oe_and_mdm_but_only_from_semester_three(self):
        self.assertEqual(rules.elective_branch("BTALOE03IT3T"), "OE")
        self.assertEqual(rules.elective_branch("BTALMD21AD5T"), "MDM")
        self.assertIsNone(rules.elective_branch("BTALOE03IT1T"))     # first year has no electives
        self.assertIsNone(rules.elective_branch("BTITPC07IT3T"))
        self.assertIsNone(rules.elective_branch(None))

    def test_unknown_elective_code_is_still_filed_in_its_section(self):
        a = rules.analyze(meta(course_code="BTALOE77CE5T", course_name="Disaster Management",
                               semester_text="SEM-V", term_text="TY-BTECH(SEM-V) MSE-I W-26 WINTER - 2026",
                               exam_text="MSE-I"), CAT)
        self.assertEqual((a.branch, a.semester), ("OE", 5))
        self.assertEqual(a.issues, [])

    def test_a_students_own_department_bracket_never_clashes_with_an_elective(self):
        a = rules.analyze(meta(course_code="BTALOE03IT3T", course_name="Soft Skills", branch_text="CIVIL"), CAT)
        self.assertEqual(a.branch, "OE")
        self.assertEqual(a.issues, [])


class PrintedMdm(unittest.TestCase):
    def test_printed_text_is_read(self):
        for t in ("MDM-I", "Multidisciplinary Minor", "Multi Disciplinary Minor (MDM)"):
            self.assertEqual(rules.printed_elective(t), "MDM", t)
        for t in (None, "", "Open Elective", "Professional Core"):
            self.assertIsNone(rules.printed_elective(t), t)

    def test_paper_marked_mdm_goes_to_mdm_whatever_the_code(self):
        a = rules.analyze(meta(course_code="BTALMD11AD3T", course_name="Fundamentals of Artificial Intelligence",
                               elective_text="MDM"), CAT)
        self.assertEqual((a.branch, a.semester), ("MDM", 3))

    def test_mdm_only_subject_goes_to_mdm_even_without_the_word(self):
        a = rules.analyze(meta(course_code="BTAIPC05AD3T", course_name="Fundamentals of Artificial Intelligence"), CAT)
        self.assertEqual(a.branch, "MDM")
        self.assertTrue(rules.is_mdm_only("Fundamentals of  Artificial Intelligence"))

    def test_normal_paper_stays_in_its_department(self):
        a = rules.analyze(meta(elective_text=None), CAT)
        self.assertEqual(a.branch, "IT")

    def test_name_with_mdm_suffix(self):
        self.assertEqual(rules.clean_mdm_name("Fundamentals of Artificial Intelligence - MDM"), "Fundamentals of Artificial Intelligence")
        self.assertEqual(rules.clean_mdm_name("Data Structures"), "Data Structures")
        a = rules.analyze(meta(course_name="Fundamentals of Artificial Intelligence - MDM", course_code="BTAIDS301T"), CAT)
        self.assertEqual((a.branch, a.subject_name), ("MDM", "Fundamentals of Artificial Intelligence"))

    def test_mdm_paper_ignores_code_and_branch_and_uses_subject_and_semester(self):
        for code in ("BTAIDS301T", "BTITPC07IT3T", "BTCSPC01CS3T", None):
            a = rules.analyze(meta(course_code=code, course_name="Fundamentals of AI - MDM", branch_text="CIVIL"), CAT)
            self.assertEqual((a.branch, a.semester, a.subject_name),
                             ("MDM", 3, "Fundamentals of Artificial Intelligence"), code)
            self.assertEqual(a.subject_code, rules.mdm_code(3, "Fundamentals of Artificial Intelligence"))
            self.assertEqual(a.issues, [], code)

    def test_two_departments_share_one_mdm_subject_code(self):
        a = rules.analyze(meta(course_code="BTAIDS301T", course_name="Data Structure", elective_text="MDM-I"), CAT)
        b = rules.analyze(meta(course_code="BTCSMD11CS3T", course_name="Data Structure (MDM)"), CAT)
        self.assertEqual(a.subject_code, b.subject_code)

    def test_department_subject_with_same_name_is_not_taken_for_mdm(self):
        a = rules.analyze(meta(course_name="Data Structures", course_code="BTITPC03IT3T"), CAT)
        self.assertNotEqual(a.branch, "MDM")

    def test_professional_elective_papers_go_to_their_pec_group_section(self):
        for code, name in [("BTITPE01IT5T", "Data Science"), ("BTCSPE03CS5T", "Internet of Things")]:
            a = rules.analyze(meta(course_code=code, course_name=name, semester_text="SEM-V",
                                   term_text="TY-BTECH(SEM-V) MSE-II W-26 WINTER - 2026"), CAT)
            self.assertEqual((a.branch, a.semester), ("PEC1", 5))
        a = rules.analyze(meta(course_code="BTITPC14IT5T", course_name="Compiler Design", semester_text="SEM-V",
                               term_text="TY-BTECH(SEM-V) MSE-II W-26 WINTER - 2026"), CAT)
        self.assertEqual(a.branch, "IT")                          # a compulsory subject stays with its department


class ForgivingSearch(unittest.TestCase):
    def hit(self, name, text):
        return rules.name_matches(name, rules.parse_search(text)["words"])

    def test_typing_mistakes_and_nicknames_find_the_subject(self):
        self.assertTrue(self.hit("Database Management System", "databse"))
        self.assertTrue(self.hit("Database Management System", "dbms"))
        self.assertTrue(self.hit("Computer Organization and Architecture", "archtecture"))
        self.assertTrue(self.hit("Machine Learning", "ml"))
        self.assertTrue(self.hit("Theory of Computation", "toc"))

    def test_initials_in_any_order_and_one_letter(self):
        self.assertTrue(self.hit("Computer Organization and Architecture", "cao"))
        self.assertTrue(self.hit("Computer Architecture & Organization", "coa"))
        self.assertTrue(self.hit("Computer Architecture & Organization", "c"))

    def test_short_words_are_not_found_inside_other_words(self):
        self.assertFalse(self.hit("Fundamentals of Stock Market", "toc"))
        self.assertFalse(self.hit("Digital Marketing", "xyz"))
