from typing import Literal
from fastapi import Query
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph
from reportlab.platypus import SimpleDocTemplate
import io
import json
import re
from xml.sax.saxutils import escape
from openpyxl import Workbook
from openpyxl.styles import Alignment
from fastapi import APIRouter, Response

from . import store
from .eda import summarize

router = APIRouter()

def clean(value):
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=True, default=str)
    value = "" if value is None else str(value)
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
    return value if len(value) <= 32000 else value[:31984] + " ...[truncated]"

def report_rows(key, data):
    yield ("Report", "EDA sample; selected field page")
    yield ("PDF note", "Non-ASCII characters are shown as Unicode escapes in PDF.")

    yield ("Dataset", key)
    yield ("Field page (1-based)", data["page"] + 1)
    for name in ("rows", "analyzed", "pages", "limits"):
        yield (name, data.get(name))
    for insight in data.get("insights", []):
        yield ("Insight", insight)
    for field in data.get("fields", []):
        yield ("Field", field.get("name"))
        for name, value in field.items():
            if name != "name":
                yield (name, value)

def excel(pairs):
    output = io.BytesIO()
    book = Workbook()
    sheet = book.active
    sheet.title = "EDA report"
    sheet.column_dimensions["A"].width = 26
    sheet.column_dimensions["B"].width = 90
    for label, value in pairs:
        sheet.append([clean(label), clean(value)])
        for cell in sheet[sheet.max_row]:
            cell.data_type = "s"
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    book.save(output)
    return output.getvalue()

def pdf(pairs):
    output = io.BytesIO()
    doc = SimpleDocTemplate(output)
    style = getSampleStyleSheet()["BodyText"]
    story = []
    for label, value in pairs:
        line = clean(label) + ": " + clean(value)
        line = line.encode("ascii", "backslashreplace").decode()
        for pos in range(0, len(line), 600):
            story.append(Paragraph(escape(line[pos:pos+600]), style))
    doc.build(story)
    return output.getvalue()

@router.get("/api/reports/{key}/{fmt}")
def download(
    key: str, fmt: Literal["pdf", "xlsx"],
    page: int = Query(default=0, ge=0),
):
    with store.engine() as con:
        data = summarize(con, key, page)
    pairs = list(report_rows(key, data))
    if fmt == "pdf":
        content, media = pdf(pairs), "application/pdf"
    else:
        content = excel(pairs)
        media = ("application/vnd.openxmlformats-officedocument."
                 "spreadsheetml.sheet")
    return Response(content, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="eda-report.{fmt}"',
        "Cache-Control": "no-store",
    })
