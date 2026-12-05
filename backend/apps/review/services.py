from collections import defaultdict

from django.db import transaction
from django.db.models import Max

from .models import Node, NodeVersion

# Kinds that remain standalone review nodes and are NOT merged into a page's singular text node.
EXCLUDED_PAGE_MERGE_KINDS = {Node.Kind.IMAGE, Node.Kind.GRAPH, Node.Kind.CODE}


def _page_number(node: Node) -> int:
    ref = node.source_ref or {}
    page = ref.get("page")
    if page is None:
        return 1
    try:
        return int(page)
    except (TypeError, ValueError):
        return 1


def _node_to_markdown(node: Node) -> str:
    """Convert a non-image, non-code node's current version into Markdown compatible with exports/rendering.py."""
    ver = node.current_version
    if not ver:
        return ""
    extra = ver.extra or {}
    content = (ver.content or "").strip()
    if not content and node.kind != Node.Kind.TABLE:
        return ""

    if node.kind == Node.Kind.TEXT:
        level = extra.get("heading_level")
        if isinstance(level, int) and 1 <= level <= 6:
            cleaned = content.lstrip("#").strip()
            return f"{'#' * level} {cleaned}"
        return content

    if node.kind == Node.Kind.EQUATION:
        stripped = content.strip("$").strip()
        return f"UTF8\n{stripped}\nUTF8"

    if node.kind == Node.Kind.TABLE:
        headers = extra.get("headers")
        rows = extra.get("rows") or []
        if headers:
            header_line = "| " + " | ".join(str(h) for h in headers) + " |"
            sep_line = "| " + " | ".join("---" for _ in headers) + " |"
            row_lines = ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
            caption = extra.get("caption") or (content if "|" not in content else "")
            table_md = "\n".join([header_line, sep_line, *row_lines])
            return f"{caption}\n\n{table_md}".strip() if caption else table_md
        return content

    return content


def consolidate_pages_to_single_nodes(
    klass_id,
    *,
    lecture_id=None,
    source_file_id=None,
    actor=None,
) -> list[Node]:
    """
    Collapse each page's non-image, non-code nodes into a singular review node per page.
    Images, graphs, and code blocks are untouched and remain separate review nodes.
    """
    qs = (
        Node.objects.filter(klass_id=klass_id)
        .exclude(kind__in=EXCLUDED_PAGE_MERGE_KINDS)
        .select_related("current_version")
        .order_by("lecture_id", "document_id", "order", "created_at")
    )
    if lecture_id:
        qs = qs.filter(lecture_id=lecture_id)
    if source_file_id:
        qs = qs.filter(document__source_file_id=source_file_id)

    grouped: dict[tuple, list[Node]] = defaultdict(list)
    for node in qs:
        grouped[(node.lecture_id, node.document_id, _page_number(node))].append(node)

    kept_nodes: list[Node] = []
    with transaction.atomic():
        for (_lec_id, _doc_id, page_num), page_nodes in grouped.items():
            primary = page_nodes[0]
            if len(page_nodes) > 1:
                blocks = [md for n in page_nodes if (md := _node_to_markdown(n))]
                merged_content = "\n\n".join(blocks)

                # Drop heading_level so rendering.py parses the merged page as full Markdown, not one heading.
                cur_ver = primary.current_version
                base_extra = dict(cur_ver.extra) if (cur_ver and cur_ver.extra) else {}
                base_extra.pop("heading_level", None)
                base_extra["page"] = page_num
                base_extra["merged_node_count"] = len(page_nodes)

                confidences = [n.confidence for n in page_nodes if n.confidence is not None]
                min_confidence = min(confidences) if confidences else primary.confidence

                max_num = primary.versions.aggregate(m=Max("number"))["m"] or 0
                new_ver = NodeVersion.objects.create(
                    node=primary,
                    number=max_num + 1,
                    content=merged_content,
                    extra=base_extra,
                    author_type=NodeVersion.AuthorType.PERSON if actor else NodeVersion.AuthorType.AI,
                    author=actor,
                    note=f"Combined page {page_num} into singular review node (excluding images/code).",
                )
                primary.kind = Node.Kind.TEXT
                primary.confidence = min_confidence
                primary.current_version = new_ver
                primary.source_ref = {**(primary.source_ref or {}), "page": page_num}
                primary.save(update_fields=["kind", "confidence", "current_version", "source_ref", "updated_at"])

                for extra_node in page_nodes[1:]:
                    extra_node.delete()

            kept_nodes.append(primary)

    return kept_nodes
