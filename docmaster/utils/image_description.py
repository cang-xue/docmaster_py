from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import requests
from loguru import logger


DEFAULT_IMAGE_DESCRIPTION_BASE_URL = "http://tianzhou-gamma.huawei.com/models/v1/chat/completions"
DEFAULT_IMAGE_DESCRIPTION_MODEL = "Qwen2-VL"
DEFAULT_IMAGE_DESCRIPTION_TIMEOUT = 60

PROMPT_TEMPLATES = {
    "coarse": """
请对这张农业论文中的图片进行全面、客观、细节丰富的初步描述。请严格基于图像视觉内容，不添加推测或解释。描述需包含以下所有方面，使用连贯的学术语言，避免使用列表格式：一、整体布局（宏观视角）图像类型：明确判断是框架图、曲线图、显微图像、田间照片、电泳图、热图、散点图、还是其他类型。布局结构：整体呈现为横向、纵向、放射状、分层或模块化布局。主要区域划分：图中是否包含多个功能模块。主线流向：是否存在明显的主干路径。二、元素说明（中观视角）按照图像区域或功能模块逐一描述。三、细节描述（微观视角）文字标注、图形符号、颜色与纹理、连接方式、辅助信息。四、注意事项不推测未在图中明确显示的内容，不解释图外的意义，保持客观、中性、顺序清晰。五、输出格式请以一个自然段输出，不要换行。
""",
    "fine": """
Please provide a comprehensive, objective, and highly detailed initial description of the image as a single continuous paragraph. Strictly base the description on visible content only, without speculation or interpretation. Cover overall layout, element grouping, text labels, visual encodings, connections, auxiliary information, and all clearly visible details. Do not use bullet points or line breaks.
""",
}


def encode_image(image_path: Path) -> str:
    return base64.b64encode(Path(image_path).read_bytes()).decode("utf-8")


def get_image_description(image_base64: str, prompt: str | None = None, mode: str | None = None, **kwargs) -> str | None:
    mode = mode or "coarse"
    system_prompt = prompt or PROMPT_TEMPLATES.get(mode, PROMPT_TEMPLATES["coarse"])
    url = os.getenv("DOCMASTER_IMAGE_DESCRIPTION_BACKEND_BASE_URL", DEFAULT_IMAGE_DESCRIPTION_BASE_URL)
    model = os.getenv("DOCMASTER_IMAGE_DESCRIPTION_BACKEND_MODEL", DEFAULT_IMAGE_DESCRIPTION_MODEL)
    api_key = os.getenv("DOCMASTER_IMAGE_DESCRIPTION_BACKEND_API_KEY", "")

    headers = {"Content-Type": "application/json"}
    if api_key and api_key != "your_api_key_here":
        headers["Authorization"] = f"Bearer {api_key}"

    payload = {
        "messages": [
            {
                "content": [
                    {"type": "text", "text": system_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_base64}"}},
                ],
                "role": "user",
            }
        ],
        "model": model,
        "stream": False,
        "temperature": kwargs.get("temperature", 0.1),
    }

    try:
        response = requests.post(
            url,
            headers=headers,
            data=json.dumps(payload),
            timeout=kwargs.get("timeout", DEFAULT_IMAGE_DESCRIPTION_TIMEOUT),
        )
        response.raise_for_status()
        response_data = response.json()
        return response_data["choices"][0]["message"]["content"].strip()
    except Exception as exc:  # pragma: no cover - best effort description
        logger.warning("Image description backend failed: {}", exc)
        return None
