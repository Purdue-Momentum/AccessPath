import io
import math
import os
import shutil
import subprocess
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pptx
import pymupdf
from celery import shared_task
from django.utils import timezone
from markitdown import MarkItDown, StreamInfo
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Pt

from apps.storage.s3 import class_key, get_bytes, put_bytes

from .models import ParsedDocument, ProcessingJob, SourceFile


@contextmanager
def _record_failure(processing_job, source_file):
    """
    Mark the job and the file as failed if the wrapped work raises, then re-raise.

    Without this a broken or unsupported file left its job "running" forever, so the
    upload screen never learned it had failed. Re-raising keeps Celery's chord from
    starting the AI step.
    """
    try:
        yield
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"[:2000]
        processing_job.status = ProcessingJob.Status.FAILED
        processing_job.error = message
        processing_job.finished_at = timezone.now()
        processing_job.save(update_fields=["status", "error", "finished_at"])
        source_file.status = SourceFile.Status.FAILED
        source_file.error = message
        source_file.save(update_fields=["status", "error"])
        raise



# PyMuPDF exposes a superscript flag; bit 4 means bold, not subscript.
_FLAG_SUPERSCRIPT = pymupdf.TEXT_FONT_SUPERSCRIPT


def _span_script(flags: int) -> str:
    """Return 'super' or '' for the script information available in span flags."""
    if flags & _FLAG_SUPERSCRIPT:
        return "super"
    return ""


def _line_text(line: dict) -> str:
    """Rebuild one line's text, wrapping superscript/subscript runs as ^{...} / _{...}.

    PDF text extraction normally flattens positioning, so "g" with a superscript "a"
    becomes the flat string "ga" and an exponent is lost. PyMuPDF marks super/subscript
    spans via font flags; we group consecutive spans of the same script and emit LaTeX-ish
    ^{...}/_{...} so the exponent survives into the AI draft and the rendered equation.
    """
    out: list[str] = []
    current = ""  # "", "super", or "sub"
    buf: list[str] = []

    def flush():
        nonlocal buf, current
        if not buf:
            return
        chunk = "".join(buf)
        if current == "super" and chunk.strip():
            out.append(f"^{{{chunk.strip()}}}")
        elif current == "sub" and chunk.strip():
            out.append(f"_{{{chunk.strip()}}}")
        else:
            out.append(chunk)
        buf = []

    for span in line.get("spans", []):
        script = _span_script(span.get("flags", 0))
        if script != current:
            flush()
            current = script
        buf.append(span.get("text", ""))
    flush()
    return "".join(out)


def _pdf_to_text(file_bytes: bytes) -> str:
    """Extract clean, paragraph-reconstructed text from a PDF with PyMuPDF.

    Uses dict (span-level) extraction so that:
      - the PDF's visual line wraps within a paragraph are joined into one line (a sentence
        or wrapped equation arrives intact, and a line fragment such as a trailing "II" is
        not mistaken for a heading), and
      - flagged superscript spans are reconstructed as ^{...}, so exponents like
        g^{ab} are preserved rather than flattened to "gab". Subscripts require the
        page image because PyMuPDF does not expose a subscript font flag.

    Blocks are separated by a blank line as paragraph boundaries, in reading order.

    No table detection, no OCR: scanned/image-only PDFs with no text layer yield an empty
    or near-empty string (MarkItDown did no better; an OCR path is a documented follow-up).
    Equations drawn as vector graphics or captured as image crops are out of this text path
    and belong to the image/vision pipeline.
    """
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    try:
        paragraphs: list[str] = []
        for page in doc:
            data = page.get_text("dict")
            for block in data.get("blocks", []):
                lines = block.get("lines")
                if not lines:
                    continue  # image block or empty; images are handled by extract_source_file
                line_texts = [_line_text(line).strip() for line in lines]
                joined = " ".join(t for t in line_texts if t)
                if joined.strip():
                    paragraphs.append(joined.strip())
    finally:
        doc.close()
    return "\n\n".join(paragraphs)


# Images whose on-page box is smaller than this (points^2) are decorations (icons,
# bullets, logos), not figures worth describing. ~40x40pt.
MIN_ASSET_AREA_PT2 = 1600


def _asset_area(asset: dict) -> float:
    box = asset.get("box")
    if not box or len(box) != 4:
        return float("inf")  # unknown size: keep it rather than guess it away
    return abs(box[2] - box[0]) * abs(box[3] - box[1])


def _filter_assets(assets: list[dict]) -> list[dict]:
    """Remove decorative/duplicate images so only real figures reach the vision step.

    Drops images with a tiny on-page footprint (icons, bullets) and deduplicates images
    that repeat across pages/slides by their storage key (the same extracted image reused,
    e.g. a slide-master logo). Reading order is preserved. A single-image upload (one asset)
    is unaffected. This cuts image-dense decks from hundreds of assets to their real figures.
    """
    kept: list[dict] = []
    seen_keys: set[str] = set()
    for asset in assets:
        if _asset_area(asset) < MIN_ASSET_AREA_PT2:
            continue
        key = asset.get("key")
        if key in seen_keys:
            continue
        if key:
            seen_keys.add(key)
        kept.append(asset)
    return kept


@shared_task
def convert_source_file(source_file_id: str) -> None:

    # Updating processing job

    source_file = SourceFile.objects.get(id=source_file_id)
    source_file.status = SourceFile.Status.PROCESSING
    source_file.save(update_fields=["status"])

    processing_job = ProcessingJob.objects.get(
        source_file=source_file, 
        stage=ProcessingJob.Stage.CONVERT,
        status=ProcessingJob.Status.QUEUED
    )

    processing_job.status = ProcessingJob.Status.RUNNING
    processing_job.started_at = timezone.now()
    processing_job.save(update_fields=["status", "started_at"])

    with _record_failure(processing_job, source_file):
        # Retrieving file from s3

        file_bytes = get_bytes(source_file.s3_key) 
        stream = io.BytesIO(file_bytes)

        # Converting file to markdown.
        #
        # PDFs go through PyMuPDF rather than MarkItDown. MarkItDown 0.1.9's PDF path
        # runs pdfplumber's borderless-"form" detector, which misreads lecture slides
        # (words spread across the page) as tables and shreds prose into one-word pipe
        # cells. That detector cannot be disabled via any option. PyMuPDF's get_text
        # returns clean reading-order text, which is also better input for the AI
        # drafting step. Other formats keep MarkItDown, where its conversion is fine.
        #
        # Known gap: get_text does not OCR, so scanned/image-only PDFs yield little or
        # no text (MarkItDown did no better). Follow-up for the team: per-format
        # pipelines and an OCR path for scanned PDFs.
        if source_file.extension.lower().lstrip(".") == "pdf":
            markdown_content = _pdf_to_text(file_bytes)
        else:
            md = MarkItDown()
            result = md.convert_stream(
                stream,
                stream_info=StreamInfo(extension=source_file.extension)
            )
            markdown_content = result.markdown
        markdown_bytes = markdown_content.encode()

        # Saving markdown to s3

        file_uuid = uuid.uuid4()
        stripped_name = os.path.splitext(source_file.original_name)[0]

        markdown_s3_key = class_key(source_file.klass_id, "converted", file_uuid, f"{stripped_name}.md")
        put_bytes(markdown_s3_key, markdown_bytes, content_type="text/markdown")

        # Marking processing job as complete

        processing_job.status = ProcessingJob.Status.SUCCEEDED
        processing_job.finished_at = timezone.now()
        processing_job.save(update_fields=["finished_at", "status"])

    # Updating parsed document
    ParsedDocument.objects.filter(source_file=source_file).update(
        markdown_s3_key=markdown_s3_key
    )

def parse_pptx(stream, source_file):
    assets = []

    prs = pptx.Presentation(stream)

    page_number = 1

    def translate(tx, ty):
        return np.array([[1, 0, tx],
                            [0, 1, ty],
                            [0, 0, 1 ]], dtype=float)

    def scale(sx, sy):
        return np.array([[sx,  0, 0],
                            [ 0, sy, 0],
                            [ 0,  0, 1]], dtype=float)
    
    def rotate(deg):
        t = math.radians(deg)
        c, s = math.cos(t), math.sin(t)
        return np.array([[c, -s, 0],
                            [s,  c, 0],
                            [0,  0, 1]], dtype=float)

    # parent is the previous transformation
    # group is the current group
    # Resource: https://stackoverflow.com/a/60776997
    def transform(group, parent):

        xfrm = group._element.xpath("./p:grpSpPr/a:xfrm")

        if not xfrm:
            return parent

        xfrm = xfrm[0]

        # XML elements' attributes are stored as strings
        # Attempts to find XML attributes in an element
        def find(tag, a, b):
            found = xfrm.xpath(f"./a:{tag}")
            if not found:
                return None
            try:
                return int(found[0].get(a)), int(found[0].get(b))
            except (TypeError, ValueError):
                return None

        # Offset and extent of group in parent
        off = find("off", "x", "y")
        ext = find("ext", "cx", "cy")
        # Offset and extent of group's children coordinates
        ch_off = find("chOff", "x", "y")
        ch_ext = find("chExt", "cx", "cy")

        if None in (off, ext, ch_off, ch_ext):
            return parent

        # Rotation
        try:
            rot = int(xfrm.get("rot", "0")) / 60000
        except ValueError:
            rot = 0.0
        
        # Flip
        fh = xfrm.get("flipH") in ("1", "true")
        fv = xfrm.get("flipV") in ("1", "true")

        # Scale
        sx = ext[0] / ch_ext[0] if ch_ext[0] else 1.0
        sy = ext[1] / ch_ext[1] if ch_ext[1] else 1.0

        m = np.eye(3)

        # Stretch
        m = np.matmul(translate(-ch_off[0], -ch_off[1]), m)
        m = np.matmul(scale(sx, sy), m)

        cx = ext[0] / 2
        cy = ext[1] / 2

        # Flip and rotate
        m = np.matmul(translate(-cx, -cy), m)
        m = np.matmul(scale(-1 if fh else 1, -1 if fv else 1), m)
        m = np.matmul(rotate(rot), m)
        m = np.matmul(translate(cx, cy), m)

        # Translate
        m = np.matmul(translate(off[0], off[1]), m)

        return np.matmul(parent, m)

    def parse(shapes, transformation=None):
        if transformation is None:
            transformation = np.eye(3)
        for shape in shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                parse(shape.shapes, transform(shape, transformation))
            elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                image_bytes = shape.image.blob

                xref = len(assets) + 1

                image_uuid = uuid.uuid4()
                image_s3_key = class_key(
                    source_file.klass_id,
                    "assets",
                    image_uuid,
                    f"image_p{page_number}-{xref}.{shape.image.ext}"
                )

                put_bytes(image_s3_key, image_bytes, content_type=shape.image.content_type)

                left = shape.left
                right = left + shape.width
                top = shape.top
                bottom = top + shape.height

                points = np.array([[left, right,  right,   left],
                                    [ top,   top, bottom, bottom],
                                    [   1,     1,      1,      1]], dtype=float)

                cx = (left + right) / 2
                cy = (top + bottom) / 2

                m = np.eye(3)

                # Rotate by picture's own rotation
                m = np.matmul(translate(-cx, -cy), m)
                m = np.matmul(rotate(shape.rotation), m)
                m = np.matmul(translate(cx, cy), m)
                
                # Compose with parent transformation
                m = np.matmul(transformation, m)
                
                points = np.matmul(m, points)
                # Rectangle configuration doesn't really support rotations
                # so we just take the topmost, leftmost, bottommost, and
                # rightmost x and y coordinates
                xs = points[0]
                ys = points[1]

                assets.append({
                    "key": image_s3_key,
                    "kind": "image",
                    "page": page_number,
                    "box": [
                        float(xs.min() / Pt(1)),
                        float(ys.min() / Pt(1)),
                        float(xs.max() / Pt(1)),
                        float(ys.max() / Pt(1)),
                    ]
                })

    for slide in prs.slides:
        parse(slide.shapes)
        page_number += 1

    return assets

def parse_pdf(stream, source_file):
    assets = []

    doc = pymupdf.open(stream=stream, filetype="pdf")
    for page in doc:
        for image_info in page.get_images():
            xref = image_info[0]
            image = doc.extract_image(xref)
            image_bytes = image["image"]
            
            # Doesn't include the '.', e.g. 'jpeg'
            image_extension = image["ext"]

            image_uuid = uuid.uuid4()
            image_s3_key = class_key(
                source_file.klass_id,
                "assets",
                image_uuid,
                f"image_p{page.number + 1}-{xref}.{image_extension}"
            )

            put_bytes(image_s3_key, image_bytes, content_type=f"image/{image_extension}")

            rects = page.get_image_rects(xref)

            for rect in rects:
                assets.append({
                    "key": image_s3_key,
                    "kind": "image",
                    "page": page.number + 1,
                    "box": list(rect)
                })
    
    return assets


# ---- PDF pages for the vision model (PIPELINE_REWORK.md items C1, C2) ----

PAGE_DPI = 150
# A page is "visual" (layout, math or a diagram that only the picture shows) when it has an
# embedded image, at least this many vector drawings, or math symbols in its text.
VISUAL_DRAWINGS = 30
MATH_CHARS = set("∈∉∗∑∏∫√≤≥≠≈≡→←↔⇒⇔↦⊂⊆∪∩∀∃∞∂∇πθλμσφψωαβγδεΣΠΩΔ×·±²³⁻ⁿ₀₁₂₃")
# A line that repeats on at least this share of pages (and on 3+ pages) is slide chrome:
# footers, running titles, logos. Removed from the text hint.
CHROME_SHARE = 0.5


def _page_lines(page):
    return [line.strip() for line in page.get_text("text", sort=True).splitlines() if line.strip()]


def _chrome_lines(pages_lines):
    counts = {}
    for lines in pages_lines:
        for line in set(lines):
            counts[line] = counts.get(line, 0) + 1
    need = max(3, int(len(pages_lines) * CHROME_SHARE))
    return {line for line, n in counts.items() if n >= need}


# "cursor" is TeX Gyre Cursor, the Courier clone LaTeX slides use for code.
MONOSPACE_FONT_HINTS = ("mono", "courier", "cursor", "consolas", "typewriter", "cmtt", "lmtt", "txtt", "menlo",
                        "inconsolata", "code", "fixed", "andale", "cousine")


def _has_monospace(page):
    """True if the page uses a fixed-width font, i.e. it can contain code (PIPELINE_REWORK.md A3c)."""
    for font in page.get_fonts():
        name = (font[3] or "").lower()  # basefont name, e.g. "ABCDEF+CMTT10"
        if any(hint in name for hint in MONOSPACE_FONT_HINTS):
            return True
    return False


def _is_page_number(line):
    return line.replace("/", "").replace(" ", "").isdigit()


def pdf_page_assets(stream, source_file):
    """
    One asset per PDF page: a PNG render plus the page's words-only text (chrome removed).

    MarkItDown guesses tables from word positions and flattens math, which turned slide
    decks into garbage; the vision model reads the page picture instead and uses this text
    only to get spelling and symbols right. Embedded images are not sent separately for
    PDFs: the page picture already contains them, so they'd be described twice.
    """
    doc = pymupdf.open(stream=stream, filetype="pdf")
    pages_lines = [_page_lines(page) for page in doc]
    chrome = _chrome_lines(pages_lines) if doc.page_count >= 3 else set()
    assets = []
    for page, lines in zip(doc, pages_lines, strict=True):
        number = page.number + 1
        text = "\n".join(line for line in lines if line not in chrome and not _is_page_number(line))
        visual = bool(page.get_images()) or len(page.get_drawings()) >= VISUAL_DRAWINGS \
            or any(ch in MATH_CHARS for ch in text)
        key = class_key(source_file.klass_id, "pages", uuid.uuid4(), f"page-{number}.png")
        put_bytes(key, page.get_pixmap(dpi=PAGE_DPI).tobytes("png"), content_type="image/png")
        rect = page.rect
        assets.append({
            "key": key,
            "kind": "page",
            "page": number,
            "box": [0.0, 0.0, float(rect.width), float(rect.height)],
            "text": text,
            "visual": visual,
            "monospace": _has_monospace(page),
            # Repeated footer/title lines, so the AI step can drop them if the model copies them.
            "chrome": sorted(chrome),
        })
    return assets


@shared_task
def extract_source_file(source_file_id: str) -> None:
    
    # Updating processing job

    source_file = SourceFile.objects.get(id=source_file_id)
    source_file.status = SourceFile.Status.PROCESSING
    source_file.save(update_fields=["status"])

    processing_job = ProcessingJob.objects.get(
        source_file=source_file, 
        stage=ProcessingJob.Stage.EXTRACT,
        status=ProcessingJob.Status.QUEUED
    )

    processing_job.status = ProcessingJob.Status.RUNNING
    processing_job.started_at = timezone.now()
    processing_job.save(update_fields=["status", "started_at"])

    with _record_failure(processing_job, source_file):
        # Retrieving file from s3

        file_bytes = get_bytes(source_file.s3_key) 
        stream = io.BytesIO(file_bytes)

        # Extracting figures and equations

        assets = []

        if source_file.extension.lower() in [".png", ".jpg", ".jpeg", ".gif", ".webp"]:

            pix = pymupdf.Pixmap(stream)

            width_pt = pix.width / pix.xres * 72
            height_pt = pix.height / pix.yres * 72

            assets = [{
                "key": source_file.s3_key,
                "kind": "image",
                "page": 1,
                "box": [0.0, 0.0, width_pt, height_pt]
            }]

        elif source_file.extension.lower() == ".pptx":
            assets = parse_pptx(stream=stream, source_file=source_file)

        elif source_file.extension.lower() == ".pdf":
            # Page pictures + text for the vision model; they include any embedded images.
            assets = pdf_page_assets(stream=stream, source_file=source_file)

        elif source_file.extension.lower() == ".docx":
            soffice = shutil.which("soffice") or shutil.which("libreoffice")
            if soffice is None:
                raise RuntimeError("LibreOffice not found")
        
            with tempfile.TemporaryDirectory() as temp_dir:
                src = Path(temp_dir, "input.docx")
                src.write_bytes(file_bytes)
                
                subprocess.run(
                    [soffice, "--headless", "--convert-to", "pdf",
                    "--outdir", temp_dir, str(src)], timeout=120,
                )

                stream = Path(temp_dir, "input.pdf").read_bytes()

            assets = parse_pdf(stream=stream, source_file=source_file)

        # Drop decorative junk so the AI only sees real figures: tiny icons/bullets and
        # images repeated across slides (logos, decorations). Image-dense lectures otherwise
        # produce hundreds of assets, most of them not figures, which overwhelms the vision
        # step (one throttled call per asset) and blows the downstream asset cap.
        if source_file.extension.lower() in {".pptx", ".docx"}:
            assets = _filter_assets(assets)

        processing_job.status = ProcessingJob.Status.SUCCEEDED
        processing_job.finished_at = timezone.now()
        processing_job.save(update_fields=["finished_at", "status"])

    # Updating parsed document

    ParsedDocument.objects.filter(source_file=source_file).update(
        assets=assets
    )
