"""Regenerate / send back hand the node to the AI, and finish_revision brings it back."""

from unittest.mock import patch

import pytest

from apps.classes import services
from apps.classes.models import ClassMembership, Lecture
from apps.pipeline.models import RevisionDraft
from apps.review.models import Node, NodeVersion
from apps.review.state_machine import finish_revision
from apps.uploads.models import ParsedDocument, SourceFile

PASSWORD = "a-good-password-123"
S = Node.State


@pytest.fixture
def world(make_user, api):
    prof = make_user("prof@purdue.edu")
    ta = make_user("ta@purdue.edu")
    klass = services.create_class(user=prof, name="Dynamics")
    ClassMembership.objects.create(user=ta, klass=klass, role=ClassMembership.Role.TA)
    lecture = Lecture.objects.create(klass=klass, title="Work and Energy")
    sf = SourceFile.objects.create(klass=klass, lecture=lecture, uploaded_by=ta, original_name="l4.pdf",
                                   extension=".pdf", s3_key="k")
    doc = ParsedDocument.objects.create(source_file=sf)

    def node(state=S.TA_REVIEW, order=0):
        n = Node.objects.create(klass=klass, lecture=lecture, document=doc, order=order, kind="equation", state=state)
        n.current_version = NodeVersion.objects.create(node=n, number=1, content="W = F d", author_type="ai")
        n.save()
        return n

    def login(user):
        assert api.post("/api/v1/auth/login", {"email": user.email, "password": PASSWORD}).status_code == 200

    return {"prof": prof, "ta": ta, "klass": klass, "sf": sf, "node": node, "login": login}


def _post(api, path, body=None):
    return api.post(path, body or {}, format="json")


@pytest.mark.django_db(transaction=True)
def test_regenerate_queues_an_ai_revision(api, world):
    n = world["node"]()
    world["login"](world["ta"])
    with patch("apps.pipeline.tasks.revise_node.delay") as delay:
        res = _post(api, f"/api/v1/nodes/{n.id}/regenerate", {"comment": "plainer"})

    assert res.status_code == 200
    assert res.json()["state"] == S.PROCESSING
    revision = RevisionDraft.objects.get(node=n)
    assert revision.comment == "plainer"
    assert revision.base_version_id == n.current_version_id
    delay.assert_called_once_with(str(revision.pk))


@pytest.mark.django_db(transaction=True)
def test_send_back_queues_an_ai_revision(api, world):
    n = world["node"](S.PROF_REVIEW)
    world["login"](world["prof"])
    with patch("apps.pipeline.tasks.revise_node.delay") as delay:
        res = _post(api, f"/api/v1/nodes/{n.id}/send-back", {"comment": "say 'force times distance'"})

    assert res.status_code == 200
    assert res.json()["state"] == S.REVISING
    delay.assert_called_once()


@pytest.mark.django_db
def test_approve_does_not_call_the_ai(api, world):
    n = world["node"]()
    world["login"](world["ta"])
    with patch("apps.review.views.revise") as revise:
        assert _post(api, f"/api/v1/nodes/{n.id}/approve").status_code == 200
    revise.assert_not_called()


def _revision(node, status, **extra):
    return RevisionDraft.objects.create(node=node, base_version=node.current_version,
                                        requested_by=node.klass.memberships.first().user,
                                        comment="c", status=status, **extra)


@pytest.mark.django_db
def test_finish_revision_ready_applies_ai_version_and_returns_to_ta_review(world):
    n = world["node"](S.PROCESSING)
    rev = _revision(n, "ready", model="m",
                    content={"content": "Work equals force times distance.", "extra": {}, "confidence": 0.9})

    finish_revision(rev.pk)

    n.refresh_from_db()
    assert n.state == S.TA_REVIEW
    assert n.current_version.number == 2
    assert n.current_version.author_type == "ai"
    assert n.current_version.content == "Work equals force times distance."
    rev.refresh_from_db()
    assert rev.status == "applied"


@pytest.mark.django_db
def test_finish_revision_failed_flags_node_and_keeps_version(world):
    n = world["node"](S.REVISING)
    rev = _revision(n, "failed", error="provider_timeout")

    finish_revision(rev.pk)

    n.refresh_from_db()
    assert n.state == S.FLAGGED
    assert "provider_timeout" in n.flag_reason
    assert n.current_version.number == 1


@pytest.mark.django_db
def test_finish_revision_ignores_stale_drafts(world):
    n = world["node"](S.PROCESSING)
    rev = _revision(n, "ready", content={"content": "x", "extra": {}, "confidence": 1})
    n.current_version = NodeVersion.objects.create(node=n, number=2, content="edited", author_type="person")
    n.save()

    assert finish_revision(rev.pk) is None
    n.refresh_from_db()
    assert n.state == S.PROCESSING
    assert n.current_version.content == "edited"


@pytest.mark.django_db
def test_node_list_filters_by_source_file(api, world):
    mine = world["node"](order=0)
    other_sf = SourceFile.objects.create(klass=world["klass"], lecture=world["sf"].lecture,
                                         uploaded_by=world["ta"], original_name="other.pdf",
                                         extension=".pdf", s3_key="k2")
    other_doc = ParsedDocument.objects.create(source_file=other_sf)
    Node.objects.create(klass=world["klass"], lecture=world["sf"].lecture, document=other_doc, order=0,
                        kind="text", state=S.TA_REVIEW)
    world["login"](world["ta"])

    res = api.get(f"/api/v1/classes/{world['klass'].id}/nodes?source_file={world['sf'].id}")

    assert [n["id"] for n in res.json()] == [str(mine.id)]
    assert api.get(f"/api/v1/classes/{world['klass'].id}/nodes?source_file=bad").status_code == 400


@pytest.mark.django_db
def test_worker_finishing_revise_node_runs_the_completion_hook(world):
    from apps.pipeline.tasks import process_document, revise_node
    from apps.review.signals import finish_revision_after_revise

    with patch("apps.review.state_machine.finish_revision") as finish:
        finish_revision_after_revise(task=revise_node, args=["rev-1"], state="SUCCESS")
        finish_revision_after_revise(task=revise_node, args=["rev-2"], state="FAILURE")
        finish_revision_after_revise(task=process_document, args=["doc-1"], state="SUCCESS")
    assert [c.args[0] for c in finish.call_args_list] == ["rev-1", "rev-2"]


@pytest.mark.django_db
def test_finish_revision_waits_while_the_draft_is_still_running(world):
    n = world["node"](S.PROCESSING)
    rev = _revision(n, "running")
    assert finish_revision(rev.pk) is None
    n.refresh_from_db()
    assert n.state == S.PROCESSING
