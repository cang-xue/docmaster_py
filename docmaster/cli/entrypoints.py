import importlib


def _call_entry(module_name: str, candidates: list[str]) -> None:
    module = importlib.import_module(module_name)
    for name in candidates:
        target = getattr(module, name, None)
        if callable(target):
            target()
            return
    raise RuntimeError(f"No callable entry point found in {module_name}. Tried: {', '.join(candidates)}")


def run_vllm_server() -> None:
    _call_entry(
        "docmaster.cli.vlm_server",
        ["openai_server", "main", "cli"],
    )


def run_fastapi() -> None:
    _call_entry(
        "docmaster.cli.fast_api",
        ["main", "cli", "app"],
    )


def run_gradio() -> None:
    _call_entry(
        "docmaster.cli.gradio_app",
        ["main", "cli", "demo"],
    )
