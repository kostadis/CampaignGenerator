"""Regression coverage for #734: quoted punctuation cannot swallow later narration."""
import json
from pathlib import Path

import pytest

from pipelines.summary_native import notes
from pipelines.summary_native.claim_support import SupportEvidence, check_claim_support


@pytest.mark.parametrize('prefix', [
    '"Start here." ',
    'Mira said, "Start here." ',
    '"Start here!" ',
    '"Start here?" ',
    '"Wait. Start here." ',
    '“Start here.” ',
])
@pytest.mark.parametrize('explicit_offset', [False, True])
def test_literal_narration_after_dialogue_keeps_its_own_support(prefix, explicit_offset):
    assertion = 'Ren opens the gate.'
    context = prefix + assertion
    evidence = SupportEvidence(assertion, '001.01', assertion, context,
                               len(prefix) if explicit_offset else None)
    assert check_claim_support(assertion, [evidence]) is None


def test_checked_event_after_quoted_sentence_is_not_dropped():
    assertion = ('Gai explains that the companions will be sold into the city as slaves '
                 'for the Arena, find the Tinfellows, and he will help orchestrate an escape.')
    target = '004.02'
    context = '### 004.02 The plan\n\n"Gai has a plan." ' + assertion + '\n'
    source = '## Scenes\n' + context
    raw = ('## Events\n- ' + assertion + ' [ch 004 / 004.02]\n  @support ' +
           json.dumps(dict(assertion=assertion, chapter=4, target=target,
                           excerpt=assertion, offset=context.index(assertion))) + '\n' +
           ''.join('\n## ' + h + '\n- (none)\n' for h in
                   ['Concluded', 'Threads', 'NPC Status', 'World', 'Party']))
    chapter = notes.Chapter(4, Path('source.md'), source, {target})
    checked = notes.check_chunk(raw, [chapter])
    assert len(checked.kept('event')) == 1
    assert not checked.drops
    assert not checked.missing


@pytest.mark.parametrize('context,excerpt,claim', [
    ('"Mira escapes." Ren opens the gate.', 'Mira escapes.', 'Mira escapes.'),
    ('"Mira escapes!" Ren opens the gate.', 'Mira escapes!', 'Mira escapes.'),
    ('"Mira escapes?" Ren opens the gate.', '"Mira escapes?"', 'Mira escapes.'),
    ('Mira: "Jory escaped?" Ren opens the gate.', 'Mira: "Jory escaped?"',
     'Mira says Jory escaped.'),
    ('"Mira escapes." Jory said. Ren opens the gate.', 'Mira escapes.', 'Mira escapes.'),
    ('"Mira escapes." The guard reported. Ren opens the gate.', 'Mira escapes.', 'Mira escapes.'),
    ('Jory says, "Mira escapes." Ren opens the gate.', 'Mira escapes.', 'Mira escapes.'),
    ('"Start here." Borin doubts that Ren opens the gate.', 'Ren opens the gate.', 'Ren opens the gate.'),
    ('"Start here." Ren opens the gate only if Jory pays.', 'Ren opens the gate', 'Ren opens the gate.'),
    ('"Start here." Ren opens the gate.', 'Ren opens the gate.', 'Mira opens the gate.'),
    ('"Start here." Ren opens the gate.', 'Ren opens the gate.', 'Ren opens the door.'),
])
def test_dialogue_boundaries_do_not_admit_questions_or_remove_scope(context, excerpt, claim):
    evidence = SupportEvidence(claim, '001.01', excerpt, context, context.index(excerpt))
    assert check_claim_support(claim, [evidence]) is not None
