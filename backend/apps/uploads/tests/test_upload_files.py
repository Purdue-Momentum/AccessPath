from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework import status

from apps.classes.models import Class, ClassMembership, Lecture
from apps.uploads.models import SourceFile

# Smallest bytes libmagic recognises as a PDF.
TINY_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _upload(client, klass, lecture_id):
  url = reverse('upload-files', kwargs={'class_id': klass.id})
  f = SimpleUploadedFile(name="sample.pdf", content=TINY_PDF, content_type="application/pdf")
  return client.post(url, {'lecture_id': lecture_id, 'files': [f]}, format="multipart")


@pytest.mark.django_db
@patch("apps.pipeline.tasks.process_document")
@patch("apps.uploads.tasks.extract_source_file")
@patch("apps.uploads.tasks.convert_source_file")
@patch("apps.uploads.views.put_fileobj")
def test_upload_files_success(
    mock_put_bytes,
    mock_convert_source_file,
    mock_extract_source_file,
    mock_process_document,
    client,
    make_user):

  user = make_user()
  client.force_login(user=user)

  klass = Class.objects.create(name="Sample Class", created_by=user)
  ClassMembership.objects.create(user=user, klass=klass, role=ClassMembership.Role.PROFESSOR)
  lecture = Lecture.objects.create(klass=klass, title="Sample Lecture")

  url = reverse('upload-files', kwargs={'class_id': klass.id})

  filename = "sample.pdf"
  file_content = TINY_PDF
  content_type = "application/pdf"

  uploaded_file = SimpleUploadedFile(
    name=filename,
    content=file_content,
    content_type=content_type
  )

  data = {
    'lecture_id': lecture.id,
    'files': [uploaded_file]
  }

  response = client.post(url, data, format="multipart")

  assert response.status_code == status.HTTP_201_CREATED
  assert len(response.data['results']) == 1
  assert response.data['results'][0]['filename'] == "sample.pdf"

  assert SourceFile.objects.count() == 1
  source_file = SourceFile.objects.first()

  assert source_file.lecture == lecture
  assert source_file.klass == klass
  assert source_file.uploaded_by == user

  assert source_file.original_name == filename
  assert source_file.extension == ".pdf"
  assert source_file.detected_type == content_type

  assert source_file.size_bytes == len(file_content)
  assert source_file.status == SourceFile.Status.UPLOADED

  mock_put_bytes.assert_called_once()


@pytest.mark.django_db
@patch("apps.uploads.views.put_fileobj")
def test_upload_outsider_forbidden(mock_put_bytes, client, make_user):
  owner = make_user(email="u1@purdue.edu")
  klass = Class.objects.create(name="Sample Class", created_by=owner)
  ClassMembership.objects.create(user=owner, klass=klass, role=ClassMembership.Role.PROFESSOR)
  lecture = Lecture.objects.create(klass=klass, title="Sample Lecture")

  outsider = make_user(email="u2@purdue.edu")
  client.force_login(user=outsider)

  response = _upload(client, klass, lecture.id)

  assert response.status_code == status.HTTP_403_FORBIDDEN
  assert SourceFile.objects.count() == 0
  mock_put_bytes.assert_not_called()


@pytest.mark.django_db
@patch("apps.uploads.views.put_fileobj")
def test_upload_logged_out_rejected(mock_put_bytes, client, make_user):
  owner = make_user(email="u3@purdue.edu")
  klass = Class.objects.create(name="Sample Class", created_by=owner)
  lecture = Lecture.objects.create(klass=klass, title="Sample Lecture")

  response = _upload(client, klass, lecture.id)

  assert response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
  assert SourceFile.objects.count() == 0


@pytest.mark.django_db
@patch("apps.uploads.views.put_fileobj")
def test_upload_lecture_from_another_class_404(mock_put_bytes, client, make_user):
  user = make_user(email="u4@purdue.edu")
  client.force_login(user=user)
  mine = Class.objects.create(name="Mine", created_by=user)
  ClassMembership.objects.create(user=user, klass=mine, role=ClassMembership.Role.PROFESSOR)
  other = Class.objects.create(name="Other", created_by=make_user(email="u5@purdue.edu"))
  other_lecture = Lecture.objects.create(klass=other, title="Not mine")

  response = _upload(client, mine, other_lecture.id)

  assert response.status_code == status.HTTP_404_NOT_FOUND
  assert SourceFile.objects.count() == 0
  mock_put_bytes.assert_not_called()


@pytest.mark.django_db
@patch("apps.uploads.views.put_fileobj")
def test_upload_invalid_lecture_id_400(mock_put_bytes, client, make_user):
  user = make_user(email="u6@purdue.edu")
  client.force_login(user=user)
  klass = Class.objects.create(name="Mine", created_by=user)
  ClassMembership.objects.create(user=user, klass=klass, role=ClassMembership.Role.PROFESSOR)

  response = _upload(client, klass, "not-a-uuid")

  assert response.status_code == status.HTTP_400_BAD_REQUEST
  mock_put_bytes.assert_not_called()



# ---- S2: the server checks every file before saving any ----

def _member_with_lecture(make_user, client):
  user = make_user()
  client.force_login(user=user)
  klass = Class.objects.create(name="Mine", created_by=user)
  ClassMembership.objects.create(user=user, klass=klass, role=ClassMembership.Role.PROFESSOR)
  return klass, Lecture.objects.create(klass=klass, title="L1")


def _post(client, klass, lecture, *files):
  url = reverse('upload-files', kwargs={'class_id': klass.id})
  return client.post(url, {'lecture_id': lecture.id, 'files': list(files)}, format="multipart")


@pytest.mark.django_db
@pytest.mark.parametrize("name, content, expected", [
  ("notes.pdf", b"<!doctype html><script>alert(1)</script>", "doesn't look like a real .pdf"),
  ("evil.html", b"<html></html>", "aren't supported"),
  ("diagram.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>", "aren't supported"),
  ("noext", TINY_PDF, "aren't supported"),
  ("empty.pdf", b"", "is empty"),
])
@patch("apps.uploads.views.put_fileobj")
def test_upload_rejects_wrong_or_fake_types(mock_put, client, make_user, name, content, expected):
  klass, lecture = _member_with_lecture(make_user, client)
  res = _post(client, klass, lecture, SimpleUploadedFile(name=name, content=content))
  assert res.status_code == status.HTTP_400_BAD_REQUEST
  assert expected in res.json()["error"]
  assert SourceFile.objects.count() == 0
  mock_put.assert_not_called()


@pytest.mark.django_db
@patch("apps.uploads.views.put_fileobj")
def test_upload_rejects_files_over_the_size_limit(mock_put, client, make_user, settings):
  settings.MAX_UPLOAD_BYTES = 50
  klass, lecture = _member_with_lecture(make_user, client)
  big = SimpleUploadedFile(name="big.pdf", content=TINY_PDF + b"0" * 100)
  res = _post(client, klass, lecture, big)
  assert res.status_code == status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
  mock_put.assert_not_called()


@pytest.mark.django_db
@patch("apps.uploads.views.put_fileobj")
def test_one_bad_file_saves_nothing(mock_put, client, make_user):
  klass, lecture = _member_with_lecture(make_user, client)
  good = SimpleUploadedFile(name="good.pdf", content=TINY_PDF)
  bad = SimpleUploadedFile(name="bad.pdf", content=b"<html>not a pdf</html>")
  res = _post(client, klass, lecture, good, bad)
  assert res.status_code == status.HTTP_400_BAD_REQUEST
  assert SourceFile.objects.count() == 0
  mock_put.assert_not_called()


@pytest.mark.django_db
@patch("apps.uploads.views.put_fileobj")
def test_upload_streams_and_hashes_without_reading_everything(mock_put, client, make_user):
  import hashlib
  klass, lecture = _member_with_lecture(make_user, client)
  res = _post(client, klass, lecture, SimpleUploadedFile(name="a.pdf", content=TINY_PDF))
  assert res.status_code == status.HTTP_201_CREATED
  sf = SourceFile.objects.get()
  assert sf.sha256 == hashlib.sha256(TINY_PDF).hexdigest()
  assert sf.detected_type == "application/pdf"
  mock_put.assert_called_once()
