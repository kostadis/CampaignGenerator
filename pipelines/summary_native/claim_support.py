"""Conservative, target-bound comparison of extracted prose with reviewed text.

The comparison recognizes bounded surface equivalents and keeps qualifications
attached to their assertion. When the relation cannot be established within
those rules, the note requires review.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Sequence


@dataclass(frozen=True)
class SupportEvidence:
    assertion: str
    target: str
    excerpt: str
    context: str
    offset: int | None = None


@dataclass(frozen=True)
class SupportIssue:
    assertion: str
    target: str
    detail: str


# Canonical forms for the relations where we support nonliteral wording.
_WORD_FORMS = {
    "say": "says said saying report reports reported reporting relay relays relayed",
    "hit": "hit hits hitting strike strikes struck striking",
    "trap": "trap traps trapped trapping",
    "escape": "escape escapes escaped escaping",
    "open": "open opens opened opening",
    "raise": "raise raises raised raising",
    "spend": "spend spends spent spending",
    "free": "free frees freed freeing",
    "steal": "steal steals stolen stole stealing",
    "reach": "reach reaches reached reaching",
    "break": "break breaks broke broken breaking",
    "descend": "descend descends descended descending",
    "cast": "cast casts casting",
    "attack": "attack attacks attacked attacking",
    "heal": "heal heals healed healing",
    "move": "move moves moved moving",
    "kill": "kill kills killed killing",
    "be": "is am are was were be",
}
_LEMMA = {word: base for base, forms in _WORD_FORMS.items() for word in forms.split()}
_NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()
_COUNTS = {word: str(number) for number, word in enumerate(_NUMBERS)}
_ORDINALS = "zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
_LEVEL_ORDINAL = re.compile(rf"\b({'|'.join(_ORDINALS)}|\d+(?:st|nd|rd|th)) level\b")
_DAWN_DUSK = re.compile(r"^(?:by|at) (?:dawn|dusk|noon|midnight),?\s+", re.IGNORECASE)
_VERBS = "|".join(sorted(_LEMMA, key=len, reverse=True))
_FIRST_VERB = re.compile(rf"\b(?:{_VERBS})\b", re.IGNORECASE)
_CONJUNCTION = re.compile(r",?\s+and\s+", re.IGNORECASE)
# Keep conditions, indirect speech, uncertainty and intent in their enclosing clauses.
_SCOPE = re.compile(
    r"\b(?:if|unless|until|only|would|could|should|might|may|must|perhaps|possibly|"
    r"allegedly|probably|not|never|no longer|tries|tried|attempts?|attempted|"
    r"poses?|posed|pretends?|pretended|appears?|seems?|believes?|believed|"
    r"thought|thinks?|said|says?|reports?|reported|relays?|relayed|claims?|claimed|"
    r"hopes?|wanted|wants?|plans?|planned|imagines?|imagined|rumou?red|rumou?r)\b",
    re.IGNORECASE,
)
_QUOTED = re.compile(r'"[^"]*"')
_BOUNDARY = re.compile(r"[.!?;]+(?=\s|$)|\n+")
_NAME = r"[A-Z][\w’'-]*(?:\s+(?:(?:of|the|and)\s+)?[A-Z][\w’'-]*)*"
_SPEAKER = re.compile(rf"(?:^|(?<=\s))(?P<actor>(?:The )?{_NAME})\s*:\s*\"(?P<speech>[^\"]+)\"")
_ENTITY_HEADING = re.compile(rf"### ((?:The )?{_NAME})$")
_PASSIVE = re.compile(
    r"^(?P<object>.+?) be (?P<action>hit|trap|raise|free|heal|kill|attack) by (?P<actor>.+)$"
)
_TOKEN = re.compile(r"[^\W_]+(?:'[^\W_]+)?", re.UNICODE)
_PRONOUN = re.compile(r"^(she|he|they|it)\b", re.IGNORECASE)


def starts_with_predicate(text: str) -> bool:
    """Whether a fragment starts with a recognized verb or auxiliary."""
    return bool(_FIRST_VERB.match(text) or re.match(
        r"^(?:has|have|had|will|would|may|might|can|could)\b", text, re.IGNORECASE,
    ))


def _plain(text: str) -> str:
    return text.translate(str.maketrans({"“": '"', "”": '"', "’": "'"}))


def _sentences(text: str) -> list[tuple[int, int, str]]:
    masked = _QUOTED.sub(lambda match: " " * len(match[0]), text)
    result = []
    start = 0
    for boundary in _BOUNDARY.finditer(masked):
        sentence = text[start:boundary.start()].strip(" \t\n-")
        if sentence:
            result.append((start, boundary.start(), sentence))
        start = boundary.end()
    sentence = text[start:].strip(" \t\n-")
    if sentence:
        result.append((start, len(text), sentence))
    return result


def _tokens(text: str, aliases: Mapping[str, str]) -> tuple[str, ...]:
    text = _plain(text).casefold()
    for alias, canonical in sorted(aliases.items(), key=lambda pair: -len(pair[0])):
        text = re.sub(rf"(?<!\w){re.escape(_plain(alias).casefold())}(?!\w)", lambda _: canonical.casefold(), text)
    tokens = (
        _COUNTS.get(word, _LEMMA.get(word, word))
        for word in _TOKEN.findall(text)
        if word not in {"the", "a", "an", "that"}
    )
    normalized = " ".join(tokens)
    normalized = _LEVEL_ORDINAL.sub(
        lambda match: "level " + (
            str(_ORDINALS.index(match[1])) if match[1] in _ORDINALS else match[1][:-2]
        ),
        normalized,
    )
    normalized = re.sub(r"\bcast forcecage (?:against|on) (.+)$", r"trap \1 in forcecage", normalized)
    passive = _PASSIVE.fullmatch(normalized)
    if passive:
        normalized = "{actor} {action} {object}".format(**passive.groupdict())
    return tuple(normalized.split())


def _actor(text: str) -> str:
    verb = _FIRST_VERB.search(text)
    return text[:verb.start()].strip() if verb else ""


def _clauses(text: str) -> list[str]:
    """Split coordinated material predicates, carrying an explicit shared subject."""
    current = text
    clauses = []
    while not _SCOPE.search(current):
        for conjunction in _CONJUNCTION.finditer(current):
            left = current[:conjunction.start()]
            right = current[conjunction.end():]
            verb = _FIRST_VERB.search(right)
            if not verb or not _FIRST_VERB.search(left):
                continue
            subject = right[:verb.start()].strip()
            if subject and not re.fullmatch(rf"(?:(?:the|a|an)\s+)?(?:{_NAME}|he|she|it|they|we|you)", subject):
                continue
            clauses.append(left)
            current = right if subject else f"{_actor(left)} {right}"
            break
        else:
            break
    return [*clauses, current]


def _simple_actor(sentence: str) -> str:
    actor = _actor(sentence)
    # Multiple named participants would make an adjacent pronoun ambiguous.
    if not re.fullmatch(rf"(?:[Tt]he )?{_NAME}", actor) or re.search(r"\band\b", actor):
        return ""
    if re.search(r"\b[A-Z][\w'-]*\b", sentence[len(actor):]):
        return ""
    return actor


def _speech_clauses(text: str) -> list[str]:
    speakers = list(_SPEAKER.finditer(text))
    clauses = []
    referent = ""
    for speaker in speakers:
        utterance = speaker["speech"]
        for _, stop, sentence in _sentences(utterance):
            if utterance[stop:stop + 1] == "?":
                continue
            if sentence.lower().startswith("they ") and referent:
                sentence = referent + sentence[4:]
            sentence = re.sub(r"^[Ww]e\b", "they", sentence)
            clauses.append(f'{speaker["actor"]} says {sentence}')
        # A named group opened as the subject of the dialogue can resolve a
        # subsequent plural pronoun within the same exchange.
        topic = re.match(rf"^(?:The )?{_NAME}(?=\?)", utterance)
        if topic:
            referent = topic[0]
    return clauses


def _source_clauses(item: SupportEvidence, aliases: Mapping[str, str]) -> list[str]:
    context = _plain(item.context)
    excerpt = _plain(item.excerpt)
    if not excerpt.strip():
        return []
    offset = item.offset
    if offset is None:
        offset = context.find(excerpt)
        if offset < 0 or context.find(excerpt, offset + 1) >= 0:
            return []
    elif offset < 0 or not context.startswith(excerpt, offset):
        return []
    excerpts = []
    previous, heading = "", ""
    for start, stop, sentence in _sentences(context):
        if sentence.startswith("#"):
            match = _ENTITY_HEADING.fullmatch(sentence)
            heading = match[1] if match else ""
            previous = ""
            continue
        if start < offset + len(excerpt) and offset < stop and context[stop:stop + 1] != "?":
            fragment = context[max(start, offset):min(stop, offset + len(excerpt))]
            excerpts.extend(_source_variants(sentence, previous, fragment, aliases))
            if heading and _tokens(sentence, aliases) == _tokens(fragment, aliases):
                if re.match(r"^(?:A|An)\s", sentence):
                    excerpts.append(f"{heading} is {sentence}")
                elif _FIRST_VERB.match(sentence) or (not previous and _PRONOUN.match(sentence)):
                    predicate = _PRONOUN.sub("", sentence, count=1).strip()
                    excerpts.append(f"{heading} {predicate}")
        previous = sentence
    return excerpts


def _source_variants(
    sentence: str, previous: str, fragment: str, aliases: Mapping[str, str],
) -> list[str]:
    sentence_tokens = _tokens(sentence, aliases)
    fragment_tokens = _tokens(fragment, aliases)
    if sentence_tokens == fragment_tokens:
        options = [sentence, *_speech_clauses(sentence)]
        if _DAWN_DUSK.match(sentence):
            options.append(_DAWN_DUSK.sub("", sentence, count=1))
    else:
        # The containing clause supplies scope and referents. An unrelated
        # assertion elsewhere in the sentence cannot ride on the attachment.
        options = [
            clause for clause in _clauses(sentence)
            if _tokens(clause, aliases) == fragment_tokens
        ]
        options.extend(_speech_clauses(fragment))
        # An action plus its complement can select a single enclosing
        # clause. Keep the clause intact, including its actor and scope.
        if (
            len(fragment_tokens) >= 2 and _FIRST_VERB.search(fragment)
            and not re.search(r'[,"—:]|\b(?:and|or|but)\b', sentence, re.IGNORECASE)
        ):
            options.append(sentence)
    if sentence_tokens == fragment_tokens and _PRONOUN.match(sentence):
        # A quoted statement with one explicit speaker may introduce the
        # speaker used in the next bullet.
        speakers = list(_SPEAKER.finditer(previous))
        if len(speakers) == 1 and not re.search(_NAME, speakers[0]["speech"][1:]):
            options.append(_PRONOUN.sub(lambda _: speakers[0]["actor"], sentence, count=1))
        antecedent = _simple_actor(previous)
        # Two consecutive summary bullets can describe different events.
        if antecedent:
            options.append(_PRONOUN.sub(lambda _: antecedent, sentence, count=1))
    if not _SCOPE.search(sentence):
        # An incidental manner phrase can be omitted. A conditional or
        # another independent predicate stays part of its own assertion.
        main = re.split(r",\s+(?:turning|using|walking|running)\b", sentence, maxsplit=1)[0]
        if sentence_tokens == fragment_tokens:
            options.extend(_clauses(main))
    # A present-perfect participial clause supplies an earlier completed
    # action of the same subject, even within a sentence with consequences.
    completed = re.fullmatch(r"(.+?) (?:is|are|was|were) [^,]+, having (\w+\b.*?)(?:, so\b.*)?", fragment.strip())
    if completed and not _SCOPE.search(sentence[:sentence.find(fragment)].rsplit('"', 1)[-1] + fragment):
        options.append(f"{completed[1]} {completed[2]}")
    possession = re.search(r"(?P<owner>(?:the )?\w+)\s+—\s+(?P<items>his |her |their )(?P<rest>.+)", sentence)
    if possession and sentence_tokens == fragment_tokens:
        properties = possession["items"] + possession["rest"]
        owners = set(re.findall(r"\b(?:his|her|their) ", properties))
        if len(owners) == 1:
            properties = properties.replace(possession["items"], "")
            options.append(f"{possession['owner']}'s {properties}")
    return options


def _role_parts(tokens: tuple[str, ...]) -> tuple[tuple[str, ...], str, tuple[str, ...]]:
    for index, word in enumerate(tokens):
        if index and word in _WORD_FORMS:
            return tokens[:index], word, tokens[index + 1:]
    return (), "", ()


def _discrepancy(claim: str, source: list[str], aliases: Mapping[str, str]) -> str:
    claim_tokens = _tokens(claim, aliases)
    actor, action, affected = _role_parts(claim_tokens)
    if not source:
        return "the attachment does not establish a distinct assertion at this target"
    for sentence in source:
        source_tokens = _tokens(sentence, aliases)
        source_actor, source_action, source_affected = _role_parts(source_tokens)
        if not action or action != source_action:
            continue
        if actor != source_actor and affected == source_affected:
            return f"actor or owner differs: the source gives {' '.join(source_actor)}"
        if actor == source_actor and affected != source_affected:
            if _SCOPE.search(sentence) and not _SCOPE.search(claim):
                return "the source qualifies the assertion through uncertainty, negation, speech or a condition"
            if any(token.isdecimal() for token in affected + source_affected):
                return "the cited action uses a different count, counted referent or numerical qualification"
            return "the cited actor performs this action with a different recipient, object or qualification"
    if any(_SCOPE.search(sentence) or _SPEAKER.search(sentence) for sentence in source) and not _SCOPE.search(claim):
        return "the excerpt does not establish the assertion with that actor, relation or degree of certainty"
    return "the cited excerpt does not establish this actor, action, recipient or other material detail together"


def check_claim_support(
    text: str,
    evidence: Sequence[SupportEvidence],
    *,
    aliases: Mapping[str, str] | None = None,
) -> SupportIssue | None:
    """Find the first assertion without bounded support in an admitted excerpt."""
    aliases = aliases or {}
    sources = [(item, _source_clauses(item, aliases)) for item in evidence]
    for _, _, sentence in _sentences(_plain(text)):
        for clause in _clauses(sentence):
            claim = _tokens(clause, aliases)
            if not claim:
                continue
            if any(claim == _tokens(source, aliases) for _, clauses in sources for source in clauses):
                continue
            if not sources:
                return SupportIssue(clause, "", "no support excerpt is attached")
            item, variants = max(
                sources,
                key=lambda entry: len(set(claim) & set(_tokens(entry[0].assertion, aliases))),
            )
            return SupportIssue(clause, item.target, _discrepancy(clause, variants, aliases))
    return None
