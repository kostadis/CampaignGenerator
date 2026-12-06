"""Deterministic noise classification primitives for the NPC number and status checks (spec 041).

Loaders for the two reviewed tables, sentence splitting with citation binding, a number/ordinal
tokenizer with label and idiom detection, and the noise-record and accounting value objects.
Deterministic: stdlib plus PyYAML only. This module makes no model call (AST-guarded by
tests/test_summary_native_no_llm.py).
"""
from __future__ import annotations

import re
from functools import lru_cache
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

from . import npc_check, schema

DATA_DIR = Path(__file__).resolve().parent / "data"
ORDINAL_IDIOMS_PATH = DATA_DIR / "ordinal_idioms.yaml"
STATUS_SYNONYMS_PATH = DATA_DIR / "status_synonyms.yaml"

CLASSES = ("label", "idiom", "negated-status", "spelled-number", "synonym", "other-citation")


def legacy_code(noise_class: str) -> str:
    if noise_class not in CLASSES:
        raise ValueError(f"unknown noise class {noise_class!r}")
    return f"noise-{noise_class}"


# ---------------------------------------------------------------- table loaders

def _load_yaml(path: Path):
    try:
        return yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"{path}: cannot load reviewed table: {exc}") from exc


def _check_strings(path: Path, items, what: str) -> tuple[str, ...]:
    if not isinstance(items, list) or not items:
        raise ValueError(f"{path}: {what} must be a non-empty list")
    for s in items:
        if not isinstance(s, str) or not s.strip() or s != s.lower():
            raise ValueError(f"{path}: {what} entries must be non-blank lowercase strings, got {s!r}")
    return tuple(items)


def load_ordinal_idioms(path: Path | None = None) -> tuple[str, ...]:
    p = Path(path) if path is not None else ORDINAL_IDIOMS_PATH
    return _check_strings(p, _load_yaml(p), "ordinal idioms")


@lru_cache(maxsize=1)
def _default_status_synonyms() -> dict[str, tuple[str, ...]]:
    return _read_status_synonyms(STATUS_SYNONYMS_PATH)


def load_status_synonyms(path: Path | None = None) -> dict[str, tuple[str, ...]]:
    if path is None:
        return dict(_default_status_synonyms())
    return _read_status_synonyms(Path(path))


def _read_status_synonyms(path: Path) -> dict[str, tuple[str, ...]]:
    # Local import: npc_verify will import this module for classification, so a module-level
    # import here would become a cycle.
    from .npc_verify import STATUS_WORDS

    p = Path(path)
    data = _load_yaml(p)
    if not isinstance(data, dict):
        raise ValueError(f"{p}: status synonyms must be a mapping")
    if set(data) != set(STATUS_WORDS):
        missing = sorted(set(STATUS_WORDS) - set(data))
        extra = sorted(set(data) - set(STATUS_WORDS))
        raise ValueError(f"{p}: keys must equal STATUS_WORDS exactly (missing {missing}, unexpected {extra})")
    return {k: _check_strings(p, v, f"synonyms for {k!r}") for k, v in data.items()}


# ---------------------------------------------------------------- sentences

@dataclass(frozen=True)
class SentenceClaim:
    line: int
    sentence: str
    claim: str
    citations: tuple[tuple[int, str], ...]
    inherited: bool
    section: str = ""
    position: int = 0


_ABBREVIATIONS = frozenset({"st.", "mr.", "mrs.", "dr.", "vs.", "e.g.", "i.e.", "ch.", "lt.", "capt.",
                            "gen.", "sgt.", "col.", "prof.", "sr.", "jr.", "mt.", "ft.", "no."})
_INITIAL_RE = re.compile(r"[A-Z]\.")
_TRAILING_BRACKET_RE = re.compile(r"\s*\[[^\[\]]*\]")
_LIST_NUMERAL_ONLY_RE = re.compile(r"^\s*(?:[-*]\s+)?\d+$")
_OPENERS = "\"'“‘("


def split_sentences(line: str) -> list[str]:
    """Split one draft line into sentences.

    A boundary is ``[.!?]`` followed by whitespace and an uppercase letter or opening quote. It is
    never inside ``[...]`` or within a direct quote, after a listed abbreviation, or after a leading
    list numeral. A closing quote and any trailing citation stay with the sentence they close.
    """
    out: list[str] = []
    n = len(line)
    start = 0
    depth = 0
    quotes = {match.start(): match.end() for match in npc_check.SPAN_RE.finditer(line)}
    i = 0
    while i < n:
        quote_end = quotes.get(i)
        if quote_end is not None:
            terminal = quote_end - 2
            if depth or line[terminal] not in ".!?":
                i = quote_end
                continue
            # Inspect the quote's final punctuation as a potential sentence break.
            i = terminal
        c = line[i]
        if c == "[":
            depth += 1
        elif c == "]":
            depth = max(0, depth - 1)
        elif c in ".!?" and depth == 0:
            j = i
            while j < n and line[j] in ".!?":
                j += 1
            end = quote_end if quote_end is not None else j
            while True:
                m = _TRAILING_BRACKET_RE.match(line, end)
                if not m:
                    break
                end = m.end()
            k = end
            while k < n and line[k].isspace():
                k += 1
            if k > end and k < n and (line[k].isupper() or line[k] in _OPENERS):
                word_m = re.search(r"(\S+)$", line[start:j])
                raw_word = word_m.group(1).lstrip("([\"'“‘") if word_m else ""
                word = raw_word.lower()
                abbrev = word in _ABBREVIATIONS or _INITIAL_RE.fullmatch(raw_word) is not None
                numeral = line[i] == "." and j == i + 1 and bool(_LIST_NUMERAL_ONLY_RE.match(line[start:i]))
                if not abbrev and not numeral:
                    out.append(line[start:end].strip())
                    start = k
                    i = k
                    continue
            i = quote_end if quote_end is not None else j
            continue
        i += 1
    tail = line[start:].strip()
    if tail:
        out.append(tail)
    return [s for s in out if s]


def _valid_citations(text: str) -> list[tuple[int, str]]:
    seen: list[tuple[int, str]] = []
    for _bracket, cit in npc_check.citation_parts(text):
        if cit[0] >= 0 and cit not in seen:  # grammar-broken brackets are reported elsewhere
            seen.append(cit)
    return seen


def sentence_claims(draft_text: str) -> list[SentenceClaim]:
    claims: list[SentenceClaim] = []
    section = ""
    for lineno, line in enumerate(draft_text.splitlines(), start=1):
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if not line.strip():
            continue
        line_cits = _valid_citations(line)
        for position, sentence in enumerate(split_sentences(line)):
            own = _valid_citations(sentence)
            # The quote verifier checks quoted text. Keep only the surrounding prose
            # for semantic comparisons, and retain the complete sentence for reporting.
            prose = npc_check.SPAN_RE.sub(" ", sentence)
            claim = re.sub(r"[ \t]+", " ", npc_check.BRACKET_RE.sub("", prose)).strip()
            claims.append(SentenceClaim(
                line=lineno, sentence=sentence, claim=claim,
                citations=tuple(own if own else line_cits), inherited=not own,
                section=section, position=position,
            ))
    return claims


# ---------------------------------------------------------------- tokens

@dataclass(frozen=True)
class Token:
    surface: str
    kind: str  # "cardinal" | "ordinal"
    value: int | None
    span: tuple[int, int]
    spelled: bool
    label: bool
    idiom: str | None


_UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
         "seventy": 70, "eighty": 80, "ninety": 90}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
_ORD_UNITS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
              "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12}
_ORD_TENS = {"twentieth": 20, "thirtieth": 30, "fortieth": 40, "fiftieth": 50, "sixtieth": 60,
             "seventieth": 70, "eightieth": 80, "ninetieth": 90, "hundredth": 100}


def _alt(words) -> str:
    return "|".join(sorted(words, key=len, reverse=True))


_NUM_WORD = _alt(list(_UNITS) + list(_TENS) + list(_SCALES))
_SCALE_WORD = _alt(_SCALES)
_ORD_COMPOUND = rf"(?:{_alt(_TENS)})-(?:{_alt(k for k, v in _ORD_UNITS.items() if v <= 9)})"
_ORD_WORD = _alt(list(_ORD_UNITS) + list(_ORD_TENS))

_TOKEN_RE = re.compile(
    r"(?P<grouped>\d{1,3}(?:,\d{3})+)(?!\d)"
    r"|(?P<ordnum>\d+(?:st|nd|rd|th))\b"
    r"|(?P<sceneid>\d{3}\.\d{2})(?!\d)"
    r"|(?P<decimal>\d+\.\d+)"
    r"|(?P<digits>\d+)"
    rf"|\b(?P<ordcomp>{_ORD_COMPOUND})\b"
    rf"|\b(?P<ordword>{_ORD_WORD})\b"
    rf"|\b(?P<spelled>(?:a\s+(?=(?:{_SCALE_WORD})\b))?(?:{_NUM_WORD})"
    rf"(?:(?:[-\s]+|\s+and\s+(?=(?:{_NUM_WORD})\b))(?:{_NUM_WORD}))*)\b",
    re.IGNORECASE,
)

_LABEL_BEFORE_RE = re.compile(
    r"\b(?:chapters?|ch|scenes?|sessions?)\b\.?\s*(?:\d[\d.]*\s*[–—-]\s*)?$", re.IGNORECASE)
_LEADING_LIST_BEFORE_RE = re.compile(r"^\s*(?:[-*]\s+)?$")
# A bare parenthesised chapter reference, "(004)", "(004, 005)", "(004–006)" (#645). Summaries number
# chapters as zero-padded NNN, so the rule is a REQUIRED LEADING ZERO: "(100 gold)", "(12)", "(3 giants)",
# "(1,000)" stay story numbers, and so does a bare "(100)", which is as likely a quantity as chapter 100.
# Cost: a campaign past chapter 099 loses this shortcut for (100)+ and those get checked as numbers
# (a false positive for the GM to see, never a silent pass). The closing paren is required, so "(004 gold)"
# is not a label.
_PAREN_CHAPTER_RE = re.compile(r"\(\s*0\d{2}(?:\s*[,–—-]\s*0\d{2})*\s*\)")
_PADDED_CHAPTER_RANGE_RE = re.compile(r"(?<![\w,])0\d{2}\s*[–—-]\s*0\d{2}(?![\w,])")


def parse_spelled_cardinal(text: str) -> int | None:
    """Value of a spelled cardinal phrase, or None. Never a partial value."""
    words = [w for w in re.split(r"[-\s]+", text.lower().strip()) if w]
    if words and words[0] == "a":
        words[0] = "one"  # only reached for "a hundred/thousand/million"
    if not words:
        return None
    if words == ["zero"]:
        return 0
    total = cur = 0
    prev = None  # unit | teen | tens | hundred | scale | and
    group_hundred = False
    last_scale = None
    for idx, w in enumerate(words):
        if w == "and":
            if prev not in ("hundred", "scale") or idx == len(words) - 1:
                return None
            prev = "and"
        elif w == "zero":
            return None
        elif w in _UNITS:
            v = _UNITS[w]
            if v < 10:
                if prev not in (None, "hundred", "scale", "and", "tens"):
                    return None
                cur += v
                prev = "unit" if prev != "tens" else "tens_unit"
            else:
                if prev not in (None, "hundred", "scale", "and"):
                    return None
                cur += v
                prev = "teen"
        elif w in _TENS:
            if prev not in (None, "hundred", "scale", "and"):
                return None
            cur += _TENS[w]
            prev = "tens"
        elif w == "hundred":
            if prev != "unit" or group_hundred or not 1 <= cur <= 9:
                return None
            cur *= 100
            group_hundred = True
            prev = "hundred"
        elif w in ("thousand", "million"):
            scale = _SCALES[w]
            if prev not in ("unit", "tens_unit", "teen", "tens", "hundred") or cur == 0:
                return None
            if last_scale is not None and last_scale <= scale:
                return None
            total += cur * scale
            cur = 0
            group_hundred = False
            last_scale = scale
            prev = "scale"
        else:
            return None
    if prev == "and":
        return None
    return total + cur


def _ordinal_value(word: str) -> int | None:
    w = word.lower()
    if "-" in w:
        t, u = w.split("-", 1)
        return _TENS[t] + _ORD_UNITS[u]
    return _ORD_UNITS.get(w, _ORD_TENS.get(w))


@lru_cache(maxsize=4)
def _idioms(path: Path) -> tuple[str, ...]:
    return load_ordinal_idioms(path)


_SCENE_WORD_BEFORE_RE = re.compile(r"\bscenes?\b(?:\W+\w+){0,2}\W*$", re.IGNORECASE)


def tokens(claim: str, cited_chapters=()) -> list[Token]:
    """Tokens of one claim. ``NNN.SS`` is a scene label only beside the word "scene" or when NNN is a
    chapter the sentence cites; otherwise it is a decimal compared by surface (e.g. 120.50 gold)."""
    cited_chapters = frozenset(cited_chapters)
    low = claim.lower()
    idiom_spans = [
        (m.start(), m.end(), phrase)
        for phrase in _idioms(ORDINAL_IDIOMS_PATH)
        for m in re.finditer(rf"(?<![\w-]){re.escape(phrase)}(?!\w)", low)
    ]
    chapter_spans = [match.span() for pattern in (_PAREN_CHAPTER_RE, _PADDED_CHAPTER_RANGE_RE)
                     for match in pattern.finditer(claim)]
    out: list[Token] = []
    for m in _TOKEN_RE.finditer(claim):
        group = m.lastgroup
        surface = m.group(0)
        span = (m.start(), m.end())
        kind, value, spelled = "cardinal", None, False
        if group == "grouped":
            value = int(surface.replace(",", ""))
        elif group == "digits":
            value = int(surface)
        elif group == "ordnum":
            kind, value = "ordinal", int(re.match(r"\d+", surface).group(0))
        elif group in ("ordword", "ordcomp"):
            kind, value, spelled = "ordinal", _ordinal_value(surface), True
        elif group == "spelled":
            spelled, value = True, parse_spelled_cardinal(surface)
        # sceneid / decimal: value stays None, compared by surface

        before = claim[:span[0]]
        after = claim[span[1]:span[1] + 2]
        numeric = kind == "cardinal" and not spelled
        scene_label = group == "sceneid" and (
            _SCENE_WORD_BEFORE_RE.search(before) is not None
            or int(surface[:3]) in cited_chapters)
        label = scene_label or (numeric and (
            _LABEL_BEFORE_RE.search(before) is not None
            or (group == "digits" and len(surface) == 3
                and any(s <= span[0] and span[1] <= e for s, e in chapter_spans))
            or (group == "digits" and _LEADING_LIST_BEFORE_RE.match(before) is not None
                and len(after) == 2 and after[0] in ".)" and after[1].isspace())
        ))
        idiom = None
        if kind == "ordinal":
            idiom = next((p for s, e, p in idiom_spans if s <= span[0] and span[1] <= e), None)
        out.append(Token(surface, kind, value, span, spelled, label, idiom))
    return out


# ---------------------------------------------------------------- records and accounting

@dataclass(frozen=True)
class NoiseRecord:
    check: str
    noise_class: str
    line: int
    token: str
    sentence: str
    cited_scenes: tuple[str, ...]
    resolved_by: str
    excerpt: str = ""

    def __post_init__(self):
        if self.check not in ("number", "status"):
            raise ValueError(f"unknown check {self.check!r}")
        if self.noise_class not in CLASSES:
            raise ValueError(f"unknown noise class {self.noise_class!r}")

    @property
    def legacy_code(self) -> str:
        return legacy_code(self.noise_class)

    def to_dict(self) -> dict:
        return {"check": self.check, "noise_class": self.noise_class, "line": self.line,
                "token": self.token, "sentence": self.sentence,
                "cited_scenes": list(self.cited_scenes), "resolved_by": self.resolved_by,
                **({"excerpt": self.excerpt} if self.excerpt else {})}

    @classmethod
    def from_dict(cls, d: dict) -> "NoiseRecord":
        return cls(check=d["check"], noise_class=d["noise_class"], line=int(d["line"]),
                   token=d["token"], sentence=d["sentence"],
                   cited_scenes=tuple(d.get("cited_scenes", ())), resolved_by=d["resolved_by"], excerpt=d.get("excerpt", ""))


@dataclass(frozen=True)
class CheckAccounting:
    examined: int = 0
    supported: int = 0
    noise: dict = field(default_factory=dict)
    findings: int = 0

    def __post_init__(self):
        unknown = set(self.noise) - set(CLASSES)
        if unknown:
            raise ValueError(f"unknown noise classes {sorted(unknown)}")
        object.__setattr__(self, "noise", {c: int(self.noise.get(c, 0)) for c in CLASSES})

    def check(self) -> None:
        total = self.supported + sum(self.noise.values()) + self.findings
        if self.examined != total:
            raise AssertionError(
                f"accounting does not partition: examined {self.examined} != supported "
                f"{self.supported} + noise {sum(self.noise.values())} + findings {self.findings}")

    def to_dict(self) -> dict:
        return {"examined": self.examined, "supported": self.supported,
                "noise": dict(self.noise), "findings": self.findings}

    @classmethod
    def from_dict(cls, d: dict) -> "CheckAccounting":
        return cls(examined=int(d.get("examined", 0)), supported=int(d.get("supported", 0)),
                   noise=dict(d.get("noise", {})), findings=int(d.get("findings", 0)))


# ---------------------------------------------------------------- number classification

def scene_name(citation: tuple[int, str]) -> str:
    return f"ch {citation[0]:03d} / {citation[1]}"


def is_bare_one(token: Token) -> bool:
    """Draft-side bare "one" is a pronoun or determiner far more often than a count (R3a)."""
    return token.kind == "cardinal" and token.spelled and token.surface.casefold() == "one"


def token_key(token: Token) -> tuple:
    """Comparison key: (kind, value) when the value is known, else the case-folded surface."""
    if token.value is not None:
        return ("v", token.kind, token.value)
    return ("s", token.kind, token.surface.casefold())


_REFERENT_WORD = r"[A-Za-z][\w-]*"
_REFERENT_RE = re.compile(rf"^[\s*_'’]*(?:[A-Z][\w’'-]+['’]s\s+)?({_REFERENT_WORD}(?: +{_REFERENT_WORD})*)")
_REFERENT_STOP = frozenset(
    "a an and are did had has have is of or remain remained remaining said says that the them then "
    "there to was were will would".split()
)
_REFERENT_EQUIVALENTS = {"gp": "gold", "men": "man"}
_REFERENT_MODIFIERS = frozenset(
    "adult ancient black blue brass bronze brown copper crystal dark empty gold golden gray green grey "
    "iron large little magical new old orange prismatic purple red small silver stone tall tiny white wooden "
    "yellow young".split()
)


def _referent(text: str, token: Token) -> str:
    """Extract an explicit counted noun from the words immediately following a number."""
    match = _REFERENT_RE.match(text[token.span[1]:])
    if match is None:
        return ""
    words = match.group(1).casefold().split()
    if words[:2] in (["gold", "piece"], ["gold", "pieces"]):
        return "gold"
    word = words[0]
    for following in words[1:]:
        if word not in _REFERENT_MODIFIERS or following in _REFERENT_STOP:
            break
        word = following
    if word in _REFERENT_STOP:
        return ""
    word = _REFERENT_EQUIVALENTS.get(word, word)
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith(("ss", "us")):
        return word[:-1]
    return word


_COUNT_CLAUSE_SPLIT_RE = re.compile(
    r";|\s[—–]\s|,?\s+(?:but|while|whereas|though|although)\s+|,\s*however\b|,\s*yet\s+",
    re.IGNORECASE,
)
_COUNT_LEADING_SUBORD_RE = re.compile(r"^\s*(?:although|though|while|whereas)\b", re.IGNORECASE)
_COUNT_AND_SPLIT_RE = re.compile(r",?\s+and\s+")
_COUNT_AND_RIGHT_RE = re.compile(
    r"^(?:(?:(?:The|A|An)\s+)?[A-Z][\w'’-]*(?:\s+[A-Z][\w'’-]*)*|(?:he|she|they|it))\s+(?P<after>[a-z][\w'’-]*)"
)
_COUNT_COMMA_AND_NP_RE = re.compile(r"^(?:a|an|the)\s+[a-z]", re.IGNORECASE)
_COUNT_NAME_CONNECTORS = frozenset({"and", "or", "of", "the", "de", "la", "van", "von", "da", "del", "al", "nor"})
_COUNT_PHRASE_CONNECTORS = frozenset({"of", "the", "de", "la", "van", "von", "da", "del", "al"})
_COUNT_NEGATION_PREFIX_RE = re.compile(
    r"\b(?:never|not|no|none|nobody|neither|nor|without|cannot|can['’]t|won['’]t|wouldn['’]t|couldn['’]t|"
    r"shouldn['’]t|didn['’]t|doesn['’]t|don['’]t|isn['’]t|aren['’]t|wasn['’]t|weren['’]t|hasn['’]t|"
    r"haven['’]t|hadn['’]t|failed\s+to|refused\s+to)\b",
    re.IGNORECASE,
)
_COUNT_DOUBLE_NEG_RE = re.compile(
    r"\b(?:(?:not|never)\s+(?:without|fail(?:s|ed)?\s+to)|"
    r"(?:did|does|do|was|were|is|are|has|have|had)(?:n['’]t|\s+not)\s+(?:without|fail\s+to))\b",
    re.IGNORECASE,
)
_COUNT_QUANTIFIER_IDIOM_RE = re.compile(r"\bno\s+(?:fewer|less|more)\s+than\b", re.IGNORECASE)
_COUNT_CONTRAST_APPOS_RE = re.compile(
    r",\s*not\s+(?:(?:the|a|an)\s+)?[A-Za-z][\w'’-]*(?:\s+[A-Za-z][\w'’-]*){0,2}\s*,",
    re.IGNORECASE,
)
_COUNT_LEADING_WITHOUT_RE = re.compile(
    r"^\s*without\s+[A-Za-z0-9'’-]+(?:\s+[A-Za-z0-9'’-]+){0,3},\s*",
    re.IGNORECASE,
)
_COUNT_NEGATION_SUFFIX_RE = re.compile(
    r"\b(?:"
    r"(?:was|were|is|are|has\s+been|have\s+been|had\s+been)\s+(?:not|never)\b|"
    r"(?:wasn['’]t|weren['’]t|isn['’]t|aren['’]t)\b|"
    r"(?:did|does|do|has|have|had)\s+(?:not|never)\s+exist\w*\b|"
    r"(?:didn['’]t|doesn['’]t|don['’]t)\s+exist\w*\b|"
    r"never\s+(?:existed|existed|created|made|built|summoned|formed|found|appeared)\b"
    r")",
    re.IGNORECASE,
)
_COUNT_RELATIVE_SPLIT_RE = re.compile(
    r"\b(?:and|or|but|that|which|who|whom|whose|where|when|because|although|though|while|unless|until|if|before|after)\b|,",
    re.IGNORECASE,
)
_POSSESSIVE_OWNER_RE = re.compile(
    r"(?:^|[\s(*_])(?P<owner>[A-Z][\w'’-]*(?:\s+[A-Z][\w'’-]*)*)(?:['’]s|(?<=s)['’])[*_]*\s+$"
)
_LEADING_INTRO_RE = re.compile(
    r"^(?:(?:In|As\s+of)\s+[Cc]hapter\s+\d+\b[\s,]*|"
    r"(?:In|On|At|By|During|After|Before|Since|From|As\s+of|Under|Over|Within|Through|Across|Near|"
    r"Outside|Inside|Without)\s+(?:the\s+)?[A-Za-z0-9'’-]+(?:\s+[A-Za-z0-9'’-]+){0,3},\s*)"
)
_PASSIVE_AGENT_RE = re.compile(
    r"\b(?:was|were|is|are|been|be|got|get|gets)\s+(?:(?:not|never)\s+)?"
    r"[a-z]+(?:ed|en|t|wn|de|lt|un|ung|ank|uck|ought|aught)\b[^,]*?\bby\s+"
    r"(?P<agent>[A-Z][\w'’-]*(?:\s+(?:(?:of|the)\s+)?[A-Z][\w'’-]*)*)"
)
_ACTOR_PHRASE_RE = re.compile(
    r"[A-Z][\w'’-]*(?:\s+(?:(?:of|the|de|la|van|von|da|del|al)\s+)?[A-Z][\w'’-]*)*"
)
_ACTOR_STOPS = frozenset(
    "a act after against all also although among an and another anybody anyone are as at be because before between "
    "both but by chapter dawn day during each earlier evening every everybody everyone few fifth first floor for "
    "fourth from he her here him his however i if in inside into is it its later level line many meanwhile morning "
    "my near neither never night no nobody nor not nothing nowhere of on once one only onto or other our outside "
    "over page part round scene second session several she since sixth some somebody someone still tenth that the "
    "their them then there these they third this those though three through tier to toward towards two under unless "
    "until upon volume we were what when whereas which while who whoever whom whose with without yet you your"
    .split()
)
_TITLE_ONLY_ACTORS = frozenset(
    "archmage baron black captain chief clan commander count dame duke duchess elder general guild hand high house "
    "king lady lord master mistress order prince princess queen sir".split()
)


def _count_clause_spans(sentence: str) -> list[tuple[int, int]]:
    coarse: list[tuple[int, int]] = []
    start = 0
    for m in _COUNT_CLAUSE_SPLIT_RE.finditer(sentence):
        coarse.append((start, m.start()))
        start = m.end()
    coarse.append((start, len(sentence)))
    subord_split: list[tuple[int, int]] = []
    for c_start, c_end in coarse:
        chunk = sentence[c_start:c_end]
        if _COUNT_LEADING_SUBORD_RE.match(chunk):
            comma = chunk.find(",")
            if comma > 0:
                subord_split.append((c_start, c_start + comma))
                subord_split.append((c_start + comma + 1, c_end))
                continue
        subord_split.append((c_start, c_end))
    spans: list[tuple[int, int]] = []
    for c_start, c_end in subord_split:
        seg_start = c_start
        chunk = sentence[c_start:c_end]
        for m in _COUNT_AND_SPLIT_RE.finditer(chunk):
            left = sentence[seg_start:c_start + m.start()]
            right = chunk[m.end():].lstrip()
            has_pred = any(
                w not in _COUNT_NAME_CONNECTORS
                for w in re.findall(r"\b[a-z]{2,}\b", left)
            )
            if not has_pred:
                continue
            right_match = _COUNT_AND_RIGHT_RE.match(right)
            is_new_clause = bool(
                (right_match and right_match.group("after").casefold() not in _NON_VERB_AFTER_SUBJECT)
                or (m.group(0).lstrip().startswith(",") and _COUNT_COMMA_AND_NP_RE.match(right))
            )
            if is_new_clause:
                spans.append((seg_start, c_start + m.start()))
                seg_start = c_start + m.end()
        spans.append((seg_start, c_end))
    return spans


def _clause_for_token(text: str, span: tuple[int, int]) -> tuple[str, int, int]:
    start, end = span
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end < 0:
        line_end = len(text)
    line = text[line_start:line_end]
    rel_start, rel_end = start - line_start, end - line_start
    sentence = line
    sent_start = 0
    cursor = 0
    for s in split_sentences(line):
        pos = line.find(s, cursor)
        if pos < 0:
            continue
        cursor = pos + len(s)
        if pos <= rel_start and rel_end <= cursor:
            sentence = s
            sent_start = pos
            break
    s_start, s_end = rel_start - sent_start, rel_end - sent_start
    for c_start, c_end in _count_clause_spans(sentence):
        if c_start <= s_start and s_end <= c_end:
            return sentence[c_start:c_end], s_start - c_start, s_end - c_start
    return sentence, s_start, s_end


def _clean_actor_names(fragment: str) -> frozenset[str]:
    names: set[str] = set()
    for part in re.split(r"\b(?:and|or|nor)\b|,", fragment, flags=re.IGNORECASE):
        for match in _ACTOR_PHRASE_RE.finditer(part):
            cleaned = re.sub(r"(?:['’]s|(?<=s)['’])\b", "", match.group(0))
            words = [w.strip("*_'’") for w in cleaned.split() if w.strip("*_'’")]
            while words and words[0].casefold() in _ACTOR_STOPS:
                words.pop(0)
            while words and words[-1].casefold() in _ACTOR_STOPS:
                words.pop()
            if words:
                names.add(" ".join(words).casefold())
    return frozenset(names)


_NON_VERB_AFTER_SUBJECT = frozenset(
    "a about across after against all among an any around as at before between both by down during each every "
    "for from her his in into its my of off on onto our out over some that the their these this those through "
    "to toward towards under up upon with without your".split()
) | set(_UNITS) | set(_TENS) | set(_ORD_UNITS) | set(_ORD_TENS)


def _clause_polarity_and_actors(clause: str, rel_start: int, rel_end: int) -> tuple[bool, frozenset[str]]:
    prefix = clause[:rel_start]
    suffix = clause[rel_end:]
    suffix_main = _COUNT_RELATIVE_SPLIT_RE.split(suffix, maxsplit=1)[0]

    # Stop prefix negation from leaking across an earlier coordinated predicate (`never X and kept Y`).
    local_prefix = prefix
    and_matches = list(re.finditer(r",?\s+and\s+", local_prefix))
    for match in reversed(and_matches):
        before_and = local_prefix[:match.start()]
        after_and = local_prefix[match.end():]
        if (
            any(w not in _COUNT_NAME_CONNECTORS for w in re.findall(r"\b[a-z]{2,}\b", before_and))
            and any(w not in _NON_VERB_AFTER_SUBJECT for w in re.findall(r"\b[a-z]{2,}\b", after_and))
        ):
            local_prefix = after_and
            break

    prefix_check = re.sub(r"^[\s*#>-]+", "", local_prefix)
    prefix_check = re.sub(r"^\s*no\s*,", "", prefix_check, flags=re.IGNORECASE)
    prefix_check = _COUNT_LEADING_WITHOUT_RE.sub("", prefix_check)
    prefix_check = _COUNT_CONTRAST_APPOS_RE.sub(" ", prefix_check)
    prefix_check = _COUNT_QUANTIFIER_IDIOM_RE.sub(" ", prefix_check)
    prefix_check = _COUNT_DOUBLE_NEG_RE.sub(" ", prefix_check)
    prefix_check = re.sub(r"\bnot\s+only\b", "", prefix_check, flags=re.IGNORECASE)
    negated = bool(
        _COUNT_NEGATION_PREFIX_RE.search(prefix_check)
        or _COUNT_NEGATION_SUFFIX_RE.search(suffix_main)
    )

    owner = _POSSESSIVE_OWNER_RE.search(prefix)
    if owner:
        direct = _clean_actor_names(owner.group("owner"))
        if direct:
            return negated, direct

    head = re.sub(r"^[\s*#>-]+", "", clause)
    head = _COUNT_CONTRAST_APPOS_RE.sub(" ", head)
    head = _LEADING_INTRO_RE.sub("", head).lstrip()
    head = re.sub(r"^(?:Neither|Nor|Only|Still|Then|Later|Meanwhile|However|Yet|Also)\s+", "", head)
    words = [w for raw in head.split() if (w := raw.strip(" ,.;:()\"'“”‘’*_"))]
    subject_tokens: list[str] = []
    next_word = ""
    for index, word in enumerate(words):
        lower = word.casefold()
        if word[0].islower():
            if (
                lower in _COUNT_NAME_CONNECTORS
                and subject_tokens
                and index + 1 < len(words)
                and words[index + 1][0].isupper()
            ):
                subject_tokens.append(word)
                continue
            next_word = word
            break
        subject_tokens.append(word)
    has_possessive = any(re.search(r"(?:['’]s|s['’])$", w) for w in subject_tokens)
    valid_subject = bool(
        subject_tokens
        and (
            has_possessive
            or (
                next_word
                and not next_word[0].isdigit()
                and next_word.casefold() not in _NON_VERB_AFTER_SUBJECT
            )
        )
    )
    actors = _clean_actor_names(" ".join(subject_tokens)) if valid_subject else frozenset()
    if not actors:
        passive = _PASSIVE_AGENT_RE.search(suffix_main)
        if passive:
            actors = _clean_actor_names(passive.group("agent"))
    return negated, actors


def _actors_compatible(claim_actors: frozenset[str], evidence_actors: frozenset[str]) -> bool:
    if not claim_actors or not evidence_actors:
        return True
    for ca in claim_actors:
        ca_words = set(ca.split())
        for ea in evidence_actors:
            if ca == ea:
                return True
            ea_words = set(ea.split())
            if ca_words <= ea_words and not (len(ca_words) == 1 and next(iter(ca_words)) in _TITLE_ONLY_ACTORS):
                return True
            if ea_words <= ca_words and not (len(ea_words) == 1 and next(iter(ea_words)) in _TITLE_ONLY_ACTORS):
                return True
    return False


def _count_tokens(text: str, cited_chapters=()) -> list[tuple[Token, str]]:
    counted = tokens(text, cited_chapters)
    result: list[tuple[Token, str]] = []
    for index, tok in enumerate(counted):
        noun = _referent(text, tok)
        if not noun and index + 1 < len(counted):
            next_token = counted[index + 1]
            between = text[tok.span[1]:next_token.span[0]]
            if re.fullmatch(r"\s*(?:and|or|to|[–—-])\s*", between):
                noun = _referent(text, next_token)
        result.append((tok, noun))
    return result


def _count_tokens_with_context(text: str, cited_chapters=()) -> list[tuple[Token, str, bool, frozenset[str]]]:
    result: list[tuple[Token, str, bool, frozenset[str]]] = []
    for tok, noun in _count_tokens(text, cited_chapters):
        clause, rel_start, rel_end = _clause_for_token(text, tok.span)
        negated, actors = _clause_polarity_and_actors(clause, rel_start, rel_end)
        result.append((tok, noun, negated, actors))
    return result


@dataclass(frozen=True)
class NumberAnalysis:
    findings: tuple  # npc_verify.Finding
    noise: tuple[NoiseRecord, ...]
    accounting: CheckAccounting
    uncited_sentences: int  # examined nothing: no own or inherited citation
    unresolved_citations: tuple[str, ...]  # a citation with 0 or >1 occurrences contributed no text


def analyse_numbers(draft_text: str, evidence) -> NumberAnalysis:
    """Classify every number/ordinal token of every cited sentence (spec 041, R2-R5, R3a).

    ``evidence`` is an ``npc_check.EvidenceIndex``. Accounting counts TOKENS throughout, so
    ``findings`` is the number of unsupported tokens, not the number of Finding objects (one
    Finding lists all of a sentence's unsupported tokens). That keeps
    ``examined == supported + sum(noise) + findings`` a true partition of examined tokens.
    """
    from .npc_verify import Finding

    findings: list = []
    records: list[NoiseRecord] = []
    noise_counts = {c: 0 for c in CLASSES}
    examined = supported = finding_tokens = uncited = 0
    unresolved: list[str] = []
    token_cache: dict[tuple[int, str], list[tuple[Token, str, bool, frozenset[str]]] | None] = {}

    def evidence_tokens(cit):
        if cit not in token_cache:
            occ = evidence.items_at(*cit)
            if len(occ) == 1:
                text = npc_check.BRACKET_RE.sub(lambda m: " " * len(m.group()), occ[0].text)
                token_cache[cit] = [
                    (t, noun, neg, actors)
                    for t, noun, neg, actors in _count_tokens_with_context(text, (cit[0],))
                    if not t.label and not t.idiom
                ]
            else:
                token_cache[cit] = None
        return token_cache[cit]

    line_citations = [_valid_citations(line) for line in draft_text.splitlines()]
    for sc in sentence_claims(draft_text):
        if not sc.citations:
            uncited += 1
            continue
        if sc.section == schema.MAP_SECTIONS[1][3:] or schema.MANUAL_CITATION_RE.search(sc.sentence):
            continue
        all_citations = line_citations[sc.line - 1]
        resolvable = []
        for cit in all_citations:
            if evidence_tokens(cit) is None:
                if scene_name(cit) not in unresolved:
                    unresolved.append(scene_name(cit))
            else:
                resolvable.append(cit)
        # A different sentence's target may provide attribution context, but cannot
        # establish that this sentence has a resolved citation.
        bound_targets = [c for c in resolvable if c in sc.citations]
        if not bound_targets:
            continue
        scenes = tuple(scene_name(c) for c in resolvable)
        first_text = evidence.items_at(*bound_targets[0])[0].text

        def note(cls, tok, resolved_by, text):
            nonlocal examined
            examined += 1
            noise_counts[cls] += 1
            records.append(NoiseRecord("number", cls, sc.line, tok.surface, sc.sentence, scenes, resolved_by,
                                       text or ""))

        unsupported: list[tuple[Token, str]] = []
        mismatched_referents: set[str] = set()
        mismatched_polarity = False
        mismatched_actors = False
        for tok, referent, negated, actors in _count_tokens_with_context(sc.claim, (c[0] for c in sc.citations)):
            if is_bare_one(tok):
                continue
            if tok.label:
                note("label", tok, "", first_text)
                continue
            if tok.idiom:
                note("idiom", tok, tok.idiom, first_text)
                continue
            key = token_key(tok)
            hits = []  # (citation, matched evidence token or None)
            tok_mismatched_polarity = False
            tok_mismatched_actors = False
            for cit in resolvable:
                candidates = [
                    (t, noun, ev_neg, ev_actors)
                    for t, noun, ev_neg, ev_actors in evidence_tokens(cit)
                    if token_key(t) == key
                ]
                same_ref = [entry for entry in candidates if referent == entry[1]]
                hit = next(
                    (t for t, _noun, ev_neg, ev_actors in same_ref
                     if negated == ev_neg and _actors_compatible(actors, ev_actors)),
                    None,
                )
                if hit is None:
                    if referent and candidates and not same_ref:
                        mismatched_referents.add(referent)
                    elif same_ref:
                        if any(negated != ev_neg for _, _, ev_neg, _ in same_ref):
                            tok_mismatched_polarity = True
                        if any(negated == ev_neg and not _actors_compatible(actors, ev_actors)
                               for _, _, ev_neg, ev_actors in same_ref):
                            tok_mismatched_actors = True
                hits.append((cit, hit))
            matched = [(c, h) for c, h in hits if h is not None]
            if len(matched) == len(hits) and any(c in sc.citations for c, _ in matched):
                normalised = next(
                    (h for _c, h in matched
                     if (tok.spelled or h.spelled) and tok.surface.casefold() != h.surface.casefold()),
                    None)
                if normalised is not None:
                    note("spelled-number", tok, normalised.surface,
                         evidence.items_at(*matched[0][0])[0].text)
                else:
                    examined += 1
                    supported += 1
            elif matched:
                cit = matched[0][0]
                note("other-citation", tok, scene_name(cit), evidence.items_at(*cit)[0].text)
            else:
                examined += 1
                finding_tokens += 1
                mismatched_polarity |= tok_mismatched_polarity
                mismatched_actors |= tok_mismatched_actors
                unsupported.append((tok, referent))
        if unsupported:
            code = ("ordinal-inconsistency" if any(t.kind == "ordinal" for t, _ in unsupported)
                    else "number-inconsistency")
            listed = ", ".join(f'"{t.surface}"' for t, _ in unsupported)
            detail = f"draft says {listed}; no scene cited on this line contains it"
            wrong_groups = sorted({noun for _, noun in unsupported} & mismatched_referents)
            if wrong_groups:
                detail += " for the counted referent " + ", ".join(wrong_groups)
            elif mismatched_polarity and mismatched_actors:
                detail += " with matching polarity and actor"
            elif mismatched_polarity:
                detail += " with matching polarity"
            elif mismatched_actors:
                detail += " for the same actor"
            nouns = {noun for _, noun in unsupported if noun}
            excerpt_target = next(
                (c for c in bound_targets if any(noun in nouns for _, noun, _, _ in evidence_tokens(c))),
                bound_targets[0],
            )
            targets = tuple(scene_name(c) for c in bound_targets)
            finding = Finding(
                code, sc.line, sc.sentence, f"{detail} (cited: {', '.join(targets)})",
                section=sc.section, position=sc.position, targets=targets,
                excerpt=evidence.items_at(*excerpt_target)[0].text,
                tokens=tuple(t.surface for t, _ in unsupported),
                comparison_target=scene_name(excerpt_target),
            )
            findings.append(finding)

    accounting = CheckAccounting(examined, supported, noise_counts, finding_tokens)
    accounting.check()
    return NumberAnalysis(tuple(findings), tuple(records), accounting,
                          uncited, tuple(unresolved))


# Use high-precision active/passive forms for concrete affected participants.
_EVENT_ACTIONS = {
    "rescue": ("rescued", "rescues", "rescue", "saved", "saves"),
    "free": ("freed", "frees", "released", "releases"),
    "kill": ("killed", "kills", "slays", "slew"),
    "attack": ("attacked", "attacks", "struck", "strikes"),
    "capture": ("captured", "captures", "seized", "seizes"),
    "wound": ("wounded", "wounds", "injured", "injures"),
    "destroy": ("destroyed", "destroys"),
    "throw": ("threw", "throws", "tossed", "tosses", "thrown"),
}
_ACTIONS = {word: action for action, words in _EVENT_ACTIONS.items() for word in words}
_ACTION_PATTERN = "|".join(_ACTIONS)
_PERSON = r"[A-Z][\w'’-]*(?: [A-Z][\w'’-]*)*"
_EVENT_ACTIVE = re.compile(rf"^({_PERSON}) ({_ACTION_PATTERN}) ({_PERSON})(?=\W|$)(.*)$")
_EVENT_PASSIVE = re.compile(rf"^({_PERSON}) (?:was|is) ({_ACTION_PATTERN}) by ({_PERSON})(?=\W|$)(.*)$")
_EVENT_WORDS = re.compile(r"[a-z]+")
_EVENT_STOPS = frozenset(
    "a an and at by for from in is it of on or remains the this to was were with".split()
)


def _claim_text(text: str) -> str:
    return text.strip(" -*#.")


def _event_roles(text: str) -> tuple[str, str, str, str] | None:
    text = _claim_text(text)
    active = _EVENT_ACTIVE.fullmatch(text)
    passive = _EVENT_PASSIVE.fullmatch(text)
    if active:
        actor, verb, affected, setting = active.groups()
    elif passive:
        affected, verb, actor, setting = passive.groups()
    else:
        return None
    return actor.casefold(), _ACTIONS[verb], affected.casefold(), setting.strip(" ,.").casefold()


def _counted_values(sc: SentenceClaim) -> dict[tuple[str, str], list[tuple[tuple, bool, frozenset[str]]]]:
    values: dict[tuple[str, str], list[tuple[tuple, bool, frozenset[str]]]] = {}
    for t, noun, negated, actors in _count_tokens_with_context(sc.claim, (c[0] for c in sc.citations)):
        if not (t.label or t.idiom or is_bare_one(t)) and noun:
            values.setdefault((t.kind, noun), []).append((token_key(t), negated, actors))
    return values


_EVENT_NEG_AUX = frozenset(
    "did didn do does doesn don had hadn has hasn have haven never no not".split()
)


def _stem_event_word(word: str) -> str:
    if len(word) > 4 and word.endswith("ed"):
        return word[:-1] if word.endswith(("ated", "ced", "ged", "ied", "led", "med", "ned", "ped", "red", "sed", "ted", "ved", "zed")) else word[:-2]
    if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us")):
        return word[:-1]
    return word


def _same_counted_event(claim: SentenceClaim, bullet: SentenceClaim) -> bool:
    claim_values = _counted_values(claim)
    bullet_values = _counted_values(bullet)
    disagrees = False
    actor_differs = False
    claim_actor_words: set[str] = set()
    bullet_actor_words: set[str] = set()
    for key in claim_values.keys() & bullet_values.keys():
        for c_tok, c_neg, c_actors in claim_values[key]:
            if not any(
                c_tok == b_tok and c_neg == b_neg and _actors_compatible(c_actors, b_actors)
                for b_tok, b_neg, b_actors in bullet_values[key]
            ):
                disagrees = True
                if any(
                    c_tok == b_tok and c_neg == b_neg and not _actors_compatible(c_actors, b_actors)
                    for b_tok, b_neg, b_actors in bullet_values[key]
                ):
                    actor_differs = True
                    for name in c_actors:
                        claim_actor_words.update(name.split())
                    for _, _, b_actors in bullet_values[key]:
                        for name in b_actors:
                            bullet_actor_words.update(name.split())
                break
        if disagrees:
            break
    if not disagrees:
        return False

    def event_words(sc: SentenceClaim, drop_actors: set[str]) -> set[str]:
        text = sc.claim
        for tok in reversed(tokens(text, (c[0] for c in sc.citations))):
            if not (tok.label or tok.idiom or is_bare_one(tok)):
                text = text[:tok.span[0]] + " " + text[tok.span[1]:]
        words = set(_EVENT_WORDS.findall(text.casefold())) - _EVENT_STOPS - _EVENT_NEG_AUX - drop_actors
        return {_stem_event_word(w) for w in words}

    # The referent alone cannot identify an event. Require shared contextual content
    # and room for concise History paraphrases such as "remains concealed in the vault".
    a = event_words(claim, claim_actor_words if actor_differs else set())
    b = event_words(bullet, bullet_actor_words if actor_differs else set())
    if not a or not b:
        return False
    min_shared = 2 if actor_differs else 3
    return len(a & b) >= min_shared and len(a & b) / min(len(a), len(b)) >= 0.75


def _event_role_difference(claim: str, bullet: str, excerpt: str) -> str:
    stated = _event_roles(claim)
    checked = _event_roles(bullet)
    if stated is None or checked is None or stated[1::2] != checked[1::2]:
        return ""
    differing = [index for index in (0, 2) if stated[index] != checked[index]]
    if len(differing) != 1:
        return ""
    changed, = differing
    source_events = [
        event for sc in sentence_claims(excerpt)
        if (event := _event_roles(sc.claim)) is not None
    ]
    if any(event[:3] == stated[:3] and (event[3] == stated[3] or not stated[3])
           for event in source_events):
        return ""
    matching = {
        event[changed] for event in source_events
        if all(event[i] == checked[i] for i in range(4) if i != changed)
    }
    # Require evidence of one event with the shared action, role and setting.
    if matching == {checked[changed]}:
        return "affected participant" if changed == 2 else "actor"
    return ""


def analyse_claims(draft_text: str, evidence) -> NumberAnalysis:
    """Compare numbers and supported History events in one finding per prose sentence."""
    from .npc_verify import Finding

    analysis = analyse_numbers(draft_text, evidence)
    claims = sentence_claims(draft_text)
    findings = {(f.line, f.position): f for f in analysis.findings}
    sections = npc_check.parse_sections(draft_text)
    first, lines = sections.get(schema.MAP_SECTIONS[0], (0, []))
    history_by_target: dict[tuple[int, str], list[tuple[SentenceClaim, str, str]]] = {}
    bullets = npc_check.bullets(lines, first)
    for index, bullet in enumerate(bullets):
        if index + 1 < len(bullets) and bullets[index + 1].indent > bullet.indent:
            continue
        for checked in sentence_claims(bullet.text):
            # An authored correction has its own precedence path.
            if schema.MANUAL_CITATION_RE.search(bullet.text):
                continue
            for target in checked.citations:
                occurrences = evidence.items_at(*target)
                if len(occurrences) == 1:
                    checked = replace(checked, line=bullet.line + 1)
                    history_by_target.setdefault(target, []).append((checked, bullet.text, occurrences[0].text))
    for sc in claims:
        if sc.section == schema.MAP_SECTIONS[0][3:] or sc.section == schema.MAP_SECTIONS[1][3:]:
            continue
        if schema.MANUAL_CITATION_RE.search(sc.sentence):
            continue
        key = (sc.line, sc.position)
        numeric = findings.get(key)
        for target in sc.citations:
            for checked, bullet, excerpt in history_by_target.get(target, ()):
                count_disagrees = numeric is not None and _same_counted_event(sc, checked)
                role_difference = _event_role_difference(sc.claim, checked.claim, excerpt)
                if not (count_disagrees or role_difference):
                    continue
                if count_disagrees:
                    checked_analysis = analyse_numbers(bullet, evidence)
                    if checked_analysis.findings:
                        continue
                target_name = scene_name(target)
                difference = "number/ordinal" if count_disagrees else role_difference
                detail = f"conflicting {difference} in the checked History bullet at line {checked.line} ({target_name})"
                if numeric is not None:
                    findings[key] = replace(
                        numeric, detail=f"{numeric.detail}; {detail}", excerpt=excerpt,
                        checked_bullet=bullet, comparison_target=target_name)
                else:
                    findings[key] = Finding(
                        "same-citation-inconsistency", sc.line, sc.sentence, detail,
                        section=sc.section, position=sc.position, targets=(target_name,),
                        excerpt=excerpt, checked_bullet=bullet, comparison_target=target_name)
                break
            else:
                continue
            break
    return replace(analysis, findings=tuple(findings[key] for key in sorted(findings)))

def classify_numbers(draft_text: str, evidence):
    """``(findings, noise_records, accounting)`` for the number/ordinal check."""
    a = analyse_numbers(draft_text, evidence)
    return list(a.findings), list(a.noise), a.accounting


# ---------------------------------------------------------------- status classification

_NOT_ESTABLISHED_PATTERNS = (
    re.compile(r"\bno (?:further )?status\b.*\bestablished\b", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bstatus\b.*\b(?:is|remains) (?:not|un)\s?(?:established|known|stated|confirmed)\b",
               re.IGNORECASE | re.DOTALL),
    re.compile(r"\b(?:not|un)known whether\b", re.IGNORECASE),
    re.compile(r"\bunclear whether\b", re.IGNORECASE),
)


def is_not_established(sentence: str) -> str | None:
    """The matched phrase if the sentence is a closed-pattern "status not established" non-claim (R7)."""
    for pattern in _NOT_ESTABLISHED_PATTERNS:
        m = pattern.search(sentence)
        if m:
            return m.group(0)
    return None


_STATUS_NEGATION_BEFORE_RE = re.compile(
    r"\b(?:(?:not|never)(?: (?:confirmed|found|known|seen|reported|proven)(?: to be| as)?)?"
    r"|neither(?:\s+\w+\s+nor)?)\s+$", re.IGNORECASE)


_CLAUSE_BREAK_RE = re.compile(r";|\s[—–]\s|,?\s+but\s|,\s*however\b|,\s*yet\s", re.IGNORECASE)


def clause_spans(sentence: str) -> list[tuple[int, int]]:
    """Spans of the clauses of a sentence, split at ';', a spaced dash, 'but', ', however' and ', yet'."""
    spans, start = [], 0
    for m in _CLAUSE_BREAK_RE.finditer(sentence):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(sentence)))
    return spans


def classify_status(draft_text: str, sections: dict, evidence, *, admitted_only: bool = False):
    """``(findings, noise_records, accounting)`` for the status-word check (spec 041, R7).

    Scope is unchanged: the Last Observed State section plus the first MAP section. A literal status
    word is supported by the whole evidence text. A synonym resolves a word only when it appears in a
    scene the sentence cites; a "not established" phrase negates only the clause containing it.
    """
    from . import schema
    from .npc_verify import LAST_STATE, STATUS_UNSUPPORTED, _STATUS_RE, Finding, _strip_frontmatter

    synonyms = load_status_synonyms()
    if isinstance(evidence, str):  # raw dossier text: parse it the way npc_verify.build_context does
        evidence = npc_check.EvidenceIndex.of(npc_check.split_chapters(_strip_frontmatter(evidence)))
    evidence_text = evidence.text
    admitted_targets = evidence.targets
    scopes = [sections.get(LAST_STATE, (0, [])), sections.get(schema.MAP_SECTIONS[0], (0, []))]
    findings: list = []
    records: list[NoiseRecord] = []
    noise_counts = {c: 0 for c in CLASSES}
    examined = supported = 0
    seen: set[tuple[int, str, str]] = set()

    def present(word: str) -> bool:
        return re.search(rf"\b{re.escape(word)}\b", evidence_text, re.IGNORECASE) is not None

    def in_cited(word: str, cits) -> bool:
        for cit in cits:
            occ = evidence.items_at(*cit)
            if len(occ) == 1 and re.search(rf"\b{re.escape(word)}\b", occ[0].text, re.IGNORECASE):
                return True
        return False

    for start, lines in scopes:
        for off, ln in enumerate(lines):
            lineno = start + off + 1
            line_cits = _valid_citations(ln)
            for sentence in split_sentences(ln):
                cits = _valid_citations(sentence) or line_cits
                if admitted_only and cits:
                    cits = [cit for cit in cits if cit in admitted_targets]
                    if not cits:
                        continue
                scenes = tuple(scene_name(c) for c in cits)
                clauses = clause_spans(sentence)
                for m in _STATUS_RE.finditer(sentence):
                    w = m.group(1).casefold()
                    if (lineno, sentence, w) in seen:
                        continue
                    seen.add((lineno, sentence, w))
                    examined += 1
                    a, b = next(((x, y) for x, y in clauses if x <= m.start() < max(y, x + 1)), (0, len(sentence)))
                    phrase = is_not_established(sentence[a:b])
                    explicit_negation = _STATUS_NEGATION_BEFORE_RE.search(sentence[a:m.start()])
                    if phrase is None and explicit_negation:
                        phrase = explicit_negation.group(0).strip()
                    if phrase is not None:
                        noise_counts["negated-status"] += 1
                        records.append(NoiseRecord("status", "negated-status", lineno, w, sentence, scenes, phrase))
                    elif present(w):
                        supported += 1
                    else:
                        syn = next((s for s in synonyms[w] if in_cited(s, cits)), None)
                        if syn is not None:
                            noise_counts["synonym"] += 1
                            records.append(NoiseRecord("status", "synonym", lineno, w, sentence, scenes, syn))
                        else:
                            findings.append(Finding(
                                STATUS_UNSUPPORTED, lineno, sentence,
                                f'draft says "{w}"; neither it nor a listed synonym appears in the evidence '
                                f'(sentence cites: {", ".join(scenes) if scenes else "none"})',
                                targets=scenes))
    accounting = CheckAccounting(examined, supported, noise_counts, len(findings))
    accounting.check()
    return findings, records, accounting
