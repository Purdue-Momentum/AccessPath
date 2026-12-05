import copy
from unittest.mock import patch

from apps.pipeline import client, drafting
from apps.pipeline.fidelity import text_fidelity_issues

SOURCE = """# Work and Measurements

A cart moves 2 metres under a constant force of 3 newtons. The measured work is 6 joules.

W = F \\cdot d

| Trial | Force (N) | Distance (m) |
| --- | --- | --- |
| A | 3 | 2 |
| B | 4 | 5 |

```python
def work(force, distance):
    return force * distance
```
"""


def node(kind, content, extra):
    return {"id": "n1", "order": 0, "kind": kind, "content": content, "extra": extra, "confidence": 0.9,
            "source_ref": {"page": None, "asset_id": None, "box": None}}


def correct_nodes():
    return [node("text", "Work and Measurements", {"heading_level": 1}),
            node("text", "A cart moves 2 metres under a constant force of 3 newtons. "
                 "The measured work is 6 joules.", {"heading_level": None}),
            node("equation", r"W = F \cdot d", {}),
            node("table", "| Trial | Force (N) | Distance (m) |\n| --- | --- | --- |\n| A | 3 | 2 |\n| B | 4 | 5 |",
                 {"headers": ["Trial", "Force (N)", "Distance (m)"], "rows": [["A", "3", "2"], ["B", "4", "5"]]}),
            node("code", "def work(force, distance):\n    return force * distance", {"language": "python"})]


def test_complete_source_passes_and_missing_prose_is_detected():
    nodes = correct_nodes()
    assert text_fidelity_issues(SOURCE, nodes) == []
    assert any("coverage" in issue for issue in text_fidelity_issues(SOURCE, nodes[2:]))


def test_collapsed_code_changed_table_and_damaged_math_are_detected():
    nodes = correct_nodes()
    nodes[-1]["content"] = "def work(force, distance): return force * distance"
    nodes[-2]["extra"]["rows"][0][1] = "999"
    nodes[2]["content"] = "W = F $ $ d"
    issues = text_fidelity_issues(SOURCE, nodes)
    assert any("code block" in i for i in issues)
    assert any("source table" in i for i in issues)
    assert any("formula" in i for i in issues)


def test_equations_in_table_cells_do_not_require_separate_equation_nodes():
    source = "| Symbol | Value |\n| --- | --- |\n| x=2 | 2 |"
    nodes = [node("table", source, {"headers": ["Symbol", "Value"], "rows": [["x=2", "2"]]})]
    assert text_fidelity_issues(source, nodes) == []


def test_cleanup_does_not_rewrite_code_strings_or_escapes():
    original = 'print("<sup>literal</sup>")\npattern = "\\\\beta"'
    item = node("code", original, {"language": "python"})
    drafting.clean_nodes({"nodes": [item]})
    assert item["content"] == original


def draft(fake):
    with patch.object(client, "complete", side_effect=fake):
        return drafting.draft_document(raw=SOURCE.encode(), manifest={}, context="", load_asset=None,
                                       accounting={"klass_id": None, "source_file_id": None})


def test_correction_keeps_source_and_rules_and_accepts_complete_result():
    calls = []

    def complete(**kwargs):
        calls.append(copy.deepcopy(kwargs))
        nodes = correct_nodes() if len(calls) == 2 else correct_nodes()[-1:]
        return client.Completion({"schema_version": "0.1-proposal", "nodes": nodes}, "test-model")

    document, models = draft(complete)
    assert len(calls) == 2
    assert "CORRECTION:" in calls[1]["messages"][0]["content"]
    assert calls[0]["messages"][1] == calls[1]["messages"][1]
    assert text_fidelity_issues(SOURCE, document["nodes"]) == []
    assert models == ["test-model"] * 5


def test_repeated_omission_is_bounded_and_retains_original_for_review():
    calls = []

    def complete(**kwargs):
        calls.append(kwargs)
        return client.Completion({"schema_version": "0.1-proposal", "nodes": correct_nodes()[-1:]}, "test-model")

    document, models = draft(complete)
    assert len(calls) == 2
    assert len(document["nodes"]) == 1
    placeholder = document["nodes"][0]
    assert placeholder["confidence"] == 0
    assert SOURCE.strip() in placeholder["content"]
    assert "source_fidelity_failed" in placeholder["content"]
    assert models == ["none"]
