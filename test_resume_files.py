"""Reading uploaded resumes. The sample files are made in memory."""
from io import BytesIO

import docx
import pypdf
import pytest
from reportlab.pdfgen import canvas

from resume_files import ResumeFileError, read_resume

LINE = "Built 12 REST endpoints in Flask for an inventory dashboard."


def make_pdf(*pages):
    buf = BytesIO()
    pdf = canvas.Canvas(buf)
    for text in pages:
        pdf.drawString(50, 700, text)
        pdf.showPage()
    pdf.save()
    buf.seek(0)
    return buf


def save(document):
    buf = BytesIO()
    document.save(buf)
    buf.seek(0)
    return buf


def test_pdf_pages_are_read():
    text = read_resume(make_pdf(LINE, "Second page"), "Resume.PDF")
    assert text.split("\n") == [LINE, "Second page"]


def test_docx_tables_are_read_in_order():
    document = docx.Document()
    document.add_paragraph("ASHA RAO")
    table = document.add_table(rows=2, cols=2)
    merged = table.cell(0, 0).merge(table.cell(0, 1))
    merged.text = "EXPERIENCE"
    table.cell(1, 0).text = LINE
    table.cell(1, 1).add_table(rows=1, cols=1).cell(0, 0).text = "Docker"
    document.add_paragraph("EDUCATION")
    lines = [x for x in read_resume(save(document), "resume.docx").split("\n") if x]
    assert lines == ["ASHA RAO", "EXPERIENCE", LINE, "Docker", "EDUCATION"]


def locked_pdf():
    writer = pypdf.PdfWriter(clone_from=make_pdf(LINE))
    writer.encrypt("secret", algorithm="RC4-128")
    buf = BytesIO()
    writer.write(buf)
    buf.seek(0)
    return buf


@pytest.mark.parametrize("make, name, message", [
    (lambda: make_pdf("", ""), "scan.pdf", "probably a scan"),
    (lambda: save(docx.Document()), "empty.docx", "No text was found"),
    (locked_pdf, "locked.pdf", "locked with a password"),
    (lambda: make_pdf(*[LINE] * 11), "long.pdf", "more than 10 pages"),
    (lambda: BytesIO(b"not a pdf"), "broken.pdf", "could not be opened"),
    (lambda: BytesIO(b"not a docx"), "broken.docx", "could not be opened"),
    (lambda: BytesIO(b"old Word file"), "resume.doc", "PDF or DOCX"),
])
def test_unusable_files_get_a_clear_message(make, name, message):
    with pytest.raises(ResumeFileError, match=message):
        read_resume(make(), name)


def test_dashboard_shows_the_message_and_never_calls_the_ai(user):
    page = user.post("/dashboard", data={
        "role": "Backend Engineer", "file": (make_pdf(""), "scan.pdf"),
    }).get_data(as_text=True)
    assert "probably a scan" in page
    assert "No analyses yet" in user.get("/history").get_data(as_text=True)


def test_dashboard_asks_for_a_resume_when_there_is_none(user):
    page = user.post("/dashboard", data={"role": "Backend Engineer"}).get_data(as_text=True)
    assert "Paste your resume text or upload" in page
