"""Regression tests ensuring Mermaid fenced blocks survive PPTX/DOCX/XLSX OCR."""

import io
from types import SimpleNamespace

import docx
import openpyxl
import pptx
from markitdown import MarkItDown, StreamInfo
from markitdown_ocr._limits import OCRLimits
from markitdown_ocr._ocr_service import LLMVisionOCRService
from openpyxl.drawing.image import Image as XLImage
from PIL import Image

from markitdown_serve.converters import register_mermaid_safe_converters

MERMAID_REPLY = (
    'Flow Overview\n```mermaid\nflowchart TD\n    user_id["Start (1)"] --> next_step["End"]\n```'
)
EXPECTED_FENCE = '```mermaid\nflowchart TD\n    user_id["Start (1)"] --> next_step["End"]\n```'


class _FakeCompletions:
    def create(self, **kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=MERMAID_REPLY))]
        )


class _FakeClient:
    def __init__(self) -> None:
        self.chat = SimpleNamespace(completions=_FakeCompletions())


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), color=(255, 0, 0)).save(buf, format="PNG")
    return buf.getvalue()


def _build_md() -> MarkItDown:
    client = _FakeClient()
    limits = OCRLimits()
    ocr_service = LLMVisionOCRService(client=client, model="mock-vision", ocr_limits=limits)
    md = MarkItDown(
        enable_builtins=True,
        enable_plugins=True,
        llm_client=client,
        llm_model="mock-vision",
    )
    register_mermaid_safe_converters(md, ocr_service, limits)
    return md


def test_pptx_preserves_multiline_mermaid_block() -> None:
    md = _build_md()
    prs = pptx.Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_picture(io.BytesIO(_make_png_bytes()), 100000, 100000)
    buf = io.BytesIO()
    prs.save(buf)
    buf.seek(0)

    out = md.convert_stream(buf, stream_info=StreamInfo(extension=".pptx")).text_content
    assert EXPECTED_FENCE in out


def test_docx_preserves_mermaid_including_repeated_images() -> None:
    md = _build_md()
    png = _make_png_bytes()
    doc = docx.Document()
    doc.add_paragraph("Before")
    doc.add_picture(io.BytesIO(png))
    doc.add_paragraph("Middle")
    doc.add_picture(io.BytesIO(png))
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)

    out = md.convert_stream(buf, stream_info=StreamInfo(extension=".docx")).text_content
    assert out.count(EXPECTED_FENCE) == 2


def test_xlsx_preserves_mermaid_block() -> None:
    md = _build_md()
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Arch"
    ws["A1"] = "Header"
    ws.add_image(XLImage(io.BytesIO(_make_png_bytes())), "A3")
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    out = md.convert_stream(buf, stream_info=StreamInfo(extension=".xlsx")).text_content
    assert EXPECTED_FENCE in out
