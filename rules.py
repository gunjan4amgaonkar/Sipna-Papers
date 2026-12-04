"""All the decision rules, as plain functions (no database, no AI) so they can be tested.

Vocabulary used everywhere in the app
  exam_type : 'MSE1' | 'MSE2' | 'ESE'
  season    : 'WINTER' | 'SUMMER'
  branch    : one of the codes in ALL_SECTIONS
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

DEPARTMENTS = [
    ("CSE", "Computer Science & Engineering"),
    ("ENTC", "Electronics & Telecommunication"),
    ("IT", "Information Technology"),
    ("CIVIL", "Civil Engineering"),
    ("MECH", "Mechanical Engineering"),
    ("AIDS", "Artificial Intelligence & Data Science"),
    ("ASH", "Applied Science & Humanities (First Year)"),
]
DEPARTMENT_NAMES = dict(DEPARTMENTS)
# Open electives and MDM subjects are offered by every department and differ a lot, so they have their own
# sections, and inside each one a page per department: "OE-IT" = open electives offered by IT. They exist
# from semester 3 onwards, never in first year. "OE" and "MDM" themselves are only the pages that list
# the departments; no paper is filed directly under them.
# Professional electives: one section per PEC group the time-table prints ("PEC-1" in semester 5, "PEC-2" in semester 6 ...).
# A group shows up on the home page only once a time-table (or a paper) puts something in it. "PEC" itself holds papers of a
# professional elective whose group is not known yet (no time-table for that semester); a time-table moves them to their group.
PEC_GROUPS = [(f"PEC{n}", f"Professional Elective {n} (PEC-{n})") for n in range(1, 7)]
PEC_GROUP_CODES = tuple(code for code, _ in PEC_GROUPS)
ELECTIVE_KINDS = [("OE", "Open Electives (OE)"), ("MDM", "Multidisciplinary Minor (MDM)"),
                  ("PEC", "Professional Electives (PEC)")] + PEC_GROUPS
ELECTIVE_BRANCHES = tuple(k for k, _ in ELECTIVE_KINDS)
ELECTIVE_TYPE_LETTERS = {"OE": "OE", "MD": "MDM", "PE": "PEC"}    # letters 5-6 of a course code: BTAL**OE**03IT3T, BTIT**PE**01IT5T
ELECTIVE_DEPARTMENTS = DEPARTMENTS[:-1]   # electives start in semester 3: no first year (ASH)

# What the department pickers, the home page and the department list use (OE and MDM sit before first year).
BRANCHES = DEPARTMENTS[:-1] + ELECTIVE_KINDS + DEPARTMENTS[-1:]
# Every place a paper can be filed: the sections above plus one page per department inside OE and MDM.
# Only open electives have a page per department. MDM is a single list per semester (3 to 8), whatever
# department the student belongs to.
HUB_ELECTIVES = ()            # OE and MDM are both a single list per semester (3 to 8): no page per department
# Older open-elective papers are still filed by the offering department ("OE-IT"); new ones go to "OE". One list is shown.
SUB_SECTIONS = [(f"{kind}-{dept}", f"{kname} - {dname}")
                for kind, kname in ELECTIVE_KINDS if kind == "OE" for dept, dname in ELECTIVE_DEPARTMENTS]

# MDM subjects of the time-table (Term Work in semester 8 has no paper). They are listed even before any
# paper is uploaded, so students see what exists and what is still missing.
MDM_SUBJECTS = {
    3: ["Web Security and Mobile Security", "Data Structure", "Cloud Infrastructure and Services",
        "Fundamentals of Civil Engineering", "Water Supply Engineering", "Manufacturing Processes",
        "Basics of Thermal Engineering", "Basic Digital Communication", "Sensors and Transducers",
        "Fundamentals of Artificial Intelligence", "Programming with Python"],
    4: ["Risk Analysis and Assessment", "Operating System", "Cloud Computing Tools and Techniques",
        "Building Construction", "Waste Water Engineering", "Advance Manufacturing Processes", "Energy Conversion",
        "Data & Wireless Communications", "Microprocessor and Microcontroller", "Introduction to Machine Learning",
        "Fundamentals of Data Science"],
    5: ["Secure Communication and Cryptography", "Database Management System", "Cloud Security and Audit",
        "Mobile Computing", "Air & Noise Pollution Engineering", "Statistical Analysis and Data Computing",
        "Introduction to Artificial Intelligence"],
    6: ["Secure Coding and Vulnerabilities", "System Analysis and Software Testing",
        "Cloud Application Development and Management", "Concrete Technology", "Waste Management",
        "Productivity Techniques", "Automobile Engineering and EV", "5G & 6G Communications", "IoT & Applications",
        "Artificial Intelligence in Practice", "Basics of Machine Learning"],
    7: [],
    8: [],
}
ALL_SECTIONS = BRANCHES + SUB_SECTIONS
BRANCH_NAMES = dict(ALL_SECTIONS)


def elective_kind_of_section(code) -> str | None:
    """'OE' for 'OE-IT' (and for the OE page itself), 'MDM' for the MDM section, else None."""
    head = str(code or "").split("-")[0]
    if head in PEC_GROUP_CODES:
        return "PEC"
    return head if head in ELECTIVE_BRANCHES else None


def elective_section(kind: str, dept: str) -> str:
    return f"{kind}-{dept}"

EXAMS = [("MSE1", "MSE 1"), ("MSE2", "MSE 2"), ("ESE", "ESE")]
EXAM_LABEL = dict(EXAMS)
SEASONS = [("WINTER", "Winter"), ("SUMMER", "Summer")]
SEASON_LABEL = dict(SEASONS)

# The 3rd and 4th letters from the END of a course code name the department that offers
# the subject, e.g. BTITPC07**IT**3T -> IT. All of these were checked against the college's
# Semester-III time-table. (BTAL... = shared elective; the letters still say who offers it.)
BRANCH_BY_LETTERS = {"IT": "IT", "AD": "AIDS", "CS": "CSE", "CE": "CIVIL", "ME": "MECH",
                     "ET": "ENTC", "SH": "ASH"}

# What people write in the brackets of "S.Y. B.Tech. (IT)".
BRACKET_ALIASES = {"IT": "IT", "CSE": "CSE", "CS": "CSE", "ENTC": "ENTC", "ET": "ENTC", "EXTC": "ENTC",
                   "CIVIL": "CIVIL", "CE": "CIVIL", "MECH": "MECH", "ME": "MECH", "AIDS": "AIDS",
                   "AD": "AIDS", "ADS": "AIDS"}

YEAR_NAMES = {1: "First Year", 2: "Second Year", 3: "Third Year", 4: "Final Year"}


def year_of_semester(sem: int) -> int:
    return (int(sem) + 1) // 2


# First year is organised in two groups, not in two semesters: every student studies the Chemistry
# group subjects in one term and the Physics group subjects in the other (the divisions swap).
# Course codes end with 1 (Chemistry group) or 2 (Physics group), so "semester" 1 / 2 stored for
# first-year papers really means the group.
GROUP_NAMES = {1: "Chemistry Group", 2: "Physics Group"}
GROUP_SHORT = {1: "Chemistry", 2: "Physics"}
GROUP_BADGE = {1: "C", 2: "P"}


def semester_label(sem: int) -> str:
    if int(sem) in GROUP_NAMES:
        return GROUP_NAMES[int(sem)]
    roman = {3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII"}
    return f"Semester {roman.get(int(sem), sem)}"


def semester_short(sem: int) -> str:
    """Short label for the jump chips on a department page."""
    return GROUP_SHORT.get(int(sem)) or f"Sem {sem}"


def semester_badge(sem: int) -> str:
    return GROUP_BADGE.get(int(sem)) or str(sem)


# --------------------------------------------------------------------------- text helpers
_TO_DIGIT = {"O": "0", "Q": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"}
_TO_LETTER = {"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z"}


def normalize_code(raw) -> str | None:
    """'BTITPCO7 IT3T' -> 'BTITPC07IT3T'.  Fixes the O/0 and I/1 mix-ups scanners and AI make."""
    if not isinstance(raw, str):
        return None
    code = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    if not (6 <= len(code) <= 20):
        return None
    if len(code) == 12 and code.startswith("BT"):
        # layout: BT + 2 letters + 2 letters + 2 digits + 2 letters + 1 digit + T
        fixed = []
        for i, ch in enumerate(code):
            want_digit = i in (6, 7, 10)
            if want_digit and not ch.isdigit():
                ch = _TO_DIGIT.get(ch, ch)
            elif not want_digit and ch.isdigit():
                ch = _TO_LETTER.get(ch, ch)
            fixed.append(ch)
        code = "".join(fixed)
    return code


def branch_letters(code: str) -> str:
    return code[-4:-2]


def elective_kind(code) -> str | None:
    """'OE', 'MDM' or 'PEC' when the course code is an open elective / MDM / professional elective of semester 3 or later."""
    if isinstance(code, str) and len(code) == 12 and code.startswith("BT") and code[-2].isdigit() \
            and int(code[-2]) >= 3:
        return ELECTIVE_TYPE_LETTERS.get(code[4:6])
    return None


# Subjects that exist only as an MDM subject: a paper of one of these goes to MDM even if the paper does not
# say "MDM" and its course code looks like an ordinary department course. (Subjects such as Data Structure or
# Operating System are also core subjects of some departments, so they are NOT listed here.)
MDM_ONLY_NAMES = ("Fundamentals of Artificial Intelligence",)


def plain_name(name) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower().replace("&", "and"))


def is_mdm_only(name) -> bool:
    return plain_name(name) in {plain_name(n) for n in MDM_ONLY_NAMES}


def clean_mdm_name(name) -> str:
    """'Fundamentals of Artificial Intelligence - MDM' -> 'Fundamentals of Artificial Intelligence'."""
    n = re.sub(r"[\s\-–—:(\[]*\b(MDM(?:[\s\-]*[IVX0-9]+)?|MULTI[\s\-]?DISCIPLINARY\s+MINOR)\b[\s)\]]*$", "", str(name or ""), flags=re.I)
    return n.strip() or str(name or "").strip()


_SHORT = {"ai": "artificial intelligence", "ml": "machine learning", "iot": "iot", "os": "operating system"}


def _mdm_plain(name) -> str:
    words = re.sub(r"[^a-z0-9 ]", " ", str(name or "").lower().replace("&", " and ")).split()
    return "".join(_SHORT.get(w, w).replace(" ", "") for w in words)


def match_mdm_subject(name, semester=None):
    """(semester, listed name) of the MDM-list subject the printed name stands for, or None."""
    p = _mdm_plain(name)
    if len(p) < 6:
        return None
    sems = [semester] if semester in MDM_SUBJECTS else []
    sems += [s for s in MDM_SUBJECTS if s not in sems]
    for sem in sems:
        for listed in MDM_SUBJECTS[sem]:
            w = _mdm_plain(listed)
            if p == w or (min(len(p), len(w)) >= 8 and (p.startswith(w) or w.startswith(p))):
                return sem, listed
    return None


def mdm_code(semester, name) -> str:
    """One stable code per MDM subject, so papers of the same subject meet whatever code each paper printed."""
    return ("MDM%s%s" % (semester or "", _mdm_plain(name).upper()))[:40]


def is_mdm_paper(meta, a, kind=None) -> bool:
    if not (a.semester is None or a.semester >= 3):
        return False
    return (kind == "MDM" or printed_elective(meta.get("elective_text")) == "MDM"
            or printed_elective(a.subject_name) == "MDM" or is_mdm_only(clean_mdm_name(a.subject_name)))


def printed_elective(text) -> str | None:
    """'MDM' when the paper itself says it is a Multidisciplinary Minor ('MDM-I', 'Multidisciplinary Minor')."""
    t = re.sub(r"[^A-Za-z]+", " ", str(text or "")).upper()
    if re.search(r"\bMDM\b|MULTI ?DISCIPLINARY|\bMINOR\b", t):
        return "MDM"
    return None


def elective_branch(code) -> str | None:
    """The section a course code belongs to when it is an open elective / MDM subject: 'OE-IT', 'MDM-AIDS' ...
    The offering department is read from the department letters of the code. None if it is not an
    elective, or if the letters are not a known department."""
    return elective_kind(code)    # "OE" or "MDM": one list per semester, whichever department offers the subject


def parse_exam(text) -> str | None:
    """Understands 'MSE-I', 'MSE - II', 'ESE (W-2026)', 'Mid Sem 2', 'End Semester'."""
    if not isinstance(text, str):
        return None
    t = " " + re.sub(r"[^A-Za-z0-9]+", " ", text).upper() + " "
    if re.search(r"\bESE\b|\bEND SEM(?:ESTER)?\b", t):
        return "ESE"
    m = re.search(r"\bMSE\s*(II|I|1|2)\b|\bMID SEM(?:ESTER)?\s*(II|I|1|2)\b", t)
    if m:
        v = m.group(1) or m.group(2)
        return "MSE2" if v in ("II", "2") else "MSE1"
    return None


def parse_term(text) -> tuple[str | None, int | None]:
    """'W-26 WINTER - 2026' -> ('WINTER', 2026);  'ESE (W-2026)' -> ('WINTER', 2026)."""
    if not isinstance(text, str):
        return None, None
    t = text.upper()
    season = None
    if re.search(r"WINTER", t):
        season = "WINTER"
    elif re.search(r"SUMMER", t):
        season = "SUMMER"
    else:
        m = re.search(r"(?<![A-Z])([WS])\s*[-/]?\s*(\d{2,4})\b", t)
        if m:
            season = "WINTER" if m.group(1) == "W" else "SUMMER"
    year = None
    m = re.search(r"\b(20\d{2})\b", t)
    if m:
        year = int(m.group(1))
    else:
        m = re.search(r"(?<![A-Z])[WS]\s*[-/]?\s*(\d{2})\b", t)
        if m:
            year = 2000 + int(m.group(1))
    return season, year


_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}


def parse_semester(*texts) -> int | None:
    for text in texts:
        if text is None:
            continue
        if isinstance(text, int) and 1 <= text <= 8:
            return text
        if not isinstance(text, str):
            continue
        t = re.sub(r"[^A-Za-z0-9]+", " ", text).upper().strip()
        m = re.search(r"\bSEM(?:ESTER)?\s*(VIII|VII|VI|IV|V|III|II|I|[1-8])\b", t)
        if not m and re.fullmatch(r"(VIII|VII|VI|IV|V|III|II|I|[1-8])", t):
            m = re.match(r"(.+)", t)
        if m:
            token = m.group(1)
            return _ROMAN.get(token) or (int(token) if token.isdigit() else None)
    return None


# Only these elective tags are ever removed from the front of a name (e.g. "OE-I", "MDM - I -").
_PREFIX = re.compile(
    r"^(?:OEC?|PEC?|MDM|MD|HM|OC|AEC|SEC|VEC|IKS)(?:\s*[-–]\s*|\s+)(?:IV|V?I{1,3}|V|\d)\b\s*[-–:.]*\s+(?=[A-Za-z])"
)


def manual_code(branch: str, semester: int, name: str) -> str:
    """A stable code for a subject the catalog does not know, built from what the student typed."""
    slug = re.sub(r"[^A-Z0-9]", "", str(name).upper())[:24]
    return f"MAN{re.sub('[^A-Z0-9]', '', branch)}{semester}{slug}"


def clean_name(raw) -> str | None:
    """Tidy a subject name: 'OE-I Soft Skills ...' -> 'Soft Skills ...'."""
    if not isinstance(raw, str):
        return None
    name = re.sub(r"\s+", " ", raw).strip(" -:.\t")
    stripped = _PREFIX.sub("", name, count=1)
    if len(stripped) >= 5:
        name = stripped
    name = name.strip(" -:.")
    return name[:120] if len(name) >= 3 else None


def name_similarity(a: str, b: str) -> float:
    na = re.sub(r"[^a-z0-9]+", " ", a.lower()).strip()
    nb = re.sub(r"[^a-z0-9]+", " ", b.lower()).strip()
    return difflib.SequenceMatcher(None, na, nb).ratio()


def within_one_edit(a: str, b: str) -> bool:
    """True if a and b differ by at most one character (and are not equal)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(short) and short[i] == long_[i]:
        i += 1
    return short[i:] == long_[i + 1:]


# --------------------------------------------------------------------------- search
_EXAM_WORDS = [
    ("MSE2", re.compile(r"\b(?:mse|mid\s*sem(?:ester)?)\s*[-_]?\s*(?:2|ii)\b")),
    ("MSE1", re.compile(r"\b(?:mse|mid\s*sem(?:ester)?)\s*[-_]?\s*(?:1|i)\b")),
    ("ESE", re.compile(r"\b(?:ese|end\s*sem(?:ester)?)\b")),
]
_SEARCH_BRANCH = {"oe": "OE", "mdm": "MDM", "cse": "CSE", "entc": "ENTC", "extc": "ENTC", "civil": "CIVIL", "mech": "MECH",
                  "mechanical": "MECH", "aids": "AIDS", "it": "IT"}
_FILLER = {"paper", "papers", "question", "questions", "qp", "pyq", "previous", "year", "exam", "of", "the"}
_SMALL_WORDS = {"and", "of", "the", "to", "for", "in", "a"}


def parse_search(query: str) -> dict:
    """'object oriented mse1 summer' -> {'words': ['object','oriented'], 'exam': 'MSE1', 'season': 'SUMMER', ...}

    The exam, season, year and department can be typed in any order, in any mix with the
    subject words. Course codes are not searched: students look for subjects, not codes."""
    text = " " + str(query or "").lower() + " "
    out = {"exam": None, "season": None, "year": None, "branch": None, "words": []}
    for key, pattern in _EXAM_WORDS:
        m = pattern.search(text)
        if m:
            out["exam"] = key
            text = text[:m.start()] + " " + text[m.end():]
            break
    for word, key in (("winter", "WINTER"), ("summer", "SUMMER")):
        if re.search(rf"\b{word}\b", text):
            out["season"] = key
            text = re.sub(rf"\b{word}\b", " ", text)
    m = re.search(r"\b(20\d{2})\b", text)
    if m:
        out["year"] = int(m.group(1))
        text = text[:m.start()] + " " + text[m.end():]
    words = []
    for w in re.findall(r"[a-z0-9]+", text):
        if w in _SEARCH_BRANCH and out["branch"] is None:
            out["branch"] = _SEARCH_BRANCH[w]
        elif w not in _FILLER:
            words.append(w)
    out["words"] = words[:6]
    return out


# What students type for a subject: short names that are not just its initials. Each one stands for words of the name.
NICKNAMES = {
    "dbms": ("database", "management"), "db": ("database",), "os": ("operating", "system"), "cn": ("network",),
    "toc": ("theory", "computation"), "se": ("software", "engineering"), "ml": ("machine", "learning"),
    "ai": ("artificial", "intelligence"), "iot": ("internet", "things"), "nlp": ("natural", "language"),
    "daa": ("algorithm",), "ds": ("data", "structure"), "dm": ("discrete",), "cd": ("compiler",),
    "mp": ("microprocessor",), "dsp": ("digital", "signal"), "oops": ("object", "oriented"), "java": ("java",),
    "maths": ("mathematics",), "math": ("mathematics",), "physics": ("physics",), "chem": ("chemistry",),
    "graphics": ("graphics",), "networks": ("network",), "networking": ("network",), "structures": ("structure",),
}


def _word_in_name(w: str, low: str, parts: list, initials: str) -> bool:
    # a short word must start a word of the name: "toc" is not found inside "S-TOC-k"
    if w == initials or any(p.startswith(w) for p in parts) or (len(w) >= 4 and w in low):
        return True
    # initials count in any order: students type CAO for "Computer Organization and Architecture" too
    if len(w) >= 3 and sorted(w) == sorted(initials):
        return True
    if w in NICKNAMES and all(any(p.startswith(t[:5]) for p in parts) for t in NICKNAMES[w]):
        return True
    # one wrong or missing letter in a word of four letters or more ("databse", "algorithim", "archtecture")
    return len(w) >= 4 and any(within_one_edit(w, p) for p in parts if len(p) >= 4)


def name_matches(name: str, words: list) -> bool:
    """Every typed word must be found in the subject name: as part of a word, as its initials (OOP, CAO or COA),
    as a nickname (DBMS, OS) or with one letter wrong (typing mistakes)."""
    low = str(name or "").lower()
    parts = re.findall(r"[a-z0-9]+", low)
    initials = "".join(p[0] for p in parts if p not in _SMALL_WORDS)
    return all(_word_in_name(w, low, parts, initials) for w in words)


def suggest_subjects(subjects: list, query: str, limit: int = 8) -> list:
    """The subjects to offer while someone types, best first. subjects = [{'code','name','semester','branch','count'}].
    One letter is enough: 'c' offers C Programming before names that only contain a c. Exam, season and year words in the
    box are ignored here (the full search uses them)."""
    words = parse_search(query)["words"] or re.findall(r"[a-z0-9]+", str(query or "").lower())
    if not words:
        return []
    ranked = []
    for s in subjects:
        low = str(s["name"] or "").lower()
        parts = re.findall(r"[a-z0-9]+", low)
        initials = "".join(p[0] for p in parts if p not in _SMALL_WORDS)
        if not name_matches(s["name"], words):
            continue
        first = words[0]
        if low.startswith(first):
            rank = 0
        elif any(p.startswith(first) for p in parts):
            rank = 1
        elif first == initials or initials.startswith(first) or (len(first) >= 3 and sorted(first) == sorted(initials)):
            rank = 2
        else:
            rank = 3
        ranked.append((rank, -int(s.get("count") or 0), low, s))
    ranked.sort(key=lambda r: r[:3])
    return [r[3] for r in ranked[:limit]]


def is_sipna(text) -> bool:
    """True if the college name printed on the paper is Sipna (tolerates one misread letter)."""
    words = re.findall(r"[a-z]+", str(text or "").lower())
    return any(w == "sipna" or within_one_edit(w, "sipna") for w in words)


# Shown for ANY paper from another college. It deliberately does not say why.
NOT_VALID = "This photograph is not valid."


# --------------------------------------------------------------------------- analysis
@dataclass
class Analysis:
    """What we learned from the AI's reading of the paper, checked against the form."""
    reject: str | None = None            # a message => stop, do not store
    issues: list = field(default_factory=list)   # reasons a human should look (=> pending)
    branch: str | None = None
    semester: int | None = None
    subject_code: str | None = None
    subject_name: str | None = None
    exam_type: str | None = None
    season: str | None = None
    exam_year: int | None = None

    @property
    def complete(self) -> bool:
        return all([self.branch, self.semester, self.subject_code, self.subject_name,
                    self.exam_type, self.season, self.exam_year])


def _truthy(v) -> bool:
    return v is True or (isinstance(v, str) and v.strip().lower() in ("true", "yes", "1"))


def parse_branch_text(text) -> str | None:
    """'IT' / 'S.Y. B.Tech. (AD)' -> branch code, or None."""
    for token in re.findall(r"[A-Za-z]+", str(text or "")):
        if token.upper() in BRACKET_ALIASES:
            return BRACKET_ALIASES[token.upper()]
    return None


def branch_for_entry(code: str, entry: dict) -> str | None:
    """Which department section a catalog subject belongs to."""
    if len(entry["branches"]) == 1:          # listed under one department only (or first year: ASH)
        return entry["branches"][0]
    return BRANCH_BY_LETTERS.get(branch_letters(code))   # shared elective: the offering department


def analyze(meta, catalog=None) -> Analysis:
    """meta = dict from the AI (or None if the AI could not be used).

    Nothing is chosen by the student: the exam, department, semester and subject all come
    from what is printed on the paper, checked against the known-subject catalog."""
    a = Analysis()
    if meta is None:
        a.issues.append("The AI reader was not available, so the details were not checked.")
        return a
    if not isinstance(meta, dict):
        a.issues.append("The AI reader gave an unusable answer.")
        return a

    if not _truthy(meta.get("is_question_paper")) or not _truthy(meta.get("header_visible", True)):
        a.reject = ("This does not look like a question paper, or its first page (with the "
                    "course code and exam name) is missing. Please upload the "
                    "full paper with a clear first page.")
        return a

    # Hidden rule: the paper must carry this college's name. The reason is never shown.
    if not is_sipna(meta.get("college_text")):
        if _truthy(meta.get("legible", True)):
            a.reject = NOT_VALID
            return a
        a.issues.append("The scan is too unclear to confirm the college.")

    header = " ".join(str(meta.get(k) or "") for k in ("exam_text", "term_text"))
    a.exam_type = parse_exam(meta.get("exam_text")) or parse_exam(header)
    season, year = parse_term(meta.get("term_text"))
    s2, y2 = parse_term(header)
    a.season, a.exam_year = season or s2, year or y2
    ai_season = str(meta.get("season") or "").upper()
    if a.season is None and ai_season in ("WINTER", "SUMMER"):
        a.season = ai_season
    if a.exam_year is None and isinstance(meta.get("year"), int):
        a.exam_year = meta["year"]
    a.subject_code = normalize_code(meta.get("course_code"))
    a.subject_name = clean_name(meta.get("course_name"))
    a.semester = parse_semester(meta.get("semester_text"), meta.get("term_text"), meta.get("exam_text"))

    # Department: the known-subject list first, then the first-year rule, then the code letters.
    code = a.subject_code
    entry = catalog.find(code) if catalog is not None else None
    kind = elective_kind(code)
    allowed = set()
    if entry:
        if a.semester and a.semester != entry["semester"] and entry["semester"] not in (1, 2):
            a.issues.append(f"The semester on the paper (Sem {a.semester}) does not match the "
                            f"subject list (Sem {entry['semester']}).")
        a.semester = entry["semester"]
        a.subject_name = a.subject_name or entry["name"]
        # first year: one course has a code per department; the group is filed under the first code
        a.subject_code = entry.get("same_as") or code
        a.branch = branch_for_entry(code, entry)
        allowed = set(entry["branches"])
    if code and not entry and len(code) == 12 and code[-2] in "12" and a.semester in (1, 2):
        a.semester = int(code[-2])   # first year: the code says which group; the printed semester may be the other one
    if kind and not a.semester:
        a.semester = int(code[-2])
    if a.semester in (1, 2):
        a.branch = "ASH"   # first year: the same subjects for every department
    elif kind:
        # open electives and MDM each have one section with every semester from 3 to 8
        a.branch = elective_branch(code)
        if kind == "PEC" and entry and entry.get("group") in PEC_GROUP_CODES:
            a.branch = entry["group"]       # the time-table says which professional-elective group this subject is in
    elif not entry and code:
        letters = branch_letters(code)
        a.branch = BRANCH_BY_LETTERS.get(letters)
        if not a.branch:
            a.issues.append(f"The department letters '{letters}' in the course code are not known yet.")
        if len(code) == 12 and code[-2].isdigit() and a.semester and int(code[-2]) != a.semester:
            a.issues.append("The semester on the paper does not match the one in the course code.")

    # MDM paper: the printed word MDM (or an MDM-only subject) decides, not the course code or the department.
    # It is filed in the MDM section under the subject of the MDM list that matches the printed name and semester.
    if is_mdm_paper(meta, a, kind):
        sem_hint = a.semester if (a.semester and a.semester >= 3) else None
        listed = match_mdm_subject(clean_mdm_name(a.subject_name), sem_hint)
        a.branch = "MDM"
        if listed:
            a.semester, a.subject_name = listed
        else:
            a.subject_name = clean_mdm_name(a.subject_name)
        if a.subject_name:
            a.subject_code = mdm_code(a.semester, a.subject_name)
        a.issues = [i for i in a.issues if not any(k in i for k in (
            "department letters", "does not match the subject list", "does not match the one in the course code",
            "course code could not be read"))]

    # Cross-check the "S.Y. B.Tech. (IT)" bracket when the paper has one.
    bracket = parse_branch_text(meta.get("branch_text"))
    if bracket and a.branch and a.branch != "ASH" and not elective_kind_of_section(a.branch) \
            and bracket != a.branch and bracket not in allowed:
        a.issues.append(f"The department printed on the paper ({bracket}) does not match its course code.")

    # Worked out from what was read, never guessed: the semester digit inside the code, the code from the printed name.
    if not a.semester and len(a.subject_code or "") == 12 and a.subject_code[-2].isdigit() and a.subject_code[-2] != "0":
        a.semester = int(a.subject_code[-2])
    if not a.subject_code and a.subject_name and catalog is not None:
        listed = catalog.code_by_name(a.subject_name, a.semester)
        if listed:
            return analyze({**meta, "course_code": listed}, catalog)

    # Everything else is soft: anything missing means "ask a human", never a guess.
    if not a.exam_type:
        a.issues.append("The exam name (MSE 1 / MSE 2 / ESE) could not be read.")
    if not a.subject_code:
        a.issues.append("The course code could not be read.")
    if not a.subject_name:
        a.issues.append("The course name could not be read.")
    if not a.season or not a.exam_year:
        a.issues.append("The season/year (Winter or Summer, and the year) could not be read.")
    elif not (2000 <= a.exam_year <= 2100):
        a.issues.append("The exam year looks wrong.")
    if not a.semester:
        a.issues.append("The semester could not be read.")
    if not _truthy(meta.get("legible", True)):
        a.issues.append("The scan is hard to read.")
    return a


def check_against_known(a: Analysis, known: list[dict], in_catalog: bool = False) -> list[str]:
    """known = [{'subject_code','subject_name','semester','branch'}] already in the library.

    Catches AI misreads (a code that is one character away from a known one, or a known
    code with a different subject name) so they never silently create a wrong subject.
    A code that is in the subject catalog is exact, so it skips the "one character away" test.
    Neighbouring real subjects (BTITPC05IT3T / BTITPC07IT3T) have different names, so a close
    code only counts as a misread when the subject name is similar too.
    """
    issues = []
    if not a.subject_code:
        return issues
    same = [k for k in known if k["subject_code"] == a.subject_code]
    if same:
        k = same[0]
        if a.subject_name and name_similarity(a.subject_name, k["subject_name"]) < 0.6:
            issues.append(f"Course code {a.subject_code} is already used for '{k['subject_name']}', "
                          f"but this paper says '{a.subject_name}'.")
        if a.semester and int(k["semester"]) != a.semester:
            issues.append(f"Course code {a.subject_code} is stored under semester {k['semester']}, "
                          f"but this paper says semester {a.semester}.")
        if k["branch"] != a.branch:
            issues.append(f"Course code {a.subject_code} is stored under {k['branch']}, not {a.branch}.")
    else:
        near = sorted({k["subject_code"] for k in known
                       if not in_catalog and within_one_edit(k["subject_code"], a.subject_code)
                       and a.subject_name and name_similarity(a.subject_name, k["subject_name"]) >= 0.6})
        if near:
            issues.append(f"Course code {a.subject_code} is one character away from existing code "
                          f"{', '.join(near)} - possibly misread.")
    return issues
