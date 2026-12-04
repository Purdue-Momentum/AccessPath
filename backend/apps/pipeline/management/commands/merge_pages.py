"""
Merge an already-processed file into one review piece per page (see drafting.merge_page_text).
New uploads are merged when they are processed; this is for files uploaded before that.

    python manage.py merge_pages <document_id>            # show what would change
    python manage.py merge_pages <document_id> --apply    # change it

Only untouched AI drafts are merged: a page is skipped if any of its text, equation or table
pieces has been edited, commented on, approved or sent back, so no review work or history is lost.
Code, image and graph pieces are never touched.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.pipeline import prompts
from apps.pipeline.drafting import PAGE_MERGED_KINDS, merge_page_text
from apps.review.models import Node, NodeVersion
from apps.uploads.models import SourceFile


def _untouched(node):
    return (node.state == Node.State.TA_REVIEW and node.versions.count() == 1
            and not node.comments.exists() and not node.actions.exists())


class Command(BaseCommand):
    help = "Merge each page's text, equation and table pieces into one review piece."

    def add_arguments(self, parser):
        parser.add_argument("document_id", help="The uploaded file's id (documents/{id}).")
        parser.add_argument("--apply", action="store_true", help="Save the change. Without it, only report.")

    def handle(self, document_id, apply, **options):
        if not SourceFile.objects.filter(pk=document_id).exists():
            raise CommandError(f"No uploaded file {document_id}.")
        nodes = list(Node.objects.filter(document__source_file_id=document_id)
                     .select_related("current_version").order_by("order"))
        pages = {}
        for node in nodes:
            page = (node.source_ref or {}).get("page")
            if node.kind in PAGE_MERGED_KINDS and page is not None and node.current_version:
                pages.setdefault(page, []).append(node)

        merged = skipped = removed = 0
        with transaction.atomic():
            for page, group in sorted(pages.items()):
                if len(group) < 2:
                    continue
                if not all(_untouched(n) for n in group):
                    skipped += 1
                    continue
                records = [({"id": str(n.pk), "order": n.order, "kind": n.kind, "confidence": n.confidence or 0.0,
                             "source_ref": {"page": page}, "content": n.current_version.content,
                             "extra": n.current_version.extra or {}}, n.current_version.model) for n in group]
                [(item, model)] = merge_page_text(records)
                first, rest = group[0], group[1:]
                merged += 1
                removed += len(rest)
                if not apply:
                    continue
                version = NodeVersion.objects.create(
                    node=first, number=2, content=item["content"], extra=item["extra"], author_type="ai",
                    model=model, prompt_version=prompts.PROCESS_VERSION)
                first.kind, first.confidence, first.current_version = "text", item["confidence"], version
                first.save(update_fields=["kind", "confidence", "current_version", "updated_at"])
                Node.objects.filter(pk__in=[n.pk for n in rest]).delete()
            if not apply:
                transaction.set_rollback(True)

        verb = "Merged" if apply else "Would merge"
        self.stdout.write(f"{verb} {merged} pages ({len(nodes)} pieces -> {len(nodes) - removed}). "
                          f"Skipped {skipped} pages that already have review work.")
        if not apply:
            self.stdout.write("Nothing was changed. Add --apply to save.")
