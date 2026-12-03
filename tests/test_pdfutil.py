import io
import unittest

import helpers  # noqa: F401  (sets sys.path)
import pdfutil
from helpers import make_pdf_bytes, make_photo


class Normalize(unittest.TestCase):
    def test_photo_becomes_small_valid_pdf(self):
        big = make_photo(size=(4000, 5300))
        out = pdfutil.normalize_files([("p.jpg", big)])
        self.assertEqual(out.pages, 1)
        self.assertTrue(out.pdf.startswith(b"%PDF-"))
        self.assertLess(len(out.pdf), len(big))
        import pypdf
        r = pypdf.PdfReader(io.BytesIO(out.pdf))
        self.assertEqual(len(r.pages), 1)
        img = pdfutil.Image.open(io.BytesIO(out.page_jpegs[0]))
        self.assertLessEqual(max(img.size), pdfutil.LONG_EDGE)

    def test_pdf_pages_counted_and_rendered(self):
        src = make_pdf_bytes(3)
        out = pdfutil.normalize_files([("a.pdf", src)])
        self.assertEqual(out.pages, 3)
        self.assertEqual(len(out.page_jpegs), 3)

    def test_several_photos_are_pages_in_order(self):
        out = pdfutil.normalize_files([("1.jpg", make_photo("one", seed=1)), ("2.png", make_photo("two", fmt="PNG", seed=2)),
                                       ("3.webp", make_photo("three", fmt="WEBP", seed=3))])
        self.assertEqual(out.pages, 3)

    def test_same_input_gives_same_hash_different_input_differs(self):
        a1 = pdfutil.normalize_files([("a.jpg", make_photo(seed=1))])
        a2 = pdfutil.normalize_files([("a.jpg", make_photo(seed=1))])
        b = pdfutil.normalize_files([("a.jpg", make_photo(seed=9))])
        self.assertEqual(a1.sha256, a2.sha256)
        self.assertNotEqual(a1.sha256, b.sha256)

    def test_output_readable_by_poppler_and_pdfium(self):
        import subprocess, tempfile, os
        out = pdfutil.normalize_files([("a.jpg", make_photo()), ("b.jpg", make_photo(seed=3))])
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(out.pdf)
        try:
            info = subprocess.run(["pdfinfo", f.name], capture_output=True, text=True).stdout
            self.assertIn("Pages:           2", info)
            import pypdfium2 as pdfium
            self.assertEqual(len(pdfium.PdfDocument(out.pdf)), 2)
        finally:
            os.unlink(f.name)

    def test_junk_is_rejected_politely(self):
        for name, data in [("x.txt", b"hello world"), ("x.exe", b"MZ\x90\x00" * 50), ("x.pdf", b"%PDF-1.4 broken"),
                           ("x.jpg", b"\xff\xd8\xff garbage")]:
            with self.assertRaises(pdfutil.UploadError, msg=name):
                pdfutil.normalize_files([(name, data)])

    def test_gif_and_other_image_formats_rejected(self):
        buf = io.BytesIO()
        pdfutil.Image.new("RGB", (50, 50)).save(buf, "GIF")
        with self.assertRaises(pdfutil.UploadError):
            pdfutil.normalize_files([("a.gif", buf.getvalue())])

    def test_empty_and_too_many(self):
        with self.assertRaises(pdfutil.UploadError):
            pdfutil.normalize_files([])
        with self.assertRaises(pdfutil.UploadError):
            pdfutil.normalize_files([("a.jpg", b"")])
        with self.assertRaises(pdfutil.UploadError):
            pdfutil.normalize_files([("a.jpg", make_photo(size=(200, 300)))] * (pdfutil.MAX_FILES + 1))

    def test_too_many_pages(self):
        from pypdf import PdfWriter
        w = PdfWriter()
        for _ in range(pdfutil.MAX_PAGES + 1):
            w.add_blank_page(width=595, height=842)
        buf = io.BytesIO()
        w.write(buf)
        with self.assertRaises(pdfutil.UploadError):
            pdfutil.normalize_files([("a.pdf", buf.getvalue())])
        # exactly at the limit is fine
        w = PdfWriter()
        for _ in range(pdfutil.MAX_PAGES):
            w.add_blank_page(width=595, height=842)
        buf = io.BytesIO()
        w.write(buf)
        self.assertEqual(pdfutil.normalize_files([("a.pdf", buf.getvalue())]).pages, pdfutil.MAX_PAGES)

    def test_transparent_png_and_palette_images_work(self):
        buf = io.BytesIO()
        pdfutil.Image.new("RGBA", (300, 400), (255, 0, 0, 80)).save(buf, "PNG")
        self.assertEqual(pdfutil.normalize_files([("a.png", buf.getvalue())]).pages, 1)
        buf = io.BytesIO()
        pdfutil.Image.new("P", (300, 400)).save(buf, "PNG")
        self.assertEqual(pdfutil.normalize_files([("a.png", buf.getvalue())]).pages, 1)

    def test_pretending_to_be_pdf_by_name_does_not_matter(self):
        # the type is decided by the bytes, never by the filename
        out = pdfutil.normalize_files([("evil.pdf", make_photo(size=(300, 400)))])
        self.assertEqual(out.pages, 1)


if __name__ == "__main__":
    unittest.main()


class SmallPages(unittest.TestCase):
    def _text_page(self):
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (2480, 3508), (236, 230, 212))
        d = ImageDraw.Draw(im)
        for i in range(36):
            d.text((220, 260 + i * 80), "Q%d. Explain the binary search tree with an example [6]" % i, fill=(25, 25, 40))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=85)
        return b.getvalue()

    def test_a_text_page_is_stored_small_and_still_opens(self):
        out = pdfutil.normalize_files([("a.jpg", self._text_page()), ("b.jpg", self._text_page())])
        for blob in out.page_blobs:
            self.assertLessEqual(len(blob[0]), pdfutil.TARGET_BYTES)
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(out.pdf)
        self.assertEqual(len(doc), 2)
        grey = doc[0].render(scale=0.5).to_pil().convert("L")
        self.assertGreater(sum(grey.getdata()) / (grey.size[0] * grey.size[1]), 200)   # white paper, dark ink

    def test_pages_stay_sharp_not_shrunk_to_a_blur(self):
        out = pdfutil.normalize_files([("a.jpg", self._text_page())])
        blob = out.page_blobs[0]
        self.assertGreaterEqual(max(blob[1], blob[2]), 1900)          # about 230 dpi: crisp when read on a phone
        self.assertLessEqual(len(blob[0]), pdfutil.TARGET_BYTES)

    def test_a_photo_cleaned_by_the_upload_page_is_not_cleaned_twice(self):
        raw = self._text_page()
        a = pdfutil.normalize_files([("a.jpg", raw)]).page_blobs[0]
        b = pdfutil.normalize_files([("a.sp.jpg", raw)]).page_blobs[0]
        self.assertEqual(b[3], "g4")
        self.assertLessEqual(len(b[0]), pdfutil.TARGET_BYTES)
        self.assertGreaterEqual(max(b[1], b[2]), 1900)
        self.assertNotEqual(a[0], b[0])      # the second one skipped the server's own cleaning

    def test_a_small_photo_is_never_enlarged(self):
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (900, 1200), "white")
        ImageDraw.Draw(im).text((60, 80), "Small photo", fill="black")
        b = io.BytesIO(); im.save(b, "JPEG", quality=85)
        blob = pdfutil.normalize_files([("s.jpg", b.getvalue())]).page_blobs[0]
        self.assertLessEqual(max(blob[1], blob[2]), 1200)

    def test_splitting_keeps_the_small_pages(self):
        out = pdfutil.normalize_files([("a.jpg", self._text_page()), ("b.jpg", self._text_page())])
        pdf, sha, count = pdfutil.sub_pdf(out.page_blobs, 2, 2)
        self.assertEqual(count, 1)
        self.assertLess(len(pdf), 45_000)


# ---- pages built in the browser (G4 + small AI copy) are checked and filed without being redone
def _browser_page(text_rows=40):
    import io as _io
    import numpy as np
    from PIL import Image as _I, ImageDraw
    im = _I.new("L", (1200, 1700), 255)
    d = ImageDraw.Draw(im)
    for i in range(text_rows):
        d.text((80, 80 + i * 36), f"Q{i}. Explain the working of a pipeline with hazards. (6 marks)", fill=0)
    bw = im.point(lambda v: 255 if v >= 150 else 0).convert("1")
    buf = _io.BytesIO()
    bw.save(buf, "TIFF", compression="group4", tiffinfo={278: bw.size[1]})
    buf.seek(0)
    with _I.open(buf) as t:
        s, c = t.tag_v2[273][0], t.tag_v2[279][0]
    g4 = buf.getvalue()[s:s + c]
    ai = _io.BytesIO()
    im.resize((600, 850)).save(ai, "JPEG", quality=55)
    return g4, ai.getvalue()


def test_a_page_built_in_the_browser_is_filed_as_it_is():
    g4, ai = _browser_page()
    out = pdfutil.normalize_files([("pg-1200x1700.sp.g4", g4), ("pg.sp.ai", ai)])
    assert out.pages == 1 and out.page_jpegs == [ai]
    assert out.page_blobs[0][3] == "g4" and out.page_blobs[0][0] == g4
    assert out.pdf.startswith(b"%PDF-")


def test_many_browser_pages_do_not_count_the_ai_copies_as_files():
    g4, ai = _browser_page()
    parts = []
    for _ in range(pdfutil.MAX_FILES):
        parts += [("pg-1200x1700.sp.g4", g4), ("pg.sp.ai", ai)]
    assert pdfutil.normalize_files(parts).pages == pdfutil.MAX_FILES


def test_a_broken_browser_page_is_refused():
    g4, ai = _browser_page()
    import pytest
    for bad in (b"\x00" * 500, g4[:300], g4 + b"x" * 200_000):
        with pytest.raises(pdfutil.UploadError):
            pdfutil.normalize_files([("pg-1200x1700.sp.g4", bad), ("pg.sp.ai", ai)])
    with pytest.raises(pdfutil.UploadError):
        pdfutil.normalize_files([("pg-1200x1700.sp.g4", g4), ("pg.sp.ai", b"not a jpeg")])
    with pytest.raises(pdfutil.UploadError):
        pdfutil.normalize_files([("pg-1200x1700.sp.g4", g4)])
    with pytest.raises(pdfutil.UploadError):
        pdfutil.normalize_files([("pg-5000x5000.sp.g4", g4), ("pg.sp.ai", ai)])


def test_an_ai_tag_in_the_original_is_still_seen_when_the_browser_builds_the_page():
    import aicheck
    g4, ai = _browser_page()
    tagged = make_photo()
    head = tagged[:2] + b"\xff\xe1" + (len(b"digitalsourcetype/trainedalgorithmicmedia") + 2).to_bytes(2, "big") + b"digitalsourcetype/trainedalgorithmicmedia" + tagged[2:]
    parts = [("pg-1200x1700.sp.g4", g4), ("pg.sp.ai", ai), ("pg.sp.meta", head[:262144])]
    assert aicheck.hard_evidence(parts)
    assert pdfutil.normalize_files(parts).pages == 1      # the extra part never becomes a page


def test_a_pdf_built_in_the_browser_can_have_more_pages_than_the_file_limit():
    g4, ai = _browser_page()
    parts = [("grp.sp.grp", b"paper.pdf")]
    for _ in range(pdfutil.MAX_FILES + 5):
        parts += [("pg-1200x1700.sp.g4", g4), ("pg.sp.ai", ai)]
    assert pdfutil.normalize_files(parts).pages == pdfutil.MAX_FILES + 5


# ---- JBIG2 pages (the smaller format the upload screen now builds)
_JB2_SAMPLE = bytes.fromhex(
    "abdcf26d13b49f48a9db8888fa20679683021ffd0acaa5c9f53c803d139f1e6cc87d15d9ff7f80745d79013ff17541f4"
    "919577e0626571489240f9faaf6b5be604e7de3d07703f5f28bc9fcd5b7c26c46ca6d83060c1890fff7be7cbfd949e49"
    "ef1e3c78fc2dec01e05d02e8f1e3c78ef24979c0c07c298647bd7e0f44dce9ef879194be09f59ba725aad2487660c183"
    "063ef980da610f6cb253e7cf9f4909fd5477ca231cf9f3e91a91c37b4be271cf9f3e91a657b6fc2559f3e7cfa479af50"
    "309714e366cd9c13dcdad6dec1132952a54abc28862dba9f5f2952a53f131c8cfcfd2f94a952af10cca0c6c614a952a5"
    "5d476f79d3e2bff76a8ac402e177ffac"
)


def _jb2_sample_bitmap():
    import numpy as np
    a = np.zeros((320, 320), np.uint8)
    for y in range(20, 300, 14):
        a[y:y + 3, 20:300 - (y % 5) * 10] = 1
    for x in range(30, 300, 37):
        a[40:280, x:x + 2] = 1
    return a


def test_a_jbig2_page_becomes_a_pdf_that_a_pdf_reader_draws_exactly():
    import numpy as np
    import pypdfium2 as pdfium
    ai = _browser_page()[1]
    out = pdfutil.normalize_files([("pg-320x320.sp.jb2", _JB2_SAMPLE), ("pg.sp.ai", ai)])
    assert out.pages == 1 and out.page_blobs[0][3] == "jb2" and b"/JBIG2Decode" in out.pdf
    page = pdfium.PdfDocument(out.pdf)[0]
    picture = next(page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE])).get_bitmap()     # the decoded page itself
    shown = np.asarray(picture.to_pil().convert("L")) < 128
    assert int((shown != (_jb2_sample_bitmap() == 1)).sum()) == 0


def test_a_jbig2_page_without_its_end_marker_is_refused():
    import pytest
    ai = _browser_page()[1]
    with pytest.raises(pdfutil.UploadError):
        pdfutil.normalize_files([("pg-320x320.sp.jb2", _JB2_SAMPLE[:-2]), ("pg.sp.ai", ai)])
    with pytest.raises(pdfutil.UploadError):
        pdfutil.normalize_files([("pg-320x320.sp.jb2", _JB2_SAMPLE)])
