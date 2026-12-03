"""
Read-only helpers for the document endpoints: access checks, overall status,
and the audit timeline. Nothing here changes data.
"""

from datetime import datetime

from django.db.models import Count, Q
from django.http import Http404
from django.utils import timezone

from apps.classes.permissions import membership_for
from apps.review.models import Node, NodeVersion, ReviewAction

from .models import ProcessingJob, SourceFile

# Pipeline order, used to sort stages and to report progress.
STAGE_ORDER = [ProcessingJob.Stage.CONVERT, ProcessingJob.Stage.EXTRACT, ProcessingJob.Stage.PROCESS]

# Review states rolled up for the document list. Keys are what the API returns.
NODE_STATE_GROUPS = {
    "total": None,
    "processing": [Node.State.PROCESSING, Node.State.REVISING],
    "awaiting_review": [Node.State.TA_REVIEW, Node.State.PROF_REVIEW],
    "flagged": [Node.State.FLAGGED],
    "failed": [Node.State.FAILED],
    "approved": [Node.State.APPROVED],
    "exported": [Node.State.EXPORTED],
}


def documents_for_class(class_id):
    """SourceFiles in a class with their review counts, newest first."""
    annotations = {}
    for key, states in NODE_STATE_GROUPS.items():
        if states is None:
            annotations[f"nodes_{key}"] = Count("parsed__nodes", distinct=True)
        else:
            annotations[f"nodes_{key}"] = Count(
                "parsed__nodes", filter=Q(parsed__nodes__state__in=states), distinct=True
            )
    return (
        SourceFile.objects.filter(klass_id=class_id)
        .select_related("lecture", "uploaded_by")
        .prefetch_related("jobs")
        .annotate(**annotations)
        .order_by("-created_at")
    )


def get_document_for(user, document_id):
    """
    The SourceFile if the user is an active member of its class.

    Non-members get the same 404 as a missing document, so ids from other
    classes can't be probed.
    """
    try:
        source_file = SourceFile.objects.select_related("lecture", "uploaded_by", "klass").get(id=document_id)
    except (SourceFile.DoesNotExist, ValueError):
        raise Http404 from None
    if membership_for(user, source_file.klass_id) is None:
        raise Http404
    return source_file


def sorted_jobs(source_file):
    """The latest job for each stage, in pipeline order (a retried stage shows only its newest try)."""
    latest = {}
    for job in sorted(source_file.jobs.all(), key=lambda j: j.created_at):
        latest[job.stage] = job
    jobs = list(latest.values())
    return sorted(jobs, key=lambda j: STAGE_ORDER.index(j.stage) if j.stage in STAGE_ORDER else len(STAGE_ORDER))


def pipeline_status(source_file):
    """
    One word for where the file is: "rejected", "failed", "ready", or "processing".

    Derived from the jobs rather than SourceFile.status, because the AI stage
    records its result on its job.
    """
    if source_file.status == SourceFile.Status.REJECTED:
        return "rejected"
    if source_file.status == SourceFile.Status.DONE:
        return "ready"  # the AI stage marks the file done; also covers files with no job rows (seed_demo)
    jobs = sorted_jobs(source_file)
    if source_file.status == SourceFile.Status.FAILED or any(j.status == ProcessingJob.Status.FAILED for j in jobs):
        return "failed"
    by_stage = {j.stage: j.status for j in jobs}
    if all(by_stage.get(stage) == ProcessingJob.Status.SUCCEEDED for stage in STAGE_ORDER):
        return "ready"
    return "processing"


# Share of the progress bar each stage fills. Converting and extracting take about a second;
# the AI takes minutes, so it gets nearly all of the bar (PIPELINE_REWORK.md P1).
STAGE_WEIGHT = {ProcessingJob.Stage.CONVERT: 5, ProcessingJob.Stage.EXTRACT: 5, ProcessingJob.Stage.PROCESS: 90}


def progress(source_file):
    """Stages in pipeline order plus a 0-100 percentage, weighted by how long each stage takes."""
    jobs = sorted_jobs(source_file)
    if source_file.status == SourceFile.Status.DONE:
        return jobs, 100
    percent = 0.0
    for job in jobs:
        weight = STAGE_WEIGHT.get(job.stage, 0)
        if job.status == ProcessingJob.Status.SUCCEEDED:
            percent += weight
        elif job.status == ProcessingJob.Status.RUNNING and job.progress_total:
            percent += weight * job.progress_done / job.progress_total
    return jobs, min(99, round(percent)) if percent < 100 else 100


def ai_progress(jobs, now=None):
    """
    {"done", "total", "seconds_left"} for a running AI stage, else None. seconds_left is None
    until the first unit finishes; after that it assumes the rest go at the average pace so far.
    """
    job = next((j for j in jobs if j.stage == ProcessingJob.Stage.PROCESS), None)
    if job is None or job.status != ProcessingJob.Status.RUNNING or not job.progress_total:
        return None
    seconds_left = None
    if job.progress_done and job.started_at:
        elapsed = ((now or timezone.now()) - job.started_at).total_seconds()
        seconds_left = round(elapsed / job.progress_done * (job.progress_total - job.progress_done))
    return {"done": job.progress_done, "total": job.progress_total, "seconds_left": seconds_left}


def _person(user):
    if user is None:
        return None
    return {"id": str(user.id), "name": user.name or user.email, "email": user.email}


def audit_events(source_file):
    """
    Everything that happened to a document, newest first.

    Sources: the upload itself, each pipeline stage, every NodeVersion (AI drafts
    and human edits), and every ReviewAction (approve, flag, send back, ...).
    """
    events = [{
        "at": source_file.created_at,
        "type": "uploaded",
        "actor": _person(source_file.uploaded_by),
        "actor_type": "person",
        "role": None,
        "node_id": None,
        "version": None,
        "detail": f"Uploaded {source_file.original_name}",
    }]

    for job in sorted_jobs(source_file):
        # Page-by-page notes from the AI stage ("Page 5 done: title, 2 text, 1 table").
        for note in job.activity or []:
            events.append({
                "at": datetime.fromisoformat(note["at"]),
                "type": "ai_progress",
                "actor": None,
                "actor_type": "ai",
                "role": None,
                "node_id": None,
                "version": None,
                "detail": note["detail"],
            })
        if job.finished_at is None and job.status != ProcessingJob.Status.FAILED:
            continue
        events.append({
            "at": job.finished_at or job.updated_at,
            "type": f"{job.stage}_{job.status}",
            "actor": None,
            "actor_type": "system",
            "role": None,
            "node_id": None,
            "version": None,
            "detail": f"{job.get_stage_display()}: {job.get_status_display().lower()}"
            + (f" ({job.error})" if job.error else ""),
        })

    versions = (
        NodeVersion.objects.filter(node__document__source_file=source_file)
        .select_related("author", "node")
    )
    for v in versions:
        is_ai = v.author_type == NodeVersion.AuthorType.AI
        what = f"{v.node.get_kind_display().lower()} #{v.node.order + 1}"
        events.append({
            "at": v.created_at,
            "type": "ai_draft" if is_ai else "edited",
            "actor": None if is_ai else _person(v.author),
            "actor_type": "ai" if is_ai else "person",
            "role": None,
            "node_id": str(v.node_id),
            "version": v.number,
            "detail": v.note or f"{'AI draft' if is_ai else 'Edit'} of {what}",
        })

    actions = (
        ReviewAction.objects.filter(node__document__source_file=source_file)
        .select_related("actor", "version", "node")
    )
    for a in actions:
        events.append({
            "at": a.created_at,
            "type": a.action,
            "actor": _person(a.actor),
            "actor_type": "person",
            "role": a.role,
            "node_id": str(a.node_id),
            "version": a.version.number if a.version else None,
            "detail": a.comment or f"{a.get_action_display()} {a.node.get_kind_display().lower()} "
            f"#{a.node.order + 1} ({a.from_state} -> {a.to_state})",
        })

    events.sort(key=lambda e: e["at"], reverse=True)
    return events
