"""The detectors behind score_document (T1) and the junk filter (Q1)."""

import pytest

from apps.pipeline import prompts
from apps.pipeline.quality import equation_converts, is_junk, is_leaked_prompt, score_nodes, table_problems


@pytest.mark.parametrize("text", ["", " ", "n", "Z∗", "“", "”  “", "------", "| --- | --- |"])
def test_junk(text):
    assert is_junk(text)


@pytest.mark.parametrize("text", ["Let N be the product of two primes.", "x = 3", "RSA"])
def test_not_junk(text):
    assert not is_junk(text)


def test_leaked_prompt_is_detected_from_our_own_prompt_text():
    leaked = prompts.TEXT.splitlines()[0]
    assert is_leaked_prompt(f"Some slide text. {leaked}")
    assert is_leaked_prompt('{“lecture_context”: “”, “page”: null}')
    assert not is_leaked_prompt("The RSA Assumption states the following.")


def test_equation_conversion():
    assert equation_converts(r"z = (y == x^e)")
    assert not equation_converts(r"\frac{1}{")


def test_fake_and_good_tables():
    fake = {"headers": ["Earlier,", "we have seen how"], "rows": [["--------", ""], ["number", ""]]}
    assert "separator dashes inside cells" in table_problems(fake)
    assert "more than 30% empty cells" in table_problems(fake)
    assert table_problems({"headers": ["x", "x^2"], "rows": [["2", "4"], ["3", "9"]]}) == []
    assert "no header row" in table_problems({"headers": [], "rows": [["a"]]})


def test_score_nodes_counts_and_coverage():
    nodes = [
        {"kind": "text", "content": "Intro", "extra": {}, "confidence": 1, "page": 1},
        {"kind": "text", "content": "“", "extra": {}, "confidence": 1, "page": 1},
        {"kind": "graph", "content": "Protocol diagram", "extra": {}, "confidence": 0.8, "page": 2},
        {"kind": "equation", "content": r"x^e", "extra": {}, "confidence": 0, "page": None},
    ]
    r = score_nodes(nodes, total_pages=3, visual_pages={2, 3})
    assert r["junk_nodes"] == 1
    assert r["zero_confidence_nodes"] == 1
    assert r["nodes_without_page"] == 1
    assert r["page_coverage"] == "2/3"
    assert r["visual_pages_with_figure"] == "1/2"
    with_table = nodes + [{"kind": "table", "content": "| a |", "extra": {"headers": ["a"], "rows": []},
                           "confidence": 1, "page": 3}]
    assert score_nodes(with_table, total_pages=3, visual_pages={2, 3})["visual_pages_with_figure"] == "2/2"
    assert r["equations_convert"] == "1/1"
