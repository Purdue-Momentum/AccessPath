"""Correcting piece kinds the vision model got wrong on 22.pdf (PIPELINE_REWORK.md A3c)."""

from apps.pipeline.contract import validate_document
from apps.pipeline.drafting import clean_nodes, normalize_kinds


def _n(kind, content, extra=None):
    defaults = {"text": {"heading_level": None}, "code": {"language": "text"}, "equation": {},
                "image": {"long_description": "d"}, "table": {"headers": [], "rows": []}}
    return {"id": "n1", "order": 0, "kind": kind, "confidence": 1.0,
            "source_ref": {"page": None, "asset_id": None, "box": None},
            "content": content, "extra": extra if extra is not None else defaults[kind]}


def _doc(*nodes):
    return {"schema_version": "0.1-proposal", "nodes": list(nodes)}


def _run(doc, **kw):
    normalize_kinds(doc, **kw)
    clean_nodes(doc)
    for i, node in enumerate(doc["nodes"]):
        node["id"], node["order"] = f"n{i + 1}", i
    validate_document(doc, assets={})
    return doc["nodes"]


def test_slide_11_rows_returned_as_code_become_one_table():
    rows = ["| | 1 | 2 | 4 |", "| $x$ | 1 | 2 | 4 |", "| $x^2$ | 1 | 4 | 16 |", "| $x^7$ | 1 | 29 | 16 |"]
    nodes = _run(_doc(_n("code", "Let us calculate a row corresponding to $x^7$."),
                      *[_n("code", r, {"language": "markdown"}) for r in rows]))
    assert [n["kind"] for n in nodes] == ["text", "table"]
    table = nodes[1]["extra"]
    assert table["headers"] == ["Column 1", "1", "2", "4"]
    assert table["rows"] == [["$x$", "1", "2", "4"], ["$x^2$", "1", "4", "16"], ["$x^7$", "1", "29", "16"]]


def test_slide_8_rows_returned_as_text_become_one_table():
    nodes = _run(_doc(_n("text", "Using repeated squaring, we compute the third row."),
                      _n("text", "| $x$ | 1 | 2 |"), _n("text", "| $x^2$ | 1 | 4 |"), _n("text", "| $x^4$ | 1 | 16 |")))
    assert [n["kind"] for n in nodes] == ["text", "table"]
    assert nodes[1]["extra"]["headers"] == ["$x$", "1", "2"]


def test_whole_pipe_table_in_one_text_piece_becomes_a_table():
    nodes = _run(_doc(_n("text", "| a | b |\n|---|---|\n| 1 | 2 |")))
    assert nodes[0]["kind"] == "table" and nodes[0]["extra"] == {"headers": ["a", "b"], "rows": [["1", "2"]]}


def test_slide_6_bullets_labelled_code_become_text():
    nodes = _run(_doc(_n("code", "* We shall use $p = 3$ and $q = 11$", {"language": "text"})))
    assert nodes[0]["kind"] == "text"


def test_code_is_only_kept_on_pages_with_a_fixed_width_font():
    python = _n("code", "work = sum(f * dx for f, dx in zip(forces, steps))", {"language": "python"})
    assert _run(_doc(dict(python)), allow_code=True)[0]["kind"] == "code"
    assert _run(_doc(dict(python)), allow_code=False)[0]["kind"] == "text"


def test_slide_14_prose_labelled_equation_becomes_text_but_real_equations_stay():
    nodes = _run(_doc(_n("equation", "Today, we will see a new computational hardness assumption: the RSA Assumption"),
                      _n("equation", r"y^d = y^{1/e}"), _n("equation", r"\frac{p-1}{q-1}")))
    assert [n["kind"] for n in nodes] == ["text", "equation", "equation"]


def test_a_single_row_alone_is_left_as_text():
    nodes = _run(_doc(_n("text", "| $y = x^e$ | 1 | 8 |")))
    assert nodes[0]["kind"] == "text"


def test_html_superscripts_become_latex():
    nodes = _run(_doc(_n("table", "| a |\n|---|\n| x<sup>e</sup> |",
                         {"headers": ["z = (y == x<sup>e</sup>)"], "rows": [["x<sub>1</sub>"]]})))
    assert nodes[0]["extra"] == {"headers": ["z = (y == x^{e})"], "rows": [["x_{1}"]]}
    assert "<sup>" not in nodes[0]["content"]
