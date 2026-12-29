"""Turns an uploaded PDF or DOCX resume into plain text."""
import zipfile

import docx
import pypdf
from docx.table import Table

MAX_PDF_PAGES = 10
MAX_DOCX_BYTES = 50 * 1024 * 1024     # a DOCX is a zip: a tiny file can unpack to gigabytes
MIN_LETTERS = 30      # fewer than this means the file holds no usable text


class ResumeFileError(Exception):
    """The file can't be used. The message is written for the person who uploaded it."""


def read_resume(file, filename):
    name = filename.lower()
    if name.endswith(".pdf"):
        read = _read_pdf
    elif name.endswith(".docx"):
        read = _read_docx
    else:
        raise ResumeFileError("Please upload a PDF or DOCX file.")

    try:
        text = read(file)
    except ResumeFileError:
        raise
    except Exception as e:
        print(f"Could not read a resume file: {type(e).__name__}: {e}")
        raise ResumeFileError(
            "This file could not be opened. It may be damaged. "
            "Save it again, or paste your resume text instead."
        ) from e

    if sum(c.isalpha() for c in text) < MIN_LETTERS:
        raise ResumeFileError(
            "No text was found in this file. It is probably a scan or a photo of a resume. "
            "Export it again from Word or Google Docs, or paste your resume text instead."
        )
    return text


def _read_pdf(file):
    reader = pypdf.PdfReader(file)
    if reader.is_encrypted and not reader.decrypt(""):
        raise ResumeFileError("This PDF is locked with a password. Upload a copy without one.")
    if len(reader.pages) > MAX_PDF_PAGES:
        raise ResumeFileError(f"This PDF has more than {MAX_PDF_PAGES} pages.")
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _read_docx(file):
    with zipfile.ZipFile(file) as z:
        if sum(part.file_size for part in z.infolist()) > MAX_DOCX_BYTES:
            raise ResumeFileError("This file is too large. Remove its pictures, or paste your resume text instead.")
    file.seek(0)
    return "\n".join(_docx_lines(docx.Document(file)))


def _docx_lines(container):
    """Text of a document or table cell, in reading order, including nested tables."""
    for block in container.iter_inner_content():
        if not isinstance(block, Table):
            yield block.text
            continue
        seen = set()
        for row in block.rows:
            for cell in row.cells:
                if cell._tc not in seen:       # a merged cell is listed more than once
                    seen.add(cell._tc)
                    yield from _docx_lines(cell)
