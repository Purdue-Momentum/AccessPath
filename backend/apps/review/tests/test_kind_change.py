"""PATCH /api/v1/nodes/<id>/kind lets a reviewer change a single node's kind.

Reuses the existing edit/version/audit path (state_machine.transition with the
EDIT action), so role/state gating is identical to a plain content edit, plus a
per-kind field validator and the one extra write that flips Node.kind.
"""

import pytest

from apps.classes import services
from apps.classes.models import ClassMembership, Lecture
from apps.review.models import Node, NodeVersion, ReviewAction
from apps.uploads.models import ParsedDocument, SourceFile

PASSWORD = "a-good-password-123"
S = Node.State


@pytest.fixture
def world(make_user, api):
    prof = make_user("prof@purdue.edu")
    ta = make_user("ta@purdue.edu")
    outsider = make_user("outsider@purdue.edu")
    klass = services.create_class(user=prof, name="Dynamics")
    ClassMembership.objects.create(user=ta, klass=klass, role=ClassMembership.Role.TA)
    lecture = Lecture.objects.create(klass=klass, title="Work and Energy")
    sf = SourceFile.objects.create(klass=klass, lecture=lecture, uploaded_by=ta, original_name="l4.pdf",
                                   extension=".pdf", s3_key="k")
    doc = ParsedDocument.objects.create(source_file=sf)

    def node(*, kind="code", state=S.TA_REVIEW, content="print('hi')", extra=None, source_ref=None, order=0):
        n = Node.objects.create(klass=klass, lecture=lecture, document=doc, order=order, kind=kind,
                                state=state, source_ref=source_ref or {})
        n.current_version = NodeVersion.objects.create(node=n, number=1, content=content,
                                                       extra=extra or {}, author_type="ai")
        n.save()
        return n

    def login(user):
        assert api.post("/api/v1/auth/login", {"email": user.email, "password": PASSWORD}).status_code == 200

    return {"prof": prof, "ta": ta, "outsider": outsider, "klass": klass, "node": node, "login": login}


def _patch(api, node_id, body):
    return api.patch(f"/api/v1/nodes/{node_id}/kind", body, format="json")


@pytest.mark.django_db
def test_code_to_text_happy_path_and_renders(api, world):
    n = world["node"](kind="code", content="print('hi')", extra={"language": "python"})
    world["login"](world["ta"])

    res = _patch(api, n.id, {"kind": "text", "content": "This is prose.", "extra": {"heading_level": None}})

    assert res.status_code == 200
    n.refresh_from_db()
    assert n.kind == "text"
    assert n.current_version.number == 2
    assert n.current_version.content == "This is prose."
    # old version preserved (append-only)
    assert n.versions.get(number=1).content == "print('hi')"

    # the corrected kind renders without an ExportError
    from apps.exports.rendering import node_content, render_lecture
    result = render_lecture(title="L", class_label="C", nodes=[node_content(n)], load_asset=lambda key: None)
    assert "This is prose." in result.html


@pytest.mark.django_db
def test_new_version_and_edit_action_recorded_history_preserved(api, world):
    n = world["node"](kind="code", content="print('hi')", extra={"language": "python"})
    world["login"](world["ta"])

    _patch(api, n.id, {"kind": "text", "content": "Prose.", "extra": {}, "note": "mislabeled"})

    n.refresh_from_db()
    assert n.versions.count() == 2
    v1 = n.versions.get(number=1)
    assert v1.content == "print('hi')" and v1.author_type == "ai"
    edit = n.actions.get(action=ReviewAction.Action.EDIT)
    assert edit.actor == world["ta"]
    assert edit.role == ClassMembership.Role.TA
    assert edit.from_state == S.TA_REVIEW and edit.to_state == S.TA_REVIEW


@pytest.mark.django_db
def test_to_table_missing_headers_is_400_and_node_unchanged(api, world):
    n = world["node"](kind="text", content="some prose")
    world["login"](world["ta"])

    res = _patch(api, n.id, {"kind": "table", "content": "a table",
                             "extra": {"headers": [], "rows": []}})

    assert res.status_code == 400
    n.refresh_from_db()
    assert n.kind == "text"
    assert n.versions.count() == 1


@pytest.mark.django_db
def test_non_rectangular_table_rows_is_400(api, world):
    n = world["node"](kind="text", content="some prose")
    world["login"](world["ta"])

    res = _patch(api, n.id, {"kind": "table", "content": "a table",
                             "extra": {"headers": ["A", "B"], "rows": [["1", "2"], ["3"]]}})

    assert res.status_code == 400
    n.refresh_from_db()
    assert n.kind == "text"


@pytest.mark.django_db
def test_forbidden_text_to_image_without_asset_is_400(api, world):
    n = world["node"](kind="text", content="some prose", source_ref={})
    world["login"](world["ta"])

    res = _patch(api, n.id, {"kind": "image", "content": "alt text",
                             "extra": {"long_description": "a long description"}})

    assert res.status_code == 400
    n.refresh_from_db()
    assert n.kind == "text"
    assert n.versions.count() == 1


@pytest.mark.django_db
def test_allowed_image_to_text(api, world):
    n = world["node"](kind="image", content="alt text", extra={"long_description": "desc"},
                      source_ref={"asset_key": "classes/x/fig_001.png"})
    world["login"](world["ta"])

    res = _patch(api, n.id, {"kind": "text", "content": "the prose", "extra": {}})

    assert res.status_code == 200
    n.refresh_from_db()
    assert n.kind == "text"


@pytest.mark.django_db
def test_non_member_is_403(api, world):
    n = world["node"](kind="code")
    world["login"](world["outsider"])

    res = _patch(api, n.id, {"kind": "text", "content": "prose", "extra": {}})

    assert res.status_code == 403
    n.refresh_from_db()
    assert n.kind == "code"


@pytest.mark.django_db
def test_ta_allowed_in_ta_review(api, world):
    n = world["node"](kind="code", state=S.TA_REVIEW, extra={"language": "python"})
    world["login"](world["ta"])

    res = _patch(api, n.id, {"kind": "text", "content": "prose", "extra": {}})

    assert res.status_code == 200


@pytest.mark.django_db
def test_ta_blocked_in_prof_review(api, world):
    n = world["node"](kind="code", state=S.PROF_REVIEW, extra={"language": "python"})
    world["login"](world["ta"])

    res = _patch(api, n.id, {"kind": "text", "content": "prose", "extra": {}})

    assert res.status_code == 400
    n.refresh_from_db()
    assert n.kind == "code"
    assert n.versions.count() == 1


@pytest.mark.django_db
def test_non_editable_state_is_400(api, world):
    n = world["node"](kind="code", state=S.APPROVED, extra={"language": "python"})
    world["login"](world["prof"])

    res = _patch(api, n.id, {"kind": "text", "content": "prose", "extra": {}})

    assert res.status_code == 400
    n.refresh_from_db()
    assert n.kind == "code"
    assert n.versions.count() == 1


@pytest.mark.django_db
def test_unknown_kind_is_400(api, world):
    n = world["node"](kind="code", extra={"language": "python"})
    world["login"](world["ta"])

    res = _patch(api, n.id, {"kind": "widget", "content": "prose", "extra": {}})

    assert res.status_code == 400
    n.refresh_from_db()
    assert n.kind == "code"
