# Data Model

| Entity | Fields and invariants |
| --- | --- |
| Installed command | Exact public name, owning package and callable reference. Each name is unique in CampaignGenerator's installed command inventory. |
| Presentation entry | Installed name, human-readable group and short description. It annotates discovery and has no role in eligibility or dispatch. |
| Invocation | Selected name and unchanged ordered argument tokens. Inherit the caller's working directory, environment and streams. |
| Invocation result | Standalone-equivalent output and exit behavior, or an actionable unknown-command error from the hub. |

The index is generated from installed metadata plus optional presentation details. It produces no campaign state. The check for duplicate or missing registrations uses the packaged inventory so a name cannot silently shadow another registered tool.
