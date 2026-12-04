"""Conservative source checks for Markdown text drafts, not OCR/vision guesses."""

import re

from markdown_it import MarkdownIt

_WORDS = re.compile(r"\w+", re.UNICODE)
_PROSE = re.compile(r"(?<![\\a-zA-Z])[a-zA-Z]{3,}")


def _compact(value):
    return re.sub(r"\s+", "", value).strip("$")


def text_fidelity_issues(source, nodes):
    """Check coverage and explicit code, tables and formulas before accepting a text draft.

    These checks cannot prove semantic equivalence. They intentionally fail closed for
    altered code/math; the original text is retained for review if correction fails.
    PDF text layers are not checked this way because their layout is often scrambled.
    """
    tokens = MarkdownIt("commonmark").enable("table").parse(source)
    issues = []
    source_words = set(_WORDS.findall(source.casefold()))
    output_text = "\n".join(n.get("content", "") for n in nodes)
    output_words = set(_WORDS.findall(output_text.casefold()))
    if len(source_words) >= 20 and len(source_words & output_words) < 0.9 * len(source_words):
        issues.append("Source coverage is incomplete: preserve all source prose and values.")
    for token in tokens:
        if token.type in {"fence", "code_block"} and token.content.strip():
            if not any(n.get("kind") == "code" and n.get("content", "").rstrip("\n")
                       == token.content.rstrip("\n") for n in nodes):
                issues.append("Preserve each code block as one code node, including indentation and newlines.")
                break

    tables, rows, row, in_table = [], [], [], False
    for token in tokens:
        if token.type == "table_open":
            rows, in_table = [], True
        elif token.type == "tr_open" and in_table:
            row = []
        elif token.type == "inline" and in_table:
            row.append(token.content)
        elif token.type == "tr_close" and in_table:
            rows.append(row)
        elif token.type == "table_close":
            tables.append(rows)
            in_table = False
    for table in tables:
        if not any(n.get("kind") == "table" and n.get("extra", {}).get("headers") == table[0]
                   and n.get("extra", {}).get("rows") == table[1:] for n in nodes):
            issues.append("Preserve each source table as a table node with its exact headers and cells.")
            break

    # Restrict bare-formula detection to math-only lines, excluding code and table cells.
    in_table = False
    for token in tokens:
        if token.type == "table_open":
            in_table = True
        elif token.type == "table_close":
            in_table = False
        if token.type != "inline" or in_table:
            continue
        for line in token.content.splitlines():
            formula = line.strip().strip("$").strip()
            if "=" in formula and len(_PROSE.findall(formula)) <= 1:
                if not any(n.get("kind") == "equation" and _compact(formula) == _compact(n.get("content", ""))
                           for n in nodes):
                    issues.append("Preserve each standalone formula as an equation with all its LaTeX commands.")
                    break
    return list(dict.fromkeys(issues))
