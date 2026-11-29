# Quickstart and Validation

Run these commands in a fresh environment with the wheel installed. Start outside the CampaignGenerator checkout and outside a configured campaign.

```bash
cg
cg --help
cg prep --help
cg registry check --help
cg story_decision answered --help
cg registry_mcp --help
cg does-not-exist
```

The first two commands show the same index. The next three show direct or nested help. The MCP example shows usage without starting a server. The last command prints a helpful diagnostic and exits nonzero. Existing standalone invocations such as `registry check --help` remain equivalent in options and exit behavior.

Run `python -m pytest tests/test_cg_cli.py tests/test_installable_wheel.py tests/test_setup_routes.py -q` from the source tree. The installed test compares declared scripts, wheel metadata and discovery from an unrelated directory without campaign configuration, checks argument forwarding and failure behavior, and verifies standalone compatibility. In the web Setup area, open the command reference and compare its list to `cg --help`. Run the frontend component checks and production build.

## Verification

The isolated wheel check matched all 76 public subcommands against the project declarations and installed entry points. All 16 wheel tests passed, including standalone parity and the four server help cases. The dispatcher and Setup regression run passed 129 tests. The frontend passed 69 tests and the production build.
