from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
from pathlib import Path

from loguru import logger
from docmaster.backend.office.office_vlm_bridge import run_mineru_mainline_for_office_pdf
from docmaster.utils.md_post_process import post_process_markdown_text
from docmaster.utils.markdown_table_html import markdown_table_to_html

try:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from pptx.util import Pt
except ImportError:  # pragma: no cover - runtime dependency guard
    Presentation = None
    MSO_SHAPE_TYPE = None
    Pt = None

TABLE_MARKER_WIDTH_THRESHOLD_PT = 327.5


def _ensure_pptx_dependency() -> None:
    if Presentation is None:
        raise ImportError(
            "PPTX parsing requires python-pptx. Install it with `pip install python-pptx`."
        )


def _ensure_soffice() -> str:
    soffice = shutil.which("soffice")
    if not soffice:
        raise RuntimeError(
            "PPTX parsing requires LibreOffice `soffice` in PATH."
        )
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

def _add_table_marker_to_slide(slide, slide_idx: int, tables_info: list[dict]) -> None:
    for shape in slide.shapes:
        if not shape.has_table:
            continue

        table_idx = len(tables_info)
        marker_text = f"MARKER|TYPE=TABLE|ID=table{table_idx}|slide{slide_idx}"
        tables_info.append(
            {
                "slide_idx": slide_idx,
                "table_idx": table_idx,
                "shape_id": shape.shape_id,
            }
        )

        left = shape.left
        top = shape.top
        width = shape.width
        height = shape.height

        if width.pt < TABLE_MARKER_WIDTH_THRESHOLD_PT:
            logger.info(
                "Skip PPTX table marker for table {} on slide {} because width {}pt < {}pt",
                table_idx,
                slide_idx,
                width.pt,
                TABLE_MARKER_WIDTH_THRESHOLD_PT,
            )
            continue

        text_box = slide.shapes.add_textbox(left, top, width, height)
        text_frame = text_box.text_frame
        text_frame.clear()
        paragraph = text_frame.add_paragraph()
        paragraph.text = marker_text
        paragraph.font.size = Pt(20)
        paragraph.font.name = "Arial"
        paragraph.alignment = 1

        shape_element = shape._element
        parent = shape_element.getparent()
        parent.remove(shape_element)


def process_pptx_to_pdf(input_pptx_path: Path, processed_pptx_path: Path, output_pdf_path: Path) -> Path:
    _ensure_pptx_dependency()
    soffice = _ensure_soffice()

    prs = Presentation(input_pptx_path)
    tables_info: list[dict] = []
    for slide_idx, slide in enumerate(prs.slides):
        _add_table_marker_to_slide(slide, slide_idx, tables_info)

    processed_pptx_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(processed_pptx_path)

    subprocess.run(
        [
            soffice,
            "--headless",
            "--convert-to",
            "pdf",
            str(processed_pptx_path),
            "--outdir",
            str(output_pdf_path.parent),
        ],
        check=True,
    )
    return output_pdf_path

def _is_table_shape(shape) -> bool:
    return MSO_SHAPE_TYPE is not None and shape.shape_type == MSO_SHAPE_TYPE.TABLE


def extract_pptx_tables_to_txt(input_pptx_path: Path, output_root: Path) -> Path:
    _ensure_pptx_dependency()
    output_folder = output_root / input_pptx_path.stem
    output_folder.mkdir(parents=True, exist_ok=True)

    prs = Presentation(input_pptx_path)
    table_counter = 0

    for slide_idx, slide in enumerate(prs.slides):
        for shape in slide.shapes:
            if not _is_table_shape(shape):
                continue
            table = shape.table
            txt_path = output_folder / f"table_{table_counter}_slide_{slide_idx}.txt"
            table_counter += 1

            cell_content_map: dict[tuple[int, int], str] = {}
            rows, cols = len(table.rows), len(table.columns)
            for i in range(rows):
                for j in range(cols):
                    cell_content_map[(i, j)] = " "

            for i, row in enumerate(table.rows):
                for j, cell in enumerate(row.cells):
                    if hasattr(cell, "is_merge_origin") and cell.is_merge_origin:
                        span_height = cell.span_height
                        span_width = cell.span_width
                        end_row = i + span_height - 1
                        end_col = j + span_width - 1

                        text = ""
                        for para in cell.text_frame.paragraphs:
                            raw_text = para.text.strip()
                            if raw_text:
                                text += raw_text + " "
                        text = text.strip() or " "

                        for r in range(i, end_row + 1):
                            for c in range(j, end_col + 1):
                                cell_content_map[(r, c)] = text

            for i, row in enumerate(table.rows):
                for j, cell in enumerate(row.cells):
                    if cell_content_map.get((i, j), " ") != " ":
                        continue
                    text = ""
                    for para in cell.text_frame.paragraphs:
                        raw_text = para.text.strip()
                        if raw_text:
                            text += raw_text + " "
                    text = text.strip() or " "
                    text = text.replace(chr(8722), "-")
                    text = text.replace(chr(8211), "-")
                    text = text.replace(chr(8212), "-")
                    cell_content_map[(i, j)] = " ".join(text.split())

            with open(txt_path, "w", encoding="utf-8") as file_obj:
                for i in range(rows):
                    row_parts = []
                    for j in range(cols):
                        content = cell_content_map.get((i, j), " ")
                        row_parts.append(content)
                    file_obj.write(" | " + " | ".join(row_parts) + " | \n")

    return output_folder


def replace_table_markers_in_md(md_dir: Path, txt_folder_path: Path, output_path: Path) -> Path:
    md_file_path = md_dir / f"{md_dir.name}.md"
    if not md_file_path.exists():
        candidates = list(md_dir.glob("*.md"))
        if not candidates:
            raise FileNotFoundError(f"No markdown file found in {md_dir}")
        md_file_path = next((path for path in candidates if path.name == "ocr_output.md"), candidates[0])

    content = md_file_path.read_text(encoding="utf-8")
    formula_marker_pattern = re.compile(
        r"\$\$\s*([A-Z\s|=0-9a-z]+)\s*\$\$",
        re.IGNORECASE | re.DOTALL,
    )

    def normalize_formula_wrapped_marker(match: re.Match[str]) -> str:
        raw_text = match.group(1)
        collapsed = re.sub(r"\s+", "", raw_text)
        if re.fullmatch(r"MARKER\|TYPE=TABLE\|ID=table\d+\|slide\d+", collapsed, re.IGNORECASE):
            return collapsed
        return match.group(0)

    content = formula_marker_pattern.sub(normalize_formula_wrapped_marker, content)
    pattern = re.compile(r"MARKER\|TYPE=TABLE\|ID=table(\d+)\|slide(\d+)", re.IGNORECASE)
    new_content = content
    offset = 0

    for match in pattern.finditer(content):
        table_idx = match.group(1)
        slide_idx = match.group(2)
        txt_file_path = txt_folder_path / f"table_{table_idx}_slide_{slide_idx}.txt"
        if not txt_file_path.exists():
            logger.warning("Missing PPTX table file {}", txt_file_path)
            continue

        table_md = txt_file_path.read_text(encoding="utf-8").strip()
        if not table_md:
            logger.warning("Empty PPTX table file {}", txt_file_path)
            continue

        replacement_text = markdown_table_to_html(table_md).rstrip()
        start_pos = match.start() + offset
        end_pos = match.end() + offset
        new_content = new_content[:start_pos] + replacement_text + new_content[end_pos:]
        offset += len(replacement_text) - len(match.group(0))

    output_path.write_text(new_content, encoding="utf-8")
    return output_path


def clean_md_file(input_path: Path, output_path: Path) -> Path:
    lines = input_path.read_text(encoding="utf-8").splitlines(keepends=True)
    pattern = re.compile(r"^TABLE:\s*!\[.*\]\(images/[^)]+\.(?:jpg|png)\)")
    cleaned_lines = [line for line in lines if not pattern.match(line.strip())]
    output_path.write_text("".join(cleaned_lines), encoding="utf-8")
    return output_path

def parse_pptx_to_markdown(
    pptx_path: Path,
    output_dir: Path,
    base_url: str | None = None,
    enable_md_post_process: bool = True,
    enable_post_process_image_enhance: bool = True,
    backend: str | None = None,
    formula_enable: bool = True,
    table_enable: bool = True,
    image_description_backend: str | None = None,
    not_extract_list: str | list[str] | None = None,
) -> dict:
    _ensure_pptx_dependency()
    _ensure_soffice()

    pptx_path = Path(pptx_path)
    output_dir = Path(output_dir)
    doc_name = pptx_path.stem
    parse_method = "office_pptx"

    local_md_dir = output_dir / doc_name / parse_method
    local_image_dir = local_md_dir / "images"
    intermediate_dir = local_md_dir / "intermediate"
    local_md_dir.mkdir(parents=True, exist_ok=True)
    local_image_dir.mkdir(parents=True, exist_ok=True)
    intermediate_dir.mkdir(parents=True, exist_ok=True)

    processed_pptx_path = intermediate_dir / "processed.pptx"
    pdf_path = intermediate_dir / "processed.pdf"
    parse_result_root = intermediate_dir / "parse_result"
    pptx_table_txt_root = intermediate_dir / "pptx_table_txt"
    process_pptx_to_pdf(pptx_path, processed_pptx_path, pdf_path)
    bridge_result = run_mineru_mainline_for_office_pdf(
        pdf_path,
        parse_result_root,
        backend=backend,
        server_url=base_url,
        image_description_backend=image_description_backend,
        not_extract_list=not_extract_list,
        formula_enable=formula_enable,
        table_enable=table_enable,
    )
    parse_result_dir = Path(bridge_result["result_dir"])
    txt_folder_path = extract_pptx_tables_to_txt(pptx_path, pptx_table_txt_root)

    marker_md_path = intermediate_dir / f"{doc_name}_with_tables.md"
    replace_table_markers_in_md(parse_result_dir, txt_folder_path, marker_md_path)

    clean_md_path = intermediate_dir / f"{doc_name}_clean.md"
    clean_md_file(marker_md_path, clean_md_path)

    final_md_path = local_md_dir / f"{doc_name}.md"
    md_content = clean_md_path.read_text(encoding="utf-8")
    final_md_path.write_text(md_content, encoding="utf-8")
    post_processed_md_path = local_md_dir / f"{doc_name}_post_processed.md"
    post_processed_md_content = None
    if enable_md_post_process:
        post_processed_md_content = post_process_markdown_text(
            md_content,
            enable_image_enhance=enable_post_process_image_enhance,
        )
        post_processed_md_path.write_text(post_processed_md_content, encoding="utf-8")

    parse_images_dir = parse_result_dir / "images"
    if parse_images_dir.exists():
        for image_file in parse_images_dir.iterdir():
            if image_file.is_file():
                target = local_image_dir / image_file.name
                if not target.exists():
                    shutil.copy2(image_file, target)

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
