"""
One page the model mishandles must not sink the whole upload.

Seen on a real 14-page slide deck: ragged tables, duplicate node ids within a
chunk, and replies cut off at the token limit ("incomplete_generation").
"""

import json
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
        if purpose == "process_page" and "Honest Challenger" in parts[1]["text"]:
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

    assert [c["purpose"] for c in calls] == ["process_page", "process_page"]  # plain pages too
    assert calls[0]["has_image"] and calls[1]["has_image"]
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
    import threading

    lock = threading.Lock()
    calls = {"n": 0}

    def fake(*, purpose, messages, **_):
        with lock:
            calls["n"] += 1
            first = calls["n"] == 1
        if first:
            raise client.ProviderError("invalid_structured_output")
        page = json.loads(messages[-1]["content"][1]["text"].split("\n", 1)[1])["page"]
        return _ok(f"page {page}")

    document, _ = _run_pages(fake)
    assert calls["n"] == 3  # two pages + one retry
    assert [n["content"] for n in document["nodes"]] == ["page 1", "page 2"]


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


# ---- Pages drafted in parallel, still in reading order (PIPELINE_REWORK.md A6) ----

def test_pages_run_in_parallel_and_keep_page_order():
    import threading
    import time

    pages = [{"key": f"classes/c/pages/{i}/page-{i}.png", "kind": "page", "page": i,
              "box": [0.0, 0.0, 10.0, 10.0], "text": f"slide {i}", "visual": True} for i in range(1, 7)]
    manifest = drafting.asset_manifest(pages, "c")
    in_flight = {"now": 0, "max": 0}
    lock = threading.Lock()

    def fake(*, messages, **_):
        page = json.loads(messages[-1]["content"][1]["text"].split("\n", 1)[1])["page"]
        with lock:
            in_flight["now"] += 1
            in_flight["max"] = max(in_flight["max"], in_flight["now"])
        time.sleep(0.05 * (7 - page))  # later pages finish first
        with lock:
            in_flight["now"] -= 1
        return client.Completion({"schema_version": "0.1-proposal", "nodes": [_node(f"page {page}")]}, "m")

    started = time.monotonic()
    with patch.object(drafting.client, "complete", side_effect=fake):
        document, _ = drafting.draft_document(raw=b"", manifest=manifest, context="",
                                              load_asset=lambda key: b"\x89PNG fake",
                                              accounting={"klass_id": None, "source_file_id": None})
    elapsed = time.monotonic() - started

    assert [n["content"] for n in document["nodes"]] == [f"page {i}" for i in range(1, 7)]
    assert in_flight["max"] > 1  # really concurrent
    assert elapsed < 0.05 * sum(range(1, 7))  # faster than one after another (1.05 s)


def test_progress_is_reported_per_page():
    import threading

    pages = [{"key": f"classes/c/pages/{i}/page-{i}.png", "kind": "page", "page": i,
              "box": [0.0, 0.0, 10.0, 10.0], "text": f"slide {i}", "visual": True} for i in range(1, 5)]
    manifest = drafting.asset_manifest(pages, "c")
    calls, lock = [], threading.Lock()

    def report(done, total):
        with lock:
            calls.append((done, total))

    def fake(*, messages, **_):
        return client.Completion({"schema_version": "0.1-proposal", "nodes": [_node("Some slide text")]}, "m")

    with patch.object(drafting.client, "complete", side_effect=fake):
        drafting.draft_document(raw=b"", manifest=manifest, context="", load_asset=lambda key: b"\x89PNG fake",
                                accounting={"klass_id": None, "source_file_id": None}, progress=report)

    assert calls[0] == (0, 4)  # the total is known before the first AI call
    assert sorted(calls[1:]) == [(1, 4), (2, 4), (3, 4), (4, 4)]


def test_progress_counts_text_chunks_when_there_are_no_pages():
    calls = []

    def fake(*, messages, **_):
        return client.Completion({"schema_version": "0.1-proposal", "nodes": [_node("Some slide text")]}, "m")

    with patch.object(drafting.client, "complete", side_effect=fake):
        drafting.draft_document(raw=b"# One\n\nSome text.", manifest={}, context="", load_asset=None,
                                accounting={"klass_id": None, "source_file_id": None},
                                progress=lambda d, t: calls.append((d, t)))

    assert calls[0][0] == 0 and calls[-1][0] == calls[-1][1] == calls[0][1] >= 1
