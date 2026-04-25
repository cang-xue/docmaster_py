from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path

from loguru import logger
from docmaster.utils.md_post_process import post_process_markdown_text
from docmaster.utils.markdown_table_html import markdown_table_to_html

try:
    from docx import Document
    from docx.document import Document as DocxDocument
    from docx.parts.image import ImagePart
    from docx.oxml.ns import qn
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table, _Cell
    from docx.text.paragraph import Paragraph
except ImportError:  # pragma: no cover - runtime dependency guard
    Document = None
    DocxDocument = None
    ImagePart = None
    qn = None
    CT_Tbl = None
    CT_P = None
    Table = None
    _Cell = None
    Paragraph = None

from PIL import Image


def _ensure_docx_dependency() -> None:
    if Document is None:
        raise ImportError(
            "DOCX parsing requires python-docx. Install it with `pip install python-docx`."
        )


def iter_block_items(parent):
    if DocxDocument is not None and isinstance(parent, DocxDocument):
        parent_elm = parent.element.body
    elif _Cell is not None and isinstance(parent, _Cell):
        parent_elm = parent._tc
    else:
        raise ValueError("Unsupported DOCX container")

    for child in parent_elm.iterchildren():
        if CT_P is not None and isinstance(child, CT_P):
            yield Paragraph(child, parent)
        elif CT_Tbl is not None and isinstance(child, CT_Tbl):
            yield Table(child, parent)


def table_to_md(table: Table) -> str:
    if not table.rows:
        return ""

    rows = []
    for row in table.rows:
        cells = []
        for cell in row.cells:
            content = ""
            for para in cell.paragraphs:
                text = para.text.strip()
                if text:
                    content += text + " "
            cells.append(content.rstrip())
        rows.append(cells)

    header = "| " + " | ".join(rows[0]) + " |"
    separator = "| " + " | ".join(["---"] * len(rows[0])) + " |"
    body = "\n".join("| " + " | ".join(row) + " |" for row in rows[1:])
    return header + "\n" + separator + ("\n" + body if body else "")


def table_to_html(table: Table) -> str:
    return markdown_table_to_html(table_to_md(table))


def _extract_images_from_paragraph(block: Paragraph, doc, image_dir: Path) -> list[str]:
    image_refs: list[str] = []
    images = block._element.xpath(".//pic:pic")

    for image in images:
        for img_id in image.xpath(".//a:blip/@r:embed"):
            try:
                part = doc.part.related_parts[img_id]
                if ImagePart is not None and isinstance(part, ImagePart):
                    image_blob = getattr(part, "blob", getattr(part, "_blob"))
                    image_obj = Image.open(BytesIO(image_blob))
                    file_hash = hashlib.md5(image_blob).hexdigest()[:16]
                    ext = image_obj.format.lower() if image_obj.format else "jpg"
                    filename = f"{file_hash}.{ext}"
                    image_path = image_dir / filename
                    image_obj.save(image_path, format=ext.upper())
                    image_refs.append(f"![](images/{filename})")
            except Exception as exc:  # pragma: no cover - best effort extraction
                logger.warning(f"Failed to extract DOCX image {img_id}: {exc}")

    return image_refs


def _convert_paragraph_to_markdown(block: Paragraph, doc, image_dir: Path) -> str:
    p_element = block._element
    style_name = getattr(block.style, "name", "")

    outline_level = None
    for attr in p_element.xpath(".//w:pPr/w:outlineLvl"):
        if attr.get(qn("w:val")):
            try:
                outline_level = int(attr.get(qn("w:val")))
            except ValueError:
                outline_level = None
            break

    text = block.text.strip()
    if outline_level is not None:
        if outline_level == 0 and text:
            return f"# {text}"
        if outline_level == 1 and text:
            return f"## {text}"

    if outline_level is None:
        if style_name == "Heading 1" and text:
            return f"# {text}"
        if style_name == "Heading 2" and text:
            return f"## {text}"

    parts: list[str] = []
    if text:
        parts.append(text)
    parts.extend(_extract_images_from_paragraph(block, doc, image_dir))
    return "\n".join(parts)


def _convert_table_to_markdown(block: Table, nested_table_registry: dict[str, int], nested_tables: list[tuple[int, str]]) -> str:
    table_rows = []

    for row in block.rows:
        row_cells = []
        for cell in row.cells:
            cell_content = ""
            nested_table_md = ""

            for child in cell._element.iterchildren():
                if CT_P is not None and isinstance(child, CT_P):
                    para_text = child.text.strip()
                    if para_text:
                        cell_content += para_text + " "
                elif CT_Tbl is not None and isinstance(child, CT_Tbl):
                    nested_table = Table(child, cell)
                    nested_table_md = table_to_md(nested_table)
                    break

            cell_content = cell_content.replace("|", "\\|").strip()
            if nested_table_md:
                table_hash = hashlib.md5(nested_table_md.encode("utf-8")).hexdigest()[:8]
                if table_hash not in nested_table_registry:
                    nested_table_registry[table_hash] = len(nested_tables) + 1
                    nested_tables.append((len(nested_tables) + 1, nested_table_md))
                table_index = nested_table_registry[table_hash]
                if cell_content:
                    cell_content += " "
                cell_content += f"【嵌套表_{table_index}】"

            row_cells.append(cell_content)
        table_rows.append(row_cells)

    if not table_rows:
        return ""

    header = "| " + " | ".join(table_rows[0]) + " |"
    separator = "| " + " | ".join(["---"] * len(table_rows[0])) + " |"
    body = "\n".join("| " + " | ".join(row) + " |" for row in table_rows[1:])
    markdown_table = header + "\n" + separator + ("\n" + body if body else "")
    return markdown_table_to_html(markdown_table)


def _docx_to_markdown(docx_path: Path, image_dir: Path) -> str:
    _ensure_docx_dependency()

    doc = Document(str(docx_path))
    parts: list[str] = []
    nested_tables: list[tuple[int, str]] = []
    nested_table_registry: dict[str, int] = {}

    for block in iter_block_items(doc):
        if Paragraph is not None and isinstance(block, Paragraph):
            md = _convert_paragraph_to_markdown(block, doc, image_dir)
            if md:
                parts.append(md)
        elif Table is not None and isinstance(block, Table):
            md = _convert_table_to_markdown(block, nested_table_registry, nested_tables)
            if md:
                parts.append(md)

    if nested_tables:
        nested_lines = [
            "=" * 60,
            "## 嵌套表格汇总",
            "=" * 60,
        ]
        for idx, md_content in nested_tables:
            nested_lines.append(f"### 【嵌套表_{idx}】")
            nested_lines.append(markdown_table_to_html(md_content))
        parts.append("\n".join(nested_lines))

    return "\n\n".join(part for part in parts if part.strip())


def parse_docx_to_markdown(
    docx_path: Path,
    output_dir: Path,
    enable_md_post_process: bool = True,
    enable_post_process_image_enhance: bool = True,
) -> dict:
    _ensure_docx_dependency()

    docx_path = Path(docx_path)
    output_dir = Path(output_dir)
    doc_name = docx_path.stem
    parse_method = "office_docx"
    local_md_dir = output_dir / doc_name / parse_method
    local_image_dir = local_md_dir / "images"
    local_image_dir.mkdir(parents=True, exist_ok=True)
    local_md_dir.mkdir(parents=True, exist_ok=True)

    md_content = _docx_to_markdown(docx_path, local_image_dir)
    md_path = local_md_dir / f"{doc_name}.md"
    md_path.write_text(md_content, encoding="utf-8")
    post_processed_md_path = local_md_dir / f"{doc_name}_post_processed.md"
    post_processed_md_content = None
    if enable_md_post_process:
        post_processed_md_content = post_process_markdown_text(
            md_content,
            enable_image_enhance=enable_post_process_image_enhance,
        )
        post_processed_md_path.write_text(post_processed_md_content, encoding="utf-8")

    logger.info(f"DOCX output dir is {local_md_dir}")

    return {
        "doc_name": doc_name,
        "parse_method": parse_method,
        "local_md_dir": str(local_md_dir),
        "local_image_dir": str(local_image_dir),
        "md_path": str(md_path),
        "md_content": md_content,
        "post_processed_md_path": str(post_processed_md_path) if enable_md_post_process else None,
        "post_processed_md_content": post_processed_md_content,
    }
