"""
Score how usable the AI's draft of one uploaded document is (PIPELINE_REWORK.md item T1).

Pipeline-agnostic: upload a file through the app with whichever pipeline is running (ours,
or a teammate's branch), then score the result. Same file + same scorer = a fair comparison.

    python manage.py score_document <document_id>                    # summary to the terminal
    python manage.py score_document <document_id> --html out.html    # also the draft HTML students would get
    python manage.py score_document <document_id> --json out.json    # machine-readable report

Reads only. Nothing is saved to the database or storage. Never send the --html file to students:
it includes pieces nobody has reviewed.
"""

from pathlib import Path

import pymupdf
from django.core.management.base import BaseCommand, CommandError

from apps.exports.checks import check_html, errors_only
from apps.exports.rendering import ExportError, NodeContent, render_lecture
from apps.exports.services import class_label
from apps.pipeline.quality import score_nodes
from apps.review.models import Node
from apps.storage import s3
from apps.uploads.models import ProcessingJob, SourceFile

# A PDF page counts as "visual" (needs a figure/diagram node) when it has this many vector
# drawings or any embedded image. Beamer frames alone draw a few lines, so the bar isn't 1.
VISUAL_DRAWINGS = 30


def pdf_pages(data: bytes) -> tuple[int, set[int]]:
    doc = pymupdf.open(stream=data, filetype="pdf")
    visual = {i + 1 for i, page in enumerate(doc)
              if page.get_images() or len(page.get_drawings()) >= VISUAL_DRAWINGS}
    return doc.page_count, visual


def _try_load(key: str) -> bytes | None:
    try:
        return s3.get_bytes(key)
    except Exception:
        return None


class Command(BaseCommand):
    help = "Score the AI draft of one uploaded document: junk, leaked prompts, math, tables, coverage, time."

    def add_arguments(self, parser):
        parser.add_argument("document_id", help="The uploaded file's id (as in /documents/<id>).")
        parser.add_argument("--html", help="Write the draft accessible HTML here.")
        parser.add_argument("--json", help="Write the full report as JSON here.")

    def handle(self, *args, document_id, html, json: str | None, **options):  # noqa: A002
        source = SourceFile.objects.select_related("klass", "lecture").filter(id=document_id).first()
        if source is None:
            raise CommandError(f"No uploaded file with id {document_id}.")
        nodes = list(Node.objects.filter(document__source_file=source)
                     .select_related("current_version").order_by("order"))
        plain = [{"kind": n.kind, "content": n.current_version.content if n.current_version else "",
                  "extra": dict(n.current_version.extra or {}) if n.current_version else {},
                  "confidence": n.confidence, "page": (n.source_ref or {}).get("page")} for n in nodes]

        total_pages = visual_pages = None
        if source.detected_type == "application/pdf":
            data = _try_load(source.s3_key)
            if data:
                total_pages, visual_pages = pdf_pages(data)

        report = {"file": source.original_name, "document_id": str(source.id),
                  **score_nodes(plain, total_pages=total_pages, visual_pages=visual_pages)}
        report["seconds"] = self._timing(source, total_pages)
        report["export"] = self._render(source, nodes, html)

        if json:
            Path(json).write_text(__import__("json").dumps(report, indent=2, ensure_ascii=False))
        self._print(report)

    def _timing(self, source, total_pages):
        jobs = {j.stage: j for j in source.jobs.all()}
        out = {}
        for stage in (ProcessingJob.Stage.CONVERT, ProcessingJob.Stage.EXTRACT, ProcessingJob.Stage.PROCESS):
            job = jobs.get(stage)
            if job and job.started_at and job.finished_at:
                out[str(stage.value)] = round((job.finished_at - job.started_at).total_seconds(), 1)
        if out.get("process") and total_pages:
            out["process_per_page"] = round(out["process"] / total_pages, 1)
        return out

    def _render(self, source, nodes, html_path):
        """Render like the real export, but for unreviewed drafts; skip pieces that can't render."""
        contents, failed = [], []
        for n in nodes:
            if not n.current_version:
                continue
            content = NodeContent(kind=n.kind, content=n.current_version.content,
                                  extra=dict(n.current_version.extra or {}),
                                  asset_key=(n.source_ref or {}).get("asset_key", ""))
            try:  # render alone first, so one broken piece doesn't hide the rest
                render_lecture(title="x", class_label="x", nodes=[content], load_asset=_try_load)
                contents.append(content)
            except ExportError as e:
                failed.append(f"{n.kind} {n.order + 1}: {e}"[:120])
        result = render_lecture(title=source.lecture.title, class_label=class_label(source.klass),
                                nodes=contents, load_asset=_try_load)
        issues = check_html(result.html)
        if html_path:
            Path(html_path).write_text(result.html)
        return {"pieces_that_would_block_export": len(failed), "blocking_examples": failed[:3],
                "warnings": len(result.warnings), "page_check_errors": len(errors_only(issues)),
                "page_check_warnings": len(issues) - len(errors_only(issues))}

    def _print(self, r):
        w = self.stdout.write
        w(f"\n{r['file']}  ({r['document_id']})")
        rows = [
            ("pieces", r["nodes"], ""), ("  by kind", r["by_kind"], ""),
            ("leaked AI instructions", r["leaked_prompt_nodes"], "should be 0"),
            ("junk pieces (empty/1-2 chars/quotes/dashes)", r["junk_nodes"], "should be 0"),
            ("equations that convert to MathML", r["equations_convert"], "should be all"),
            ("bad tables", f"{r['bad_tables']}/{r['tables']}", "should be 0"),
            ("pieces with no page number", r["nodes_without_page"], "should be 0"),
            ("pages with at least one piece", r.get("page_coverage", "n/a"), "should be all"),
            ("visual pages with a figure or table piece", r.get("visual_pages_with_figure", "n/a"), "should be all"),
            ("zero-confidence pieces", r["zero_confidence_nodes"], ""), ("mean confidence", r["mean_confidence"], ""),
            ("seconds (by stage)", r["seconds"], ""),
            ("pieces that would block export", r["export"]["pieces_that_would_block_export"], "should be 0"),
            ("export warnings", r["export"]["warnings"], ""),
        ]
        for label, value, target in rows:
            w(f"  {label:<44} {value!s:<28} {target}")
        for name, items in r["examples"].items():
            if items:
                w(f"  e.g. {name}: {items}")
        for item in r["export"]["blocking_examples"]:
            w(f"  e.g. blocks export: {item}")
