from __future__ import annotations

import re
from pathlib import Path

from loguru import logger


INTRODUCTION_PATTERN = re.compile(
    r"^#\s*(?:(?:\d+|[IVXLCDM]+)\s*\.\s*)?Introduction",
    re.IGNORECASE,
)
MARKDOWN_IMAGE_PATTERN = re.compile(r"^!\[.*?\]\((.*?)\)\s*$")
DIAGRAM_FENCE_PATTERN = re.compile(r"^```diagram\s*$", re.IGNORECASE)
FENCE_END_PATTERN = re.compile(r"^```\s*$")


def post_process_markdown_file(
    input_path: Path,
    output_path: Path,
    enable_image_enhance: bool = True,
) -> str:
    md_text = Path(input_path).read_text(encoding="utf-8")
    processed = post_process_markdown_text(
        md_text,
        enable_image_enhance=enable_image_enhance,
    )
    Path(output_path).write_text(processed, encoding="utf-8")
    return processed


def post_process_markdown_text(md_text: str, enable_image_enhance: bool = True) -> str:
    content = md_text

    for processor in (
        fix_directory_section,
        normalize_titles,
        lambda text: restructure_paper_markdown(
            text, enable_image_enhance=enable_image_enhance
        ),
    ):
        try:
            content = processor(content)
        except Exception as exc:  # pragma: no cover - best effort post-processing
            logger.warning("Markdown post-process stage failed: {}", exc)
    return content


def fix_directory_section(md_text: str) -> str:
    pattern = re.compile(r"(^#\s*目录\s*$\n?)(.*?)(?=^\s*#|\Z)", re.DOTALL | re.MULTILINE)
    match = pattern.search(md_text)
    if not match:
        return md_text

    header = match.group(1)
    raw_body = match.group(2).strip()
    if not raw_body:
        return md_text

    fixed_entries: list[str] = []
    entry_pattern = re.compile(r"([。．…—–-]{6,})\s*(\d+)", re.UNICODE)

    for raw_line in raw_body.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        matches = list(entry_pattern.finditer(line))
        if not matches:
            fixed_entries.append(line)
            continue

        start = 0
        for match_item in matches:
            pos = match_item.start()
            page_num = match_item.group(2).strip()
            title_part = line[start:pos].strip()
            if title_part:
                fixed_entries.append(f"{title_part}{'.' * 20}{page_num}")
            start = match_item.end()

        remaining = line[start:].strip()
        if remaining:
            fixed_entries.append(remaining)

    if not fixed_entries:
        return md_text

    replacement = header + "\n".join(fixed_entries) + "\n"
    return pattern.sub(replacement, md_text, count=1)


class MarkdownTitleProcessor:
    def __init__(self) -> None:
        self.pattern_chinese = re.compile(
            r"^第\s*([一二三四五六七八九十百千万亿零\d]+)\s*(章|部分|条)\s*"
        )
        self.pattern_numeric_inner_space = re.compile(r"^(\d+(?:\.\d+)+)\.\s+(\d+)(?=\D|$)")
        self.pattern_numeric_single_level = re.compile(r"^(\d+\.)(?=[^\s\d])")
        self.pattern_numeric_multi_level = re.compile(r"^(\d+(?:\.\d+){1,2})(?=[^\s\d.])")
        self.pattern_decimal_number = re.compile(r"^\d+\.\d{2,}(?:\s|$)")
        self.pattern_level1 = re.compile(r"^(\d+[\.\、\．]\s*)")
        self.pattern_level2 = re.compile(r"^([★\*]?\d+\.\d+)(?!\.\d)[\s、．.]*")
        self.pattern_third_level = re.compile(r"^\d+\.\d+\.\d+\s*")
        self.pattern_chinese_level1 = re.compile(
            r"^([一二三四五六七八九十百千万亿零]+)[\、\．]\s*"
        )

    def is_third_level(self, level_str: str) -> bool:
        return bool(self.pattern_third_level.match(level_str.strip()))

    def normalize_numeric_prefix(self, text: str) -> str:
        normalized = self.pattern_numeric_inner_space.sub(r"\1.\2", text, count=1)
        normalized = self.pattern_numeric_single_level.sub(r"\1 ", normalized, count=1)
        normalized = self.pattern_numeric_multi_level.sub(r"\1 ", normalized, count=1)
        return normalized

    def process_line(self, line: str) -> str:
        stripped = line.strip()
        cleaned_content = re.sub(r"^#+\s*", "", stripped)
        cleaned_content = self.normalize_numeric_prefix(cleaned_content)

        if self.pattern_decimal_number.match(cleaned_content):
            return line

        if self.is_third_level(cleaned_content):
            return f"### {cleaned_content}\n"

        if self.pattern_chinese.match(cleaned_content):
            return f"# {cleaned_content}\n"

        match_chinese_level1 = self.pattern_chinese_level1.match(cleaned_content)
        if match_chinese_level1:
            level_text = match_chinese_level1.group(1)
            content = cleaned_content[len(match_chinese_level1.group(0)):].lstrip()
            return f"# {level_text} {content}\n"

        match2 = self.pattern_level2.match(cleaned_content)
        if match2:
            level_text = match2.group(1)
            content = cleaned_content[len(match2.group(0)):].lstrip()
            return f"## {level_text} {content}\n"

        match1 = self.pattern_level1.match(cleaned_content)
        if match1:
            level_text = match1.group(1)
            content = cleaned_content[len(match1.group(0)):].lstrip()
            return f"# {level_text}{content}\n"

        return line


def normalize_titles(md_text: str) -> str:
    processor = MarkdownTitleProcessor()
    lines = md_text.splitlines(keepends=True)
    output_lines = []
    in_table = False
    in_fenced_code = False

    for line in lines:
        stripped_line = line.strip()

        if stripped_line.startswith("```"):
            output_lines.append(line)
            in_fenced_code = not in_fenced_code
            continue

        if in_fenced_code:
            output_lines.append(line)
            continue

        if not in_table and re.match(r"^\s*<table\b", stripped_line, re.IGNORECASE):
            output_lines.append(line)
            if not re.search(r"</table>\s*$", stripped_line, re.IGNORECASE):
                in_table = True
            continue

        if in_table:
            output_lines.append(line)
            if re.search(r"</table>\s*$", stripped_line, re.IGNORECASE):
                in_table = False
            continue

        output_lines.append(processor.process_line(line))

    return "".join(output_lines)


def extract_figure_number(text: str | None):
    if not text:
        return None
    pattern = r"(?:Figure|Fig\.?|图)\s*[:：]?\s*([0-9]+(?:[-.][0-9]+)*[a-zA-Z]?)"
    match = re.search(pattern, text, re.IGNORECASE)
    if match:
        return f"Figure {match.group(1).strip()}"
    return None


def extract_table_number(text: str | None):
    if not text:
        return None
    pattern = r"(?:Table|Tbl\.?|Tab\.?|表)\s*[:：]?\s*([0-9]+(?:[-.][0-9]+)*[a-zA-Z]?)"
    match = re.search(pattern, text, re.IGNORECASE)
    if match:
        return f"Table {match.group(1).strip()}"
    return None


def normalize_ref(ref_str: str | None) -> str:
    if not ref_str:
        return ""
    s = ref_str.lower()
    s = s.replace("figure", "fig").replace("fig.", "fig").replace("图", "fig")
    s = s.replace("table", "tab").replace("tbl.", "tab").replace("tab.", "tab").replace("表", "tab")
    return re.sub(r"[^a-z0-9]", "", s)


def is_markdown_image_line(line: str) -> bool:
    return bool(MARKDOWN_IMAGE_PATTERN.match(line.strip()))


def is_html_table_start(line: str) -> bool:
    return line.strip().lower().startswith("<table")


def is_probable_caption_line(line: str) -> bool:
    stripped = line.strip()
    return bool(extract_figure_number(stripped) or extract_table_number(stripped))


def is_block_boundary(line: str) -> bool:
    stripped = line.strip()
    return (
        not stripped
        or stripped.startswith("#")
        or is_markdown_image_line(stripped)
        or is_html_table_start(stripped)
    )


def starts_structured_block(line: str) -> bool:
    stripped = line.strip()
    return (
        stripped.startswith("#")
        or stripped.startswith(">")
        or stripped == "$$"
        or stripped.startswith("```")
        or is_block_placeholder(stripped)
        or is_markdown_image_line(stripped)
        or is_html_table_start(stripped)
    )


def make_block_placeholder(block_type: str, block_id: str) -> str:
    return f"__POST_PROCESS_{block_type.upper()}_{block_id}__"


def is_block_placeholder(line: str) -> bool:
    return line.startswith("__POST_PROCESS_") and line.endswith("__")


def extract_raw_description_from_image_block(block_lines: list[str]) -> str:
    fence_start = None
    fence_end = None
    for idx, line in enumerate(block_lines):
        if DIAGRAM_FENCE_PATTERN.match(line.strip()):
            fence_start = idx
            break

    if fence_start is not None:
        for idx in range(fence_start + 1, len(block_lines)):
            if FENCE_END_PATTERN.match(block_lines[idx].strip()):
                fence_end = idx
                break

    if fence_start is not None and fence_end is not None:
        raw_lines = [line.strip() for line in block_lines[fence_start + 1:fence_end]]
        cleaned = []
        for line in raw_lines:
            if not line:
                continue
            if line.startswith("被提取的信息是"):
                continue
            cleaned.append(line)
        if cleaned:
            return "\n".join(cleaned)

    text_candidates = []
    for line in block_lines[1:]:
        stripped = line.strip()
        if stripped and not stripped.startswith("```") and not is_markdown_image_line(stripped):
            text_candidates.append(stripped)

    if text_candidates:
        return "\n".join(text_candidates)
    return ""


def replace_raw_description_in_image_block(
    block_lines: list[str], enhanced_desc: str
) -> list[str]:
    if not enhanced_desc:
        return block_lines

    new_block = list(block_lines)
    diagram_start = None
    diagram_end = None
    for idx, line in enumerate(new_block):
        if DIAGRAM_FENCE_PATTERN.match(line.strip()):
            diagram_start = idx
            break

    if diagram_start is not None:
        for idx in range(diagram_start + 1, len(new_block)):
            if FENCE_END_PATTERN.match(new_block[idx].strip()):
                diagram_end = idx
                break

    if diagram_start is not None and diagram_end is not None:
        return new_block[:diagram_start + 1] + [enhanced_desc] + new_block[diagram_end:]
    return new_block


def parse_image_block(lines: list[str], start_idx: int):
    if start_idx >= len(lines) or not is_markdown_image_line(lines[start_idx]):
        return [], start_idx + 1, {}

    block = [lines[start_idx]]
    image_path = MARKDOWN_IMAGE_PATTERN.match(lines[start_idx].strip()).group(1)
    original_indices = [start_idx]
    i = start_idx + 1
    caption_text = ""

    while i < len(lines) and not lines[i].strip():
        block.append(lines[i])
        original_indices.append(i)
        i += 1

    if i < len(lines) and is_probable_caption_line(lines[i]):
        caption_text = lines[i].strip()
        block.append(lines[i])
        original_indices.append(i)
        i += 1

    while i < len(lines) and not lines[i].strip():
        block.append(lines[i])
        original_indices.append(i)
        i += 1

    if i < len(lines) and DIAGRAM_FENCE_PATTERN.match(lines[i].strip()):
        block.append(lines[i])
        original_indices.append(i)
        i += 1
        while i < len(lines):
            block.append(lines[i])
            original_indices.append(i)
            if FENCE_END_PATTERN.match(lines[i].strip()):
                i += 1
                break
            i += 1

    content_lines = []
    content_indices = []
    while i < len(lines):
        current = lines[i]
        if is_block_boundary(current):
            break
        content_lines.append(current)
        content_indices.append(i)
        i += 1

    if content_lines:
        block.extend(content_lines)
        original_indices.extend(content_indices)

    metadata = {
        "image_path": image_path,
        "caption_text": caption_text,
        "raw_description": extract_raw_description_from_image_block(block),
        "figure_name": extract_figure_number(caption_text),
        "original_indices": original_indices,
    }
    return block, i, metadata


def parse_html_table_block(lines: list[str], start_idx: int):
    if start_idx >= len(lines) or not is_html_table_start(lines[start_idx]):
        return [], start_idx + 1, {}

    block = []
    original_indices = []
    caption_text = ""
    start_line = start_idx

    if start_idx >= 2 and not lines[start_idx - 1].strip() and extract_table_number(lines[start_idx - 2]):
        start_line = start_idx - 2
    elif start_idx >= 1 and extract_table_number(lines[start_idx - 1]):
        start_line = start_idx - 1

    for idx in range(start_line, start_idx):
        block.append(lines[idx])
        original_indices.append(idx)
        if extract_table_number(lines[idx]):
            caption_text = lines[idx].strip()

    i = start_idx
    while i < len(lines):
        block.append(lines[i])
        original_indices.append(i)
        if lines[i].strip().lower().endswith("</table>"):
            i += 1
            break
        i += 1

    trailing_lines = []
    trailing_indices = []
    while i < len(lines):
        current = lines[i]
        if is_block_boundary(current):
            break
        trailing_lines.append(current)
        trailing_indices.append(i)
        i += 1

    if trailing_lines:
        block.extend(trailing_lines)
        original_indices.extend(trailing_indices)

    metadata = {
        "caption_text": caption_text,
        "table_name": extract_table_number(caption_text),
        "original_indices": original_indices,
    }
    return block, i, metadata


def is_sentence_complete(text: str) -> bool:
    text = text.strip()
    if not text:
        return False
    trailing_quote_pattern = re.compile(r"\s*[)\]）】」』”’\"']+\s*$")
    trailing_parenthetical_pattern = re.compile(r"\s*[（(【\[].*?[)\]）】\]]\s*$")

    while True:
        updated = trailing_quote_pattern.sub("", text)
        if updated == text:
            break

        updated = trailing_parenthetical_pattern.sub("", text)
        if updated != text:
            text = updated.strip()
            continue
        break

    return bool(re.search(r"[.!?…。！？：:]$", text))


def merge_incomplete_paragraphs(clean_lines: list[str]) -> list[str]:
    processed_lines = []
    i = 0

    while i < len(clean_lines):
        line = clean_lines[i].rstrip("\n")

        if line.strip() == "$$":
            processed_lines.append(line)
            i += 1
            while i < len(clean_lines):
                formula_line = clean_lines[i].rstrip("\n")
                processed_lines.append(formula_line)
                i += 1
                if formula_line.strip() == "$$":
                    break
            continue

        if line.startswith("#"):
            processed_lines.append(line)
            i += 1
            continue

        if is_block_placeholder(line):
            processed_lines.append(line)
            i += 1
            continue

        if not line.strip():
            processed_lines.append(line)
            i += 1
            continue

        current_paragraph = []
        while i < len(clean_lines) and clean_lines[i].strip():
            if current_paragraph and starts_structured_block(clean_lines[i]):
                break
            current_paragraph.append(clean_lines[i].rstrip("\n"))
            i += 1

        para_text = "\n".join(current_paragraph)
        if not is_sentence_complete(para_text):
            skipped_blank_lines = []
            while i < len(clean_lines) and not clean_lines[i].strip():
                skipped_blank_lines.append("")
                i += 1

            next_paragraph = []
            if i < len(clean_lines) and not starts_structured_block(clean_lines[i]):
                while i < len(clean_lines) and clean_lines[i].strip():
                    next_paragraph.append(clean_lines[i].rstrip("\n"))
                    i += 1

            if next_paragraph:
                para_text += " " + "\n".join(next_paragraph)
            else:
                processed_lines.append(para_text)
                processed_lines.extend(skipped_blank_lines)
                continue

        processed_lines.append(para_text)

        while i < len(clean_lines) and not clean_lines[i].strip():
            processed_lines.append("")
            i += 1

    return processed_lines


def collect_context(corrected_lines: list[str], paragraph_end_idx: int, max_lines: int = 2) -> str:
    context_lines = []
    i = paragraph_end_idx
    while i >= 0 and len(context_lines) < max_lines:
        if corrected_lines[i].strip():
            context_lines.append(corrected_lines[i].strip())
        i -= 1
    context_lines.reverse()
    return " ".join(context_lines).strip()


def sort_block_ids(block_ids: list[str], block_map: dict, name_key: str) -> list[str]:
    def sort_key(block_id: str):
        name = block_map[block_id].get(name_key) or ""
        return (name == "", normalize_ref(name), block_id)

    return sorted(block_ids, key=sort_key)


def append_block_with_spacing(output_lines: list[str], block_lines: list[str]) -> None:
    if output_lines and output_lines[-1].strip():
        output_lines.append("")
    output_lines.extend(block_lines)


def enhance_description_with_qwen(raw_description: str, context: str) -> str:
    try:
        from langchain_openai import ChatOpenAI
    except Exception as exc:  # pragma: no cover - optional dependency
        logger.warning("Image enhancement dependency unavailable: {}", exc)
        return raw_description

    api_key = "{api-key}"
    base_url = "http://tianzhou-gamma.huawei.com/models/v1"
    llm = ChatOpenAI(
        model="Qwen2.5-72B-Instruct-910B3",
        api_key=api_key,
        base_url=base_url,
        temperature=0.3,
        max_tokens=8096,
    )
    prompt = f"""
你是一位专业的学术论文润色助手。请根据以下上下文，丰富图片的描述，使其更准确、完整、符合学术表达习惯。

原始描述：
{raw_description}

上下文（图片被引用的前两段正文）：
{context}

要求：
1. 可适当补充图中关键信息（如趋势、显著性、相关性等）。
2. 结合上下文的内容，丰富原始描述。
3. 输出仅返回增强后的描述文本，不要加解释或说明。

增强后的描述：
"""
    try:
        response = llm.invoke(prompt).content
        enhanced_text = response.strip()
        if not enhanced_text or len(enhanced_text) < 10:
            return raw_description
        return enhanced_text
    except Exception as exc:  # pragma: no cover - remote service
        logger.warning("Image enhancement failed: {}", exc)
        return raw_description


def enhance_image_block_if_possible(
    block_data: dict,
    context: str,
    enable_image_enhance: bool = True,
) -> None:
    if not enable_image_enhance:
        return

    raw_desc = block_data.get("raw_description") or block_data.get("caption_text", "")
    if not raw_desc:
        return

    enhanced_desc = enhance_description_with_qwen(raw_desc, context or raw_desc)
    if enhanced_desc:
        block_data["content"] = replace_raw_description_in_image_block(
            block_data["content"], enhanced_desc
        )
        block_data["raw_description"] = enhanced_desc


def restructure_paper_markdown(md_text: str, enable_image_enhance: bool = True) -> str:
    lines = md_text.splitlines()
    image_blocks = {}
    table_blocks = {}
    removed_indices = set()
    placeholder_to_block = {}
    placeholder_by_index = {}

    i = 0
    image_count = 0
    while i < len(lines):
        if is_markdown_image_line(lines[i]):
            block, next_i, metadata = parse_image_block(lines, i)
            if block:
                block_id = f"image_{image_count}"
                image_blocks[block_id] = {
                    "block_id": block_id,
                    "content": block,
                    "image_path": metadata.get("image_path", ""),
                    "caption_text": metadata.get("caption_text", ""),
                    "raw_description": metadata.get("raw_description", ""),
                    "figure_name": metadata.get("figure_name"),
                    "original_indices": metadata.get("original_indices", []),
                }
                removed_indices.update(image_blocks[block_id]["original_indices"])
                if not image_blocks[block_id]["figure_name"] and image_blocks[block_id]["original_indices"]:
                    placeholder = make_block_placeholder("image", block_id)
                    placeholder_to_block[placeholder] = ("image", block_id)
                    placeholder_by_index[image_blocks[block_id]["original_indices"][0]] = placeholder
                image_count += 1
            i = next_i
        else:
            i += 1

    i = 0
    table_count = 0
    while i < len(lines):
        if is_html_table_start(lines[i]):
            block, next_i, metadata = parse_html_table_block(lines, i)
            if block:
                block_id = f"table_{table_count}"
                table_blocks[block_id] = {
                    "block_id": block_id,
                    "content": block,
                    "caption_text": metadata.get("caption_text", ""),
                    "table_name": metadata.get("table_name"),
                    "original_indices": metadata.get("original_indices", []),
                }
                removed_indices.update(table_blocks[block_id]["original_indices"])
                if not table_blocks[block_id]["table_name"] and table_blocks[block_id]["original_indices"]:
                    placeholder = make_block_placeholder("table", block_id)
                    placeholder_to_block[placeholder] = ("table", block_id)
                    placeholder_by_index[table_blocks[block_id]["original_indices"][0]] = placeholder
                table_count += 1
            i = next_i
        else:
            i += 1

    clean_lines = []
    for idx, line in enumerate(lines):
        if idx in placeholder_by_index:
            clean_lines.append(placeholder_by_index[idx])
            continue
        if idx in removed_indices:
            continue
        clean_lines.append(line)

    introduction_start_idx = -1
    for idx, line in enumerate(clean_lines):
        if INTRODUCTION_PATTERN.match(line.strip()):
            introduction_start_idx = idx
            break

    if introduction_start_idx == -1:
        corrected_lines = merge_incomplete_paragraphs(clean_lines)
    else:
        corrected_lines = (
            clean_lines[:introduction_start_idx]
            + merge_incomplete_paragraphs(clean_lines[introduction_start_idx:])
        )

    for block_data in image_blocks.values():
        context = block_data.get("caption_text") or block_data.get("figure_name") or ""
        enhance_image_block_if_possible(
            block_data,
            context=context,
            enable_image_enhance=enable_image_enhance,
        )

    output_lines = []
    moved_images = set()
    moved_tables = set()

    for idx, line in enumerate(corrected_lines):
        if line in placeholder_to_block:
            block_type, block_id = placeholder_to_block[line]
            if block_type == "image":
                append_block_with_spacing(output_lines, image_blocks[block_id]["content"])
                moved_images.add(block_id)
            else:
                append_block_with_spacing(output_lines, table_blocks[block_id]["content"])
                moved_tables.add(block_id)
            continue

        output_lines.append(line)

        if idx != len(corrected_lines) - 1 and line != "":
            continue

        start_idx = idx
        while start_idx > 0 and corrected_lines[start_idx - 1] != "":
            start_idx -= 1
        paragraph_text = " ".join(corrected_lines[start_idx:idx + 1])
        normalized_paragraph = normalize_ref(paragraph_text)

        to_insert_images = []
        for block_id, block_data in image_blocks.items():
            figure_name = block_data.get("figure_name")
            if not figure_name or block_id in moved_images:
                continue
            if normalize_ref(figure_name) in normalized_paragraph:
                to_insert_images.append(block_id)

        to_insert_tables = []
        for block_id, block_data in table_blocks.items():
            table_name = block_data.get("table_name")
            if not table_name or block_id in moved_tables:
                continue
            if normalize_ref(table_name) in normalized_paragraph:
                to_insert_tables.append(block_id)

        _ = collect_context(corrected_lines, idx)

        for block_id in sort_block_ids(to_insert_images, image_blocks, "figure_name"):
            append_block_with_spacing(output_lines, image_blocks[block_id]["content"])
            output_lines.append("")
            moved_images.add(block_id)

        for block_id in sort_block_ids(to_insert_tables, table_blocks, "table_name"):
            append_block_with_spacing(output_lines, table_blocks[block_id]["content"])
            output_lines.append("")
            moved_tables.add(block_id)

    unreferenced_images = [block_id for block_id in image_blocks if block_id not in moved_images]
    unreferenced_tables = [block_id for block_id in table_blocks if block_id not in moved_tables]

    if unreferenced_images:
        output_lines.append("<!-- 未被引用或无法定位的图片 -->")
        output_lines.append("")
        for block_id in sort_block_ids(unreferenced_images, image_blocks, "figure_name"):
            append_block_with_spacing(output_lines, image_blocks[block_id]["content"])
            output_lines.append("")
        output_lines.append("")

    if unreferenced_tables:
        output_lines.append("<!-- 未被引用或无法定位的表格 -->")
        output_lines.append("")
        for block_id in sort_block_ids(unreferenced_tables, table_blocks, "table_name"):
            append_block_with_spacing(output_lines, table_blocks[block_id]["content"])
            output_lines.append("")
        output_lines.append("")

    return "\n".join(output_lines)
