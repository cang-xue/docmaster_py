# Copyright (c) Opendatalab. All rights reserved.
import os
import sys

import click
from pathlib import Path
from loguru import logger

log_level = os.getenv("DOCMASTER_LOG_LEVEL", "INFO").upper()
logger.remove()  # 移除默认handler
logger.add(sys.stderr, level=log_level)  # 添加新handler

from docmaster.utils.cli_parser import arg_parse
from docmaster.utils.config_reader import get_device
from docmaster.utils.guess_suffix_or_lang import guess_suffix_by_path
from docmaster.utils.model_utils import get_vram
from ..version import __version__
from .common import (
    do_parse,
    do_parse_office_docx,
    do_parse_office_pptx,
    read_fn,
    pdf_suffixes,
    image_suffixes,
    office_suffixes,
)


@click.command(context_settings=dict(ignore_unknown_options=True, allow_extra_args=True))
@click.pass_context
@click.version_option(__version__,
                      '--version',
                      '-v',
                      help='display the version and exit')
@click.option(
    '-p',
    '--path',
    'input_path',
    type=click.Path(exists=True),
    required=True,
    help='local filepath or directory. support pdf, png, jpg, jpeg, docx, pptx files',
)
@click.option(
    '-o',
    '--output',
    'output_dir',
    type=click.Path(),
    required=True,
    help='output local directory',
)
@click.option(
    '-m',
    '--method',
    'method',
    type=click.Choice(['auto', 'txt', 'ocr']),
    help="""\b
    the method for parsing pdf:
      auto: Automatically determine the method based on the file type.
      txt: Use text extraction method.
      ocr: Use OCR method for image-based PDFs.
    Without method specified, 'auto' will be used by default.
    Adapted only for the case where the backend is set to 'pipeline' and 'hybrid-*'.""",
    default='auto',
)
@click.option(
    '-b',
    '--backend',
    'backend',
    type=click.Choice(['pipeline', 'vlm-http-client', 'hybrid-http-client', 'vlm-auto-engine', 'hybrid-auto-engine',]),
    help="""\b
    the backend for parsing pdf:
      pipeline: More general.
      vlm-auto-engine: High accuracy via local computing power.
      vlm-http-client: High accuracy via remote computing power(client suitable for openai-compatible servers).
      hybrid-auto-engine: Next-generation high accuracy solution via local computing power.
      hybrid-http-client: High accuracy but requires a little local computing power(client suitable for openai-compatible servers).
    Without method specified, hybrid-auto-engine will be used by default.""",
    default='hybrid-auto-engine',
)
@click.option(
    '-l',
    '--lang',
    'lang',
    type=click.Choice(['ch', 'ch_server', 'ch_lite', 'en', 'korean', 'japan', 'chinese_cht', 'ta', 'te', 'ka', 'th', 'el',
                       'latin', 'arabic', 'east_slavic', 'cyrillic', 'devanagari']),
    help="""
    Input the languages in the pdf (if known) to improve OCR accuracy.
    Without languages specified, 'ch' will be used by default.
    Adapted only for the case where the backend is set to 'pipeline' and 'hybrid-*'.
    """,
    default='ch',
)
@click.option(
    '-u',
    '--url',
    'server_url',
    type=str,
    help="""
    When the backend is `<vlm/hybrid>-http-client`, you need to specify the server_url, for example:`http://127.0.0.1:30000`
    """,
    default=None,
)
@click.option(
    '-s',
    '--start',
    'start_page_id',
    type=int,
    help='The starting page for PDF parsing, beginning from 0.',
    default=0,
)
@click.option(
    '-e',
    '--end',
    'end_page_id',
    type=int,
    help='The ending page for PDF parsing, beginning from 0.',
    default=None,
)
@click.option(
    '-f',
    '--formula',
    'formula_enable',
    type=bool,
    help='Enable formula parsing. Default is True. ',
    default=True,
)
@click.option(
    '-t',
    '--table',
    'table_enable',
    type=bool,
    help='Enable table parsing. Default is True. ',
    default=True,
)
@click.option(
    '-d',
    '--device',
    'device_mode',
    type=str,
    help="""Device mode for model inference, e.g., "cpu", "cuda", "cuda:0", "npu", "npu:0", "mps".
         Adapted only for the case where the backend is set to "pipeline". """,
    default=None,
)
@click.option(
    '--vram',
    'virtual_vram',
    type=int,
    help='Upper limit of GPU memory occupied by a single process. Adapted only for the case where the backend is set to "pipeline". ',
    default=None,
)
@click.option(
    '--source',
    'model_source',
    type=click.Choice(['huggingface', 'modelscope', 'local']),
    help="""
    The source of the model repository. Default is 'huggingface'.
    """,
    default='huggingface',
)
@click.option(
    '--enable-md-post-process/--disable-md-post-process',
    'enable_md_post_process',
    help='Enable markdown post-processing and generate an extra *_post_processed.md file.',
    default=True,
)
@click.option(
    '--enable-post-process-image-enhance/--disable-post-process-image-enhance',
    'enable_post_process_image_enhance',
    help='Enable image description enhancement during markdown post-processing.',
    default=False,
)
@click.option(
    '--docx-parse-mode',
    'docx_parse_mode',
    type=click.Choice(['no-vlm', 'vlm']),
    help='DOCX parsing mode. Only applies to Word documents.',
    default='no-vlm',
)
@click.option(
    '--image-description-backend',
    'image_description_backend',
    type=click.Choice(['vlm', 'tianzhou']),
    help='Image description backend for PDF/image main pipeline.',
    default='vlm',
)


def main(
        ctx,
        input_path, output_dir, method, backend, lang, server_url,
        start_page_id, end_page_id, formula_enable, table_enable,
        device_mode, virtual_vram, model_source,
        enable_md_post_process, enable_post_process_image_enhance, docx_parse_mode,
        image_description_backend, **kwargs
):

    kwargs.update(arg_parse(ctx))

    if not backend.endswith('-client'):
        def get_device_mode() -> str:
            if device_mode is not None:
                return device_mode
            else:
                return get_device()
        if os.getenv('DOCMASTER_DEVICE_MODE', None) is None:
            os.environ['DOCMASTER_DEVICE_MODE'] = get_device_mode()

        def get_virtual_vram_size() -> int:
            if virtual_vram is not None:
                return virtual_vram
            else:
                return get_vram(get_device_mode())
        if os.getenv('DOCMASTER_VIRTUAL_VRAM_SIZE', None) is None:
            os.environ['DOCMASTER_VIRTUAL_VRAM_SIZE']= str(get_virtual_vram_size())

        if os.getenv('DOCMASTER_MODEL_SOURCE', None) is None:
            os.environ['DOCMASTER_MODEL_SOURCE'] = model_source

    if os.getenv('DOCMASTER_IMAGE_DESCRIPTION_BACKEND', None) is None:
        os.environ['DOCMASTER_IMAGE_DESCRIPTION_BACKEND'] = image_description_backend

    os.makedirs(output_dir, exist_ok=True)

    def parse_doc(path_list: list[Path]):
        try:
            pdf_image_paths = []
            docx_paths = []
            pptx_paths = []

            for path in path_list:
                suffix = guess_suffix_by_path(path)
                if suffix in pdf_suffixes + image_suffixes:
                    pdf_image_paths.append(path)
                elif suffix == "docx":
                    docx_paths.append(path)
                elif suffix == "pptx":
                    pptx_paths.append(path)

            if pdf_image_paths:
                file_name_list = []
                pdf_bytes_list = []
                lang_list = []
                for path in pdf_image_paths:
                    file_name = str(Path(path).stem)
                    pdf_bytes = read_fn(path)
                    file_name_list.append(file_name)
                    pdf_bytes_list.append(pdf_bytes)
                    lang_list.append(lang)

                do_parse(
                    output_dir=output_dir,
                    pdf_file_names=file_name_list,
                    pdf_bytes_list=pdf_bytes_list,
                    p_lang_list=lang_list,
                    backend=backend,
                    parse_method=method,
                    formula_enable=formula_enable,
                    table_enable=table_enable,
                    server_url=server_url,
                    start_page_id=start_page_id,
                    end_page_id=end_page_id,
                    enable_md_post_process=enable_md_post_process,
                    enable_post_process_image_enhance=enable_post_process_image_enhance,
                    **kwargs,
                )

            if docx_paths:
                do_parse_office_docx(
                    output_dir=output_dir,
                    docx_paths=docx_paths,
                    backend=backend,
                    parse_method=method,
                    formula_enable=formula_enable,
                    table_enable=table_enable,
                    server_url=server_url,
                    start_page_id=start_page_id,
                    end_page_id=end_page_id,
                    enable_md_post_process=enable_md_post_process,
                    enable_post_process_image_enhance=enable_post_process_image_enhance,
                    docx_parse_mode=docx_parse_mode,
                    image_description_backend=image_description_backend,
                    **kwargs,
                )

            if pptx_paths:
                do_parse_office_pptx(
                    output_dir=output_dir,
                    pptx_paths=pptx_paths,
                    backend=backend,
                    parse_method=method,
                    formula_enable=formula_enable,
                    table_enable=table_enable,
                    server_url=server_url,
                    start_page_id=start_page_id,
                    end_page_id=end_page_id,
                    enable_md_post_process=enable_md_post_process,
                    enable_post_process_image_enhance=enable_post_process_image_enhance,
                    image_description_backend=image_description_backend,
                    **kwargs,
                )
        except Exception as e:
            logger.exception(e)

    if os.path.isdir(input_path):
        doc_path_list = []
        for doc_path in Path(input_path).glob('*'):
            if guess_suffix_by_path(doc_path) in pdf_suffixes + image_suffixes + office_suffixes:
                doc_path_list.append(doc_path)
        parse_doc(doc_path_list)
    else:
        parse_doc([Path(input_path)])

if __name__ == '__main__':
    main()
