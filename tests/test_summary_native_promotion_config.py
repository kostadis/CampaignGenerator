from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from campaignlib.grounding_config import (
    DEFAULT_CLAIM_CHUNK_CHARS,
    PromotionConfig,
    promotion_config_from_summary_native,
)


def test_missing_promotion_block_has_central_defaults() -> None:
    value = promotion_config_from_summary_native({"extract": {"backend": "claude-code"}})
    assert value.claim_chunk_chars == DEFAULT_CLAIM_CHUNK_CHARS


def test_promotion_block_is_strict_and_does_not_mutate_input() -> None:
    raw = {"promotion": {"claim_chunk_chars": 1234}}
    before = repr(raw)
    assert promotion_config_from_summary_native(raw).claim_chunk_chars == 1234
    assert repr(raw) == before
    with pytest.raises(ValidationError):
        promotion_config_from_summary_native({"promotion": {"chunk_size": 1}})


def test_limits_are_positive() -> None:
    with pytest.raises(ValidationError):
        PromotionConfig(claim_max_tokens=0)
