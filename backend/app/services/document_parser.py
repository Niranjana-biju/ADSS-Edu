from pathlib import Path
from typing import Tuple
from docx import Document
from docx.oxml.text.paragraph import CT_P
from docx.oxml.table import CT_Tbl
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader


class DocumentParseError(Exception):
    """Raised when a PDF or DOCX document cannot be read."""


def _iter_docx_blocks(doc: Document):
    """Yield Paragraph and Table objects in exact document reading order."""
    parent_elm = doc.element.body
    for child in parent_elm.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, doc)
        elif isinstance(child, CT_Tbl):
            yield Table(child, doc)


def _format_docx_table(table: Table) -> str:
    rows_out = []
    for row in table.rows:
        cells = [" ".join(cell.text.split()) for cell in row.cells]
        if any(cells):
            rows_out.append(" | ".join(cells))
    if not rows_out:
        return ""
    return "[TABLE]\n" + "\n".join(rows_out) + "\n[/TABLE]"


def parse_docx(file_path: Path) -> Tuple[str, int]:
    try:
        doc = Document(str(file_path))
    except Exception as exc:
        raise DocumentParseError(f"Unable to read DOCX file: {exc}") from exc

    blocks: list[str] = []

    # Include header/footer text briefly if present in first section
    for section in doc.sections[:1]:
        header_text = "\n".join(p.text.strip() for p in section.header.paragraphs if p.text.strip())
        if header_text:
            blocks.append(f"[HEADER] {header_text}")

    for block in _iter_docx_blocks(doc):
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if not text:
                # Detect horizontal rule/page break separators as visual divider
                xml = block._p.xml
                if 'w:type="page"' in xml or "lastRenderedPageBreak" in xml:
                    blocks.append("\n--- PAGE BREAK ---\n")
                continue
            style_name = (block.style.name or "").lower() if block.style else ""
            if "heading 1" in style_name or "title" in style_name:
                blocks.append(f"\n# {text}")
            elif "heading 2" in style_name:
                blocks.append(f"\n## {text}")
            elif "heading 3" in style_name:
                blocks.append(f"\n### {text}")
            elif "list" in style_name:
                blocks.append(f"- {text}")
            else:
                blocks.append(text)
            if 'w:type="page"' in block._p.xml:
                blocks.append("\n--- PAGE BREAK ---\n")
        elif isinstance(block, Table):
            formatted = _format_docx_table(block)
            if formatted:
                blocks.append(formatted)

    full_text = "\n".join(blocks).strip()
    if not full_text:
        raise DocumentParseError("The DOCX file contains no extractable text.")

    # Approximate page count from explicit page breaks or character length
    explicit_breaks = full_text.count("--- PAGE BREAK ---")
    approx_pages = max(explicit_breaks + 1, max(1, len(full_text) // 2800))
    return full_text, approx_pages


def parse_pdf(file_path: Path) -> Tuple[str, int]:
    try:
        reader = PdfReader(str(file_path))
    except Exception as exc:
        raise DocumentParseError(f"Unable to read PDF file: {exc}") from exc

    if len(reader.pages) == 0:
        raise DocumentParseError("The PDF file has no pages.")

    parts: list[str] = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:
            text = ""
        if text:
            parts.append(f"[Page {idx}]\n{text}")

    full_text = "\n\n".join(parts).strip()
    if not full_text:
        raise DocumentParseError(
            "No extractable text found in the PDF. It may be a scanned image PDF requiring OCR."
        )
    return full_text, len(reader.pages)


def parse_document(file_path: str | Path, file_ext: str) -> Tuple[str, int]:
    path = Path(file_path)
    ext = file_ext.lower()
    if ext == ".docx":
        return parse_docx(path)
    if ext == ".pdf":
        return parse_pdf(path)
    raise DocumentParseError(f"Unsupported file extension: {ext}")
