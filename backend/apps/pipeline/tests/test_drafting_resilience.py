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
                      "instruction": messages[0]["content"], "data": parts[1]["text"]})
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
    # Pages run in parallel, so page 2's call may come first.
    page_2 = next(c for c in calls if "Honest Challenger" in c["data"])
    assert page_2["data"].startswith("SOURCE DATA") and "text_layer" in page_2["data"]
    assert all("Honest Challenger" not in c["instruction"] for c in calls)  # slide text only in the data part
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


def test_each_finished_page_is_described_in_the_activity_list():
    pages = [{"key": f"classes/c/pages/{i}/page-{i}.png", "kind": "page", "page": i,
              "box": [0.0, 0.0, 10.0, 10.0], "text": f"slide {i}", "visual": True} for i in range(1, 3)]
    manifest = drafting.asset_manifest(pages, "c")
    notes = []

    def fake(*, messages, **_):
        title = {**_node("Recall"), "extra": {"heading_level": 1}}
        return client.Completion({"schema_version": "0.1-proposal", "nodes": [title, _node("Some slide text")]}, "m")

    with patch.object(drafting.client, "complete", side_effect=fake):
        drafting.draft_document(raw=b"", manifest=manifest, context="", load_asset=lambda key: b"\x89PNG fake",
                                accounting={"klass_id": None, "source_file_id": None}, activity=notes.append)

    assert notes[0] == "The AI is reading 2 pages, 2 at a time"
    assert sorted(notes[1:]) == ["Page 1 done: title, 1 text", "Page 2 done: title, 1 text"]


def test_page_note_names_what_was_found_and_flags_unreadable_pages():
    nodes = [{"kind": "text", "extra": {"heading_level": 1}}, {"kind": "text", "extra": {}},
             {"kind": "table"}, {"kind": "table"}, {"kind": "image"}]
    assert drafting.page_note(5, nodes) == "Page 5 done: title, 1 text, 2 tables, 1 diagram"
    placeholder = drafting.unconverted_page(7, "", "timeout")
    assert drafting.page_note(7, [placeholder]) == "Page 7: the AI couldn't read it, so it is marked for you to check"


def test_heading_run_into_the_next_sentence_is_split_at_the_slide_title():
    data = {"nodes": [{"kind": "text", "content": "Working Example We add a row that computes $y$.",
                       "extra": {"heading_level": 1}, "confidence": 0.9}]}
    drafting.tidy_page_nodes(data, text_layer="Working Example        IV\nWe add a row that computes y")
    assert [(n["content"], n["extra"]["heading_level"]) for n in data["nodes"]] == [
        ("Working Example", 1), ("We add a row that computes $y$.", None)]


def test_a_heading_that_is_only_the_title_is_left_alone():
    data = {"nodes": [{"kind": "text", "content": "Working Example", "extra": {"heading_level": 1}}]}
    drafting.tidy_page_nodes(data, text_layer="Working Example IV\nmore")
    assert [n["content"] for n in data["nodes"]] == ["Working Example"]


def test_slide_footer_copied_by_the_model_is_dropped():
    data = {"nodes": [{"kind": "text", "content": "RSA Assumption", "extra": {"heading_level": None}},
                      {"kind": "text", "content": "RSA Assumption I", "extra": {"heading_level": 1}}]}
    drafting.tidy_page_nodes(data, text_layer="RSA Assumption I", chrome=["RSA Assumption"])
    assert [n["content"] for n in data["nodes"]] == ["RSA Assumption I"]


def test_row_missing_its_label_is_realigned_and_sent_to_review():
    data = {"nodes": [{"kind": "table", "content": "Powers of x", "confidence": 0.95,
                       "extra": {"headers": ["x", "1", "2", "4"], "rows": [["1", "4", "16"]]}}]}
    drafting.clean_nodes(data)
    node = data["nodes"][0]
    assert node["extra"]["rows"] == [["", "1", "4", "16"]]  # 1² under 1, 2² under 2, 4² under 4
    assert node["confidence"] <= drafting.LOW_CONFIDENCE


def test_latex_written_into_prose_without_dollars_gets_them():
    data = {"nodes": [{"kind": "text", "confidence": 0.9, "extra": {"heading_level": None},
                       "content": "We verify that x^{3} is a bijection (as \\varphi(N) is even), not file_name, x^2."}]}
    drafting.clean_nodes(data)
    assert data["nodes"][0]["content"] == \
        "We verify that $x^{3}$ is a bijection (as $\\varphi(N)$ is even), not file_name, $x^2$."


def test_table_summary_html_superscripts_become_math():
    data = {"nodes": [{"kind": "table", "content": "Powers", "confidence": 0.9,
                       "extra": {"headers": ["x", "y"], "rows": [["1", "1"]], "summary": "The x<sup>2</sup> row."}}]}
    drafting.clean_nodes(data)
    assert data["nodes"][0]["extra"]["summary"] == "The $x^{2}$ row."


def test_word_only_or_prose_equations_become_text():
    data = {"nodes": [{"kind": "equation", "content": "Quick Summary"},
                      {"kind": "equation", "content": "it is easy to compute $y^{1/e}$, because $y^d$"},
                      {"kind": "equation", "content": "e \\cdot d = 1 \\bmod \\varphi(N)"}]}
    drafting.normalize_kinds(data)
    assert [n["kind"] for n in data["nodes"]] == ["text", "text", "equation"]


def test_slide_title_returned_as_plain_text_becomes_the_heading():
    data = {"nodes": [{"kind": "text", "content": "Quick Summary", "extra": {"heading_level": None}},
                      {"kind": "text", "content": "Body", "extra": {"heading_level": None}}]}
    drafting.tidy_page_nodes(data, text_layer="Quick Summary\nThe function")
    assert [n["extra"]["heading_level"] for n in data["nodes"]] == [1, None]


def test_a_page_whose_pieces_are_all_unusable_is_kept_for_review():
    pages = [{"key": "classes/c/pages/1/page-1.png", "kind": "page", "page": 1,
              "box": [0.0, 0.0, 10.0, 10.0], "text": "Quick Summary\nThe function is a bijection", "visual": True}]
    manifest = drafting.asset_manifest(pages, "c")
    notes = []

    def fake(*, messages, **_):  # only junk comes back, so cleanup drops every piece
        return client.Completion({"schema_version": "0.1-proposal", "nodes": [_node("--")]}, "m")

    with patch.object(drafting.client, "complete", side_effect=fake):
        document, _ = drafting.draft_document(raw=b"", manifest=manifest, context="", load_asset=lambda key: b"\x89PNG",
                                              accounting={"klass_id": None, "source_file_id": None},
                                              activity=notes.append)

    [node] = document["nodes"]
    assert node["confidence"] == 0 and "The function is a bijection" in node["content"]
    assert notes[-1] == "Page 1: the AI couldn't read it, so it is marked for you to check"


def test_latex_eaten_by_json_is_repaired_in_long_descriptions():
    data = {"nodes": [{"kind": "image", "content": "RSA game", "confidence": 0.9,
                       "source_ref": {"page": 1, "asset_id": None, "box": None},
                       "extra": {"long_description": "It computes $N = p \times q$."}}]}
    drafting.clean_nodes(data)
    assert data["nodes"][0]["extra"]["long_description"] == "It computes $N = p \\times q$."


# ---- ML Lecture 1: code, bold titles and math written without backslashes ----

def test_tex_gyre_cursor_counts_as_a_code_font():
    from apps.uploads import tasks

    class Page:
        def get_fonts(self):
            return [(0, "", "", "KYVNUF+TeXGyreCursor-Regular-Identity-H", "", "")]
    assert tasks._has_monospace(Page())


def test_bold_slide_title_becomes_a_plain_heading():
    data = {"nodes": [{"kind": "text", "content": "**Fit a line, then predict a new delivery**",
                       "extra": {"heading_level": None}},
                      {"kind": "text", "content": "Body", "extra": {"heading_level": None}}]}
    drafting.tidy_page_nodes(data, text_layer="Fit a line, then predict a new delivery\nLinear regression")
    assert data["nodes"][0]["content"] == "Fit a line, then predict a new delivery"
    assert data["nodes"][0]["extra"]["heading_level"] == 1


def test_heading_loses_its_bold_markers():
    data = {"nodes": [{"kind": "text", "content": "**Regularization**", "extra": {"heading_level": 1}}]}
    drafting.clean_nodes(data)
    assert data["nodes"][0]["content"] == "Regularization"


def test_display_math_written_as_text_becomes_an_equation():
    data = {"nodes": [{"kind": "text", "content": "$$(26 - 29)^2 = 9$$", "extra": {"heading_level": None}},
                      {"kind": "text", "content": "$$a$$ and $$b$$", "extra": {"heading_level": None}}]}
    drafting.normalize_kinds(data)
    assert data["nodes"][0] == {"kind": "equation", "content": "(26 - 29)^2 = 9", "extra": {}}
    assert data["nodes"][1]["kind"] == "text"  # prose with two formulas stays text


def test_missing_backslashes_are_put_back_inside_math_only():
    data = {"nodes": [
        {"kind": "equation", "content": "min_{θ} 1/n  sum_{i=1}^{n}  ℓ(f_{θ}(x_{i}), y_{i})"},
        {"kind": "equation", "content": "MSE(a,b) = {1 over n} sum_{i=1}^{n} (a + b x_i - y_i)^2"},
        {"kind": "equation", "content": "\\min_{\\theta} \\frac{1}{n} \\sum_i x_i + \\text{max loss}"},
        {"kind": "text", "content": "We sum the errors and find the min: $argmin_{a} sum_i e_i$.",
         "extra": {"heading_level": None}},
    ]}
    drafting.clean_nodes(data)
    eq1, eq2, eq3, text = (n["content"] for n in data["nodes"])
    assert eq1 == "\\min_{θ} 1/n  \\sum_{i=1}^{n}  ℓ(f_{θ}(x_{i}), y_{i})"
    assert eq2 == "MSE(a,b) = \\frac{1}{n} \\sum_{i=1}^{n} (a + b x_i - y_i)^2"
    assert eq3 == "\\min_{\\theta} \\frac{1}{n} \\sum_i x_i + \\text{max loss}"  # already right; \text kept
    assert text == "We sum the errors and find the min: $\\arg\\min_{a} \\sum_i e_i$."
    from apps.pipeline.quality import equation_converts
    assert equation_converts(eq1) and equation_converts(eq2)


def test_a_bare_formula_line_becomes_an_equation_but_sentences_stay_text():
    # Real pieces from the text-only fallback on ML Lecture 1, pages 6 and 8.
    contents = ["min_{a,b} 1/n sum_{i=1}^{n} (a + b x_{i} - y_{i})^{2}",
                "(y - hat{y})^{2}",
                "R̂(θ) = 1/n $Σ_{i=1}^{n}$ ℓ(f_θ(x_i), y_i)",
                "Example: if y = 29 and hat{y} = 26 minutes, the squared error is (26 - 29)^{2} = 9.",
                "Fit a and b by minimizing mean squared error (MSE) across n deliveries:",
                "x_1 = 3\nx_2 = 4"]
    data = {"nodes": [{"kind": "text", "content": c, "extra": {"heading_level": None}} for c in contents]}
    drafting.normalize_kinds(data)
    kinds = [n["kind"] for n in data["nodes"]]
    assert kinds == ["equation", "equation", "equation", "text", "text", "text"]
    assert data["nodes"][0]["content"] == "\\min_{a,b} 1/n \\sum_{i=1}^{n} (a + b x_{i} - y_{i})^{2}"
    assert data["nodes"][1]["content"] == "(y - \\hat{y})^{2}"
    assert "$" not in data["nodes"][2]["content"]


def test_a_heading_is_never_turned_into_an_equation():
    data = {"nodes": [{"kind": "text", "content": "x^2 = y", "extra": {"heading_level": 1}}]}
    drafting.normalize_kinds(data)
    assert data["nodes"][0]["kind"] == "text"


# ---- One review piece per page ----

def _rec(kind, content, page, confidence=0.9, **extra):
    return ({"id": "n1", "order": 0, "kind": kind, "confidence": confidence,
             "source_ref": {"page": page, "asset_id": "a" if kind in {"image", "graph"} else None, "box": None},
             "content": content, "extra": extra}, "m")


def test_a_pages_text_equation_and_table_become_one_piece():
    records = [
        _rec("text", "Fit a line", 2, heading_level=1),
        _rec("text", "We predict time from distance.", 2),
        _rec("image", "Scatter plot", 2, long_description="Dots"),
        _rec("equation", r"\hat{y} = a + bx", 2, confidence=0.4),
        _rec("table", "", 2, headers=["x", "y"], rows=[["1", "a|b"]], summary="Each row is one trip."),
        _rec("code", "print(1)", 2, language="python"),
        _rec("text", "Next slide", 3),
    ]
    out = [node for node, _ in drafting.merge_page_text(records)]
    assert [n["kind"] for n in out] == ["text", "image", "code", "text"]
    page = out[0]
    assert page["content"] == ("# Fit a line\n\nWe predict time from distance.\n\n$$\n\\hat{y} = a + bx\n$$\n\n"
                               "About this table: Each row is one trip.\n\n| x | y |\n|---|---|\n| 1 | a\\|b |")
    assert page["confidence"] == 0.4  # the least sure part flags the page
    assert page["extra"] == {"heading_level": None}
    assert out[3]["content"] == "Next slide"


def test_draft_document_returns_one_text_piece_per_page():
    def fake(*, purpose, messages, **_):
        nodes = [_node("Title"), _node("A sentence.", node_id="n2", order=1)]
        nodes[0]["extra"] = {"heading_level": 1}
        return client.Completion({"schema_version": "0.1-proposal", "nodes": nodes}, "m")

    document, models = _run_pages(fake)
    assert [n["content"] for n in document["nodes"]] == ["# Title\n\nA sentence."] * len(_page_manifest())
    assert len(models) == len(document["nodes"])
