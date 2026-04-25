from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path

from loguru import logger

from docmaster.backend.vlm.vlm_analyze import doc_analyze as vlm_doc_analyze
from docmaster.backend.vlm.vlm_middle_json_mkcontent import union_make as vlm_union_make
from docmaster.data.data_reader_writer import FileBasedDataWriter
from docmaster.utils.engine_utils import get_vlm_engine
from docmaster.utils.enum_class import MakeMode


def _ensure_unique_dir(base_path: Path, prefix: str) -> Path:
    path = base_path / prefix
    counter = 1
    while path.exists():
        path = base_path / f"{prefix}_{counter}"
        counter += 1
    path.mkdir(parents=True, exist_ok=False)
    return path


def _resolve_office_vlm_backend(backend: str | None, server_url: str | None) -> tuple[str, str | None]:
    requested = backend or ("vlm-http-client" if server_url else "vlm-auto-engine")
    if not requested.startswith("vlm-"):
        fallback = "vlm-http-client" if server_url else "vlm-auto-engine"
        logger.info(
            "Office PDF bridge only supports docMaster VLM backends, fallback from {} to {}",
            requested,
            fallback,
        )
        requested = fallback

    resolved_backend = requested[4:]
    resolved_server_url = server_url
    if resolved_backend == "auto-engine":
        resolved_backend = get_vlm_engine(inference_engine="auto", is_async=False)
    if not resolved_backend.endswith("client"):
        resolved_server_url = None
    return resolved_backend, resolved_server_url


@contextmanager
def _temporary_env(updates: dict[str, str | None]):
    previous = {}
    try:
        for key, value in updates.items():
            previous[key] = os.environ.get(key)
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        yield
    finally:
        for key, old_value in previous.items():
            if old_value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old_value


def run_mineru_mainline_for_office_pdf(
    pdf_path: Path,
    output_root: Path,
    backend: str | None = None,
    server_url: str | None = None,
    image_description_backend: str | None = None,
    not_extract_list: str | list[str] | None = None,
    formula_enable: bool = True,
    table_enable: bool = True,
) -> dict:
    pdf_path = Path(pdf_path)
    output_root = Path(output_root)
    result_dir = _ensure_unique_dir(output_root, pdf_path.stem)
    image_dir = result_dir / "images"
    image_dir.mkdir(parents=True, exist_ok=True)

    resolved_backend, resolved_server_url = _resolve_office_vlm_backend(backend, server_url)
    env_updates = {
        "DOCMASTER_VLM_FORMULA_ENABLE": str(formula_enable),
        "DOCMASTER_VLM_TABLE_ENABLE": str(table_enable),
    }
    if image_description_backend:
        env_updates["DOCMASTER_IMAGE_DESCRIPTION_BACKEND"] = image_description_backend

    with _temporary_env(env_updates):
        image_writer = FileBasedDataWriter(str(image_dir))
        middle_json, infer_result = vlm_doc_analyze(
            pdf_path.read_bytes(),
            image_writer=image_writer,
            backend=resolved_backend,
            server_url=resolved_server_url,
            not_extract_list=not_extract_list,
        )

    md_content = vlm_union_make(middle_json["pdf_info"], MakeMode.MM_MD, "images")
    md_path = result_dir / "ocr_output.md"
    md_path.write_text(md_content, encoding="utf-8")

    middle_json_path = result_dir / "middle.json"
    middle_json_path.write_text(json.dumps(middle_json, ensure_ascii=False, indent=2), encoding="utf-8")

    model_json_path = result_dir / "model.json"
    model_json_path.write_text(json.dumps(infer_result, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "result_dir": str(result_dir),
        "md_path": str(md_path),
        "image_dir": str(image_dir),
        "middle_json_path": str(middle_json_path),
        "model_json_path": str(model_json_path),
        "backend": resolved_backend,
    }
