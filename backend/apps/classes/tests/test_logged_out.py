import uuid

import pytest

# Class-scoped endpoints guarded by IsClassMember / IsClassProfessor. A logged-out
# request must be refused (401/403), never crash with a 500.
CLASS_SCOPED_GETS = [
    "/api/v1/classes/{id}/members",
    "/api/v1/classes/{id}/lectures",
    "/api/v1/classes/{id}/nodes",
    "/api/v1/classes/{id}/queue",
]
CLASS_SCOPED_POSTS = [
    "/api/v1/classes/{id}/invites",
    "/api/v1/classes/{id}/nodes/bulk-approve",
    "/api/v1/uploads/classes/{id}/files/",
]


@pytest.mark.django_db
@pytest.mark.parametrize("path", CLASS_SCOPED_GETS)
def test_logged_out_get_is_refused_not_500(api, path):
    response = api.get(path.format(id=uuid.uuid4()))
    assert response.status_code in (401, 403)


@pytest.mark.django_db
@pytest.mark.parametrize("path", CLASS_SCOPED_POSTS)
def test_logged_out_post_is_refused_not_500(api, path):
    response = api.post(path.format(id=uuid.uuid4()), {})
    assert response.status_code in (401, 403)
