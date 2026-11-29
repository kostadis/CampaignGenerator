# Implementation Plan: Discover and Run CampaignGenerator Commands with cg

**Branch** `spec/cg-command-discovery`
**Date** 2026-11-28
**Spec** [Command discovery](spec.md)

## Summary

Install a thin `cg` command that lists CampaignGenerator's own commands and dispatches to the selected installed entry point. Keep the top level independent of campaign configuration and optional backends. Reuse the installed-wheel CI harness to verify discovery and standalone parity. Expose the command index in the existing web Setup area as a reference.

## Technical Context

| Item | Plan |
| --- | --- |
| Runtime | Python 3.10+ and the standard library for the dispatcher. Existing FastAPI, Vue and subprocess infrastructure for web discovery. |
| Inventory | Read only CampaignGenerator's installed console entry points. Exclude the `cg` dispatcher itself. |
| Descriptions | Use a small presentation catalog for workflow groups and summaries. Newly registered commands remain listed and dispatchable if they lack custom presentation metadata. |
| Dispatch | Load only the selected entry point and preserve its argument sequence and standalone exit convention. Resolve help-only requests for known servers without native help in the launcher before loading the child. |
| Tests | Focused dispatcher and web adapter tests. Extend the existing clean installed-wheel test to compare declared scripts, installed entry points and the index. Cover nested help parity and help-only requests for servers. |
| Operating scope | No network, campaign settings or model backend required to display the index. Existing commands retain their normal environmental dependencies. |

## Constitution Check

| Principle | Before and after design |
| --- | --- |
| I. Disk is Truth, the Model is a Draft | Installed package metadata is the command inventory. No model or persisted campaign changes. |
| II. The Human Checkpoint is Non-Negotiable | The user chooses the command explicitly. Every existing command keeps its approval and review behavior. |
| III. Retrieval and Render are Separated | Listing reads package metadata. It does not start selection, retrieval or rendering in a child tool. |
| IV. Verbatim is Sacred | Dispatch preserves the child command's output and existing exactness guarantees. |
| V. One Seam per Boundary | One dispatch seam uses installed entry points. The web command reference invokes the same CLI index. |
| VI. CLI is the Engine, UI is a Face | Web discovery delegates to `cg --help` through the existing subprocess runner. |
| VII. Extract Once, Synthesize Deliberately | Existing workflows retain their processing, caching and staged behavior. |
| VIII. State is Discoverable | The installed help lists public tools, with descriptions and instructions for finding command-specific usage. |
| IX. The UI Mechanizes; Claude Converses | The web reference presents command discovery without moving domain judgments into the browser. |
| X. Selection is Explicit; There Is No Silent “All” | A missing command shows help. Only the named entry point is loaded or executed. |
| XI. Parity is Bidirectional | The new command-index capability is reachable through Setup. Existing web workflows retain their existing invocation surfaces. |
| XII. One Spelling per Option | Standalone names and child options stay unchanged. The wrapper forwards delegated tokens, scope and configuration without reinterpretation. Its help-only server notes use the existing help spelling. |
| XIII. Breaking State Changes Migrate Out of Band | Installation adds an entry point. Workspace layouts and existing standalone names stay intact. |

## Project Structure

```text
pipelines/
    cli.py
pyproject.toml
server/routers/
    setup.py
frontend/src/views/
    SetupTools.vue
tests/
    test_cg_cli.py
    test_installable_wheel.py
    test_setup_routes.py
README.md
specs/048-cg-command-discovery/
    plan.md
    research.md
    data-model.md
    contracts/cg.md
    quickstart.md
```

Place the dispatcher in the packaged, lightweight pipelines namespace. Keep command routing in one module. Verify the existing Setup view and subprocess route conventions at implementation time before adding the read-only command index.

## Delivery sequence

1. Add focused tests for distribution scoping, unique names, no child imports during help, and exact argument and exit forwarding.
2. Install the dispatcher and add the command index. Use the selected entry point for all child invocations and preserve standalone commands.
3. Extend installed-wheel CI. Test help from a directory outside the checkout, compare discovery with both declared scripts and the installed inventory, and compare representative CLI results. Verify server help returns without starting a listener.
4. Make the index reachable from the existing Setup UI. Test the fixed subprocess invocation and update the README examples.

## Complexity Tracking

No constitution exception is proposed.
