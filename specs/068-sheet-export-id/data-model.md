# Data Model: Attribute Sheets by Export ID

## Character mapping

- `PartyCharacter.dndbeyond_id` is optional. Existing entries without it remain valid. Store canonical positive ASCII decimal digits as a string. Accept a positive YAML integer and normalize decimal text to the same representation. Reject booleans, zero, negative values, fractions and non-decimal text. The editor sends no ID when the field is cleared.
- Check uniqueness across character records for new roster writes. An importer reading a hand-edited duplicate resolves that ID as ambiguous and can still admit unrelated IDs. A player-level ID and the existing `sheet_name` alias have no import role. Preserve both fields for their existing independent uses.
- The roster continues to own the sheet directory, canonical basename and player binding through existing configuration. Existing basename and directory refusals remain applicable.

## Import preflight

| Field | Meaning |
|-------|---------|
| Submitted path and basename | The selected input as written by the operator, used to parse the export ID and report outcomes |
| Resolved PDF path | Source to read after preflight finds that it exists and is readable |
| Export ID | Canonical decimal segment after the final underscore |
| Roster character and destination | The unique character and validated sheet destination from the selected campaign roster |
| Result | Eligible, refused, converted, or failed, with a per-file reason where applicable |

Preflight finishes for the entire submitted list before client construction. Compare resolved destinations and character identity across the eligible entries. Multiple eligible entries for the same destination or character are all refused. An eligible item is passed to the conversion renderer with its already chosen destination. Before publication, confirm the selected ID, character and destination still agree with the approved roster entry. Refuse if that mapping changed during conversion.

## Live sheet and archive

Retain the existing directory lock, level-derived archive of the displaced sheet, exclusive archive slot creation and atomic replacement. Compute archive state under that lock from the live sheet about to be displaced. Rejected or failed conversions make no changes to that input's sheet or archive through the normal pipeline. Archive errors still leave an actionable per-file outcome. An immutable import decision exists only for the current command and adds no persisted workflow state.
