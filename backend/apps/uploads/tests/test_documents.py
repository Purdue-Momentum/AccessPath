import uuid
from unittest.mock import patch

import pytest

from apps.classes import services
from apps.classes.models import ClassMembership, Lecture
from apps.review.models import Node, NodeVersion
from apps.review.state_machine import transition
from apps.uploads.models import ParsedDocument, ProcessingJob, SourceFile

PASSWORD = "a-good-password-123"
S = ProcessingJob.Status
STAGES = [ProcessingJob.Stage.CONVERT, ProcessingJob.Stage.EXTRACT, ProcessingJob.Stage.PROCESS]


@pytest.fixture
def world(make_user):
    prof = make_user("prof@purdue.edu")
    ta = make_user("ta@purdue.edu")
    outsider = make_user("outsider@purdue.edu")
    klass = services.create_class(user=prof, name="Dynamics")
    ClassMembership.objects.create(user=ta, klass=klass, role=ClassMembership.Role.TA)
    l4 = Lecture.objects.create(klass=klass, title="Work and Energy")
    l5 = Lecture.objects.create(klass=klass, title="Momentum")
    other_class = services.create_class(user=outsider, name="Other")

    def upload(lecture=l4, name="l4.pdf", stages=(S.SUCCEEDED, S.SUCCEEDED, S.SUCCEEDED), node_states=()):
        sf = SourceFile.objects.create(klass=klass, lecture=lecture, uploaded_by=ta, original_name=name,
                                       extension=".pdf", size_bytes=1234, s3_key=f"k/{name}",
                                       status=SourceFile.Status.PROCESSING)
        for stage, status in zip(STAGES, stages, strict=False):
            if status is not None:
                ProcessingJob.objects.create(source_file=sf, stage=stage, status=status)
        doc = ParsedDocument.objects.create(source_file=sf)
        for i, state in enumerate(node_states):
            n = Node.objects.create(klass=klass, lecture=lecture, document=doc, order=i, kind="text", state=state)
            n.current_version = NodeVersion.objects.create(node=n, number=1, content="hi", author_type="ai")
            n.save()
        return sf

    return {"prof": prof, "ta": ta, "outsider": outsider, "klass": klass, "l4": l4, "l5": l5,
            "other_class": other_class, "upload": upload}


def login(api, user):
    assert api.post("/api/v1/auth/login", {"email": user.email, "password": PASSWORD}).status_code == 200


# ---- list ----

@pytest.mark.django_db
def test_list_returns_class_documents_with_review_counts(api, world):
    N = Node.State
    world["upload"](name="a.pdf", node_states=[N.TA_REVIEW, N.PROF_REVIEW, N.FLAGGED, N.APPROVED])
    world["upload"](name="b.pdf", stages=(S.RUNNING, S.SUCCEEDED, None))
    login(api, world["ta"])

    res = api.get(f"/api/v1/classes/{world['klass'].id}/documents")

    assert res.status_code == 200
    by_name = {d["filename"]: d for d in res.json()}
    assert set(by_name) == {"a.pdf", "b.pdf"}
    a = by_name["a.pdf"]
    assert a["pipeline_status"] == "ready"
    assert a["lecture"]["title"] == "Work and Energy"
    assert a["uploaded_by"]["email"] == "ta@purdue.edu"
    assert a["review"] == {"total": 4, "processing": 0, "awaiting_review": 2, "flagged": 1,
                           "failed": 0, "approved": 1, "exported": 0}
    assert by_name["b.pdf"]["pipeline_status"] == "processing"


@pytest.mark.django_db
def test_list_filters_by_lecture(api, world):
    world["upload"](lecture=world["l4"], name="l4.pdf")
    world["upload"](lecture=world["l5"], name="l5.pdf")
    login(api, world["prof"])

    res = api.get(f"/api/v1/classes/{world['klass'].id}/documents?lecture={world['l5'].id}")

    assert [d["filename"] for d in res.json()] == ["l5.pdf"]


@pytest.mark.django_db
def test_list_bad_lecture_id_is_400(api, world):
    login(api, world["prof"])
    res = api.get(f"/api/v1/classes/{world['klass'].id}/documents?lecture=nope")
    assert res.status_code == 400


@pytest.mark.django_db
def test_list_outsider_forbidden(api, world):
    world["upload"]()
    login(api, world["outsider"])
    assert api.get(f"/api/v1/classes/{world['klass'].id}/documents").status_code == 403


@pytest.mark.django_db
def test_list_logged_out_refused(api, world):
    res = api.get(f"/api/v1/classes/{world['klass'].id}/documents")
    assert res.status_code in (401, 403)


@pytest.mark.django_db
def test_list_only_this_class(api, world):
    world["upload"](name="mine.pdf")
    other = world["other_class"]
    lecture = Lecture.objects.create(klass=other, title="x")
    SourceFile.objects.create(klass=other, lecture=lecture, uploaded_by=world["outsider"],
                              original_name="theirs.pdf", extension=".pdf", s3_key="k")
    login(api, world["prof"])
    names = [d["filename"] for d in api.get(f"/api/v1/classes/{world['klass'].id}/documents").json()]
    assert names == ["mine.pdf"]


# ---- detail / status ----

@pytest.mark.django_db
def test_detail_includes_jobs_in_pipeline_order(api, world):
    sf = world["upload"](stages=(S.SUCCEEDED, S.SUCCEEDED, S.RUNNING))
    login(api, world["ta"])

    res = api.get(f"/api/v1/documents/{sf.id}")

    assert res.status_code == 200
    body = res.json()
    assert [j["stage"] for j in body["jobs"]] == ["convert", "extract", "process"]
    assert body["progress"] == 10  # convert 5% + extract 5%; the AI stage is the other 90%
    assert body["pipeline_status"] == "processing"


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["", "/status", "/audit"])
def test_document_endpoints_hide_other_classes(api, world, path):
    sf = world["upload"]()
    login(api, world["outsider"])
    assert api.get(f"/api/v1/documents/{sf.id}{path}").status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["", "/status", "/audit"])
def test_document_endpoints_missing_is_404(api, world, path):
    login(api, world["prof"])
    assert api.get(f"/api/v1/documents/{uuid.uuid4()}{path}").status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["", "/status", "/audit"])
def test_document_endpoints_logged_out_refused(api, world, path):
    sf = world["upload"]()
    assert api.get(f"/api/v1/documents/{sf.id}{path}").status_code in (401, 403)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "stages, expected, done, percent",
    [
        ((S.QUEUED, S.QUEUED, None), "processing", False, 0),
        ((S.SUCCEEDED, S.RUNNING, None), "processing", False, 5),
        ((S.SUCCEEDED, S.SUCCEEDED, S.SUCCEEDED), "ready", True, 100),
        ((S.FAILED, S.SUCCEEDED, None), "failed", True, 5),
    ],
)
def test_status(api, world, stages, expected, done, percent):
    sf = world["upload"](stages=stages)
    if S.FAILED in stages:
        sf.jobs.filter(status=S.FAILED).update(error="Not a PDF")
    login(api, world["ta"])

    body = api.get(f"/api/v1/documents/{sf.id}/status").json()

    assert body["pipeline_status"] == expected
    assert body["done"] is done
    assert body["progress"] == percent
    if expected == "failed":
        assert body["error"] == "Not a PDF"


@pytest.mark.django_db
def test_status_reports_ai_pages_and_time_left(api, world):
    from datetime import timedelta

    from django.utils import timezone

    sf = world["upload"](stages=(S.SUCCEEDED, S.SUCCEEDED, S.RUNNING))
    sf.jobs.filter(stage="process").update(progress_done=6, progress_total=14,
                                           started_at=timezone.now() - timedelta(seconds=60))
    login(api, world["ta"])

    body = api.get(f"/api/v1/documents/{sf.id}/status").json()

    assert body["progress"] == 49  # 10 + 90 * 6/14
    assert body["ai"]["done"] == 6 and body["ai"]["total"] == 14
    assert 75 <= body["ai"]["seconds_left"] <= 85  # 10 s a page so far, 8 pages left


@pytest.mark.django_db
def test_status_has_no_ai_progress_before_the_ai_starts(api, world):
    sf = world["upload"](stages=(S.SUCCEEDED, S.RUNNING, None))
    login(api, world["ta"])
    assert api.get(f"/api/v1/documents/{sf.id}/status").json()["ai"] is None


# ---- audit ----

@pytest.mark.django_db
def test_audit_has_upload_pipeline_drafts_and_review_actions_newest_first(api, world):
    sf = world["upload"](node_states=[Node.State.TA_REVIEW])
    sf.jobs.update(finished_at=sf.created_at)
    node = Node.objects.get(document__source_file=sf)
    transition(node, "approve", actor=world["ta"], role="ta")
    login(api, world["prof"])

    events = api.get(f"/api/v1/documents/{sf.id}/audit").json()

    types = [e["type"] for e in events]
    assert "uploaded" in types
    assert {"convert_succeeded", "extract_succeeded", "process_succeeded"} <= set(types)
    assert "ai_draft" in types
    assert types[0] == "approve"  # the newest thing that happened
    approve = events[0]
    assert approve["actor"]["email"] == "ta@purdue.edu"
    assert approve["role"] == "ta"
    assert approve["version"] == 1
    assert [e["at"] for e in events] == sorted((e["at"] for e in events), reverse=True)


# ---- original file ----

@pytest.mark.django_db
def test_original_returns_the_file_for_members(api, world):
    sf = world["upload"](name="Week 4.pdf")
    sf.detected_type = "application/pdf"
    sf.save()
    login(api, world["ta"])
    with patch("apps.uploads.views.get_bytes", return_value=b"%PDF-1.4 hello") as get:
        res = api.get(f"/api/v1/documents/{sf.id}/original")
        dl = api.get(f"/api/v1/documents/{sf.id}/original?download=1")

    get.assert_called_with("k/Week 4.pdf")
    assert res.status_code == 200
    assert res.content == b"%PDF-1.4 hello"
    assert res["Content-Type"] == "application/pdf"
    assert res["Content-Disposition"].startswith("inline;")
    assert "Week%204.pdf" in res["Content-Disposition"]
    assert dl["Content-Disposition"].startswith("attachment;")


@pytest.mark.django_db
def test_original_hidden_from_other_classes(api, world):
    sf = world["upload"]()
    login(api, world["outsider"])
    with patch("apps.uploads.views.get_bytes") as get:
        assert api.get(f"/api/v1/documents/{sf.id}/original").status_code == 404
    get.assert_not_called()


@pytest.mark.django_db
def test_original_can_be_framed_by_our_own_pages_only(api, world):
    sf = world["upload"]()
    login(api, world["ta"])
    with patch("apps.uploads.views.get_bytes", return_value=b"x"):
        res = api.get(f"/api/v1/documents/{sf.id}/original")
    assert res["X-Frame-Options"] == "SAMEORIGIN"


@pytest.mark.django_db
def test_original_missing_from_storage_is_404_not_500(api, world):
    from apps.storage.s3 import MissingObject

    sf = world["upload"]()
    login(api, world["ta"])
    with patch("apps.uploads.views.get_bytes", side_effect=MissingObject(sf.s3_key)):
        res = api.get(f"/api/v1/documents/{sf.id}/original")
    assert res.status_code == 404
    assert "missing" in res.json()["detail"]


@pytest.mark.django_db
def test_done_file_without_job_rows_is_ready(api, world):
    # seed_demo creates finished files with no ProcessingJob rows.
    sf = world["upload"](stages=(None, None, None))
    sf.status = SourceFile.Status.DONE
    sf.save()
    login(api, world["ta"])
    body = api.get(f"/api/v1/documents/{sf.id}/status").json()
    assert (body["pipeline_status"], body["done"], body["progress"]) == ("ready", True, 100)


# ---- S1: an uploaded page must never run on the app's origin ----

@pytest.mark.django_db
@pytest.mark.parametrize("detected, name", [
    ("text/html", "notes.pdf"),           # HTML renamed .pdf
    ("text/html", "evil.html"),
    ("image/svg+xml", "diagram.svg"),      # SVG can carry script
    ("text/xml", "page.xhtml"),
    ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "slides.pptx"),
])
def test_original_unsafe_types_download_as_opaque_bytes(api, world, detected, name):
    sf = world["upload"](name=name)
    sf.detected_type = detected
    sf.save()
    login(api, world["ta"])
    with patch("apps.uploads.views.get_bytes", return_value=b"<script>alert(1)</script>"):
        res = api.get(f"/api/v1/documents/{sf.id}/original")

    assert res.status_code == 200
    assert res["Content-Type"] == "application/octet-stream"
    assert res["Content-Disposition"].startswith("attachment;")
    assert "sandbox" in res["Content-Security-Policy"]
    assert res["X-Content-Type-Options"] == "nosniff"


@pytest.mark.django_db
@pytest.mark.parametrize("detected", ["application/pdf", "image/png", "image/jpeg"])
def test_original_safe_types_still_open_inline(api, world, detected):
    sf = world["upload"]()
    sf.detected_type = detected
    sf.save()
    login(api, world["ta"])
    with patch("apps.uploads.views.get_bytes", return_value=b"x"):
        res = api.get(f"/api/v1/documents/{sf.id}/original")

    assert res["Content-Type"] == detected
    assert res["Content-Disposition"].startswith("inline;")
    assert "script-src" not in res["Content-Security-Policy"]  # default-src 'none' covers scripts
    assert "default-src 'none'" in res["Content-Security-Policy"]


@pytest.mark.django_db
def test_retried_stage_shows_only_its_latest_attempt(api, world):
    sf = world["upload"](stages=(S.SUCCEEDED, S.SUCCEEDED, S.FAILED))
    ProcessingJob.objects.create(source_file=sf, stage=ProcessingJob.Stage.PROCESS, status=S.SUCCEEDED)
    sf.status = SourceFile.Status.DONE
    sf.save()
    login(api, world["ta"])
    body = api.get(f"/api/v1/documents/{sf.id}/status").json()
    assert body["pipeline_status"] == "ready" and body["done"] is True
    assert [j["status"] for j in body["jobs"]] == ["succeeded", "succeeded", "succeeded"]


# ---- page pictures (R1) ----

@pytest.mark.django_db
def test_page_image_served_to_members_only(api, world):
    sf = world["upload"]()
    sf.parsed.assets = [{"key": "classes/x/pages/a/page-2.png", "kind": "page", "page": 2}]
    sf.parsed.save()
    with patch("apps.uploads.views.get_bytes", return_value=b"\x89PNG data") as get:
        login(api, world["ta"])
        res = api.get(f"/api/v1/documents/{sf.id}/pages/2")
        missing = api.get(f"/api/v1/documents/{sf.id}/pages/3")
        login(api, world["outsider"])
        outsider = api.get(f"/api/v1/documents/{sf.id}/pages/2")

    get.assert_called_once_with("classes/x/pages/a/page-2.png")
    assert res.status_code == 200 and res.content == b"\x89PNG data"
    assert res["Content-Type"] == "image/png"
    assert missing.status_code == 404
    assert outsider.status_code == 404
