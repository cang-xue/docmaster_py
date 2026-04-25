from pathlib import Path

from setuptools import Extension, find_packages, setup


ROOT = Path(__file__).resolve().parent
version_ns = {}
exec((ROOT / "docmaster" / "version.py").read_text(encoding="utf-8"), version_ns)


def build_extensions():
    extensions = []
    exclude_from_cython = {
        "docmaster/cli/fast_api.py",
        "docmaster/cli/gradio_app.py",
    }
    for package_root in ("docmaster", "docmaster_vl_utils"):
        root_path = ROOT / package_root
        for path in root_path.rglob("*.py"):
            if path.name == "__init__.py":
                continue
            if path.relative_to(ROOT).as_posix() in exclude_from_cython:
                continue
            module_name = ".".join(path.relative_to(ROOT).with_suffix("").parts)
            extensions.append(
                Extension(
                    module_name,
                    [str(path)],
                )
            )
    return extensions


ext_modules = []
cmdclass = {}
try:
    from Cython.Build import cythonize

    ext_modules = cythonize(
        build_extensions(),
        compiler_directives={"language_level": "3"},
    )
except ImportError:
    # Keep plain-Python installation working even if Cython is not installed.
    pass


setup(
    name="docmaster",
    version=version_ns["__version__"],
    description="docMaster document parsing toolkit",
    packages=find_packages(
        include=[
            "docmaster",
            "docmaster.*",
            "docmaster_vl_utils",
            "docmaster_vl_utils.*",
        ]
    ),
    include_package_data=True,
    package_data={
        "docmaster": ["resources/*.json", "resources/*.html"],
    },
    ext_modules=ext_modules,
    cmdclass=cmdclass,
    entry_points={
        "console_scripts": [
            "docmaster=docmaster.cli.client:main",
            "docmaster-models-download=docmaster.cli.models_download:download_models",
            "docmaster-vllm-server=docmaster.cli.entrypoints:run_vllm_server",
            "docmaster-fastapi=docmaster.cli.entrypoints:run_fastapi",
            "docmaster-gradio=docmaster.cli.entrypoints:run_gradio",
        ]
    },
)
