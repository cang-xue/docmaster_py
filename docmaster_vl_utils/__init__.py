import importlib
from typing import TYPE_CHECKING

from docmaster_vl_utils.version import __version__

__lazy_attrs__ = {
    "DocMasterClient": (".docmaster_client", "DocMasterClient"),
    "DocMasterSamplingParams": (".docmaster_client", "DocMasterSamplingParams"),
    "DocMasterLogitsProcessor": (
        ".logits_processor.vllm_v1_no_repeat_ngram",
        "VllmV1NoRepeatNGramLogitsProcessor",
    ),
}

if TYPE_CHECKING:
    from .docmaster_client import DocMasterClient, DocMasterSamplingParams
    from .logits_processor.vllm_v1_no_repeat_ngram import (
        VllmV1NoRepeatNGramLogitsProcessor as DocMasterLogitsProcessor,
    )


def __getattr__(name: str):
    if name in __lazy_attrs__:
        module_name, attr_name = __lazy_attrs__[name]
        module = importlib.import_module(module_name, __name__)
        return getattr(module, attr_name)
    raise AttributeError(f"Module '{__name__}' has no attribute '{name}'")


__all__ = [
    "DocMasterClient",
    "DocMasterSamplingParams",
    "DocMasterLogitsProcessor",
    "__version__",
]
