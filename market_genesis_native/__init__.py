"""In-process OCaml Book, preserving the former PyO3 method/JSON contract."""

from __future__ import annotations

import ctypes as C
import hashlib
import json
import operator
from pathlib import Path
import threading
import weakref

_library = None
_loaded_metadata = None
_load_lock = threading.Lock()


def build_metadata():
    if _loaded_metadata is not None:
        return dict(_loaded_metadata)
    path = Path(__file__).with_name("ocaml_build.json")
    result = json.loads(path.read_text()) if path.is_file() else {"abi": 1, "build": "unrecorded"}
    library = path.with_name("libmarket_genesis_ocaml.so")
    if library.is_file():
        digest = hashlib.sha256(library.read_bytes()).hexdigest()
        if result.get("library_sha256", digest) != digest:
            raise RuntimeError("OCaml build metadata is stale; run `make build`")
        result["library_sha256"] = digest
    return result


def _load():
    global _library, _loaded_metadata
    with _load_lock:
        if _library is not None:
            return _library
        path = Path(__file__).with_name("libmarket_genesis_ocaml.so")
        metadata = build_metadata()
        try:
            lib = C.CDLL(str(path))
        except OSError as exc:
            raise RuntimeError("Build the OCaml engine with `make build` before selecting OCaml") from exc
        lib.mg_abi_version.restype = C.c_int
        if lib.mg_abi_version() != 1:
            raise RuntimeError("Unsupported Market Genesis OCaml ABI")
        lib.mg_init.argtypes, lib.mg_init.restype = [], None
        lib.mg_create.argtypes, lib.mg_create.restype = [], C.c_int64
        text = [C.c_char_p, C.c_size_t]
        lib.mg_submit.argtypes = [C.c_int64, *text, *text, C.c_int64, C.c_int64, C.c_int64, C.c_int]
        lib.mg_cancel.argtypes = [C.c_int64, *text, *text, *text, C.c_int64]
        lib.mg_query.argtypes = [C.c_int64, C.c_int, C.c_int64]
        for name in ("mg_submit", "mg_cancel", "mg_query"):
            getattr(lib, name).restype = C.c_void_p
        lib.mg_destroy.argtypes, lib.mg_destroy.restype = [C.c_int64], None
        lib.mg_free.argtypes, lib.mg_free.restype = [C.c_void_p], None
        lib.mg_init()
        _loaded_metadata = metadata
        _library = lib  # Keep runtime loaded for the lifetime of this process.
        return lib


def _text(value):
    if not isinstance(value, str):
        raise TypeError("expected str")
    value = value.encode("utf-8")
    return value, len(value)


def _integer(value, minimum=1, maximum=2**31 - 1, message="invalid order domain"):
    value = operator.index(value)  # PyO3's native API also accepts bool/__index__.
    if not -(2**63) <= value < 2**63:
        raise OverflowError("integer outside signed 64-bit domain")
    if not minimum <= value <= maximum:
        raise ValueError(message)
    return value


class Book:
    """Sequential, thread-safe native matching book with deterministic handles.

    Use spawn for multiprocessing: an initialized OCaml runtime is process-local.
    close() releases history promptly; otherwise weakref.finalize releases it.
    """

    def __init__(self):
        self._lib = _load()
        self._handle = self._lib.mg_create()
        if not self._handle:
            raise MemoryError("OCaml book allocation failed")
        self._finalizer = weakref.finalize(self, self._lib.mg_destroy, self._handle)
        self._lock = threading.RLock()

    def close(self):
        with self._lock:
            self._finalizer()

    def _call(self, function, *args):
        with self._lock:
            if not self._finalizer.alive:
                raise ValueError("closed or unknown book")
            pointer = function(self._handle, *args)
            if not pointer:
                raise MemoryError("Native result allocation failed")
            try:
                result = C.string_at(pointer).decode("utf-8")
            finally:
                self._lib.mg_free(pointer)
            # Successful deltas remain strings to preserve the old native API.
            if result.startswith('{"_error":'):
                raise ValueError(json.loads(result)["_error"])
            return result

    def submit(self, agent, side, price, quantity, timestamp=0, market=False):
        if not isinstance(market, bool):
            raise TypeError("expected bool for market")
        # Rust str::trim follows Unicode White_Space (Python additionally strips
        # U+001C..001F). The public OrderBook adapter retains Python strip semantics.
        whitespace = "\t\n\v\f\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
        agent = agent.strip(whitespace) if isinstance(agent, str) else agent
        return self._submit_validated(
            agent, side, _integer(price), _integer(quantity), _integer(timestamp, 0), market
        )

    def _submit_validated(self, agent, side, price, quantity, timestamp, market):
        # The application adapter has already checked these domain values.
        # The C/OCaml boundary independently enforces the integer/side domain.
        a, s = agent.encode("utf-8"), side.encode("utf-8")
        return self._call(self._lib.mg_submit, a, len(a), s, len(s), price, quantity, timestamp, market)

    def cancel(self, order_id, agent, reason, timestamp=None):
        time = -1 if timestamp is None else _integer(timestamp, 0, message="invalid cancellation timestamp")
        return self._call(self._lib.mg_cancel, *_text(order_id), *_text(agent), *_text(reason), time)

    def quotes(self):
        return tuple(json.loads(self._call(self._lib.mg_query, 0, 0)))

    def depth(self, count):
        count = operator.index(count)
        if not 0 <= count < 2**64:
            raise OverflowError("depth outside unsigned 64-bit domain")
        return self._call(self._lib.mg_query, 1, min(count, 2**31 - 1))

    def check_invariants(self):
        self._call(self._lib.mg_query, 2, 0)

    def allocation_stats(self):
        return json.loads(self._call(self._lib.mg_query, 3, 0))
