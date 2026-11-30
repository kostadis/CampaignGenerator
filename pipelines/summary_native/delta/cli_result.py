"""One machine-readable contract for every delta leaf."""

from __future__ import annotations

from functools import wraps
import json
import re
import sys

from .errors import EXIT_OK, DeltaRefusal

_CODE = re.compile(r"^([A-Z][A-Z0-9_]+):")
_STATUS = {0: "OK", 1: "REFUSED", 2: "USAGE", 3: "STALE", 4: "PARTIAL", 5: "RECOVERY"}


def emit(args, record: dict, text: str, *, exit_code: int = EXIT_OK) -> int:
    if args.json:
        match = _CODE.match(text) if exit_code else None
        if exit_code:
            record = {**record, "exit_code": exit_code}
        payload = {
            "ok": exit_code == EXIT_OK,
            "code": match.group(1) if match else _STATUS.get(exit_code, "REFUSED"),
            "message": text,
            "data": record,
        } if hasattr(args, "delta_leaf") else record
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    elif text:
        print(text)
    return exit_code


def refuse(args, exc: DeltaRefusal) -> int:
    if args.json:
        legacy = {} if hasattr(args, "delta_leaf") else {"error": exc.message}
        emit(args, legacy, exc.message, exit_code=exc.exit_code)
    print(f"Error: {exc.message}", file=sys.stderr)
    return exc.exit_code


def guarded(fn):
    @wraps(fn)
    def wrapper(args, *extra):
        try:
            return fn(args, *extra)
        except DeltaRefusal as exc:
            return refuse(args, exc)
    return wrapper
