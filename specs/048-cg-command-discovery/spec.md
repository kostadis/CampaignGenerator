# Feature Specification: Discover and Run CampaignGenerator Commands with cg

**Feature Branch** `spec/cg-command-discovery`

**Created** 2026-11-28

**Status** Draft

**Input** [#687, Add a top-level cg command for discovering and running CampaignGenerator tools](https://github.com/kostadis/CampaignGenerator/issues/687).

## User Scenarios & Testing

### User Story 1 — Find the right command from one place (Priority P1)

A user who has installed CampaignGenerator can run `cg --help` and find the public command for their task. They can do this outside a checkout, before setting up a campaign or configuring a model backend.

**Why this priority** — Discovering the available tools should require remembering one command.

**Independent test** — Install CampaignGenerator from its wheel in a clean environment, change into an unrelated directory, and compare `cg --help` with the package's public command inventory.

1. **Given** an installed wheel and a directory without campaign configuration, **when** the user runs `cg --help`, **then** help succeeds and shows every public CampaignGenerator command once, with its installed name and a short description.
2. **Given** a freshly installed public command in the same package, **when** the user opens the index again, **then** the command is discoverable from the package's command inventory without maintaining a second dispatch list.
3. **Given** no network, model credentials or optional backend configuration, **when** the user runs `cg` or `cg --help`, **then** they can still read the command index without initializing a child command.

### User Story 2 — Inspect and run a command through cg (Priority P1)

A user finds a command and asks for its help or runs it through `cg`. The command interprets the same flags, nested actions, workspace, and configuration as its existing standalone invocation.

**Why this priority** — Discovery should lead directly to a working invocation whose semantics users and scripts already know.

**Independent test** — Run a direct command and a nested command through both entry points, then compare help content, forwarded argument values, workspace context, output and exit status.

1. **Given** the command `prep`, **when** the user runs `cg prep --help`, **then** the selected command's usage and options are available with equivalent help content.
2. **Given** a nested action such as `story_decision answered` or `registry check`, **when** the user appends `--help`, **then** the nested action shows its own help.
3. **Given** valid flags and positional values, including a value containing spaces, **when** the command is run through `cg`, **then** argument boundaries and order, workspace resolution, input/output behavior, and exit status match the standalone command.
4. **Given** an installed server command without a help parser, **when** the user runs `cg <server> --help` or `cg <server> -h`, **then** the launcher shows its purpose and usage without loading or starting the server.

### User Story 3 — Recover from mistakes and retain current invocations (Priority P2)

A user who mistypes a command gets a clear correction path. Existing users, skills, and scripts can keep invoking standalone commands with their current arguments.

**Why this priority** — A discovery entry point should be safe to adopt one invocation at a time.

**Independent test** — Invoke an unknown name, a legitimate command that rejects its flags, a command whose optional dependency is unavailable, and a representative set of existing standalone scripts.

1. **Given** an unknown top-level command name, **when** invoked through `cg`, **then** the result identifies that name, points to `cg --help`, and exits with a nonzero status without selecting another command.
2. **Given** a selected command that needs an unavailable optional dependency, **when** it is invoked, **then** its failure is surfaced for that invocation. The index and unrelated commands remain available.
3. **Given** existing automation that calls `prep`, `registry` or `story_decision` directly, **when** it runs with the new package, **then** its standalone names and invocation behavior remain available.

### Edge Cases

- Exact standalone names may use underscores or hyphens. The command index shows the names accepted by `cg`.
- Help-only calls to server entry points without a help parser return a launcher usage note. Run the server normally through its exact command name.
- Selected commands may use their own help flags, nested action names, repeated options, values beginning with a dash, or an end-of-options delimiter. Preserve the original argument sequence for the child command.
- A selected command may print diagnostics to standard error, return a nonzero exit status, or interact with standard input. The umbrella invocation preserves that behavior.
- Other installed packages may expose unrelated console commands. Discovery and dispatch stay scoped to CampaignGenerator's public command inventory.
- A missing or duplicate public command registration is detectable by verification. A public command is never silently shadowed by a similarly named tool.

## Requirements

### Functional Requirements

- **FR-001** CampaignGenerator MUST install an executable named `cg`. Invoking `cg` or `cg --help` MUST show the command index and exit successfully.
- **FR-002** The command index MUST list every public installed CampaignGenerator CLI command exactly once, with the exact callable name and a short description. Use workflow headings where they improve discovery.
- **FR-003** Top-level discovery MUST work in a clean installed environment outside the source checkout, without campaign configuration, model credentials, network access or initialization of optional backends.
- **FR-004** Discovery and dispatch MUST use one maintained command inventory. Adding a public command through normal registration MUST make it discoverable and callable through `cg`.
- **FR-005** `cg <command> --help` and nested help invocations MUST preserve a selected command's existing help, including nested action help. For public server entry points without native help, a help-only `cg <server> --help` or `cg <server> -h` MUST return a purpose and usage note with a successful exit before loading the entry point.
- **FR-006** `cg <command> [args]` MUST dispatch to the same behavior as the standalone command. Preserve arguments, current workspace and configuration resolution, standard input, output, errors, and exit status for delegated invocations.
- **FR-007** An unknown top-level command MUST identify the unknown name, point to `cg --help`, and return a nonzero status. A selected command's own invalid usage and optional dependency failures MUST be scoped to that invocation.
- **FR-008** Existing standalone names MUST continue to work for users, scripts, skills, and web subprocess invocations. The new index MUST introduce no separate campaign configuration or command-option spelling.
- **FR-009** Verification MUST compare the declared public scripts, the installed public entry points, and the command index so a command missing from both the wheel and index is still detected. Detect extra and duplicate registrations as well. Tests MUST include an installed-wheel invocation and equivalent standalone and umbrella invocations across multiple workflows.

### Key Entities

- **Public command** — An installed CampaignGenerator tool with its existing name, description, help and invocation behavior.
- **Command index** — The user-visible list of public commands and how to ask each for help.
- **Invocation** — The chosen command, argument sequence, working directory, resolved configuration, output streams and exit result.

## Success Criteria

### Measurable Outcomes

- **SC-001** In a fresh wheel installation outside a source or campaign directory, `cg --help` exits successfully and lists 100% of the public command inventory exactly once. The declared scripts, installed entries and index agree. No optional backend or credentials are needed for that check.
- **SC-002** At least three workflows, including prep, registry and story decisions, pass standalone versus umbrella parity checks. Collectively they cover direct and nested help, argument forwarding, normal output and exit behavior, plus a rejected argument. Each known server without native help returns a help-only usage note without loading or starting.
- **SC-003** An unknown command, an unavailable optional dependency, and a child usage error each produce an actionable diagnostic. Following any such failure, the top-level index and an unrelated command remain available.
- **SC-004** Existing standalone command names continue to resolve from an installed wheel. Command registration tests detect a missing entry and a duplicate name before release.

## Assumptions

- Public commands are the package's supported installed command names. Internal modules and commands from other packages are outside the discovery inventory.
- Invoking `cg` without arguments shows the same discovery help as `cg --help`.
- Help parity concerns usage and options. The displayed invocation prefix may reflect whether the user called the standalone command or `cg`.
- This feature adds a discovery and invocation surface for existing operations. Existing configuration, approval gates, workspace behavior, and web capabilities remain in force. [Constitution](../../.specify/memory/constitution.md)
