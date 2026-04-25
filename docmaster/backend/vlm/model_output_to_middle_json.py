import os
import time

import re
import base64
from collections import Counter
from io import BytesIO

import cv2
import numpy as np
from loguru import logger

from docmaster.backend.utils import cross_page_table_merge
from docmaster.backend.vlm.vlm_magic_model import MagicModel
from docmaster.utils.config_reader import get_table_enable, get_llm_aided_config
from docmaster.utils.cut_image import cut_image_and_table
from docmaster.utils.enum_class import ContentType
from docmaster.utils.hash_utils import bytes_md5
from docmaster.utils.image_description import get_image_description
from docmaster.utils.pdf_image_tools import get_crop_img
from docmaster.version import __version__


heading_level_import_success = False
llm_aided_config = get_llm_aided_config()
if llm_aided_config:
    title_aided_config = llm_aided_config.get('title_aided', {})
    if title_aided_config.get('enable', False):
        try:
            from docmaster.utils.llm_aided import llm_aided_title
            from docmaster.backend.pipeline.model_init import AtomModelSingleton
            heading_level_import_success = True
        except Exception as e:
            logger.warning("The heading level feature cannot be used. If you need to use the heading level feature, "
                            "please execute `pip install mineru[core]` to install the required packages.")


def _line_key(line: str) -> str:
    s = (line or "").strip().lower()
    # 压缩多空格
    s = re.sub(r"\s+", " ", s)

    # 去掉常见序号前缀: "1. ", "(1) ", "一、", "① ", "A. "
    s = re.sub(r"^\(?\d+\)?[\.、:\-]\s*", "", s)      # 1. / 1、 / (1) / 1:
    s = re.sub(r"^[①②③④⑤⑥⑦⑧⑨⑩]+\s*", "", s)          # 圈号数字
    s = re.sub(r"^[a-zA-Z][\.\):\-]\s*", "", s)       # A. / a) / B:
    s = re.sub(r"^[一二三四五六七八九十]+[、.\s]+", "", s)  # 中文序号

    return s

def _delete_deplicate_and_repeat_lines(
    text: str | None,
    duplicate_threshold: int = 8,
    keep_repeats: int = 3,
    max_chars: int = 5000,
) -> str:
    text = text or ""
    if not text:
        return ""

    lines = text.splitlines()
    if not lines:
        return ""

    keys = [_line_key(line) for line in lines]
    key_count = Counter(keys)

    kept_count = {}
    normalized_lines = []
    for line, key in zip(lines, keys):
        if not key:  # 空行直接保留
            normalized_lines.append(line)
            continue

        total = key_count[key]
        if total > duplicate_threshold:
            cur = kept_count.get(key, 0)
            if cur < keep_repeats:
                normalized_lines.append(line)
                kept_count[key] = cur + 1
        else:
            normalized_lines.append(line)

    normalized = "\n".join(normalized_lines)
    if len(normalized) > max_chars:
        normalized = normalized[:max_chars]
    return normalized


def _describe_image_with_tianzhou(span: dict, page_pil_img, scale: float) -> str:
    try:
        cropped_img = get_crop_img(span["bbox"], page_pil_img, scale)
        buffer = BytesIO()
        cropped_img.save(buffer, format="PNG")
        image_base64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
        return (get_image_description(image_base64=image_base64, mode="fine", temperature=0.1) or "").strip()
    except Exception as exc:  # pragma: no cover - best effort fallback
        logger.warning("Tianzhou image description failed: {}", exc)
        return ""


def blocks_to_page_info(
    page_blocks,
    image_dict,
    page,
    image_writer,
    page_index,
    skip_image_description: bool = False,
) -> dict:
    """将blocks转换为页面信息"""

    scale = image_dict["scale"]
    # page_pil_img = image_dict["img_pil"]
    page_pil_img = image_dict["img_pil"]
    page_img_md5 = bytes_md5(page_pil_img.tobytes())
    width, height = map(int, page.get_size())

    magic_model = MagicModel(page_blocks, width, height)
    image_blocks = magic_model.get_image_blocks()
    table_blocks = magic_model.get_table_blocks()
    title_blocks = magic_model.get_title_blocks()
    discarded_blocks = magic_model.get_discarded_blocks()
    code_blocks = magic_model.get_code_blocks()
    ref_text_blocks = magic_model.get_ref_text_blocks()
    phonetic_blocks = magic_model.get_phonetic_blocks()
    list_blocks = magic_model.get_list_blocks()
    seal_blocks = magic_model.get_seal_blocks()

    # 如果有标题优化需求，则对title_blocks截图det
    if heading_level_import_success:
        atom_model_manager = AtomModelSingleton()
        ocr_model = atom_model_manager.get_atom_model(
            atom_model_name='ocr',
            ocr_show_log=False,
            det_db_box_thresh=0.3,
            lang='ch_lite'
        )
        for title_block in title_blocks:
            title_pil_img = get_crop_img(title_block['bbox'], page_pil_img, scale)
            title_np_img = np.array(title_pil_img)
            # 给title_pil_img添加上下左右各50像素白边padding
            title_np_img = cv2.copyMakeBorder(
                title_np_img, 50, 50, 50, 50, cv2.BORDER_CONSTANT, value=[255, 255, 255]
            )
            title_img = cv2.cvtColor(title_np_img, cv2.COLOR_RGB2BGR)
            ocr_det_res = ocr_model.ocr(title_img, rec=False)[0]
            if len(ocr_det_res) > 0:
                # 计算所有res的平均高度
                avg_height = np.mean([box[2][1] - box[0][1] for box in ocr_det_res])
                title_block['line_avg_height'] = round(avg_height/scale)

    text_blocks = magic_model.get_text_blocks()
    interline_equation_blocks = magic_model.get_interline_equation_blocks()

    all_spans = magic_model.get_all_spans()
    image_description_backend = os.getenv("DOCMASTER_IMAGE_DESCRIPTION_BACKEND", "vlm").lower()
    # 对image/table/interline_equation的span截图
    for span in all_spans:
        if span["type"] in [ContentType.IMAGE, ContentType.TABLE, ContentType.INTERLINE_EQUATION]:
            span = cut_image_and_table(span, page_pil_img, page_img_md5, page_index, image_writer, scale=scale)
            # 把对image（actually here just diagram) 的识别内容加到middle.json里面
            if span["type"] == ContentType.IMAGE:
                if skip_image_description:
                    span["image_description"] = ""
                elif image_description_backend == "tianzhou":
                    tianzhou_image_description = _describe_image_with_tianzhou(
                        span, page_pil_img, scale
                    )
                    span["image_description"] = _delete_deplicate_and_repeat_lines(
                        tianzhou_image_description
                    )
                else:
                    span["image_description"] = _delete_deplicate_and_repeat_lines(
                        span.get("content")
                    )
                
        if span["type"] in [ContentType.SEAL, ContentType.YINZHANG]:
            span = cut_image_and_table(span, page_pil_img, page_img_md5, page_index, image_writer, scale=scale) 

    page_blocks = []
    page_blocks.extend([
        *image_blocks,
        *table_blocks,
        *code_blocks,
        *ref_text_blocks,
        *phonetic_blocks,
        *title_blocks,
        *text_blocks,
        *interline_equation_blocks,
        *list_blocks,
        *seal_blocks,
    ])
    # 对page_blocks根据index的值进行排序
    page_blocks.sort(key=lambda x: x["index"])

    page_info = {"para_blocks": page_blocks, "discarded_blocks": discarded_blocks, "page_size": [width, height], "page_idx": page_index}
    return page_info


def result_to_middle_json(
    model_output_blocks_list,
    images_list,
    pdf_doc,
    image_writer,
    skip_image_description: bool = False,
):
    middle_json = {"pdf_info": [], "_backend":"vlm", "_version_name": __version__}
    for index, page_blocks in enumerate(model_output_blocks_list):
        page = pdf_doc[index]
        image_dict = images_list[index]
        page_info = blocks_to_page_info(
            page_blocks,
            image_dict,
            page,
            image_writer,
            index,
            skip_image_description=skip_image_description,
        )
        middle_json["pdf_info"].append(page_info)

    """表格跨页合并"""
    table_enable = get_table_enable(os.getenv('DOCMASTER_VLM_TABLE_ENABLE', 'True').lower() == 'true')
    if table_enable:
        cross_page_table_merge(middle_json["pdf_info"])

    """llm优化标题分级"""
    if heading_level_import_success:
        llm_aided_title_start_time = time.time()
        llm_aided_title(middle_json["pdf_info"], title_aided_config)
        logger.info(f'llm aided title time: {round(time.time() - llm_aided_title_start_time, 2)}')

    # 关闭pdf文档
    pdf_doc.close()
    return middle_json
