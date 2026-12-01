from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework import status

from apps.classes.models import Class, ClassMembership, Lecture
from apps.uploads.models import SourceFile


def _upload(client, klass, lecture_id):
  url = reverse('upload-files', kwargs={'class_id': klass.id})
  f = SimpleUploadedFile(name="sample.txt", content=b"hello", content_type="text/plain")
  return client.post(url, {'lecture_id': lecture_id, 'files': [f]}, format="multipart")


@pytest.mark.django_db
@patch("apps.pipeline.tasks.process_document")
@patch("apps.uploads.tasks.extract_source_file")
@patch("apps.uploads.tasks.convert_source_file")
@patch("apps.uploads.views.put_bytes")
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

  filename = "sample.txt"
  file_content = b"something something something"
  content_type = "text/plain"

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
  assert response.data['results'][0]['filename'] == "sample.txt"

  assert SourceFile.objects.count() == 1
  source_file = SourceFile.objects.first()

  assert source_file.lecture == lecture
  assert source_file.klass == klass
  assert source_file.uploaded_by == user

  assert source_file.original_name == filename
  assert source_file.extension == ".txt"
  assert source_file.detected_type == content_type

  assert source_file.size_bytes == len(file_content)
  assert source_file.status == SourceFile.Status.UPLOADED

  mock_put_bytes.assert_called_once()


@pytest.mark.django_db
@patch("apps.uploads.views.put_bytes")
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
@patch("apps.uploads.views.put_bytes")
def test_upload_logged_out_rejected(mock_put_bytes, client, make_user):
  owner = make_user(email="u3@purdue.edu")
  klass = Class.objects.create(name="Sample Class", created_by=owner)
  lecture = Lecture.objects.create(klass=klass, title="Sample Lecture")

  response = _upload(client, klass, lecture.id)

  assert response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
  assert SourceFile.objects.count() == 0


@pytest.mark.django_db
@patch("apps.uploads.views.put_bytes")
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
@patch("apps.uploads.views.put_bytes")
def test_upload_invalid_lecture_id_400(mock_put_bytes, client, make_user):
  user = make_user(email="u6@purdue.edu")
  client.force_login(user=user)
  klass = Class.objects.create(name="Mine", created_by=user)
  ClassMembership.objects.create(user=user, klass=klass, role=ClassMembership.Role.PROFESSOR)

  response = _upload(client, klass, "not-a-uuid")

  assert response.status_code == status.HTTP_400_BAD_REQUEST
  mock_put_bytes.assert_not_called()
