# Extraction and dossier contracts

## Extraction

Extend the existing bullet grammar with an indented metadata line immediately following its candidate. Proposed syntax:

~~~text
- Unla Key casts forcecage against the SEER. [ch 083 / 083.05]
  @support {"assertion":"Unla Key casts forcecage against the SEER","chapter":83,"target":"083.05","excerpt":"<verbatim text from 083.05>"}
~~~

The example illustrates shape only. A test fixture must substitute actual source wording. Repeat the metadata line for multiple clauses or targets. Parse it before the existing nested-bullet and quotation checks, and apply those checks to the original bullet. Reject a missing, misplaced or invalid attachment explicitly without attaching it to the next candidate. Retain existing structural drop reasons for malformed notes. For a structurally valid unsupported note use `unsupported-claim` with a detail such as wrong actor, missing qualification or excerpt outside cited target. Exclude dropped text from the checked-note stream. Reports may include it for review.

Existing checked JSON remains readable with absent support metadata. Never advertise an old result as support-checked. A selected re-extraction replaces only its requested scope and may produce a mixture of explicitly identifiable legacy and newly checked chunks. Reuse requires matching source, audience, prompt and checker revision.

## Dossier verification

A finding identifies the section and line, the sentence, the target, what differs and the allowed source text. Include the checked bullet for same-event disagreement. Both Identity and Last Observed State can yield findings. Preserve the existing number/ordinal and same-citation review categories where applicable. Show a single finding with both comparison details when the same mismatch is discovered by both checks. A separate mistaken sentence remains separately locatable.

An advisory-only dossier keeps its passing verdict and existing publication eligibility. A malformed citation, unsupported direct quotation or missing required manual edit continues through its current blocking path. Reports and launcher views must agree on severity and location. Restricted views use only evidence already admitted for that audience, including evidence used to construct counts, diagnostics and excerpts.
