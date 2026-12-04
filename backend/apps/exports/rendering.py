"""
Turns approved nodes into one accessible HTML page.

One method per node kind. Each returns HTML that is already escaped, so the page
template can insert it as is. Nothing here touches the database or S3, which keeps
it fast to test. The caller passes in a function that loads image bytes.

Two content formats are accepted, so nothing breaks while the pipeline format settles:
  - pipeline format 0.1 (Engineer C's schema): heading_level on text, tables in
    extra.headers and extra.rows, transcripts in extra.transcript
  - the original format: Markdown headings, Markdown pipe tables, transcript in content

The rules this code follows are written down in docs/accessibility-rules.md.
"""

import base64
import html
import mimetypes
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from django.template.loader import render_to_string
from latex2mathml.converter import convert as latex_to_mathml
from markdown_it import MarkdownIt
from mdit_py_plugins.dollarmath import dollarmath_plugin

from .speech import mathml_to_words

PAGE_LANGUAGE = "en"  # Every class is taught in English for now. See docs/accessibility-rules.md.
ALT_TEXT_SOFT_LIMIT = 150
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml"}
LANGUAGE_NAMES = {"python": "Python", "matlab": "MATLAB", "javascript": "JavaScript", "cpp": "C++", "c": "C",
                  "java": "Java", "r": "R", "julia": "Julia", "sql": "SQL", "bash": "Bash"}

AssetLoader = Callable[[str], bytes | None]


class ExportError(Exception):
    """A problem a TA or professor can fix. The message is shown to them as is."""


@dataclass
class NodeContent:
    """What the renderer needs from one node. Built from a Node and its current NodeVersion."""

    kind: str
    content: str
    extra: dict = field(default_factory=dict)
    asset_key: str = ""


@dataclass
class RenderResult:
    html: str
    warnings: list[str] = field(default_factory=list)


def node_content(node) -> NodeContent:
    """Read a review.Node (with current_version loaded). Never changes the node."""
    version = node.current_version
    # TODO: pipeline format 0.1 has source_ref["asset_id"] instead of a full key. Waiting on B and C
    # for how an asset_id becomes an S3 key. Until then those figures export their description only.
    return NodeContent(kind=node.kind, content=version.content, extra=dict(version.extra or {}),
                       asset_key=(node.source_ref or {}).get("asset_key", ""))

# for the whole lecture, renders all nodes into one HTML page
def render_lecture(*, title: str, class_label: str, nodes: list[NodeContent], load_asset: AssetLoader) -> RenderResult:
    """Build the whole page. Raises ExportError with a fixable message if any node can't be rendered."""
    renderer = _LectureRenderer(load_asset)
    renderer.top_heading = min((lvl for n in nodes if n.kind == "text" for lvl in renderer.heading_levels(n)),
                               default=1)
    body = "\n".join(renderer.render(position, node) for position, node in enumerate(nodes, start=1))
    page = render_to_string("exports/lecture.html", {
        "lang": PAGE_LANGUAGE, "title": title, "class_label": class_label, "body": body})
    return RenderResult(html=page, warnings=renderer.warnings)

# latex to mathml conversion. validates if input can be converted properly
def mathml(latex: str, *, display: str) -> str:
    """LaTeX to MathML. Refuses anything latex2mathml could not really convert."""
    latex = _strip_math_delimiters(latex)
    if not latex:
        raise ExportError("An equation is empty.")
    # latex2mathml writes a bare "&" for aligned, which is not valid XML. align* gives the same layout.
    latex = latex.replace(r"\begin{aligned}", r"\begin{align*}").replace(r"\end{aligned}", r"\end{align*}")
    # "\\int" is a line break followed by the letters i, n, t. Usually text copied from JSON without decoding.
    if "\\begin" not in latex and re.search(r"\\\\[A-Za-z]", latex):
        raise ExportError(f"This LaTeX has a double backslash before a command. Use one backslash: {latex}")
    try:
        out = latex_to_mathml(latex, display=display)
    except Exception as e:  # latex2mathml raises several types for broken input
        raise ExportError(f"This LaTeX could not be turned into MathML, check its braces: {latex}") from e
    # latex2mathml copies commands it does not know straight into the output, e.g. <mi>\SI</mi>.
    unknown = sorted(set(re.findall(r">\s*(\\[A-Za-z]+)\s*<", out)))
    if unknown:
        raise ExportError(f"Unsupported LaTeX command {', '.join(unknown)} in: {latex}")
    return out.replace("<math ", f'<math alttext="{html.escape(latex, quote=True)}" ', 1)


def _strip_math_delimiters(latex: str) -> str:
    latex = latex.strip()
    for start, end in (("$$", "$$"), ("\\[", "\\]"), ("\\(", "\\)"), ("$", "$")):
        if latex.startswith(start) and latex.endswith(end) and len(latex) > len(start) + len(end):
            return latex[len(start):-len(end)].strip()
    return latex


_BARE_LATEX = re.compile(r"[\^_]\{|[\^_][A-Za-z0-9]|\\[A-Za-z]+")
_PLAIN_NUMBER = re.compile(r"^[-+]?\d+([.,]\d+)?$")


def _looks_like_math(text: str) -> bool:
    """x^{2}, v_{max}, \\alpha: yes. user_id, "Speed (m/s^2)": no, those are words, not maths."""
    if "$" in text or len(text) > 80 or not _BARE_LATEX.search(text):
        return False
    rest = re.sub(r"\\[A-Za-z]+", "", text)        # drop commands like \\alpha
    rest = re.sub(r"[_^]\{[^{}]*\}", "", rest)      # drop braced sub/superscripts like _{max}
    return not re.search(r"[A-Za-z]{2,}", rest)   # any word left means it is text


WIDE_TABLE_COLUMNS = 8


def _is_wide_labelled(header: list[str], rows: list[list[str]]) -> bool:
    """Many columns, few rows, every row labelled, and the column headings are values (1, 2, 4 ...)."""
    if len(header) <= WIDE_TABLE_COLUMNS or not rows or len(header) < 2 * (len(rows) + 1):
        return False
    return all(row and str(row[0]).strip() for row in rows) and \
        sum(bool(_PLAIN_NUMBER.match(str(h).strip())) for h in header[1:]) >= (len(header) - 1) * 0.8


def _flip(header: list[str], rows: list[list[str]]) -> tuple[list[str], list[list[str]]]:
    rows = [row + [""] * (len(header) - len(row)) for row in rows]
    return [header[0]] + [row[0] for row in rows], [[header[j]] + [row[j] for row in rows]
                                                    for j in range(1, len(header))]


class _LectureRenderer:
    # Node.Kind value -> method name. Every kind in apps/review/models.py must appear here.
    KINDS = {"text": "text", "equation": "equation", "image": "figure", "graph": "figure",
             "code": "code", "table": "table", "video": "transcript", "audio": "transcript"}

    def __init__(self, load_asset: AssetLoader):
        self.load_asset = load_asset
        self.warnings: list[str] = []
        self.figures = 0
        self.tables = 0
        self.top_heading = 1  # the smallest heading level used in the lecture's text
        self.last_heading = 1  # the lecture title is the only h1
        self.md = MarkdownIt("commonmark", {"html": False})  # raw HTML in content is shown as text, never run
        self.md.disable("image")  # pictures come only from image and graph nodes
        self.md.use(dollarmath_plugin, allow_space=False, allow_digits=False,
                    renderer=lambda latex, opts: mathml(latex, display="block" if opts.get("display_mode")
                                                        else "inline"))

    def render(self, position: int, node: NodeContent) -> str:
        method = self.KINDS.get(node.kind)
        if method is None:
            raise ExportError(f"Item {position} has a kind the export does not know: {node.kind!r}.")
        try:
            return getattr(self, method)(node)
        except ExportError as e:
            raise ExportError(f"Item {position} ({node.kind}): {e}") from e

    # ---- one method per node kind -------------------------------------------------

    # for text type of node
    def text(self, node: NodeContent) -> str:
        level = node.extra.get("heading_level")
        if isinstance(level, int) and 1 <= level <= 6:
            # Pipeline format 0.1: the whole node is one heading.
            # Models sometimes keep the Markdown marks ("# Recall") in a heading node; drop them.
            heading = re.sub(r"^#{1,6}\s+", "", " ".join(node.content.split()))
            if not heading:
                raise ExportError("a heading is empty.")
            tag = f"h{self._heading_level(level)}"
            return f"<{tag}>{self._inline(heading)}</{tag}>"
        # A whole page in one piece (pipeline drafting.merge_page_text) holds display equations and
        # pipe tables between its paragraphs. Give those the same accessible markup as equation and
        # table pieces (MathML with words, real tables with a summary) instead of plain Markdown.
        out, prose = [], []

        def flush():
            if prose:
                out.append(self._markdown("\n\n".join(prose)))
                prose.clear()

        for block in re.split(r"\n\s*\n", node.content.strip()):
            display = _DISPLAY_MATH.match(block)
            if display:
                flush()
                out.append(self.equation(NodeContent("equation", display.group(1).strip())))
            elif _is_pipe_table(block):
                summary = ""
                if prose and prose[-1].startswith(TABLE_SUMMARY_LABEL):
                    summary = prose.pop()[len(TABLE_SUMMARY_LABEL):].strip()
                flush()
                out.append(self.table(NodeContent("table", block, {"summary": summary})))
            elif block.strip():
                prose.append(block)
        flush()
        return "\n".join(out)

    def _markdown(self, text: str) -> str:
        tokens = self.md.parse(text)
        for i, token in enumerate(tokens):
            if token.type == "heading_open":
                # heading_open, inline, heading_close
                token.tag = tokens[i + 2].tag = f"h{self._heading_level(int(token.tag[1]))}"
        return self.md.renderer.render(tokens, self.md.options, {}).strip()

    # for the equation type of node
    def equation(self, node: NodeContent) -> str:
        # tabindex: a wide equation scrolls sideways on a phone, and keyboard users must be able to reach it.
        math = mathml(node.content, display="block")
        # The same equation in plain words, for read-aloud tools that only read the visible characters.
        try:
            words = html.escape(mathml_to_words(math))
        except Exception:  # the "In words" line is a bonus; never fail the whole export over it
            self.warnings.append("An equation could not be put into words, so it has no 'In words' line.")
            return f'<div class="equation" tabindex="0">{math}</div>'
        return (f'<div class="equation" tabindex="0">{math}</div>\n'
                f'<p class="math-words"><span class="math-words-label">In words:</span> {words}</p>')
    # for the figure type of node
    def figure(self, node: NodeContent) -> str:
        self.figures += 1
        number = self.figures
        alt = " ".join(node.content.split())
        if not alt:
            raise ExportError("there is no description. Write alt text before exporting.")
        if len(alt) > ALT_TEXT_SOFT_LIMIT:
            self.warnings.append(f"Figure {number} alt text is {len(alt)} characters. Aim for under "
                                 f"{ALT_TEXT_SOFT_LIMIT} and move the detail into the long description.")
        long_description = (node.extra.get("long_description") or "").strip()
        if node.kind == "graph" and not long_description:
            self.warnings.append(f"Figure {number} is a graph with no long description. Graphs should explain "
                                 f"their axes, trend and key values.")

        image = self._image(node.asset_key, alt, number)
        if not image:
            if image is None:
                self.warnings.append(f"Figure {number} has no image file, so only its description was exported.")
            image = f'<p class="figure-description">{html.escape(alt)}</p>'
        caption = f'<span class="figure-label">Figure {number}.</span>'
        if long_description:
            caption += " " + self._paragraphs(long_description, inline_first=True)
        return f"<figure>\n{image}\n<figcaption>{caption}</figcaption>\n</figure>"

    # for the code type of node
    def code(self, node: NodeContent) -> str:
        language = re.sub(r"[^a-z0-9+#-]", "", (node.extra.get("language") or "").lower())
        label = LANGUAGE_NAMES.get(language, language.capitalize())
        caption = f"{label} code" if label else "Code"
        css = f' class="language-{language}"' if language else ""
        code = html.escape(node.content.strip("\n"))
        return (f'<figure class="code">\n<figcaption>{caption}</figcaption>\n'
                f'<pre tabindex="0"><code{css}>{code}</code></pre>\n</figure>')

    # for the table type of node 
    def table(self, node: NodeContent) -> str:
        if node.extra.get("headers") is not None:
            # Pipeline format 0.1: cells in extra.headers and extra.rows, content is the caption.
            header = [str(cell) for cell in node.extra["headers"]]
            rows = [[str(cell) for cell in row] for row in node.extra.get("rows") or []]
            caption_text = node.extra.get("caption") or node.content
            if "|" in caption_text:
                # The AI pipeline also puts a Markdown copy of the table in content. That is a
                # duplicate of the cells, not a caption.
                caption_text = node.extra.get("caption") or ""
            # The AI sometimes repeats the header row as the first data row.
            rows = [row for row in rows if [c.strip() for c in row] != [c.strip() for c in header]]
        else:
            # Original format: a Markdown pipe table in content.
            lines = [line for line in node.content.strip().splitlines() if line.strip()]
            if len(lines) < 2 or not _TABLE_SEPARATOR.match(lines[1]):
                raise ExportError("this is not a Markdown table with a header row.")
            header = _split_row(lines[0])
            rows = [_split_row(line) for line in lines[2:]]
            caption_text = node.extra.get("caption")
        if not header:
            raise ExportError("the table has no header row.")
        if any(len(row) > len(header) for row in rows):
            raise ExportError("a row has more cells than the header.")

        self.tables += 1
        number = self.tables
        caption_id = f"table-{number}-caption"
        caption = f"Table {number}."
        if caption_text:
            caption += " " + self._inline(caption_text)
        row_headers = bool(node.extra.get("row_headers"))
        flipped = _is_wide_labelled(header, rows)
        if flipped:
            # A short, very wide table ("x | 1 | 2 | ... | 32" over a few labelled rows) reads badly on
            # a screen and worse aloud. Each column becomes a row: "x = 2: x² = 4, x⁴ = 16".
            header, rows = _flip(header, rows)
            row_headers = True
        summary = " ".join(str(node.extra.get("summary") or "").split())
        if not summary:
            self.warnings.append(f"Table {number} has no description. Say in words what it shows.")
        summary_id = f"table-{number}-summary"
        described = f' aria-describedby="{summary_id}"' if summary else ""

        out = []
        if summary:
            # The description was written about the original layout, so say it has been turned.
            turned = (" Here the original's rows are shown as columns, one row per "
                      f"{self._cell(header[0])} value.") if flipped else ""
            out.append(f'<p class="table-summary" id="{summary_id}"><span class="table-summary-label">'
                       f"About table {number}:</span> {self._inline(summary)}{turned}</p>")
        out += [f'<div class="table-wrap" role="region" aria-labelledby="{caption_id}" tabindex="0">',
                f"<table{described}>", f'<caption id="{caption_id}">{caption}</caption>', "<thead>",
                "<tr>" + "".join(f'<th scope="col">{self._cell(cell)}</th>' for cell in header) + "</tr>",
                "</thead>", "<tbody>"]
        for row in rows:
            row = row + [""] * (len(header) - len(row))
            cells = [f'<th scope="row">{self._cell(cell)}</th>' if i == 0 and row_headers
                     else f"<td>{self._cell(cell)}</td>" for i, cell in enumerate(row)]
            out.append("<tr>" + "".join(cells) + "</tr>")
        out += ["</tbody>", "</table>", "</div>"]
        sentences = self._table_sentences(number, header, rows, name_first_column=flipped)
        if sentences:
            out.append(sentences)
        return "\n".join(out)

    # for the transcript type of node 
    def transcript(self, node: NodeContent) -> str:
        # Pipeline format 0.1: content is a title and the text is in extra.transcript.
        # Original format: content is the transcript itself.
        kind = "Video" if node.kind == "video" else "Audio"
        transcript = (node.extra.get("transcript") or "").strip()
        title = " ".join(node.content.split()) if transcript else ""
        text = transcript or node.content
        if not text.strip():
            raise ExportError("there is no transcript.")
        label = f"<strong>{kind} transcript.</strong>"
        if title:
            label += " " + self._inline(title)
        out = [f"<p>{label}</p>", self._paragraphs(text)]
        visual = (node.extra.get("visual_description") or "").strip()
        if visual:
            # What happens on screen, for students who can't see the video (WCAG 1.2.3).
            out += ["<p><strong>What the video shows.</strong></p>", self._paragraphs(visual)]
        return '<div class="transcript">\n' + "\n".join(out) + "\n</div>"

    # ---- helpers ------------------------------------------------------------------

    def heading_levels(self, node: NodeContent) -> list[int]:
        level = node.extra.get("heading_level")
        if isinstance(level, int) and 1 <= level <= 6:
            return [level]
        return [int(t.tag[1]) for t in self.md.parse(node.content) if t.type == "heading_open"]

    def _heading_level(self, level: int) -> int:
        """The top level used in the lecture becomes h2, and no level is ever skipped."""
        wanted = level - self.top_heading + 2
        self.last_heading = max(2, min(wanted, self.last_heading + 1, 6))
        return self.last_heading


    def _table_sentences(self, number: int, header: list[str], rows: list[list[str]], *,
                         name_first_column: bool = False) -> str:
        """Each row as a sentence, e.g. "Rope tension. Work (J): 60.0; Sign: Positive." Read-aloud tools read
        tables cell by cell with no headers, so this gives them a version that makes sense. Closed by default.
        name_first_column: the first cells are bare values ("2"), so say which column they are ("x = 2")."""
        items = []
        for row in rows:
            row = row + [""] * (len(header) - len(row))
            label = self._cell(row[0])
            if name_first_column and label:
                label = f"{self._cell(header[0])} = {label}"
            pairs = zip(header[1:], row[1:], strict=True)  # same length: the row was padded above
            parts = [f"{self._cell(h)}: {self._cell(c)}" for h, c in pairs if c.strip()]
            if label or parts:
                items.append(f"<li>{label}{'. ' if label and parts else ''}{'; '.join(parts)}.</li>")
        if not items:
            return ""
        return (f'<details class="table-words">\n<summary>Table {number} read as sentences</summary>\n<ul>\n'
                + "\n".join(items) + "\n</ul>\n</details>")


    def _cell(self, text: str) -> str:
        """A table cell. Models often write math in cells without $ ("x^{2}"); show it as math."""
        text = str(text).strip()
        if _looks_like_math(text):
            try:
                return mathml(text, display="inline")
            except Exception:  # not LaTeX after all: show the characters
                pass
        return self._inline(text)

    def _inline(self, text: str) -> str:
        return self.md.renderInline(str(text)).strip()

    def _paragraphs(self, text: str, *, inline_first: bool = False) -> str:
        parts = [self._inline(p) for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
        if inline_first and len(parts) == 1:
            return parts[0]
        return "\n".join(f"<p>{p}</p>" for p in parts)

    def _image(self, key: str, alt: str, number: int) -> str | None:
        if not key:
            return None
        mime = mimetypes.guess_type(key)[0] or ""
        if mime not in IMAGE_TYPES:
            # e.g. EMF or WMF diagrams from PowerPoint. Browsers can't show them; nobody in review can fix that.
            self.warnings.append(f"Figure {number} is in {key.rsplit('.', 1)[-1].upper()} format, which browsers "
                                 "can't show, so only its description was exported.")
            return ""
        try:
            data = self.load_asset(key)
        except Exception as e:
            raise ExportError(f"the image for Figure {number} could not be loaded from storage.") from e
        if not data:
            return None
        encoded = base64.b64encode(data).decode("ascii")
        return f'<img src="data:{mime};base64,{encoded}" alt="{html.escape(alt, quote=True)}">'


_TABLE_SEPARATOR = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
_DISPLAY_MATH = re.compile(r"^\s*\$\$(.+?)\$\$\s*$", re.S)
TABLE_SUMMARY_LABEL = "About this table:"  # the line before a table in a merged page piece


def _is_pipe_table(block: str) -> bool:
    lines = [line for line in block.strip().splitlines() if line.strip()]
    return len(lines) >= 2 and lines[0].lstrip().startswith("|") and bool(_TABLE_SEPARATOR.match(lines[1]))


def _split_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line)]