# Research: Attribute Sheets by Export ID

## Ownership and representation

**Decision** — Add optional `dndbeyond_id` to `PartyCharacter` in `party.yaml`. Treat it as a canonical positive decimal identifier. Accept decimal text and a positive YAML integer, storing the canonical digits as text. A blank editor field clears the optional mapping.

**Rationale** — The same player can play more than one character. The current player field is unused for attribution. Canonical decimal comparison prevents a padded spelling from becoming a second identity. The existing model, atomic save path and shared party editor already own character data.

**Alternatives considered** — Reuse the player field, infer an ID for a sole player binding, or introduce a second mapping file. Each moves the decision away from the authored character record.

## Authority and import modes

**Decision** — Parse the original submitted basename before resolving the PDF path, using the final underscore and a positive decimal ID. Treat a missing or invalid explicitly selected roster as an error in roster mode. Keep deliberate explicit-output conversions outside roster selection. A roster failure never switches modes.

**Rationale** — The current command reads the PDF, calls the model and matches its title. The current shared config helper can downgrade a missing config to absent. Neither behavior should decide where a roster-backed file lands. A path alias also must not supply a different basename during resolution.

**Alternatives considered** — Match the model title, consult the player record, search the PDF for an ID, or migrate hand-renamed files. The GM chose the original export filename.

## Preflight and existing sheet custody

**Decision** — Inspect the entire explicit batch first. Build an ID-to-candidates index, resolve each parsed ID, run the existing destination checks, and group otherwise eligible entries by resolved destination. Reject every competitor and proceed with independent inputs. Keep the existing requirement that the declared sheet basename agrees with the roster name.

**Rationale** — The existing converter reports per-file refusals. Rejecting every input in a collision avoids relying on order. The existing write helper locks the destination directory, creates an exclusive archive and atomically installs the new sheet. Keep that transaction and re-evaluate live archive conditions under its lock.

**Alternatives considered** — Convert first and decide later, use the first candidate, or abort the entire batch for a bad input. Those choices weaken either custody or existing batch behavior.

## App integration

**Decision** — Add the roster field through the existing party editor and persistence route. Keep parsing, preflight and error decisions on the CLI side. Update the existing mode guidance to prompt for original export filenames and show how to fix missing mappings.

**Rationale** — The Setup route already forwards the PDF path list and config option and merges subprocess output for the browser. A second parser in the browser could disagree with the CLI.

**Alternatives considered** — Add a new upload endpoint, new import command or duplicate client-side ID resolution. The current surfaces are sufficient.
