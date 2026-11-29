# Research

## Command inventory

**Decision** Read `console_scripts` entry points from the CampaignGenerator distribution using the standard library. Register `cg` as an additional entry point and exclude it from its own index. Use presentation-only metadata for groups and useful summaries. An unmapped public entry still appears with a deterministic fallback label and description.

**Rationale** The package already declares its installed commands in `pyproject.toml`. Distribution-scoped lookup uses the same inventory in an installed wheel or editable install. An environment-wide search can pick up commands owned by other packages. Presentation metadata must never decide whether a tool can run.

**Alternatives considered** Parsing `pyproject.toml` at runtime assumes source files ship in the wheel. A second dispatch registry invites drift. Reading child module docstrings by importing every command can initialize unrelated dependencies before a user selects a tool.

## Dispatch and parity

**Decision** Load the single selected entry point and invoke its no-argument console-script callable with the original remaining argument tokens in `sys.argv`. Set the child command name in `argv[0]` and restore temporary argument state when the call returns or raises. Propagate the callable's return result or exception as for a standalone entry point. Before loading a known server with no native help parser, handle a lone `-h` or `--help` using its presentation metadata. Cover `registry_mcp`, `provenance_mcp`, `mcp_server`, and `kanka_mcp`.

**Rationale** Some entries read `sys.argv` directly. Passing an argument list to every callable would change the entry-point contract. Lazy entry-point loading keeps the hub available even if a selected module cannot load its optional dependency. Place the hub in a lightweight packaged namespace so it starts without CampaignGenerator backend initialization. The listed server entry points start MCP transport when called. Handling their help request before import also avoids eager server configuration.

**Alternatives considered** Searching `PATH` for a standalone executable can invoke an unrelated installation. Rebuilding each command's parser can reinterpret flags, exit codes or a nested help request. The selected callable already owns those choices.

## Installed verification and web discovery

**Decision** Extend the existing installed-wheel test harness. Compare the declared public scripts, installed distribution metadata, and index. Run installed commands from an unrelated directory without campaign configuration, run representative standalone and umbrella commands with the same working directory and environment, and verify failure isolation separately. Make only the read-only command index available from the web Setup reference using the shared subprocess path.

**Rationale** A successful editable invocation does not establish that a wheel includes the dispatcher and inventory. A fixed web call surfaces the new discovery capability without introducing a second dispatch path or an arbitrary web command runner. Existing web workflow controls keep their current execution behavior.

**Alternatives considered** Running installation tests only from the checkout could hide packaging errors. Maintaining a separate web help list creates a second inventory. Expanding web dispatch to arbitrary commands would exceed the requested discovery scope.
