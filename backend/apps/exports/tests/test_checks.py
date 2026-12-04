from apps.exports.checks import check_html
from apps.exports.rendering import NodeContent, render_lecture

GOOD = ('<!DOCTYPE html><html lang="en"><head><title>T</title></head>'
        "<body><main><h1>T</h1><h2>A</h2><p>Text</p></main></body></html>")


def rules(page, level="error"):
    return {issue.rule for issue in check_html(page) if issue.level == level}


def test_good_page_passes():
    assert rules(GOOD) == set()


def test_missing_language():
    assert "html-lang" in rules(GOOD.replace(' lang="en"', ""))


def test_skipped_heading_level():
    assert "heading-order" in rules(GOOD.replace("<h2>A</h2>", "<h3>A</h3>"))


def test_two_h1s():
    assert "one-h1" in rules(GOOD.replace("<h2>A</h2>", "<h1>A</h1>"))


def test_image_without_alt():
    assert "image-alt" in rules(GOOD.replace("<p>Text</p>", '<img src="data:image/png;base64,AA==">'))


def test_linked_image():
    assert "image-embedded" in rules(GOOD.replace("<p>Text</p>", '<img src="https://x.org/a.png" alt="A">'))


def test_table_header_without_scope():
    table = "<table><caption>C</caption><tr><th>H</th></tr><tr><td>1</td></tr></table>"
    assert "th-scope" in rules(GOOD.replace("<p>Text</p>", table))


def test_leftover_latex_in_math():
    assert "math-unconverted" in rules(GOOD.replace("<p>Text</p>", '<math alttext="x"><mi>\\SI</mi></math>'))


def test_node_metadata_left_in_page():
    assert "no-metadata" in rules(GOOD.replace("<p>Text</p>", '<p data-confidence="0.4">Text</p>'))


def test_scrollable_equation_must_be_reachable_by_keyboard():
    page = GOOD.replace("<p>Text</p>", '<div class="equation"><math alttext="x"><mi>x</mi></math></div>')
    assert "scroll-focus" in rules(page, "warning")


def test_script():
    assert "no-script" in rules(GOOD.replace("<p>Text</p>", "<script>x()</script>"))


def test_every_kind_rendered_together_passes():
    png = b"\x89PNG\r\n\x1a\nx"
    nodes = [
        NodeContent("text", "## Work\n\nWork is the integral of force along a path, $W = Fd$."),
        NodeContent("equation", r"W = \int_{s_1}^{s_2} F \cos\theta \, ds"),
        NodeContent("graph", "Force against displacement.", {"long_description": "A straight line."}, "a/fig.png"),
        NodeContent("image", "A block on a ramp.", {}, "a/ramp.jpg"),
        NodeContent("code", "work = sum(f * dx for f, dx in zip(forces, steps))", {"language": "python"}),
        NodeContent("table", "| Object | Work (J) |\n|---|---|\n| Block A | 40 |", {"caption": "Work"}),
        NodeContent("video", "The professor pulls a block up a ramp."),
    ]
    page = render_lecture(title="Lecture 4", class_label="ME 27400 Dynamics", nodes=nodes,
                          load_asset=lambda key: png).html
    assert rules(page) == set()
    assert rules(page, "warning") == set()


def test_every_kind_in_pipeline_format_0_1_passes():
    png = b"\x89PNG\r\n\x1a\nx"
    nodes = [
        NodeContent("text", "Work", {"heading_level": 1}),
        NodeContent("text", "Work is force times distance, $W = Fd$.", {"heading_level": None}),
        NodeContent("text", "Springs", {"heading_level": 2}),
        NodeContent("equation", r"U = \frac{1}{2} k x^2"),
        NodeContent("image", "A block on a ramp.", {"long_description": "A rope pulls it uphill."}, "a/ramp.png"),
        NodeContent("graph", "Force against displacement.", {"long_description": "A straight line."}, "a/fig.png"),
        NodeContent("code", "print('<work>')", {"language": "python"}),
        NodeContent("table", "Measured work", {"headers": ["Object", "Work (J)"], "rows": [["Block A", "40"]]}),
        NodeContent("audio", "Recap", {"transcript": "Work is force times distance."}),
        NodeContent("video", "Ramp demo", {"transcript": "Watch this.", "visual_description": "A block moves."}),
    ]
    page = render_lecture(title="Lecture 4", class_label="ME 27400 Dynamics", nodes=nodes,
                          load_asset=lambda key: png).html
    assert rules(page) == set()
    assert rules(page, "warning") == set()

def test_heading_node_drops_markdown_marks():
    page = render_lecture(title="Lecture 22", class_label="CS 355",
                          nodes=[NodeContent("text", "# Recall", {"heading_level": 1})],
                          load_asset=lambda key: b"").html
    assert "<h2>Recall</h2>" in page
    assert "# Recall" not in page


def test_table_ignores_markdown_copy_and_repeated_header_row():
    node = NodeContent("table", "| x | 1 |\n|---|---|\n| x^2 | 1 |",
                       {"headers": ["x", "1"], "rows": [["x", "1"], ["x^2", "1"]]})
    page = render_lecture(title="L", class_label="C", nodes=[node], load_asset=lambda key: b"").html
    assert "| x |" not in page
    assert page.count("<th") == 3  # x, 1 in the header row and x^2 as row header; repeated row dropped


def test_table_summary_is_shown_and_linked_to_the_table():
    node = NodeContent("table", "", {"headers": ["Name", "Score"], "rows": [["A", "1"]],
                                     "summary": "Scores for each team; A won."})
    result = render_lecture(title="L", class_label="C", nodes=[node], load_asset=lambda key: b"")
    assert 'aria-describedby="table-1-summary"' in result.html
    assert "About table 1:</span> Scores for each team; A won." in result.html
    assert check_html(result.html) == []


def test_table_without_summary_warns():
    node = NodeContent("table", "", {"headers": ["Name", "Score"], "rows": [["A", "1"]]})
    result = render_lecture(title="L", class_label="C", nodes=[node], load_asset=lambda key: b"")
    assert any("no description" in w for w in result.warnings)


def test_math_in_table_cells_without_dollars_becomes_mathml():
    node = NodeContent("table", "", {"headers": ["x", "x^{2}"], "rows": [["2", "4"]], "summary": "s"})
    page = render_lecture(title="L", class_label="C", nodes=[node], load_asset=lambda key: b"").html
    assert "x^{2}</th>" not in page and "<math" in page
    assert check_html(page) == []


def test_wide_labelled_table_is_flipped_to_read_top_to_bottom():
    header = ["x"] + [str(n) for n in range(1, 11)]
    rows = [["x^{2}"] + [str(n * n) for n in range(1, 11)], ["x^{3}"] + [str(n ** 3) for n in range(1, 11)]]
    node = NodeContent("table", "", {"headers": header, "rows": rows, "summary": "Powers of x."})
    page = render_lecture(title="L", class_label="C", nodes=[node], load_asset=lambda key: b"").html
    assert page.count('scope="col"') == 3  # x, x², x³
    assert page.count('scope="row"') == 10  # one row per value of x
    assert "rows are shown as columns" in page
    assert check_html(page) == []




def test_words_in_table_cells_stay_text():
    rows = [["user_id", "1"], ["Speed (m/s^2)", "2"], ["x_1", "3"], ["v_{max}", "4"], ["\\alpha", "5"]]
    node = NodeContent("table", "", {"headers": ["Item", "Value"], "rows": rows, "summary": "s"})
    page = render_lecture(title="L", class_label="C", nodes=[node], load_asset=lambda key: b"").html
    assert "<td>user_id</td>" in page and "<td>Speed (m/s^2)</td>" in page
    table = page[page.index("<table"):page.index("</table>")]
    assert table.count("<math") == 3  # x_1, v_{max} and \alpha are maths


def test_aligned_equation_is_exported_with_words():
    result = render_lecture(title="L", class_label="C", load_asset=lambda key: b"",
                            nodes=[NodeContent("equation", r"\begin{aligned} W &= Fd \\ &= 20 \end{aligned}")])
    assert "<math" in result.html and "In words:" in result.html
    assert check_html(result.html) == []


def test_image_format_browsers_cant_show_exports_its_description():
    node = NodeContent("image", "A force diagram.", {}, "classes/c/assets/u/slide3.emf")
    result = render_lecture(title="L", class_label="C", nodes=[node], load_asset=lambda key: b"x")
    assert '<p class="figure-description">A force diagram.</p>' in result.html
    assert result.warnings == ["Figure 1 is in EMF format, which browsers can't show, so only its description "
                               "was exported."]