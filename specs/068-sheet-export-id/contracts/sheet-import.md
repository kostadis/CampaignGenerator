# Contract: Roster-backed Sheet Import

## Roster

A GM can add the optional ID through the existing party roster editor or by editing the campaign roster.

```yaml
characters:
  - name: Orsik
    sheet: docs/party/Orsik.md
    dndbeyond_id: "67390528"
```

The valid directory and basename rules from Feature 008 apply. The saved field is visible when the roster is reloaded. Duplicate submissions through the roster editor are rejected with enough information to locate the conflicting entries.

## CLI

Use the existing command with an explicitly selected party config and one or more PDF paths. The current working directory remains the campaign base for roster paths.

```bash
dnd_sheet --party-config config/party.yaml docs/imports/kostadis1_67390528.pdf
```

A submitted basename must be a nonempty prefix, an underscore, a positive decimal ID and the PDF extension. Match the final underscore, accept a case-insensitive extension, and ignore the prefix during attribution. There is no automatic crossover from roster mode to default output. Explicit single-file or directory output still selects standalone conversion. Reject a supplied single-file output argument with multiple inputs as invalid rather than using it to bypass roster mode.

| Input or outcome | Observable behavior |
|------------------|--------------------|
| Eligible original export | Report the basename, matched character and destination. Convert after the complete batch preflight. |
| Missing, renamed, malformed or unreadable export | Report the affected file and what needs correcting. No model call for that file. |
| Missing or ambiguous character mapping | Identify the export ID and selected roster in the refusal. No model call for that file. |
| Multiple inputs compete for one character or destination | Report the competing files and refuse each competitor before the first conversion. |
| Missing or unusable explicitly requested roster | Report the roster failure and refuse roster-backed inputs. |
| Failure during conversion or writing | Report a failed item, preserve sheet/archive custody and continue eligible independent inputs where possible. |

The existing nonzero exit behavior for per-file refusals also covers failures. A mixed exit can include successfully saved independent files. Retain existing successful archive and save reports.

## Web

The shared roster editor saves the optional field through the existing party-character API. Setup → D&D Sheet submits the chosen PDF paths and config to the existing `/api/setup/run/dnd-sheet` route and displays the CLI's per-file messages. The page explains the original filename rule and where to correct the mapping. The router and browser do not infer filename identity. Verify labels, keyboard reachability, scrolling, and shared styles at 1280×720 and 1024×600.
