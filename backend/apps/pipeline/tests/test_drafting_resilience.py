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

    text = messages[-1]["content"][0]["text"]
    return json.loads(text[text.index('{"lecture_context"'):])["markdown"]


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


def test_duplicate_ids_and_ragged_tables_from_the_model_are_repaired():
    def fake(**_):
        return client.Completion({"schema_version": "0.1-proposal", "nodes": [
            _node("Intro", node_id="n1", order=0),
            _node("Table of n and phi(n)", kind="table", node_id="n1", order=5),
        ]}, "m")

    document, _ = _draft("RSA lecture text.", fake)

    table = document["nodes"][1]
    assert [n["id"] for n in document["nodes"]] == ["n1", "n2"]
    assert table["extra"] == {"headers": ["a", "b"], "rows": [["c", ""]]}
