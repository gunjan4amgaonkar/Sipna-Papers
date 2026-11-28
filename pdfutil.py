"""Turn whatever a student uploads (PDF, phone photos) into ONE small, safe PDF.

Everything is re-drawn page by page as a JPEG, so:
  * a 15 MB phone photo becomes a ~200 KB page,
  * nothing from the original file (scripts, odd PDF features) is ever stored,
  * every paper in the database has the same simple format.
"""
from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_FILES = 8
MAX_PAGES = 15
LONG_EDGE = 1700          # pixels of the longest side of every stored page
JPEG_QUALITY = 72
MAX_PIXELS = 80_000_000   # refuse absurdly large images (decompression bombs)
AI_MAX_PAGES = 3          # pages shown to the AI reader

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class UploadError(Exception):
    """A problem with the uploaded file that the student can understand."""


@dataclass
class Normalized:
    pdf: bytes
    pages: int
    page_jpegs: list  # list[bytes], one JPEG per page
    sha256: str


def _to_jpeg(img: Image.Image) -> tuple[bytes, int, int]:
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, "white")
        bg.paste(rgba, mask=rgba.split()[-1])
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")
    w, h = img.size
    longest = max(w, h)
    if longest > LONG_EDGE:
        scale = LONG_EDGE / longest
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=JPEG_QUALITY, optimize=True)
    return buf.getvalue(), img.size[0], img.size[1]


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


def build_pdf(pages: list[tuple[bytes, int, int]]) -> bytes:
    """Write a minimal PDF where each page is one embedded JPEG."""
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}

    def add(num: int, body: bytes) -> None:
        offsets[num] = len(out)
        out.extend(b"%d 0 obj\n" % num + body + b"\nendobj\n")

    n = len(pages)
    kids = " ".join(f"{3 + i * 3} 0 R" for i in range(n))
    add(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    add(2, f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    for i, (jpeg, w, h) in enumerate(pages):
        page_no, content_no, image_no = 3 + i * 3, 4 + i * 3, 5 + i * 3
        pw = 595.0
        ph = round(pw * h / w, 2)
        add(page_no, (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw} {ph}] "
            f"/Resources << /XObject << /Im0 {image_no} 0 R >> >> /Contents {content_no} 0 R >>"
        ).encode())
        stream = f"q {pw} 0 0 {ph} 0 0 cm /Im0 Do Q".encode()
        add(content_no, b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        add(image_no, (
            f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB "
            f"/BitsPerComponent 8 /Filter /DCTDecode /Length {len(jpeg)} >>\nstream\n"
        ).encode() + jpeg + b"\nendstream")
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
    files = [(n, b) for n, b in files if b]
    if not files:
        raise UploadError("Please choose a file to upload.")
    if len(files) > MAX_FILES:
        raise UploadError(f"Please upload at most {MAX_FILES} files at once.")
    pages = []    # (jpeg, width, height); each page is turned into a small JPEG right away and the big image is dropped
    for _name, data in files:
        source = _pdf_pages(data) if data[:5] == b"%PDF-" else _image_pages(data)
        for img in source:
            pages.append(_to_jpeg(img))
            img.close()
            if len(pages) > MAX_PAGES:
                raise UploadError(f"That is more than {MAX_PAGES} pages. A paper should be at most {MAX_PAGES} pages.")
    pdf = build_pdf(pages)
    return Normalized(
        pdf=pdf,
        pages=len(pages),
        page_jpegs=[p[0] for p in pages],
        sha256=hashlib.sha256(pdf).hexdigest(),
    )


def sub_pdf(page_jpegs: list, start: int, end: int) -> tuple[bytes, str, int]:
    """A new PDF made of pages start..end (1-based, inclusive) of an already normalized file.
    Returns (pdf bytes, sha256, page count)."""
    pages = []
    for jpeg in page_jpegs[start - 1:end]:
        with Image.open(io.BytesIO(jpeg)) as im:
            w, h = im.size
        pages.append((jpeg, w, h))
    pdf = build_pdf(pages)
    return pdf, hashlib.sha256(pdf).hexdigest(), len(pages)
