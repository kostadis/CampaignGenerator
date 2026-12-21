# Validate the capability audit

Run from the repository root. The snapshot and its contract tests are implementation deliverables. The registration check works now. For snapshot reading, only Python 3.11+ and the reviewed Git history are needed. For the isolated tests use the project test environment. Never point migration at real wiring.

## 1. Reconcile the reviewed revision

```sh
git show 8f8b3643c20a23c5826f8d581ba9238143bb8916:pyproject.toml | python3 -c 'import sys,tomllib; s=tomllib.loads(sys.stdin.read())["project"]["scripts"]; print(len(s), len(set(s.values())), sorted(s))'
```

Expect 81 names and 81 distinct targets. Compare against [#769](https://github.com/kostadis/CampaignGenerator/issues/769). Search for both wiring names. Expect 37 exact matches plus one mapping, 43 other registrations and no blanket conclusion for sibling migrations.

## 2. Check the delivered snapshot offline

```sh
python3 -m json.tool docs/cli/capability-inventory.json > /dev/null
python3 - <<'PY'
import json, pathlib, subprocess, tomllib
a = json.loads(pathlib.Path("docs/cli/capability-inventory.json").read_text())
raw = subprocess.check_output(["git", "show", a["revision"] + ":pyproject.toml"])
assert {r["name"]: r["target"] for r in a["registrations"]} == tomllib.loads(raw.decode())["project"]["scripts"]
print(len(a["entries"]), len(a["registrations"]))
for c in a["choices"]:
    if c["finding"]["status"] == "pending":
        print(c["finding"]["issue"], c["id"], c["finding"]["reason"])
PY
```

Expect 38 and 81 at the design revision. Verify each pending line has an actionable reason. Compare the GM guide with the [contract](contracts/inventory.md). Confirm that mixed results remain visible.

## 3. Exercise isolated evidence

Use an existing test environment or set one up once with the following commands.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
PYTHONPATH=. pytest -q tests/test_cli_capability_inventory.py tests/test_players_check.py tests/test_players_routes.py tests/test_migrate_cli.py tests/test_migrate_wiring.py tests/test_wiring_migration_route.py
```

Expect contract tests to reject duplicates, missing references, cycles, unscoped exemptions, unsupported verdicts and pending choices without issues. Report these results separately from the two human checks below. An unobserved check stays pending.

### Supporting audit checks for T025

1. Examine all seven parent mappings in [plan 070](../070-cli-ui-parity/plan.md). For saved-input merge, require proof that extraction is skipped. Reject implicit verification of corrections import or check from Regenerate alone.
2. Check each approved exemption against its source. Confirm the library ruling excludes adjacent ingest tools. Verify legacy Ensemble appears as deprecated under the GM ruling. Filter UI recommendations for summary and grounding. Only Summary Native and Grounding Native may appear. Check a shared helper retains one identity with distinct uses, and a deprecated option does not retire unrelated choices.

## 4. Independent reviewer acceptance (T026)

Record the revision, reviewer, date and observed results in the inventory guide. Reproduce both pilots without author assistance.

1. In Setup → Players, locate the actual check action. Compare campaign choice, two style directories and a transcript against the captured finder inputs. Record unavailable controls as gaps even if roster editing works.
2. In a mocked browser session following `frontend/e2e/ui-audit-workflows.spec.ts`, intercept the wiring submission before clicking Move wiring. Use synthetic source and target values. Toggle overwrite both ways and verify the captured values, then return a successful and a failing response. Confirm visible exit code and output. Compare against route forwarding tests. If no submission demonstration is available, keep the finding pending.

## 5. GM acceptance (T027)

Have the GM locate a roster check, a saved-input merge and Kanka push from the CLI guide. Record elapsed time and evidence, decision or issue for each. Each lookup should take at most two minutes. Record any missed target before sign-off.
