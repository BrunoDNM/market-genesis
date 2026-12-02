"""Optional validation-only loader for the ORIGINAL, archived Rust extension.

This never participates in production engine selection. Set
MG_RUST_REFERENCE_EXTENSION to a compiled pre-migration .so to compare directly.
The task-local reference cache is used when available, with a legacy-venv fallback.
"""

import importlib.util
import os
from pathlib import Path

from src.backends import OcamlOrderBook

_module = None


def original_book_type():
    global _module
    if _module is None:
        root = Path(__file__).resolve().parents[1]
        default = list((root / ".toolchain/reference").glob("*.so"))
        default += list((root / ".venv").glob("lib/python*/site-packages/market_genesis_rust/*.so"))
        path = os.environ.get("MG_RUST_REFERENCE_EXTENSION", str(default[0]) if default else "")
        if not path or not Path(path).is_file():
            raise RuntimeError("Set MG_RUST_REFERENCE_EXTENSION to the original Rust extension")
        spec = importlib.util.spec_from_file_location("market_genesis_rust", path)
        _module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_module)
    return _module.Book


class OriginalRustOrderBook(OcamlOrderBook):
    def _new_native_book(self):
        return original_book_type()()

    def close(self):
        pass
