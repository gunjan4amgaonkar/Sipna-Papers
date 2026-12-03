"""Is this upload a picture made by an AI instead of a photo or scan of the real printed paper?

No detector is perfect (the open-source ai-image-detector project says so itself: "one signal, not proof"), so
an honest student must never be turned away by a guess. This module only says "fake" when the evidence is
hard, in two ways:

  1. HARD EVIDENCE  The file itself says it was generated: the IPTC / XMP tag DigitalSourceType =
     trainedAlgorithmicMedia (written by DALL-E, Firefly, Imagen / Gemini, Midjourney ...), or a generator name in
     the PNG text chunks / EXIF "Software" field (Stable Diffusion, Midjourney, DALL-E, ComfyUI ...).
     A phone photo or a scanner never writes these. Nothing else is needed to reject.

  2. TWO SIGNALS MUST AGREE  The Gemini reader says the page "looks generated" AND an image detector you run
     yourself (the FastAPI server of github.com/lynote-ai/ai-image-detector, address in AI_DETECTOR_URL) gives
     probability_ai of at least AI_DETECTOR_MIN. One signal alone never rejects. With no detector address set,
     rule 2 never fires.

Anything else (no camera info, odd lighting, a clean digital PDF) is NOT evidence, because WhatsApp and many
scanner apps strip metadata from honest photos.
"""
from __future__ import annotations

import io
import json
import logging
import urllib.error
import urllib.request
import uuid

log = logging.getLogger("sipna")

MESSAGE = ("This file looks like a picture made by AI, not a photo or scan of the printed question paper. "
           "Please upload a photo or scan of the real paper.")

# names a generator leaves in PNG text chunks, EXIF Software / description or XMP
GENERATORS = (b"midjourney", b"stable diffusion", b"stablediffusion", b"dall-e", b"dall\xc2\xb7e", b"dalle",
              b"comfyui", b"automatic1111", b"invokeai", b"adobe firefly", b"firefly", b"leonardo.ai",
              b"ideogram", b"flux.1", b"imagen", b"gpt-image", b"sdxl", b"novelai", b"nightcafe")
# IPTC "Digital Source Type": fully generated. ("composite" = a real photo edited with AI, which is fine.)
SOURCE_TYPE = b"digitalsourcetype/trainedalgorithmicmedia"
HEAD = 262_144        # metadata sits at the start of an image file: look at the first 256 KB only


def _is_image(data: bytes) -> bool:
    return data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")


def _text_fields(data: bytes) -> bytes:
    """PNG text chunks and EXIF text of an image, lower-cased, as one blob."""
    out = []
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            for k, v in (im.info or {}).items():
                if isinstance(v, (str, bytes)):
                    out.append(str(k).encode() + b"=" + (v if isinstance(v, bytes) else v.encode("utf-8", "ignore")))
            exif = im.getexif()
            for tag in (270, 305, 315, 37510):      # description, software, artist, user comment
                if tag in exif:
                    v = exif[tag]
                    out.append(v if isinstance(v, bytes) else str(v).encode("utf-8", "ignore"))
    except Exception:
        pass
    return b"\n".join(out).lower()


def hard_evidence(files) -> str | None:
    """files = [(name, bytes)]. The reason the file says it is AI-made, or None when it does not say so."""
    for _name, data in files:
        if not data or not _is_image(data):
            continue
        head = data[:HEAD].lower()
        if SOURCE_TYPE in head:
            return "digital source type: generated"
        blob = _text_fields(data)
        for g in GENERATORS:
            if g in blob:
                return "generator named in the file: " + g.decode("utf-8", "ignore")
    return None


def detector_probability(data: bytes, url: str, timeout: float = 8.0) -> float | None:
    """Ask a running ai-image-detector API (`aidetect api`, POST /detect) for probability_ai. None on any trouble."""
    if not url:
        return None
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"page.jpg\"\r\n"
            f"Content-Type: image/jpeg\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(url.rstrip("/") + "/detect", data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            p = json.loads(resp.read().decode("utf-8", "ignore")).get("probability_ai")
        return float(p) if p is not None else None
    except (urllib.error.URLError, OSError, ValueError, TypeError):
        log.info("AI image detector did not answer")
        return None


def two_signals(meta, image: bytes, url: str, minimum: float, ask=detector_probability) -> bool:
    """True only when the reader says 'looks generated' AND the detector is at least `minimum` sure."""
    if not url or not isinstance(meta, dict):
        return False
    flagged = meta.get("looks_generated")
    if not (flagged is True or (isinstance(flagged, str) and flagged.strip().lower() in ("true", "yes"))):
        return False
    p = ask(image, url)
    log.info("AI image detector said %s", p)
    return p is not None and p >= minimum


def suspected(meta) -> bool:
    """The reader thinks the picture looks AI-made. Not enough to reject: the paper is only tagged 'Unverified'."""
    flagged = meta.get("looks_generated") if isinstance(meta, dict) else None
    return flagged is True or (isinstance(flagged, str) and flagged.strip().lower() in ("true", "yes"))
