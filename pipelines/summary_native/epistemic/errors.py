"""Domain error and exit-code definitions for `summary_native epistemic`."""

from __future__ import annotations

from typing import Any

EXIT_OK = 0
EXIT_VIOLATION = 1
EXIT_USAGE = 2
VALID_EXIT_CODES = frozenset({EXIT_OK, EXIT_VIOLATION, EXIT_USAGE})

EPISTEMIC_OK = "OK"

# Exit 1: Continuity violation, kernel failure, or lock tampering/missing locked file.
EPISTEMIC_VIOLATION = "EPISTEMIC_VIOLATION"
EPISTEMIC_LOCK_TAMPERED = "EPISTEMIC_LOCK_TAMPERED"
EPISTEMIC_LOCK_MISSING = "EPISTEMIC_LOCK_MISSING"
EPISTEMIC_KERNEL_FAILED = "EPISTEMIC_KERNEL_FAILED"

# Exit 2: Usage, configuration, vocabulary, schema, or precondition refusal.
EPISTEMIC_TOOLCHAIN_MISSING = "EPISTEMIC_TOOLCHAIN_MISSING"
EPISTEMIC_ALREADY_INITIALIZED = "EPISTEMIC_ALREADY_INITIALIZED"
EPISTEMIC_NOT_INITIALIZED = "EPISTEMIC_NOT_INITIALIZED"
EPISTEMIC_CHAPTER_ALREADY_LOCKED = "EPISTEMIC_CHAPTER_ALREADY_LOCKED"
EPISTEMIC_VOCAB_UNKNOWN = "EPISTEMIC_VOCAB_UNKNOWN"
EPISTEMIC_VOCAB_COLLISION = "EPISTEMIC_VOCAB_COLLISION"
EPISTEMIC_SCHEMA_INVALID = "EPISTEMIC_SCHEMA_INVALID"
EPISTEMIC_CONFIG_ERROR = "EPISTEMIC_CONFIG_ERROR"

DEFAULT_EXIT_BY_CODE: dict[str, int] = {
    EPISTEMIC_OK: EXIT_OK,
    EPISTEMIC_VIOLATION: EXIT_VIOLATION,
    EPISTEMIC_LOCK_TAMPERED: EXIT_VIOLATION,
    EPISTEMIC_LOCK_MISSING: EXIT_VIOLATION,
    EPISTEMIC_KERNEL_FAILED: EXIT_VIOLATION,
    EPISTEMIC_TOOLCHAIN_MISSING: EXIT_USAGE,
    EPISTEMIC_ALREADY_INITIALIZED: EXIT_USAGE,
    EPISTEMIC_NOT_INITIALIZED: EXIT_USAGE,
    EPISTEMIC_CHAPTER_ALREADY_LOCKED: EXIT_USAGE,
    EPISTEMIC_VOCAB_UNKNOWN: EXIT_USAGE,
    EPISTEMIC_VOCAB_COLLISION: EXIT_USAGE,
    EPISTEMIC_SCHEMA_INVALID: EXIT_USAGE,
    EPISTEMIC_CONFIG_ERROR: EXIT_USAGE,
}


class EpistemicError(Exception):
    """Structured domain error carrying stable code, exit status, and details."""

    def __init__(
        self,
        code: str,
        message: str,
        exit_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        resolved_exit = DEFAULT_EXIT_BY_CODE.get(code, EXIT_USAGE) if exit_code is None else exit_code
        if isinstance(resolved_exit, bool) or resolved_exit not in VALID_EXIT_CODES:
            raise ValueError(f"Invalid EpistemicError exit_code {resolved_exit!r}; expected one of {sorted(VALID_EXIT_CODES)}")
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = resolved_exit
        self.details: dict[str, Any] = dict(details) if details is not None else {}
