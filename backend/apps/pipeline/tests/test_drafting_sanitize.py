"""The table sanitizer keeps one ragged model table from failing the whole document."""

from apps.pipeline.contract import ContractError, validate_document
from apps.pipeline.drafting import clean_nodes


def _table_node(headers, rows, content="Measured work"):
    return {
        "id": "n1", "order": 0, "kind": "table", "confidence": 0.8,
        "source_ref": {"page": None, "asset_id": None, "box": None},
        "content": content, "extra": {"headers": headers, "rows": rows},
    }


def _doc(nodes):
    return {"schema_version": "0.1-proposal", "nodes": nodes}


def test_short_rows_are_padded_to_header_width():
    node = _table_node(["A", "B", "C"], [["1", "2"], ["x"]])
    clean_nodes(_doc([node]))
    assert node["extra"]["rows"] == [["1", "2", ""], ["x", "", ""]]
    validate_document(_doc([node]), assets={})  # now valid


def test_over_wide_rows_are_preserved_as_low_confidence_text():
    node = _table_node(["A", "B"], [["1", "2", "3", "4"]], content="")
    clean_nodes(_doc([node]))
    assert node["kind"] == "text"
    assert "3 | 4" in node["content"]
    assert node["confidence"] <= 0.3
    validate_document(_doc([node]), assets={})


def test_table_without_headers_is_demoted_to_text():
    node = _table_node([], [["orphan", "cells"]], content="")
    clean_nodes(_doc([node]))
    assert node["kind"] == "text"
    assert node["extra"] == {"heading_level": None}
    assert node["content"].strip()  # content preserved, not empty
    validate_document(_doc([node]), assets={})


def test_well_formed_table_is_unchanged():
    node = _table_node(["Object", "Work (J)"], [["Block A", "40"]])
    clean_nodes(_doc([node]))
    assert node["extra"]["headers"] == ["Object", "Work (J)"]
    assert node["extra"]["rows"] == [["Block A", "40"]]
    validate_document(_doc([node]), assets={})


def test_structured_table_with_empty_content_is_preserved():
    node = _table_node(["Object", "Work (J)"], [["Block A", "40"]], content="")
    doc = _doc([node])
    clean_nodes(doc)
    assert doc["nodes"] == [node]
    assert node["kind"] == "table"
    assert "| Block A | 40 |" in node["content"]
    validate_document(doc, assets={})


def test_ragged_table_would_fail_contract_without_sanitize():
    # Guards the premise: the raw ragged table is what was crashing the document.
    node = _table_node(["A", "B", "C"], [["1", "2"]])
    try:
        validate_document(_doc([node]), assets={})
        raised = False
    except ContractError:
        raised = True
    assert raised
