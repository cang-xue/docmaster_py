from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from pathlib import Path

from loguru import logger
from docmaster.backend.office.office_vlm_bridge import run_mineru_mainline_for_office_pdf
from docmaster.utils.markdown_table_html import markdown_table_to_html
from docmaster.utils.md_post_process import post_process_markdown_text

try:
    from docx import Document
    from docx.document import Document as DocxDocument
    from docx.oxml import OxmlElement
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table, _Cell
except ImportError:  # pragma: no cover - runtime dependency guard
    Document = None
    DocxDocument = None
    OxmlElement = None
    CT_Tbl = None
    CT_P = None
    Table = None
    _Cell = None


def _ensure_docx_dependency() -> None:
    if Document is None:
        raise ImportError(
            "DOCX VLM parsing requires python-docx. Install it with `pip install python-docx`."
        )


def _ensure_soffice() -> str:
    soffice = shutil.which("soffice")
    if not soffice:
        raise RuntimeError("DOCX VLM parsing requires LibreOffice `soffice` in PATH.")
    return soffice


def _safe_filename(name: str) -> str:
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        name = name.replace(char, "_")
    return name.strip()


def _ensure_unique_dir(base_path: Path, prefix: str) -> Path:
    dir_name = _safe_filename(prefix)
    path = base_path / dir_name
    counter = 1
    while path.exists():
        path = base_path / f"{dir_name}_{counter}"
        counter += 1
    path.mkdir(parents=True, exist_ok=False)
    return path

def _table_to_md(table: Table) -> str:
    if not table.rows:
        return ""

    rows: list[list[str]] = []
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


def extract_tables_only_to_md(docx_path: Path, output_folder: Path) -> None:
    _ensure_docx_dependency()
    doc = Document(str(docx_path))
    output_folder.mkdir(parents=True, exist_ok=True)

    nested_table_registry: dict[str, int] = {}
    nested_tables: list[tuple[int, str]] = []
    nested_table_counter = 0

    for i, table in enumerate(doc.tables):
        table_id = i + 1
        filepath = output_folder / f"table_{table_id}.md"
        table_md_lines: list[list[str]] = []

        for row in table.rows:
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
                        nested_table_md = _table_to_md(nested_table)
                        break

                cell_content = cell_content.replace("|", "\\|")
                if nested_table_md:
                    table_hash = hashlib.md5(nested_table_md.encode("utf-8")).hexdigest()[:8]
                    if table_hash not in nested_table_registry:
                        nested_table_counter += 1
                        nested_table_registry[table_hash] = nested_table_counter
                        nested_tables.append((nested_table_counter, nested_table_md))
                    table_index = nested_table_registry[table_hash]
                    cell_content += f" 【嵌套表_{table_index}】"

                row_cells.append(cell_content.strip() if cell_content.strip() else "")

            table_md_lines.append(row_cells)

        if table_md_lines:
            header = "| " + " | ".join(table_md_lines[0]) + " |"
            separator = "| " + " | ".join(["---"] * len(table_md_lines[0])) + " |"
            body = "\n".join("| " + " | ".join(row) + " |" for row in table_md_lines[1:])
            filepath.write_text(header + "\n" + separator + ("\n" + body if body else "") + "\n", encoding="utf-8")

    nested_md_path = output_folder / "nested_tables.md"
    nested_lines = [
        "=" * 60,
        "## 嵌套表格汇总（供替换占位符使用）",
        "=" * 60,
        "",
    ]
    for idx, md_content in nested_tables:
        nested_lines.append(f"### 【嵌套表_{idx}】")
        nested_lines.append(md_content)
        nested_lines.append("")
    nested_md_path.write_text("\n".join(nested_lines), encoding="utf-8")


def replace_tables_with_marker_and_save(docx_path: Path, output_docx_path: Path) -> None:
    _ensure_docx_dependency()
    doc = Document(str(docx_path))

    for i in reversed(range(len(doc.tables))):
        table = doc.tables[i]
        table_id = i + 1
        marker_text = f"MARKER|TABLEID{table_id}"
        table_element = table._tbl
        parent = table_element.getparent()

        p = OxmlElement("w:p")
        parent.insert(parent.index(table_element), p)
        run = OxmlElement("w:r")
        text = OxmlElement("w:t")
        text.text = marker_text
        run.append(text)
        p.append(run)
        parent.remove(table_element)

    output_docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_docx_path))


def process_docx_to_pdf(input_docx_path: Path, processed_docx_path: Path, output_pdf_path: Path) -> Path:
    soffice = _ensure_soffice()
    replace_tables_with_marker_and_save(input_docx_path, processed_docx_path)
    subprocess.run(
        [
            soffice,
            "--headless",
            "--convert-to",
            "pdf",
            str(processed_docx_path),
            "--outdir",
            str(output_pdf_path.parent),
        ],
        check=True,
    )
    generated_pdf_path = output_pdf_path.parent / f"{processed_docx_path.stem}.pdf"
    if generated_pdf_path.exists():
        return generated_pdf_path
    if output_pdf_path.exists():
        return output_pdf_path
    raise FileNotFoundError(
        f"LibreOffice conversion finished but no PDF was found at "
        f"{generated_pdf_path} or {output_pdf_path}"
    )

def _select_ocr_md_path(parse_result_dir: Path) -> Path:
    candidates = list(parse_result_dir.rglob("*.md"))
    if not candidates:
        raise FileNotFoundError(f"No markdown file found in {parse_result_dir}")
    return next((path for path in candidates if path.name == "ocr_output.md"), candidates[0])


def replace_placeholders_in_docx_with_tables(
    ocr_md_path: Path,
    table_md_folder: Path,
    output_final_md_path: Path,
) -> Path:
    ocr_content = ocr_md_path.read_text(encoding="utf-8")
    ocr_content = re.sub(r"^\s*#\s*(MARKER\|TABLEID\d+)\s*$", r"\n\1\n", ocr_content, flags=re.MULTILINE)
    pattern = r"MARKER\s*\|\s*TABLEID(\d+)"
    matches = list(re.finditer(pattern, ocr_content))

    final_content = ocr_content
    for match in matches:
        table_id = int(match.group(1))
        placeholder = match.group(0)
        table_file = table_md_folder / f"table_{table_id}.md"
        if not table_file.exists():
            logger.warning("Missing DOCX VLM table file {}", table_file)
            continue
        table_md_content = table_file.read_text(encoding="utf-8").strip()
        replacement = markdown_table_to_html(table_md_content).strip()
        final_content = final_content.replace(placeholder, replacement)

    output_final_md_path.parent.mkdir(parents=True, exist_ok=True)
    output_final_md_path.write_text(final_content, encoding="utf-8")
    return output_final_md_path


def _copy_parse_result_images(parse_result_dir: Path, local_image_dir: Path) -> None:
    for image_dir in parse_result_dir.rglob("images"):
        if not image_dir.is_dir():
            continue
        for image_file in image_dir.iterdir():
            if image_file.is_file():
                target = local_image_dir / image_file.name
                if not target.exists():
                    shutil.copy2(image_file, target)


def parse_docx_to_markdown_vlm(
    docx_path: Path,
    output_dir: Path,
    enable_md_post_process: bool = True,
    enable_post_process_image_enhance: bool = True,
    backend: str | None = None,
    formula_enable: bool = True,
    table_enable: bool = True,
    server_url: str | None = None,
    image_description_backend: str | None = None,
    not_extract_list: str | list[str] | None = None,
) -> dict:
    _ensure_docx_dependency()
    _ensure_soffice()

    docx_path = Path(docx_path)
    output_dir = Path(output_dir)
    doc_name = docx_path.stem
    parse_method = "office_docx"

    local_md_dir = output_dir / doc_name / parse_method
    local_image_dir = local_md_dir / "images"
    intermediate_dir = local_md_dir / "intermediate_vlm"
    table_md_dir = intermediate_dir / "docx_table_md" / doc_name
    local_md_dir.mkdir(parents=True, exist_ok=True)
    local_image_dir.mkdir(parents=True, exist_ok=True)
    intermediate_dir.mkdir(parents=True, exist_ok=True)

    processed_docx_path = intermediate_dir / f"{doc_name}_processed.docx"
    pdf_path = intermediate_dir / f"{doc_name}.pdf"
    parse_result_root = intermediate_dir / "parse_result"
    final_md_path = local_md_dir / f"{doc_name}.md"

    extract_tables_only_to_md(docx_path, table_md_dir)
    pdf_path = process_docx_to_pdf(docx_path, processed_docx_path, pdf_path)
    bridge_result = run_mineru_mainline_for_office_pdf(
        pdf_path,
        parse_result_root,
        backend=backend,
        server_url=server_url,
        image_description_backend=image_description_backend,
        not_extract_list=not_extract_list,
        formula_enable=formula_enable,
        table_enable=table_enable,
    )
    parse_result_dir = Path(bridge_result["result_dir"])
    ocr_md_path = _select_ocr_md_path(parse_result_dir)
    replace_placeholders_in_docx_with_tables(ocr_md_path, table_md_dir, final_md_path)
    _copy_parse_result_images(parse_result_dir, local_image_dir)

    md_content = final_md_path.read_text(encoding="utf-8")
    post_processed_md_path = local_md_dir / f"{doc_name}_post_processed.md"
    post_processed_md_content = None
    if enable_md_post_process:
        post_processed_md_content = post_process_markdown_text(
            md_content,
            enable_image_enhance=enable_post_process_image_enhance,
        )
        post_processed_md_path.write_text(post_processed_md_content, encoding="utf-8")

    logger.info("DOCX VLM output dir is {}", local_md_dir)
    return {
        "doc_name": doc_name,
        "parse_method": parse_method,
        "local_md_dir": str(local_md_dir),
        "local_image_dir": str(local_image_dir),
        "md_path": str(final_md_path),
        "md_content": md_content,
        "post_processed_md_path": str(post_processed_md_path) if enable_md_post_process else None,
        "post_processed_md_content": post_processed_md_content,
    }
