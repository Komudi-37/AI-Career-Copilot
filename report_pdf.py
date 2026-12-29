"""Builds the PDF version of a saved report."""
import unicodedata
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

# reportlab's built-in fonts have no "₹", "→" or "ł", so the app brings its own font
FONT, BOLD = "DejaVuSans", "DejaVuSans-Bold"
FONT_DIR = Path(__file__).resolve().parent / "fonts"
for _name in (FONT, BOLD):
    pdfmetrics.registerFont(TTFont(_name, str(FONT_DIR / f"{_name}.ttf")))
pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)
_GLYPHS = pdfmetrics.getFont(FONT).face.charToGlyph

GREY = "#666666"

# The same words as templates/_evidence.html
NOT_PROOF = {
    "not_named": "(in your resume, but it doesn't mention this skill)",
    "skills_list": "(only from your skills list, so it isn't proof)",
    "not_found": "(quote could not be verified)",
}


def clean(text):
    """Make text safe to print: plain hyphens, only characters the font has, and escaped XML."""
    text = unicodedata.normalize("NFC", str(text))
    text = text.replace("\u2010", "-").replace("\u2011", "-")   # so that searching the PDF works
    out = []
    for char in text:
        if char.isspace():
            out.append(" ")
        elif unicodedata.category(char) in ("Cc", "Cf") or "\ufe00" <= char <= "\ufe0f":
            continue    # invisible characters
        elif ord(char) in _GLYPHS:
            out.append(char)
        else:
            simple = unicodedata.normalize("NFKC", char)
            out.append(simple if all(ord(c) in _GLYPHS for c in simple) else "?")
    return escape("".join(out))


def _evidence_line(item):
    """One quote, marked as proof or with the reason it is not proof."""
    status = item.get("status") or ("proven" if item.get("verified") else "not_found")
    line = f'<b>{clean(item.get("skill", ""))}</b>: "{clean(item.get("evidence", ""))}"'
    if status != "proven":
        reason = NOT_PROOF.get(status, NOT_PROOF["not_found"])
        line += f' <font color="{GREY}">{reason}</font>'
    return line


def _styles():
    styles = getSampleStyleSheet()
    for name in ("Title", "Heading2", "Heading3"):
        styles[name].fontName = BOLD
    for name in ("BodyText", "Italic"):
        styles[name].fontName = FONT
        styles[name].fontSize = 9.5     # this font is wider than Helvetica
        styles[name].leading = 13
    styles["Title"].fontSize = 16
    styles["Italic"].textColor = HexColor(GREY)
    return styles


def build_report_pdf(report_id, goal, score, data):
    """Return the PDF as a BytesIO. The sections are the same as on the report page."""
    styles = _styles()
    story = [
        Paragraph("AI Career Copilot - Resume Analysis", styles["Title"]),
        Paragraph(f"Target role: {clean(goal)}", styles["Heading3"]),
    ]
    if score is not None:
        story.append(Paragraph(f"Match score: {score}/100", styles["Heading3"]))
    if data.get("score_reason"):
        story.append(Paragraph(clean(data["score_reason"]), styles["Italic"]))
    story.append(Spacer(1, 12))

    def lines(key):
        return [clean(item) for item in data.get(key) or []]

    evidence = [_evidence_line(e) for e in data.get("skill_evidence") or [] if isinstance(e, dict)]
    sections = [
        ("Skills", None, lines("skills")),
        ("Skills with Evidence", None, evidence),
        ("Unsupported Claims",
         "Listed on your resume but not backed by any experience. Add proof or remove them.",
         lines("unsupported_claims")),
        ("Missing Skills", None, lines("missing_skills")),
        ("Roadmap", None, lines("roadmap")),
        ("Interview Questions", None, lines("interview_questions")),
    ]
    for title, note, items in sections:
        if not items:
            continue
        story.append(Paragraph(title, styles["Heading2"]))
        if note:
            story.append(Paragraph(note, styles["Italic"]))
        story.append(ListFlowable(
            [ListItem(Paragraph(item, styles["BodyText"])) for item in items],
            bulletType="bullet", bulletFontName=FONT,
        ))
        story.append(Spacer(1, 10))

    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, title=f"Report {report_id}",
                      leftMargin=50, rightMargin=50, topMargin=50, bottomMargin=50).build(story)
    buf.seek(0)
    return buf
