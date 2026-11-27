from html import escape
from io import BytesIO
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def _paragraph(text, style):
    return Paragraph(str(text or "").replace("\n", "<br/>"), style)


def build_simple_pdf(title, lines, output_path=None):
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        title=str(title or ""),
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )
    styles = getSampleStyleSheet()
    title_text = "" if title is None else str(title)
    story = [_paragraph(escape(title_text), styles["Title"]), Spacer(1, 6 * mm)]

    if isinstance(lines, str) or lines is None:
        lines = [lines]
    for line in lines:
        line_text = "" if line is None else str(line)
        story.append(_paragraph(escape(line_text), styles["BodyText"]))

    document.build(story)
    content = buffer.getvalue()

    if output_path is None:
        return content

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return str(path)
