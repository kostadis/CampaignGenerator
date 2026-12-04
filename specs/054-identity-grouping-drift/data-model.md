# Data Model

| Record | Fields | Rules |
| --- | --- | --- |
| Reviewed identity group | Source, member names, approved or rejected disposition | Preserve existing per-source applicability and registry comparison. Only admitted identity evidence contributes group members to presence accounting. |
| Transcription pair | Wrong form, corrected form, glossary source | Supports the projection conflict check. It never becomes a registry alias through these commands. |
| Source notice | Campaign-relative path, reason | Identifies an excluded or unreadable source. It carries no identity verdict and does not contribute to grouping or presence counts. |
| Identity projection | Canonical entity name to list of legitimate aliases | Preserve the current JSON representation. Refresh regenerates it from the registry after checking existing output conflicts. |
