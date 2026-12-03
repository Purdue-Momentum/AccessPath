"""
Measures how usable the AI's draft of a document is. Pure functions over plain node dicts
({"kind", "content", "extra", "confidence", "page"}), so the same detectors serve the
`score_document` command (PIPELINE_REWORK.md item T1) and the junk filter (item Q1).
"""

import re
from collections import Counter

from apps.exports.rendering import ExportError, mathml

from . import prompts

# Distinctive lines of our own prompts. If one shows up in a node, the model echoed its
# instructions as content (root cause #5).
_PROMPT_LINES = [
    line.strip()[:40]
    for text in (prompts.SYSTEM, prompts.TEXT, prompts.VISION, prompts.REVISION)
    for line in text.splitlines()
    if len(line.strip()) >= 30
]
_PROMPT_MARKERS = ('"lecture_context"', "“lecture_context”", "schema_version", "0.1-proposal")
_SEPARATOR = re.compile(r"^[\s|:\-–—=_*]+$")
_QUOTES_ONLY = re.compile(r"^[\s\"'“”‘’`«»]+$")


def is_leaked_prompt(content: str) -> bool:
    text = content or ""
    return any(m in text for m in _PROMPT_MARKERS) or any(line in text for line in _PROMPT_LINES)


_KINDS_WORDS = (r"(code|code blocks?|tables?|images?|graphs?|figures?|diagrams?|equations?|pictures?|charts?"
                r"|additional content( types)?)")
_META = re.compile(
    rf"^(this|the) (page|slide) (contains|has|includes|shows) no\b"
    rf"|^there (is|are) no {_KINDS_WORDS}\b"
    rf"|^no {_KINDS_WORDS}\b(on|in|are|is|\.|$)",
    re.I,
)


def is_meta_commentary(content: str) -> bool:
    """The model talking about the page ("This page contains no tables.") rather than converting it."""
    return bool(_META.match((content or "").strip()))


def is_junk(content: str) -> bool:
    """Empty, one or two characters, only quote marks, or only table-separator dashes."""
    text = (content or "").strip()
    return len(text) <= 2 or bool(_QUOTES_ONLY.match(text)) or bool(_SEPARATOR.match(text))


def equation_converts(latex: str) -> bool:
    try:
        mathml(latex, display="block")
        return True
    except ExportError:
        return False
    except Exception:  # latex2mathml raises a variety of errors on malformed input
        return False


def table_problems(extra: dict) -> list[str]:
    """Signs a table is fake (sentences chopped into cells) or broken."""
    problems = []
    headers = extra.get("headers") or []
    rows = extra.get("rows") or []
    if not headers:
        problems.append("no header row")
    cells = [c for r in rows for c in r]
    if any(_SEPARATOR.match(c or "") and (c or "").strip() for c in cells + headers):
        problems.append("separator dashes inside cells")
    if cells and sum(1 for c in cells if not (c or "").strip()) / len(cells) > 0.3:
        problems.append("more than 30% empty cells")
    if headers and any(len(r) != len(headers) for r in rows):
        problems.append("uneven rows")
    return problems


def score_nodes(nodes: list[dict], *, total_pages: int | None = None,
                visual_pages: set[int] | None = None) -> dict:
    """
    One report for a document's nodes. Lower is better for every count except
    `equations_convert`, `page_coverage` and `visual_pages_with_figure`.
    """
    kinds = Counter(n["kind"] for n in nodes)
    leaked = [i for i, n in enumerate(nodes) if is_leaked_prompt(n["content"])]
    junk = [i for i, n in enumerate(nodes) if is_junk(n["content"])]
    equations = [n for n in nodes if n["kind"] == "equation"]
    bad_equations = [n["content"] for n in equations if not equation_converts(n["content"])]
    tables = [n for n in nodes if n["kind"] == "table"]
    bad_tables = {i: p for i, n in enumerate(nodes) if n["kind"] == "table" and (p := table_problems(n["extra"]))}
    pages = {n.get("page") for n in nodes}
    known_pages = {p for p in pages if p is not None}
    # A "visual" page (lots of vector drawing) is either a diagram or a ruled table; either kind
    # of piece means its visual content was captured.
    figure_pages = {n.get("page") for n in nodes if n["kind"] in {"image", "graph", "table"}}
    confidences = [n["confidence"] for n in nodes if n.get("confidence") is not None]

    report = {
        "nodes": len(nodes),
        "by_kind": dict(kinds),
        "leaked_prompt_nodes": len(leaked),
        "junk_nodes": len(junk),
        "equations": len(equations),
        "equations_convert": f"{len(equations) - len(bad_equations)}/{len(equations)}",
        "tables": len(tables),
        "bad_tables": len(bad_tables),
        "nodes_without_page": sum(1 for n in nodes if n.get("page") is None),
        "zero_confidence_nodes": sum(1 for c in confidences if c == 0),
        "mean_confidence": round(sum(confidences) / len(confidences), 2) if confidences else None,
        "examples": {
            "leaked": [nodes[i]["content"][:80] for i in leaked[:3]],
            "junk": [nodes[i]["content"][:20] for i in junk[:5]],
            "bad_equations": [e[:80] for e in bad_equations[:3]],
            "bad_tables": [f"node {i}: {', '.join(p)}" for i, p in list(bad_tables.items())[:3]],
        },
    }
    if total_pages:
        report["page_coverage"] = f"{len(known_pages)}/{total_pages}"
    if visual_pages is not None:
        covered = len(visual_pages & figure_pages)
        report["visual_pages_with_figure"] = f"{covered}/{len(visual_pages)}"
    return report
