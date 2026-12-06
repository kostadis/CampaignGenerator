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
    "die": "die dies died dying",
    "revive": "revive revives revived reviving",
    "return": "return returns returned returning",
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
    r"thought|thinks?|doubts?|doubted|denies|denied|said|says?|reports?|reported|relays?|relayed|claims?|claimed|"
    r"hopes?|wanted|wants?|plans?|planned|imagines?|imagined|rumou?red|rumou?r)\b",
    re.IGNORECASE,
)
_QUOTED = re.compile(r'"[^"]*"')
_BOUNDARY = re.compile(
    r"[.!?;]+(?=\s|$)|\n(?:[ \t]*\n)+|\n(?=[ \t]*(?:#{1,6}[ \t]|[-+*][ \t]|>[ \t]|\d+\.[ \t]))",
)
_SOURCE_ANCHOR = re.compile(r"^[ \t]*<!--\s*anchor:[^\n]+?-->[ \t]*(?:\n|$)", re.M)
_HEADING_LINE = re.compile(r"^[ \t]*#{1,6}[ \t]+[^\n]+\n", re.M)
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
    boundaries = [(match.start(), match.end()) for match in _BOUNDARY.finditer(masked)]
    boundaries.extend(match.span() for match in _SOURCE_ANCHOR.finditer(text))
    boundaries.extend((match.end() - 1, match.end()) for match in _HEADING_LINE.finditer(masked))
    for left, right in sorted(boundaries):
        if left < start:
            continue
        sentence = text[start:left].strip(" \t\n-")
        if sentence:
            result.append((start, left, sentence))
        start = right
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


_SCENERY_OBJECTS = {"bridge", "door", "gate", "hatch", "window"}
_TIME_ADJUNCT = re.compile(r"^(?:at|by) (?:dawn|dusk|noon|midnight)$", re.I)


def _simple_actor(sentence: str, pronoun: str) -> str:
    """Resolve only an explicit singular subject with no plausible second referent."""
    actor = _actor(sentence)
    if not re.fullmatch(rf"(?:[Tt]he )?{_NAME}", actor) or re.search(r"\b(?:and|or)\b", actor):
        return ""
    predicate = _FIRST_VERB.match(sentence[len(actor):].lstrip())
    if not predicate:
        return ""
    tail = predicate.string[predicate.end():].strip()
    lemma = _LEMMA[predicate[0].casefold()]
    if not tail or _TIME_ADJUNCT.fullmatch(tail) or (
        lemma == "be" and tail.casefold() in {"alive", "dead", "missing", "imprisoned", "departed"}
    ):
        return actor
    # The object in an ordinary door-opening clause cannot be the
    # antecedent of a personal pronoun. For other objects, do not guess
    # whether an unnamed or uncapitalized participant could be intended.
    object_name = re.fullmatch(r"(?:the|a|an) (\w+)", tail, re.I)
    if (
        pronoun.casefold() in {"he", "she"} and lemma == "open"
        and object_name and object_name[1].casefold() in _SCENERY_OBJECTS
    ):
        return actor
    return ""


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
        topic = re.fullmatch(
            rf"((?:The )?{_NAME})\?(?:\s+The same group that (?:tried to )?"
            r"(?:attack(?:ed)?|assassinat(?:e|ed)|ambush(?:ed)?|hunt(?:ed)?) (?:me|us)\?)?",
            utterance.strip(),
        )
        referent = topic[1] if topic else ""
    return clauses


def _source_clauses(item: SupportEvidence, aliases: Mapping[str, str]) -> list[tuple[str, int, int]]:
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
            excerpts.extend((variant, start, stop) for variant in _source_variants(sentence, previous, fragment, aliases))
            excerpts.extend(_quoted_suffix_variants(context, start, stop, offset, len(excerpt)))
            if heading and _tokens(sentence, aliases) == _tokens(fragment, aliases):
                if re.match(r"^(?:A|An)\s", sentence):
                    excerpts.append((f"{heading} is {sentence}", start, stop))
                elif _FIRST_VERB.match(sentence) or (not previous and _PRONOUN.match(sentence)):
                    predicate = _PRONOUN.sub("", sentence, count=1).strip()
                    excerpts.append((f"{heading} {predicate}", start, stop))
        previous = sentence
    return excerpts


def _quoted_suffix_variants(
    context: str, start: int, stop: int, offset: int, excerpt_length: int,
) -> list[tuple[str, int, int]]:
    """Admit a complete narrated suffix inside the actual excerpt, retaining scope and position.

    Keep sentence segmentation unchanged: postposed attribution and adjacent
    dialogue still need the full containing sentence for their interpretation.
    """
    sentence = context[start:stop]
    masked = _QUOTED.sub(lambda match: " " * len(match[0]), sentence)
    for quote in _QUOTED.finditer(sentence):
        if quote[0][-2:-1] not in {".", "!", "?"}:
            continue
        suffix_start = start + quote.end()
        while suffix_start < stop and context[suffix_start].isspace():
            suffix_start += 1
        if suffix_start < offset or stop > offset + excerpt_length:
            continue
        suffix = context[suffix_start:stop]
        first = re.match(r"[*_]*([^\W\d_])", suffix)
        if not first or not first[1].isupper():
            continue
        # Leave question-bearing reports to the existing dialogue matcher;
        # token equality alone cannot distinguish them from an affirmation.
        if any("?" in quoted[0] for quoted in _QUOTED.finditer(suffix)):
            continue
        # Completed reported speech may precede independent narration. Other
        # qualifications still govern the enclosing sentence and cannot be lost.
        reports = {"say", "says", "said", "report", "reports", "reported",
                   "relay", "relays", "relayed", "claim", "claims", "claimed"}
        if any(match[0].casefold() not in reports
               for match in _SCOPE.finditer(masked, 0, quote.start())):
            continue
        if re.search(r"\b(?:when|while|because|although|whether|whenever|provided|assuming|before|after)\b",
                     masked[:quote.start()], re.I):
            continue
        return [(variant, suffix_start, stop)
                for variant in (suffix, *_clauses(suffix), *_speech_clauses(suffix))]
    return []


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
    pronoun = _PRONOUN.match(sentence)
    if sentence_tokens == fragment_tokens and pronoun:
        antecedent = _simple_actor(previous, pronoun[0])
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


_STATE_TIME = {"then", "later", "now", "finally", "subsequently", "afterward", "afterwards"}
_PRIOR_STATE = re.compile(r"\b(?:earlier|previously|formerly|once)\b", re.I)
_SENTENCE_LEADING_SCOPE = re.compile(
    r"^\s*(?:if|unless|until|perhaps|possibly|allegedly|probably|rumou?red)\b", re.IGNORECASE,
)
_CLAUSE_INTRO_SCOPE = re.compile(
    r"\b(?:if|unless|until|whether|though|although|because|since|so\s+that)\b", re.IGNORECASE,
)
_COMPLEMENT_SCOPE = re.compile(
    r"\b(?:believes?|believed|thought|thinks?|doubts?|doubted|denies|denied|"
    r"said|says?|reports?|reported|relays?|relayed|claims?|claimed|"
    r"hopes?|wanted|wants?|plans?|planned|imagines?|imagined|rumou?red|rumou?r|"
    r"appears?|seems?|pretends?|pretended|poses?|posed|tries|tried|attempts?|attempted)\b",
    re.IGNORECASE,
)
_VITAL_CONJUNCTION = re.compile(r",?\s+(?:and|but)\s+", re.IGNORECASE)
_VITAL_AUX = re.compile(r"\b(?:has|have|had|will|would|may|might|can|could|did|does|do)\b", re.IGNORECASE)
_VITAL_LEAD_TIME = re.compile(
    rf"^(?:{'|'.join(sorted(_STATE_TIME, key=len, reverse=True))}),?\s+",
    re.IGNORECASE,
)
_VITAL_ADJUNCT_PREPS = frozenset(
    "in at on during near by after before under over outside inside within from".split()
)
_VITAL_IRREGULAR_VERBS = frozenset(
    "began blew bore broke brought built bought caught came crept dealt drank drew dreamt fell felt fled flew "
    "fought found gave grew heard held hid kept knelt knew laid leapt left learnt lost made meant met paid ran "
    "rose sang sank saw sent slept sold sought spoke spelt spent stood stole struck swore taught told tore "
    "threw took wept went woke won wore".split()
)
_CLOSED_NP_OBJECT = re.compile(
    r"^(?:it|them|this|nothing|everything|news|victory|defeat|success|failure|"
    r"(?:the|a|an|her|his|their|its|our|my|this)\s+(?:[a-z]+(?:['’]s)?\s+){0,2}[a-z]+)$",
    re.IGNORECASE,
)
_VITAL_SUBJECT = rf"(?:(?:[Tt]he|[Aa]|[Aa]n)\s+(?:{_NAME}|[a-z][\w'’-]*)|{_NAME}|[Hh]e|[Ss]he|[Ii]t|[Tt]hey|[Ww]e|[Yy]ou)"
_VITAL_EXPLICIT_CLAUSE_START = re.compile(rf"^{_VITAL_SUBJECT}\s+[a-z][\w'’-]*")


def _is_closed_np_object(tail: str) -> bool:
    """Whether ``tail`` after a reporting/epistemic verb is clearly a simple NP, not a clause."""
    cleaned = tail.strip(" ,;.")
    if not cleaned:
        return True
    if not _CLOSED_NP_OBJECT.fullmatch(cleaned):
        return False
    words = cleaned.casefold().split()
    if any(w in _VITAL_IRREGULAR_VERBS for w in words) or _FIRST_VERB.search(cleaned) or _VITAL_AUX.search(cleaned):
        return False
    # Reject a trailing past-tense verb after a noun (`the ambush failed`).
    if len(words) >= 3 and words[-1].endswith("ed"):
        return False
    return True


def _has_open_scope(left: str) -> bool:
    """Whether a scope marker in ``left`` can govern a following coordinated clause."""
    if _CLAUSE_INTRO_SCOPE.search(left):
        return True
    for match in _COMPLEMENT_SCOPE.finditer(left):
        tail = left[match.end():].strip()
        if not _is_closed_np_object(tail):
            return True
    return False


def _vital_clauses(sentence: str) -> list[str]:
    """Split independent coordinated clauses for vital-state tracking without leaking scope."""
    if sentence.startswith("#") or _SENTENCE_LEADING_SCOPE.match(sentence):
        return []
    current = sentence
    clauses: list[str] = []
    while True:
        masked = _QUOTED.sub(lambda m: " " * len(m[0]), current)
        for conjunction in _VITAL_CONJUNCTION.finditer(masked):
            left = current[:conjunction.start()]
            right = current[conjunction.end():]
            if not re.search(r"\b[a-z]{2,}\b", left) or _has_open_scope(left):
                continue
            right_trimmed = _VITAL_LEAD_TIME.sub("", right.strip(), count=1)
            verb = _FIRST_VERB.search(right_trimmed)
            if verb:
                subject = right_trimmed[:verb.start()].strip()
                if subject:
                    if not re.fullmatch(_VITAL_SUBJECT, subject):
                        continue
                    clauses.append(left)
                    current = right_trimmed
                    break
                if _SCOPE.search(left) or _PRIOR_STATE.search(left) or _QUOTED.search(left):
                    continue
                actor = _actor(left)
                if not actor:
                    continue
                clauses.append(left)
                current = f"{actor} {right_trimmed}"
                break
            if _FIRST_VERB.search(left) and _VITAL_EXPLICIT_CLAUSE_START.match(right_trimmed):
                clauses.append(left)
                current = right_trimmed
                break
        else:
            break
    return [
        clause for clause in (*clauses, current)
        if not (_SCOPE.search(clause) or _QUOTED.search(clause) or _PRIOR_STATE.search(clause))
    ]


_QUOTE_REPORTS = frozenset(
    "say says said report reports reported relay relays relayed claim claims claimed".split()
)
_QUOTE_SUBORDINATOR = re.compile(
    r"\b(?:when|while|because|although|whether|whenever|provided|assuming|before|after)\b",
    re.IGNORECASE,
)


def _narrated_after_quotes(sentence: str) -> str | None:
    """Extract an independent narrated suffix after sentence-ending dialogue, honoring #734 scope guards."""
    current = sentence
    extracted = False
    while _QUOTED.search(current):
        masked = _QUOTED.sub(lambda match: " " * len(match[0]), current)
        next_suffix = None
        for quote in _QUOTED.finditer(current):
            if quote[0][-2:-1] not in {".", "!", "?"}:
                continue
            suffix = current[quote.end():].lstrip()
            if not suffix:
                continue
            first = re.match(r"[*_]*([^\W\d_])", suffix)
            if not first or not first[1].isupper():
                continue
            if any("?" in quoted[0] for quoted in _QUOTED.finditer(suffix)):
                continue
            if any(match[0].casefold() not in _QUOTE_REPORTS
                   for match in _SCOPE.finditer(masked, 0, quote.start())):
                continue
            if _QUOTE_SUBORDINATOR.search(masked[:quote.start()]):
                continue
            next_suffix = suffix
            break
        if next_suffix is None:
            break
        current = next_suffix
        extracted = True
    return current if extracted else None


def _later_vital_state(
    target: str, start: int, end: int, subject: tuple[str, ...], aliases: Mapping[str, str],
) -> str | None:
    """Find the final explicit life-state observation after the matched assertion."""
    target = _plain(target)
    previous = target[start:end].strip(" \t\n-")
    later_text = target[end:]
    latest = None
    for _, stop, sentence in _sentences(later_text):
        if sentence.startswith("#"):
            previous = ""
            continue
        pronoun = _PRONOUN.match(sentence)
        antecedent = _simple_actor(previous, pronoun[0]) if pronoun else ""
        previous = sentence
        if later_text[stop:stop + 1] == "?":
            continue
        if antecedent:
            sentence = _PRONOUN.sub(lambda _: antecedent, sentence, count=1)
        elif _QUOTED.search(sentence):
            narrated = _narrated_after_quotes(sentence)
            if narrated:
                sentence = narrated
        for clause in _vital_clauses(sentence):
            tokens = _tokens(clause, aliases)
            if tokens[:1] and tokens[0] in _STATE_TIME:
                tokens = tokens[1:]
            if tokens[:len(subject)] == subject:
                predicate = tuple(word for word in tokens[len(subject):] if word not in _STATE_TIME)
                if (
                    (predicate[:2] in {("be", "alive"), ("be", "revive")}
                     and (len(predicate) == 2 or predicate[2] in _VITAL_ADJUNCT_PREPS))
                    or (predicate[:3] == ("return", "to", "life")
                        and (len(predicate) == 3 or predicate[3] in _VITAL_ADJUNCT_PREPS))
                ):
                    latest = "alive"
                elif (
                    predicate[:1] == ("die",)
                    or (predicate[:2] in {("be", "dead"), ("be", "kill")}
                        and (len(predicate) == 2 or predicate[2] in _VITAL_ADJUNCT_PREPS))
                ):
                    latest = "dead"
            else:
                _, action, affected = _role_parts(tokens)
                if (
                    action in {"kill", "revive"}
                    and affected[:len(subject)] == subject
                    and (len(affected) == len(subject) or affected[len(subject)] in _VITAL_ADJUNCT_PREPS)
                ):
                    latest = "dead" if action == "kill" else "alive"
    return latest


def _final_vital_state(
    item: SupportEvidence,
    start: int,
    stop: int,
    subject: tuple[str, ...],
    aliases: Mapping[str, str],
    later_contexts: Mapping[str, Sequence[tuple[str, str]]] | None,
) -> tuple[str | None, str]:
    latest = _later_vital_state(item.context, start, stop, subject, aliases)
    superseding_target = item.target
    for later_anchor, later_context in (later_contexts or {}).get(item.target, ()):
        state = _later_vital_state(later_context, 0, 0, subject, aliases)
        if state is not None:
            latest = state
            superseding_target = later_anchor
    return latest, superseding_target


_PURSUIT_VERB = (
    r"(?:pursue|search(?:\s+for)?|seek|hunt(?:\s+for)?|investigate|follow|continue|complete|"
    r"recover|rescue|accept|take\s+up|help|aid|join|fulfill|honou?r|keep|carry\s+out|undertake)"
)
_PURSUIT_NOUN = (
    r"(?:search|quest|plan|lead|effort|pursuit|chase|trail|matter|case|hunt|mission|"
    r"investigation|inquiry|contract|deal|agreement)"
)
_SCOPED_ABANDONMENT_DECISION = re.compile(
    rf"\b(?:(?:decid(?:es?|ed|ing)|chos(?:e|en)|choos(?:es?|ing))\s+not\s+to\s+{_PURSUIT_VERB}|"
    rf"(?:refus(?:es?|ed|ing)|declin(?:es?|ed|ing))\s+to\s+{_PURSUIT_VERB}|"
    rf"decid(?:es?|ed|ing)\s+against\s+(?:pursuing|searching|seeking|hunting|investigating|following|"
    rf"continuing|completing|recovering|rescuing|accepting|taking\s+up|helping|aiding|joining|"
    rf"(?:the|its|their|his|her|this|that)\s+{_PURSUIT_NOUN})|"
    rf"no\s+longer\s+(?:pursues?|pursuing|seeks?|seeking|searches?|searching|hunts?|hunting|"
    rf"chases?|chasing|tracks?|tracking|intends?\s+to|plans?\s+to))\b",
    re.IGNORECASE,
)
_DIRECT_ABANDONMENT_CUE = re.compile(
    rf"\b(?:"
    rf"abandon(?:s|ed|ing)?|"
    rf"gav(?:e|en?)\s+up|giv(?:es?|ing)\s+up|"
    rf"drop(?:s|ped|ping)?\s+(?:the|its|their|his|her|this|that)\s+{_PURSUIT_NOUN}|"
    rf"call(?:s|ed|ing)?\s+off|"
    rf"abort(?:s|ed|ing)?|"
    rf"fors(?:ake[sn]?|ook)|"
    rf"walk(?:s|ed|ing)?\s+away\s+from|"
    rf"turn(?:s|ed|ing)?\s+(?:away|back)\s+from|"
    rf"ceas(?:es?|ed|ing)\s+(?:searching|looking|pursuing|chasing|hunting|investigating|tracking|trying|"
    rf"(?:the|its|their|his|her)\s+{_PURSUIT_NOUN})|"
    rf"stop(?:s|ped|ping)?\s+(?:searching|looking|pursuing|chasing|hunting|investigating|tracking|trying)|"
    rf"shelv(?:es?|ed|ing)|"
    rf"(?:set|sets|setting|put|puts|putting)\s+aside|"
    rf"le(?:ft|aves?|aving)\s+(?:the\s+{_PURSUIT_NOUN}|it|them)\s+behind|"
    rf"mov(?:es?|ed|ing)\s+on\s+from\s+(?:the|its|their|his|her|this|that)\s+{_PURSUIT_NOUN}|"
    rf"cut(?:s|ting)?\s+(?:its|their|his|her)\s+losses|"
    rf"forfeit(?:s|ed|ing)?|"
    rf"quit(?:s|ting)?|"
    rf"withdr(?:ew|aws?|awn|awing)\s+from\s+(?:the|its|their|his|her|this|that)\s+{_PURSUIT_NOUN}|"
    rf"cancel(?:s|led|ed|ling|ing)?"
    rf")\b",
    re.IGNORECASE,
)
_OPEN_THREAD_CUE = re.compile(
    r"\b(?:"
    r"began|begins?|beginning|"
    r"start(?:s|ed|ing)?|"
    r"commenc(?:es?|ed|ing)|"
    r"initiat(?:es?|ed|ing)|"
    r"launch(?:es|ed|ing)?|"
    r"set(?:s|ting)?\s+out|"
    r"embark(?:s|ed|ing)?|"
    r"under(?:took|takes?|taking)|"
    r"t(?:ook|akes?|aking)\s+up|"
    r"open(?:s|ed|ing)?\s+(?:a|an|the|its|their|his|her)\s+"
    r"(?:search|quest|hunt|investigation|inquiry|pursuit|effort|mission)|"
    r"continu(?:es?|ed|ing)|"
    r"resum(?:es?|ed|ing)|"
    r"persist(?:s|ed|ing)?|"
    r"ke(?:pt|eps?)\s+(?:searching|looking|hunting|tracking|pursuing|investigating|working|following|"
    r"trying|waiting|pressing|pushing)|"
    r"still|"
    r"remains?\s+(?:open|unresolved|unfinished|incomplete|missing|unsolved|unfound|at\s+large|ongoing|"
    r"underway|in\s+progress|unknown|unclear|unanswered|a\s+mystery)|"
    r"underway|in\s+progress|ongoing|unfinished|unresolved|unsolved|incomplete|not\s+yet|"
    r"search(?:es|ed|ing)?\s+for|"
    r"look(?:s|ed|ing)?\s+for|"
    r"hunt(?:s|ed|ing)?\s+for|"
    r"sought|seeks?|seeking|"
    r"pursu(?:es?|ed|ing)|"
    r"track(?:s|ed|ing)?|"
    r"investigat(?:es?|ed|ing)|"
    r"(?:is|are|was|were)\s+(?:searching|looking|hunting|seeking|tracking|pursuing|investigating|"
    r"preparing|planning|working|waiting)|"
    r"(?:agreed|agrees?|promised|promises?|vowed|vows?|swore|swears?|planned|plans?|decided|decides?|"
    r"intends?|intended|hopes?|hoped|wants?|wanted|needs?|needed|aims?|aimed|prepares?|prepared|"
    r"offered|offers?|tries|tried|attempts?|attempted)\s+to|"
    r"wonders?\s+(?:what|whether|if|how|where|who|why)|"
    r"plans?\s+(?:a|an|the|its|their|his|her)\s+(?:search|quest|hunt|investigation|mission|expedition)"
    r")\b",
    re.IGNORECASE,
)
_CLOSURE_NEGATION = re.compile(
    r"\b(?:not|never|cannot|can['’]t|won['’]t|wouldn['’]t|couldn['’]t|shouldn['’]t|"
    r"didn['’]t|doesn['’]t|don['’]t|isn['’]t|aren['’]t|wasn['’]t|weren['’]t|hasn['’]t|haven['’]t|hadn['’]t|"
    r"failed\s+to|unable\s+to|no\s+longer|found\s+no|refus(?:es?|ed|ing)\s+to|declin(?:es?|ed|ing)\s+to)\b",
    re.IGNORECASE,
)
_CLOSURE_MODAL_OR_SCOPE = re.compile(
    r"\b(?:if|unless|until|would|could|should|might|may|must|will|perhaps|possibly|allegedly|probably|"
    r"rumou?red|rumou?r|said|says?|reports?|reported|relays?|relayed|claims?|claimed|"
    r"believes?|believed|thought|thinks?|doubts?|doubted|denies|denied|"
    r"hopes?|hoped|wants?|wanted|plans?|planned|intends?|intended|tries|tried|attempts?|attempted|"
    r"pretends?|pretended|poses?|posed|appears?|seems?|imagines?|imagined)\b",
    re.IGNORECASE,
)
_PRENOMINAL_MODIFIER = re.compile(
    r"\b(?:the|a|an|his|her|their|its|this|that)\s+"
    r"(?:broken|captured|slain|closed|stolen|lost|missing|fallen|ruined|destroyed|trapped|mended|resolved)\s+"
    r"[a-z][\w'’-]*",
    re.IGNORECASE,
)
_INFINITIVE_PHRASE = re.compile(r"\bto\s+[a-z][\w'’-]*", re.IGNORECASE)
_SETTLED_OUTCOME_IDIOM = re.compile(r"\bnobody\s+could\s+say\s+what\s+became\s+of\b", re.IGNORECASE)
_RESOLUTION_CUE = re.compile(
    r"\b(?:"
    r"resolv(?:es?|ed)|"
    r"recover(?:s|ed)|"
    r"retriev(?:es?|ed)|"
    r"return(?:s|ed)\s+(?:(?:the|a|an|its|their|his|her)\s+\w+|to\s+life|home)|"
    r"complet(?:es?|ed)|"
    r"finish(?:es|ed)|"
    r"fulfill(?:s|ed)|"
    r"settl(?:es?|ed)|"
    r"end(?:s|ed)|"
    r"conclud(?:es?|ed)|"
    r"clos(?:es?|ed)|"
    r"solv(?:es?|ed)|"
    r"mend(?:s|ed)|"
    r"defeat(?:s|ed)|"
    r"sl(?:ay|ays|ew|ain)|"
    r"kill(?:s|ed)|"
    r"destroy(?:s|ed)|"
    r"rescu(?:es?|ed)|"
    r"free(?:s|d)|"
    r"sav(?:es?|ed)|"
    r"lift(?:s|ed)|"
    r"brok(?:e|en)|breaks?|"
    r"secur(?:es?|ed)|"
    r"captur(?:es?|ed)|"
    r"deliver(?:s|ed)|"
    r"found|finds?|"
    r"open(?:s|ed)\s+(?:the|a|an)\s+(?:gate|door|vault|portal|lock|chest|passage|way)|"
    r"le(?:aves?|ft)\s+without\s+a\s+word|depart(?:s|ed)|"
    r"claim(?:s|ed)\s+(?:the|a|an|his|her|their|its)\s+(?:prize|hoard|crown|throne|reward|bounty|title|victory)"
    r")\b",
    re.IGNORECASE,
)


def _closure_clauses(text: str) -> list[str]:
    clauses: list[str] = []
    for _, _, sentence in _sentences(_plain(text)):
        if sentence.startswith("#"):
            continue
        if _QUOTED.search(sentence):
            narrated = _narrated_after_quotes(sentence)
            if narrated:
                sentence = narrated
        if _SENTENCE_LEADING_SCOPE.match(sentence):
            clauses.append(sentence)
            continue
        current = sentence
        while True:
            masked = _QUOTED.sub(lambda m: " " * len(m[0]), current)
            for conjunction in _VITAL_CONJUNCTION.finditer(masked):
                left = current[:conjunction.start()].strip()
                right = current[conjunction.end():].strip()
                if not left or not right or _has_open_scope(left):
                    continue
                clauses.append(left)
                current = right
                break
            else:
                break
        if current.strip():
            clauses.append(current.strip())
    return clauses


def _clause_establishes_abandonment(clause: str) -> bool:
    if _QUOTED.search(clause) or _CLOSURE_MODAL_OR_SCOPE.search(clause):
        return False
    scoped = _SCOPED_ABANDONMENT_DECISION.search(clause)
    if scoped:
        remaining = clause[:scoped.start()] + " " + clause[scoped.end():]
        return not _CLOSURE_NEGATION.search(remaining)
    if _CLOSURE_NEGATION.search(clause):
        return False
    return bool(_DIRECT_ABANDONMENT_CUE.search(clause))


def _clause_establishes_resolution(clause: str) -> bool:
    if _QUOTED.search(clause):
        return False
    if _SETTLED_OUTCOME_IDIOM.search(clause):
        return True
    if (
        _CLOSURE_NEGATION.search(clause)
        or _CLOSURE_MODAL_OR_SCOPE.search(clause)
        or _OPEN_THREAD_CUE.search(clause)
        or _DIRECT_ABANDONMENT_CUE.search(clause)
        or _SCOPED_ABANDONMENT_DECISION.search(clause)
    ):
        return False
    cleaned = _PRENOMINAL_MODIFIER.sub(" ", clause)
    cleaned = _INFINITIVE_PHRASE.sub(" ", cleaned)
    return bool(_RESOLUTION_CUE.search(cleaned))


def _closure_tag_issue(
    closure_tag: str, text: str, matched_sources: Sequence[tuple[SupportEvidence, str]],
) -> SupportIssue | None:
    target = matched_sources[0][0].target if matched_sources else ""
    clauses = _closure_clauses(text)
    for _, source in matched_sources:
        clauses.extend(_closure_clauses(source))
    if closure_tag == "ABANDONED":
        if not any(_clause_establishes_abandonment(clause) for clause in clauses):
            return SupportIssue(text, target, "the cited excerpt does not establish that this thread was abandoned")
        return None
    if closure_tag == "RESOLVED":
        if not any(_clause_establishes_resolution(clause) for clause in clauses):
            return SupportIssue(
                text, target,
                "the cited excerpt does not establish that this thread was resolved",
            )
    return None


def check_claim_support(
    text: str,
    evidence: Sequence[SupportEvidence],
    *,
    aliases: Mapping[str, str] | None = None,
    current_state: bool = False,
    later_contexts: Mapping[str, Sequence[tuple[str, str]]] | None = None,
    closure_tag: str | None = None,
) -> SupportIssue | None:
    """Find the first assertion without bounded support in an admitted excerpt."""
    aliases = aliases or {}
    sources = [(item, _source_clauses(item, aliases)) for item in evidence]
    matched_sources: list[tuple[SupportEvidence, str]] = []
    for _, _, sentence in _sentences(_plain(text)):
        for clause in _clauses(sentence):
            claim = _tokens(clause, aliases)
            if not claim:
                continue
            matches = [
                (item, source, start, stop)
                for item, clauses in sources for source, start, stop in clauses
                if claim == _tokens(source, aliases)
            ]
            if matches:
                matched_sources.append((matches[0][0], matches[0][1]))
                subject, action, affected = _role_parts(claim)
                if current_state and action == "be" and affected in {
                    ("alive",), ("dead",), ("missing",), ("imprisoned",), ("departed",),
                }:
                    outcomes = [
                        _final_vital_state(item, start, stop, subject, aliases, later_contexts)
                        for item, _, start, stop in matches
                    ]
                    if affected in {("alive",), ("dead",)}:
                        superseded = all(state not in {None, affected[0]} for state, _ in outcomes)
                    else:
                        superseded = all(state == "dead" for state, _ in outcomes)
                    if superseded:
                        return SupportIssue(clause, outcomes[0][1], "a later observation changes this status")
                continue
            if not sources:
                return SupportIssue(clause, "", "no support excerpt is attached")
            item, variants = max(
                sources,
                key=lambda entry: len(set(claim) & set(_tokens(entry[0].assertion, aliases))),
            )
            return SupportIssue(clause, item.target, _discrepancy(clause, [source for source, _, _ in variants], aliases))
    if closure_tag in {"RESOLVED", "ABANDONED"} and matched_sources:
        return _closure_tag_issue(closure_tag, text, matched_sources)
    return None
