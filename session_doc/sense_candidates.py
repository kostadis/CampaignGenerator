"""Select transcript cues for sense review without making a model call."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import groupby
import re

from campaignlib.vtt import Cue


@dataclass(frozen=True)
class Candidate:
    cue: Cue
    signals: tuple[str, ...]
    suggestions: tuple[str, ...]


_WORD = re.compile(r"[a-z]+(?:['’][a-z]+)?|\d+", re.IGNORECASE)
_SPEAKER = re.compile(r"^\s*(?:<v [^>]+>|[\w .?'’/-]{1,60}:)\s*")
_ABILITY_WORDS = (
    "Str", "Dex", "Con", "Int", "Wis", "Cha",
    "strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma",
)
_ABILITY_WORDS_LOWER = frozenset(word.lower() for word in _ABILITY_WORDS)
_RULE_WORDS = frozenset({
    "ability", "armor", "attack", "bonus", "check", "class", "condition",
    "damage", "dice", "die", "feat", "grapple", "hit", "level", "modifier",
    "restrain", "roll", "rules", "saving", "spell", "throw",
    *_ABILITY_WORDS_LOWER,
})
_FEAT_LEADS = frozenset({"associated", "choose", "choosing", "new", "pick", "specific", "take", "taking"})
_NUMBERS = frozenset({"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"})
_ECHO_ANCHORS = frozenset({
    "additional", "automatic", "double", "extra", "half", "infinite",
    "maximum", "minimum", "unlimited",
})
_LETTER_EQUIVALENTS = str.maketrans("bcdgvz", "pktkfs")


def _tokens(text: str) -> tuple[str, ...]:
    """Ignore voice markup and speaker prefixes while retaining cue identity."""
    spoken = "\n".join(_SPEAKER.sub("", line) for line in text.splitlines())
    spoken = re.sub(r"<[^>]+>", "", spoken)
    return tuple(_WORD.findall(spoken.lower()))


@lru_cache(maxsize=4096)
def _sound_key(word: str) -> str:
    """Approximate an English consonant skeleton for short review candidates."""
    consonants = re.sub(r"[^a-z]|[aeiouy]", "", word.replace("x", "ks"))
    return "".join(letter for letter, _ in groupby(consonants.translate(_LETTER_EQUIVALENTS)))


def _similar(left: str, right: str, minimum: float) -> bool:
    return SequenceMatcher(None, left, right).ratio() >= minimum


def _has_bonus_frame(prior: tuple[str, ...]) -> bool:
    frame = prior[-4:]
    return (
        bool({"minus", "plus"}.intersection(frame))
        and any(word.isdecimal() or word in _NUMBERS for word in frame)
    )


def _vocabulary_matches(
    words: tuple[str, ...],
    nearby: set[str],
    vocabulary: dict[tuple[str, ...], str],
    indexed: dict[str, list[tuple[str, str]]],
) -> set[str]:
    suggestions: set[str] = set()
    domain_count = len(nearby & _RULE_WORDS)
    for offset, word in enumerate(words):
        if len(word) < 3 or (word,) in vocabulary:
            continue
        prior = words[max(0, offset - 4):offset]
        for target, spelling in indexed.get(_sound_key(word), ()):
            if not _similar(word, target, 0.5):
                continue
            if target in _ABILITY_WORDS_LOWER:
                supported = _has_bonus_frame(prior)
            elif target == "feat":
                supported = bool(_FEAT_LEADS.intersection(prior[-2:])) and (
                    "feat" in nearby or domain_count >= 2
                )
            else:
                supported = target in nearby and domain_count >= 2
            if supported:
                suggestions.add(spelling)
    return suggestions


def _phrase_matches(
    words: tuple[str, ...],
    neighbors: list[tuple[str, ...]],
    vocabulary: dict[tuple[str, ...], str],
) -> set[str]:
    suggestions: set[str] = set()
    for size in (2, 3):
        windows = {words[i:i + size] for i in range(len(words) - size + 1)}
        for sentence in neighbors:
            for i in range(len(sentence) - size + 1):
                expected = sentence[i:i + size]
                if expected not in vocabulary or expected in windows:
                    continue
                for observed in windows:
                    if observed in vocabulary:
                        continue
                    changes = [(left, right) for left, right in zip(observed, expected) if left != right]
                    if len(changes) == 1:
                        left, right = changes[0]
                        if left not in _RULE_WORDS and _similar(left, right, 0.65):
                            suggestions.add(vocabulary[expected])
    return suggestions


def _phrase_echoes(words: tuple[str, ...], preceding: list[tuple[str, ...]]) -> set[str]:
    suggestions: set[str] = set()
    current_pairs = {
        (anchor, (first, second))
        for anchor, first, second in zip(words, words[1:], words[2:])
        if anchor in _ECHO_ANCHORS and not _RULE_WORDS.intersection((first, second))
    }
    for sentence in preceding:
        for anchor, first, second in zip(sentence, sentence[1:], sentence[2:]):
            expected = (first, second)
            if not _RULE_WORDS.intersection(expected):
                continue
            for current_anchor, observed in current_pairs:
                if current_anchor == anchor and _similar(" ".join(observed), " ".join(expected), 0.58):
                    suggestions.add(" ".join(expected))
    return suggestions


def discover_candidates(cues: list[Cue], vocabulary: Iterable[str] = ()) -> list[Candidate]:
    """Rank cue suggestions by local evidence, with cue order breaking ties.

    The caller owns transcript scope, model assessment, and the assessment budget.
    Candidates carry original cue text and are provisional until reviewed.
    """
    terms = {
        key: label.strip()
        for label in sorted(set(vocabulary), key=lambda value: (value.casefold(), value))
        if 1 <= len(key := _tokens(label)) <= 3
    }
    terms.update({(label.lower(),): label for label in (*_ABILITY_WORDS, "feat")})
    indexed: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for key, label in terms.items():
        if len(key) == 1 and (sound := _sound_key(key[0])):
            indexed[sound].append((key[0], label))

    tokenized = [_tokens(cue.text) for cue in cues]
    ranked: list[tuple[int, int, Candidate]] = []
    for pos, (cue, words) in enumerate(zip(cues, tokenized)):
        start = max(0, pos - 4)
        neighbors = tokenized[max(0, pos - 3):pos] + tokenized[pos + 1:pos + 4]
        nearby = {word for tokens in [words, *neighbors] for word in tokens}
        signals = {
            "nearby phrase repetition": _phrase_echoes(words, tokenized[start:pos]),
            "nearby vocabulary phrase": _phrase_matches(words, neighbors, terms),
            "rules vocabulary in context": _vocabulary_matches(words, nearby, terms, indexed),
        }
        selected = tuple(name for name, suggestions in signals.items() if suggestions)
        if selected:
            alternatives = tuple(sorted(set().union(*signals.values()), key=lambda value: (value.casefold(), value)))
            weight = sum(3 - index for index, name in enumerate(signals) if name in selected)
            ranked.append((-weight, pos, Candidate(cue, selected, alternatives)))
    return [candidate for _, _, candidate in sorted(ranked)]
