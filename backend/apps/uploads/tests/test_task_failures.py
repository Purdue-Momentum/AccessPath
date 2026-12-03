"""A file that can't be converted must end up "failed", not stuck "running"."""

from unittest.mock import patch

import pytest

from apps.classes import services
from apps.classes.models import Lecture
from apps.uploads.models import ParsedDocument, ProcessingJob, SourceFile
from apps.uploads.tasks import convert_source_file, extract_source_file


@pytest.fixture
def broken_pdf(make_user):
    user = make_user()
    klass = services.create_class(user=user, name="Dynamics")
    lecture = Lecture.objects.create(klass=klass, title="Work and Energy")
    sf = SourceFile.objects.create(klass=klass, lecture=lecture, uploaded_by=user, original_name="t.pdf",
                                   extension=".pdf", s3_key="k")
    for stage in (ProcessingJob.Stage.CONVERT, ProcessingJob.Stage.EXTRACT):
        ProcessingJob.objects.create(source_file=sf, stage=stage)
    ParsedDocument.objects.create(source_file=sf)
    return sf


class Unreadable(Exception):
    pass


@pytest.mark.django_db
@pytest.mark.parametrize(
    "task, stage, breaks",
    [
        # PDFs convert via PyMuPDF (_pdf_to_text), not MarkItDown; a broken PDF must still
        # fail the job rather than leave it stuck "running".
        (convert_source_file, ProcessingJob.Stage.CONVERT, "apps.uploads.tasks._pdf_to_text"),
        (extract_source_file, ProcessingJob.Stage.EXTRACT, "apps.uploads.tasks.parse_pdf"),
    ],
)
def test_unreadable_file_marks_job_and_file_failed(broken_pdf, task, stage, breaks):
    with patch("apps.uploads.tasks.get_bytes", return_value=b"%PDF-1.4 not really a pdf"), \
         patch("apps.uploads.tasks.put_bytes"), \
         patch(breaks, side_effect=Unreadable("No /Root object! - Is this really a PDF?")), \
         pytest.raises(Unreadable):
        task(broken_pdf.id)

    job = broken_pdf.jobs.get(stage=stage)
    assert job.status == ProcessingJob.Status.FAILED
    assert "Is this really a PDF?" in job.error
    assert job.finished_at is not None
    broken_pdf.refresh_from_db()
    assert broken_pdf.status == SourceFile.Status.FAILED
    assert broken_pdf.error == job.error
