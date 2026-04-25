from pathlib import Path

from loguru import logger
from magika import ContentTypeLabel, Magika


DEFAULT_LANG = "txt"
PDF_SIG_BYTES = b'%PDF'
magika = Magika()

def guess_language_by_text(code):
    codebytes = code.encode(encoding="utf-8")
    lang = magika.identify_bytes(codebytes).prediction.output.label
    return lang if lang != "unknown" else DEFAULT_LANG


def guess_suffix_by_bytes(file_bytes, file_path=None) -> str:
    suffix = magika.identify_bytes(file_bytes).prediction.output.label
    if file_path and suffix in ["ai", "html"] and Path(file_path).suffix.lower() in [".pdf"] and file_bytes[:4] == PDF_SIG_BYTES:
        suffix = "pdf"
    if file_path and Path(file_path).suffix.lower() == ".docx" and suffix not in ["pdf"]:
        suffix = "docx"
    if file_path and Path(file_path).suffix.lower() == ".pptx" and suffix not in ["pdf"]:
        suffix = "pptx"
    if isinstance(suffix, ContentTypeLabel):
        return str(suffix)
    return suffix


def guess_suffix_by_path(file_path) -> str:
    if not isinstance(file_path, Path):
        file_path = Path(file_path)
    suffix = magika.identify_path(file_path).prediction.output.label
    if suffix in ["ai", "html"] and file_path.suffix.lower() in [".pdf"]:
        try:
            with open(file_path, 'rb') as f:
                if f.read(4) == PDF_SIG_BYTES:
                    suffix = "pdf"
        except Exception as e:
            logger.warning(f"Failed to read file {file_path} for PDF signature check: {e}")
    if file_path.suffix.lower() == ".docx" and suffix != "pdf":
        suffix = "docx"
    if file_path.suffix.lower() == ".pptx" and suffix != "pdf":
        suffix = "pptx"
    if isinstance(suffix, ContentTypeLabel):
        return str(suffix)
    return suffix
