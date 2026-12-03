"""
One page the model mishandles must not sink the whole upload.

Seen on a real 14-page slide deck: ragged tables, duplicate node ids within a
chunk, and replies cut off at the token limit ("incomplete_generation").
"""

from unittest.mock import patch

import pytest

from apps.pipeline import client, drafting


def _node(content, kind="text", node_id="n1", order=0):
    extra = {"heading_level": None} if kind == "text" else {"headers": [], "rows": [["a", "b"], ["c"]]}
    return {"id": node_id, "order": order, "kind": kind, "confidence": 0.9,
            "source_ref": {"page": None, "asset_id": None, "box": None}, "content": content, "extra": extra}


def _draft(raw, fake):
    with patch.object(drafting.client, "complete", side_effect=fake):
        return drafting.draft_document(raw=raw.encode(), manifest={}, context="", load_asset=None,
                                       accounting={"klass_id": None, "source_file_id": None})


def _markdown_of(messages):
    """The chunk of lecture Markdown sent to the model (the prompt is instructions + JSON data)."""
    import json

    data = messages[-1]["content"][1]["text"]  # part 0 is the instruction, part 1 the labelled data
    return json.loads(data[data.index("{"):])["markdown"]


def test_cut_off_reply_is_retried_on_halves():
    paragraphs = [f"Paragraph {i}. " + "RSA modulus words. " * 12 for i in range(8)]
    raw = "\n\n".join(paragraphs)
    sizes = []

    def fake(*, messages, **_):
        md = _markdown_of(messages)
        sizes.append(len(md))
        if len(md) > len(raw) * 0.6:  # too long: the reply gets cut off
            raise client.ProviderError("incomplete_generation")
        return client.Completion({"schema_version": "0.1-proposal", "nodes": [_node(md[:40])]}, "m")

    document, models = _draft(raw, fake)

    assert sizes[0] > len(raw) * 0.6  # first try was the whole chunk
    assert len(document["nodes"]) == 2  # then two halves
    assert [n["order"] for n in document["nodes"]] == [0, 1]
    assert models == ["m", "m"]


def test_other_provider_errors_still_fail():
    def fake(**_):
        raise client.ProviderError("missing_genai_api_key")

    with pytest.raises(client.ProviderError, match="missing_genai_api_key"):
        _draft("Some lecture text.", fake)


def test_duplicate_ids_fixed_and_fake_tables_kept_as_text():
    def fake(**_):
        return client.Completion({"schema_version": "0.1-proposal", "nodes": [
            _node("Intro", node_id="n1", order=0),
            _node("Table of n and phi(n)", kind="table", node_id="n1", order=5),
        ]}, "m")

    document, _ = _draft("RSA lecture text.", fake)

    # The header-less table is kept as low-confidence text for review, not promoted.
    table = document["nodes"][1]
    assert [n["id"] for n in document["nodes"]] == ["n1", "n2"]
    assert table["kind"] == "text" and table["confidence"] <= 0.3


# ---- PDF pages: picture + text to the vision model (PIPELINE_REWORK.md A1, A2) ----

def _page_manifest():
    pages = [
        {"key": "classes/c/pages/1/page-1.png", "kind": "page", "page": 1, "box": [0.0, 0.0, 10.0, 10.0],
         "text": "Lecture 22: RSA Assumption", "visual": False},
        {"key": "classes/c/pages/2/page-2.png", "kind": "page", "page": 2, "box": [0.0, 0.0, 10.0, 10.0],
         "text": "Honest Challenger  Adversary A\np, q $<- Pn", "visual": True},
    ]
    return drafting.asset_manifest(pages, "c")


def test_pdf_pages_go_to_vision_with_the_picture_and_get_page_numbers():
    calls = []

    def fake(*, messages, purpose, **_):
        parts = messages[-1]["content"]
        calls.append({"purpose": purpose, "has_image": any(p.get("type") == "image_url" for p in parts),
                      "instruction": parts[0]["text"], "data": parts[1]["text"]})
        if purpose == "process_page":
            nodes = [_node("RSA Assumption II"),
                     {"id": "n2", "order": 1, "kind": "graph", "confidence": 0.9,
                      "source_ref": {"page": None, "asset_id": None, "box": None},
                      "content": "Protocol between the challenger and the adversary.",
                      "extra": {"long_description": "Challenger sends N, n, e, y; adversary returns x."}},
                     _node("“")]  # junk, dropped
        else:
            nodes = [_node("Lecture 22: RSA Assumption")]
        return client.Completion({"schema_version": "0.1-proposal", "nodes": nodes}, "m")

    manifest = _page_manifest()
    with patch.object(drafting.client, "complete", side_effect=fake):
        document, _ = drafting.draft_document(raw=b"ignored for PDFs", manifest=manifest, context="",
                                              load_asset=lambda key: b"\x89PNG fake",
                                              accounting={"klass_id": None, "source_file_id": None})

    assert [c["purpose"] for c in calls] == ["process", "process_page"]
    assert calls[1]["has_image"] and not calls[0]["has_image"]
    assert calls[1]["data"].startswith("SOURCE DATA") and "text_layer" in calls[1]["data"]
    assert "Honest Challenger" not in calls[1]["instruction"]  # slide text only in the data part
    assert "Honest Challenger" in calls[1]["data"]
    nodes = document["nodes"]
    assert [n["source_ref"]["page"] for n in nodes] == [1, 2, 2]
    graph = nodes[2]
    page_asset = next(aid for aid, a in manifest.items() if a["source_ref"]["page"] == 2)
    assert graph["kind"] == "graph" and graph["source_ref"]["asset_id"] == page_asset
    assert all(n["content"] != "“" for n in nodes)


def test_cut_off_vision_reply_falls_back_to_the_text_layer():
    def fake(*, purpose, **_):
        if purpose == "process_page":
            raise client.ProviderError("incomplete_generation")
        return client.Completion({"schema_version": "0.1-proposal", "nodes": [_node("from text layer")]}, "m")

    with patch.object(drafting.client, "complete", side_effect=fake):
        document, _ = drafting.draft_document(raw=b"", manifest=_page_manifest(), context="",
                                              load_asset=lambda key: b"\x89PNG fake",
                                              accounting={"klass_id": None, "source_file_id": None})
    assert [n["source_ref"]["page"] for n in document["nodes"]] == [1, 2]


# ---- One bad page doesn't fail the file (PIPELINE_REWORK.md A7) ----
# Seen live: 22.pdf slide 14 came back malformed once (invalid_structured_output) and the
# whole 14-page document failed although the other 13 pages had succeeded.

def _run_pages(fake):
    with patch.object(drafting.client, "complete", side_effect=fake):
        return drafting.draft_document(raw=b"", manifest=_page_manifest(), context="",
                                       load_asset=lambda key: b"\x89PNG fake",
                                       accounting={"klass_id": None, "source_file_id": None})


def _ok(content):
    return client.Completion({"schema_version": "0.1-proposal", "nodes": [_node(content)]}, "m")


def test_malformed_reply_is_retried_once():
    calls = {"page": 0}

    def fake(*, purpose, **_):
        if purpose == "process_page":
            calls["page"] += 1
            if calls["page"] == 1:
                raise client.ProviderError("invalid_structured_output")
            return _ok("from vision")
        return _ok("plain page")

    document, _ = _run_pages(fake)
    assert calls["page"] == 2
    assert [n["content"] for n in document["nodes"]] == ["plain page", "from vision"]


def test_page_that_keeps_failing_falls_back_to_its_text():
    def fake(*, purpose, messages, **_):
        if purpose == "process_page":
            raise client.ProviderError("invalid_structured_output")
        return _ok("text-layer version")

    document, _ = _run_pages(fake)
    assert [n["source_ref"]["page"] for n in document["nodes"]] == [1, 2]
    assert document["nodes"][1]["content"] == "text-layer version"


def test_page_that_fails_every_way_becomes_a_flagged_placeholder_and_the_rest_survives():
    def fake(*, purpose, messages, **_):
        data = messages[-1]["content"][1]["text"]
        if purpose == "process_page" or "Honest Challenger" in data:
            raise client.ProviderError("invalid_structured_output")
        return _ok("Lecture 22: RSA Assumption")

    document, models = _run_pages(fake)
    first, placeholder = document["nodes"]
    assert first["content"] == "Lecture 22: RSA Assumption"
    assert placeholder["source_ref"]["page"] == 2 and placeholder["confidence"] == 0
    assert placeholder["content"].startswith("Page 2 couldn't be converted automatically")
    assert "Honest Challenger" in placeholder["content"]  # the page's text is kept for the reviewer
    assert models[1] == "none"


def test_setup_errors_still_fail_the_whole_file():
    def fake(**_):
        raise client.ProviderError("missing_genai_api_key")

    with pytest.raises(client.ProviderError, match="missing_genai_api_key"):
        _run_pages(fake)
