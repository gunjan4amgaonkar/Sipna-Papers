import io
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["SIPNA_NO_AUTOAPP"] = "1"

from PIL import Image, ImageDraw  # noqa: E402

import ai  # noqa: E402
from db import Database  # noqa: E402


def make_photo(text="QUESTION PAPER", size=(1200, 1600), fmt="JPEG", seed=0):
    """A fake phone photo of a paper. `seed` makes different photos."""
    img = Image.new("RGB", size, (250 - seed % 40, 250, 245))
    d = ImageDraw.Draw(img)
    d.text((60, 60 + seed), text, fill=(0, 0, 0))
    for i in range(12):
        d.line([(60, 140 + i * 60), (size[0] - 60, 140 + i * 60 + seed % 7)], fill=(20, 20, 20), width=2)
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


def make_pdf_bytes(pages=2):
    from pypdf import PdfWriter
    import pdfutil
    pdf = pdfutil.normalize_files([("a.jpg", make_photo(f"page {i}", seed=i)) for i in range(pages)]).pdf
    return pdf


def good_meta(code="BTITPC07IT3T", name="Computer Architecture & Organization", exam="MSE-II",
              term="SY-BTECH(SEM-III) MSE-II W-26 WINTER - 2026", **kw):
    m = dict(is_question_paper=True, header_visible=True, legible=True,
             college_text="Sipna College of Engineering and Technology, Amravati.", exam_text=exam, term_text=term,
             season="WINTER", year=2026, semester_text="SEM-III", course_code=code, course_name=name)
    m.update(kw)
    return m


def temp_db(seed=True):
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.unlink(path)
    db = Database("", path)
    db.init_schema()
    if seed:
        from seed import seed_if_needed
        seed_if_needed(db, log=lambda *_: None)
    return db, path


class Cfg:
    GEMINI_API_KEY = "test-key"
    GEMINI_MODELS = []
    UPLOADS_PER_HOUR_PER_IP = 40
    UPLOADS_PER_HOUR_TOTAL = 300
    AI_CALLS_PER_DAY = 300

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


def fake_ai(meta=None, error=None):
    calls = []

    def run(jpegs):
        calls.append(len(jpegs))
        if error:
            raise error
        return meta
    run.calls = calls
    return run


AIUnavailable = ai.AIUnavailable
