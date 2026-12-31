"""Advisory closed-schema epistemic continuity ledger backed by Lean 4 verification."""

from __future__ import annotations

from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_ALREADY_INITIALIZED,
    EPISTEMIC_CHAPTER_ALREADY_LOCKED,
    EPISTEMIC_CONFIG_ERROR,
    EPISTEMIC_KERNEL_FAILED,
    EPISTEMIC_LOCK_MISSING,
    EPISTEMIC_LOCK_TAMPERED,
    EPISTEMIC_NOT_INITIALIZED,
    EPISTEMIC_OK,
    EPISTEMIC_SCHEMA_INVALID,
    EPISTEMIC_TOOLCHAIN_MISSING,
    EPISTEMIC_VIOLATION,
    EPISTEMIC_VOCAB_COLLISION,
    EPISTEMIC_VOCAB_UNKNOWN,
    EXIT_OK,
    EXIT_USAGE,
    EXIT_VIOLATION,
    EpistemicError,
)
from pipelines.summary_native.epistemic.models import (
    ChapterRecord,
    EpistemicEvent,
    LockManifest,
    SecretSpec,
    ViolationReport,
    VocabEntry,
    VocabManifest,
)
from pipelines.summary_native.epistemic.service import (
    approve_chapter,
    check_epistemic_ledger,
    init_epistemic_ledger,
    sync_epistemic_vocab,
)

__all__ = [
    "ChapterRecord",
    "EPISTEMIC_ALREADY_INITIALIZED",
    "EPISTEMIC_CHAPTER_ALREADY_LOCKED",
    "EPISTEMIC_CONFIG_ERROR",
    "EPISTEMIC_KERNEL_FAILED",
    "EPISTEMIC_LOCK_MISSING",
    "EPISTEMIC_LOCK_TAMPERED",
    "EPISTEMIC_NOT_INITIALIZED",
    "EPISTEMIC_OK",
    "EPISTEMIC_SCHEMA_INVALID",
    "EPISTEMIC_TOOLCHAIN_MISSING",
    "EPISTEMIC_VIOLATION",
    "EPISTEMIC_VOCAB_COLLISION",
    "EPISTEMIC_VOCAB_UNKNOWN",
    "EXIT_OK",
    "EXIT_USAGE",
    "EXIT_VIOLATION",
    "EpistemicError",
    "EpistemicEvent",
    "LockManifest",
    "SecretSpec",
    "ViolationReport",
    "VocabEntry",
    "VocabManifest",
    "approve_chapter",
    "check_epistemic_ledger",
    "init_epistemic_ledger",
    "sync_epistemic_vocab",
]
