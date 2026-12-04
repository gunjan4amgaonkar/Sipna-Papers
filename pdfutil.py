"""Turn whatever a student uploads (PDF, phone photos) into ONE small, safe PDF.

Everything is re-drawn page by page as a clean grey JPEG, so:
  * a 15 MB phone photo becomes a page of about 30 KB or less,
  * nothing from the original file (scripts, odd PDF features) is ever stored,
  * every paper in the database has the same simple format.
"""
from __future__ import annotations

import hashlib
import io
import re
import struct
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

MAX_FILES = 8
MAX_PAGES = 15
LONG_EDGE = 2400          # pixels of the longest side when a page is first read
MIN_BYTES = 10_000        # a page smaller than this has room to be sharper, so a bigger version is tried first
TARGET_BYTES = 45_000     # a stored page may use up to this much; sharpness comes first, plain pages are far smaller
# Tried in order, best-looking first: (longest side in pixels, JPEG quality). The first one that fits wins.
# Used only for pages that are not plain text (diagrams, photos); text pages are stored as 1-bit fax-style images.
LADDER = [(1400, 58), (1400, 48), (1280, 46), (1280, 38)]
BW_EDGES = (2400, 2100, 1900, 1650, 1450)   # tried sharpest first; the first that fits the size limit wins (never enlarged)
BW_EDGE = 1650            # a 1-bit page this tall is about 200 dpi, sharp and easy to read
BW_THRESHOLD = 150        # grey level (after cleaning) below which a pixel is ink
AI_EDGE, AI_QUALITY = 1200, 55   # the copy the AI reads; never stored. Smaller = faster to send and read
MAX_PIXELS = 80_000_000   # refuse absurdly large images (decompression bombs)
AI_MAX_PAGES = 3          # pages shown to the AI reader

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class UploadError(Exception):
    """A problem with the uploaded file that the student can understand."""


@dataclass
class Normalized:
    pdf: bytes
    pages: int
    page_jpegs: list  # list[bytes], one JPEG per page (what the AI reads; not stored)
    page_blobs: list  # stored pages: (bytes, width, height, "g4" | "jpeg"), used to build PDFs
    sha256: str


_G4_NAME = re.compile(r"^pg-(\d{3,4})x(\d{3,4})\.sp\.(g4|jb2)$")     # a finished page made in the browser
PREBUILT_MAX_BYTES = 120_000      # only a sanity limit; the browser aims for 30 KB a page
AI_COPY_MAX_BYTES = 400_000


def is_ai_copy(name: str) -> bool:
    return name.lower().endswith(".sp.ai")


def is_meta(name: str) -> bool:
    """The first bytes of the student's original photo, sent only so the file's own AI-generator tags can be checked."""
    return name.lower().endswith(".sp.meta")


def _jb2_stream(coded: bytes, w: int, h: int) -> bytes:
    """The embedded JBIG2 stream for one page: a page-information segment and one generic-region segment. The headers are
    written here, never taken from the upload, so a student's file can only ever contribute the coded picture data."""
    page = struct.pack(">IBBBI", 0, 48, 0, 1, 19) + struct.pack(">IIIIBH", w, h, 0, 0, 0, 0)
    region = (struct.pack(">IIIIB", w, h, 0, 0, 0) + b"\x00" + struct.pack(">bbbbbbbb", 3, -1, -3, -1, 2, -2, -2, -2) + coded)
    return page + struct.pack(">IBBBI", 1, 38, 0, 1, len(region)) + region


def is_marker(name: str) -> bool:
    """Starts a new upload inside one request (each PDF is its own upload); its content is the label to show."""
    return name.lower().endswith(".sp.grp")


def counts_as_file(name: str) -> bool:
    """False for the helper parts of a browser-built page; those pages are limited by MAX_PAGES instead."""
    n = name.lower()
    return not (is_ai_copy(n) or is_meta(n) or is_marker(n) or _G4_NAME.match(n))


def _g4_tiff(data: bytes, w: int, h: int) -> bytes:
    """Wrap a raw G4 stream in a tiny TIFF so Pillow (libtiff) can decode it to prove it is a real page."""
    entries = [(256, 4, w), (257, 4, h), (258, 3, 1), (259, 3, 4), (262, 3, 0), (273, 4, 8 + 2 + 9 * 12 + 4),
               (277, 3, 1), (278, 4, h), (279, 4, len(data))]
    entries.sort()
    ifd = struct.pack("<H", len(entries))
    for tag, typ, val in entries:
        ifd += struct.pack("<HHII", tag, typ, 1, val)
    ifd += struct.pack("<I", 0)
    head = b"II*\x00" + struct.pack("<I", 8)
    return head + ifd + data


def check_ai_copy(data: bytes) -> bytes:
    if not data or len(data) > AI_COPY_MAX_BYTES or data[:3] != b"\xff\xd8\xff":
        raise UploadError("One of the files is not a valid photo.")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format != "JPEG" or max(im.size) > 1600 or min(im.size) < 100:
                raise UploadError("One of the files is not a valid photo.")
    except UploadError:
        raise
    except Exception as exc:
        raise UploadError("One of the files is not a valid photo.") from exc
    return data


def check_prebuilt_page(data: bytes, w: int, h: int, kind: str = "g4") -> tuple:
    """A page the upload screen built in the browser: accept it only if it is a small, real, readable 1-bit page."""
    if not (300 <= w <= 3200 and 300 <= h <= 3200) or not data or len(data) > PREBUILT_MAX_BYTES:
        raise UploadError("One of the files is not a valid photo.")
    if kind == "jb2":
        # JBIG2 picture data always ends with the 0xFF 0xAC marker. The headers are added by us (see _jb2_stream), so
        # whatever the bytes are they can only decode to some black-and-white picture, never to anything else.
        if len(data) < 16 or data[-2:] != b"\xff\xac":
            raise UploadError("One of the files is not a valid photo.")
        return (data, w, h, "jb2")
    tail = int.from_bytes(data[-5:], "big")      # a complete stream ends with the end-of-block marker (then padding)
    if not any((tail >> k) & 0xFFFFFF == 0x001001 for k in range(8)):
        raise UploadError("One of the files is not a valid photo.")
    try:
        with Image.open(io.BytesIO(_g4_tiff(data, w, h))) as im:
            im.load()
            if im.size != (w, h):
                raise ValueError("size")
    except Exception as exc:
        raise UploadError("One of the files is not a valid photo.") from exc
    return (data, w, h, "g4")


def _clean_gray(img: Image.Image) -> Image.Image:
    """Question papers are black text on white, so keep one grey channel, flatten shadows and make the paper
    pure white. White compresses to almost nothing, which is what lets a page fit in about 30 KB."""
    g = ImageOps.grayscale(img)
    try:
        import numpy as np
        a = np.asarray(g, dtype=np.float32)
        small = g.resize((max(1, g.size[0] // 12), max(1, g.size[1] // 12)), Image.BILINEAR)
        bg = small.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(2))
        bg = np.asarray(bg.resize(g.size, Image.BILINEAR), dtype=np.float32)
        flat = np.clip(a / np.maximum(bg, 40.0), 0, 1.0) * 255.0       # shadows and uneven light gone
        flat = np.clip((flat - 70.0) * (255.0 / (232.0 - 70.0)), 0, 255)  # paper -> white, ink -> black
        return Image.fromarray(flat.astype("uint8"), "L")
    except Exception:  # pragma: no cover - numpy missing: plain auto-contrast still helps
        return ImageOps.autocontrast(g, cutoff=(1, 35))


def _encode(img: Image.Image, edge: int, quality: int) -> tuple[bytes, int, int]:
    w, h = img.size
    if max(w, h) > edge:
        k = edge / max(w, h)
        img = img.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True, subsampling=0)
    return buf.getvalue(), img.size[0], img.size[1]


def _to_g4(img: Image.Image, edge: int = BW_EDGE) -> tuple[bytes, int, int]:
    """1-bit CCITT Group 4: the format fax machines use. A full page of text is typically 15-30 KB."""
    w, h = img.size
    if max(w, h) > edge:
        k = edge / max(w, h)
        img = img.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    img = img.filter(ImageFilter.GaussianBlur(0.5))
    bw = img.point(lambda v: 255 if v >= BW_THRESHOLD else 0).convert("1")
    buf = io.BytesIO()
    bw.save(buf, "TIFF", compression="group4", tiffinfo={278: bw.size[1]})   # one strip = one raw G4 stream
    buf.seek(0)
    with Image.open(buf) as t:
        start, count = t.tag_v2[273][0], t.tag_v2[279][0]
    return buf.getvalue()[start:start + count], bw.size[0], bw.size[1]


def _to_page(img: Image.Image, preclean: bool = False):
    """Returns (jpeg for the AI, stored page) where stored page = (bytes, width, height, "g4" | "jpeg")."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, "white")
        bg.paste(rgba, mask=rgba.split()[-1])
        img = bg
    w, h = img.size
    if max(w, h) > LONG_EDGE:
        k = LONG_EDGE / max(w, h)
        img = img.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    img = ImageOps.grayscale(img) if preclean else _clean_gray(img)   # the browser already cleaned its own photos
    ai = _encode(img, AI_EDGE, AI_QUALITY)
    g4 = None
    long_side = max(img.size)
    for edge in sorted({min(e, long_side) for e in BW_EDGES}, reverse=True):   # sharpest page that fits the size limit
        try:
            cand = _to_g4(img, edge)
        except Exception:  # pragma: no cover - libtiff missing: fall back to grey JPEG below
            break
        g4 = cand                       # each step is smaller, so the last one tried is the smallest
        if len(cand[0]) <= TARGET_BYTES:
            break
    if g4 and len(g4[0]) <= TARGET_BYTES:
        return ai, (g4[0], g4[1], g4[2], "g4")
    best = None
    for edge, quality in LADDER:        # not plain text: a smooth grey JPEG keeps diagrams readable
        best = _encode(img, edge, quality)
        if len(best[0]) <= TARGET_BYTES:
            break
    if g4 and len(g4[0]) < len(best[0]):
        return ai, (g4[0], g4[1], g4[2], "g4")
    return ai, (best[0], best[1], best[2], "jpeg")


def header_crop(pdf: bytes, share: float = 0.42, edge: int = 1700) -> bytes | None:
    """The top part of the first page (course code, name, exam, semester) as one sharp JPEG, for a second look."""
    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(pdf)
        try:
            page = doc[0]
            try:
                w, h = page.get_size()
                img = page.render(scale=max(0.5, min(4.0, edge / max(w, 1)))).to_pil()
            finally:
                page.close()
        finally:
            doc.close()
        img = img.convert("RGB")
        img = img.crop((0, 0, img.size[0], max(1, int(img.size[1] * share))))
        out = io.BytesIO()
        img.save(out, "JPEG", quality=82)
        return out.getvalue()
    except Exception:
        return None


def _pdf_pages(data: bytes):
    """Yield the pages of a PDF one at a time, so only one full-size page is in memory at once."""
    try:
        import pypdfium2 as pdfium
    except Exception as exc:  # pragma: no cover - dependency problem
        raise UploadError("PDF support is not installed on the server.") from exc
    try:
        doc = pdfium.PdfDocument(data)
        n = len(doc)
    except Exception as exc:
        raise UploadError("That PDF could not be opened (it may be damaged or password-protected).") from exc
    try:
        if n == 0:
            raise UploadError("That PDF has no pages.")
        if n > MAX_PAGES:
            raise UploadError(f"That PDF has {n} pages. A paper should be at most {MAX_PAGES} pages.")
        for i in range(n):
            try:
                page = doc[i]
                try:
                    w, h = page.get_size()
                    if w <= 0 or h <= 0:
                        raise UploadError("That PDF has an unreadable page.")
                    scale = max(0.2, min(4.0, LONG_EDGE / max(w, h)))
                    img = page.render(scale=scale).to_pil()
                finally:
                    page.close()
            except UploadError:
                raise
            except Exception as exc:
                raise UploadError("That PDF could not be read.") from exc
            yield img
    finally:
        try:
            doc.close()
        except Exception:
            pass


def _image_pages(data: bytes):
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ("JPEG", "PNG", "WEBP"):
            raise UploadError("Only PDF, JPG, PNG or WEBP files are accepted.")
        img.load()
    except UploadError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as exc:
        raise UploadError("One of the files is not a valid PDF or photo.") from exc
    yield img


def build_pdf(pages: list[tuple]) -> bytes:
    """Write a minimal PDF where each page is one embedded image.
    A page is (bytes, w, h) for a JPEG (older papers) or (bytes, w, h, kind) with kind "g4" or "jpeg"."""
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}

    def add(num: int, body: bytes) -> None:
        offsets[num] = len(out)
        out.extend(b"%d 0 obj\n" % num + body + b"\nendobj\n")

    n = len(pages)
    kids = " ".join(f"{3 + i * 3} 0 R" for i in range(n))
    add(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    add(2, f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    for i, page in enumerate(pages):
        data, w, h = page[0], page[1], page[2]
        kind = page[3] if len(page) > 3 else "jpeg"
        page_no, content_no, image_no = 3 + i * 3, 4 + i * 3, 5 + i * 3
        pw = 595.0
        ph = round(pw * h / w, 2)
        add(page_no, (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw} {ph}] "
            f"/Resources << /XObject << /Im0 {image_no} 0 R >> >> /Contents {content_no} 0 R >>"
        ).encode())
        stream = f"q {pw} 0 0 {ph} 0 0 cm /Im0 Do Q".encode()
        add(content_no, b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        if kind == "jb2":
            data = _jb2_stream(data, w, h)
            head = (f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceGray "
                    f"/BitsPerComponent 1 /Filter /JBIG2Decode /Length {len(data)} >>\nstream\n").encode()
        elif kind == "g4":
            head = (f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceGray "
                    f"/BitsPerComponent 1 /Filter /CCITTFaxDecode /DecodeParms << /K -1 /Columns {w} /Rows {h} /BlackIs1 true >> "
                    f"/Length {len(data)} >>\nstream\n").encode()
        else:
            try:
                with Image.open(io.BytesIO(data)) as im:
                    cs = b"/DeviceGray" if im.mode == "L" else b"/DeviceRGB"
            except Exception:
                cs = b"/DeviceRGB"
            head = (f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace ".encode() + cs
                    + f" /BitsPerComponent 8 /Filter /DCTDecode /Length {len(data)} >>\nstream\n".encode())
        add(image_no, head + data + b"\nendstream")
    total = 2 + 3 * n
    xref_at = len(out)
    out.extend(f"xref\n0 {total + 1}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for num in range(1, total + 1):
        out.extend(b"%010d 00000 n \n" % offsets[num])
    out.extend(f"trailer\n<< /Size {total + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode())
    return bytes(out)


def normalize_files(files: list[tuple[str, bytes]]) -> Normalized:
    """files = [(filename, bytes), ...] in the order the student chose them."""
    files = [(n, b) for n, b in files if b and not is_meta(n) and not is_marker(n)]
    if not files:
        raise UploadError("Please choose a file to upload.")
    if len([1 for n, _ in files if counts_as_file(n)]) > MAX_FILES:
        raise UploadError(f"Please upload at most {MAX_FILES} files at once.")
    pages, ai_pages = [], []    # each page is shrunk right away and the big image is dropped
    i = 0
    while i < len(files):
        _name, data = files[i]
        i += 1
        built = _G4_NAME.match(_name.lower())
        if built:                                   # finished in the browser: check it, do not redo it
            ai = None
            if i < len(files) and is_ai_copy(files[i][0]):
                ai = check_ai_copy(files[i][1])
                i += 1
            pages.append(check_prebuilt_page(data, int(built.group(1)), int(built.group(2)), built.group(3)))
            if ai is None:
                raise UploadError("One of the files is not a valid photo.")
            ai_pages.append(ai)
            if len(pages) > MAX_PAGES:
                raise UploadError(f"That is more than {MAX_PAGES} pages. A paper should be at most {MAX_PAGES} pages.")
            continue
        if is_ai_copy(_name):
            raise UploadError("One of the files is not a valid photo.")
        source = _pdf_pages(data) if data[:5] == b"%PDF-" else _image_pages(data)
        pre = _name.lower().endswith(".sp.jpg") and data[:5] != b"%PDF-"     # made by our own upload page
        for img in source:
            ai, stored = _to_page(img, pre)
            ai_pages.append(ai[0])
            pages.append(stored)
            img.close()
            if len(pages) > MAX_PAGES:
                raise UploadError(f"That is more than {MAX_PAGES} pages. A paper should be at most {MAX_PAGES} pages.")
    pdf = build_pdf(pages)
    return Normalized(
        pdf=pdf,
        pages=len(pages),
        page_jpegs=ai_pages,
        page_blobs=pages,
        sha256=hashlib.sha256(pdf).hexdigest(),
    )


def sub_pdf(page_blobs: list, start: int, end: int) -> tuple[bytes, str, int]:
    """A new PDF made of pages start..end (1-based, inclusive) of an already normalized file.
    Returns (pdf bytes, sha256, page count)."""
    pages = list(page_blobs[start - 1:end])
    pdf = build_pdf(pages)
    return pdf, hashlib.sha256(pdf).hexdigest(), len(pages)
