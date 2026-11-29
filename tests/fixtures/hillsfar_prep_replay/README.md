# Hillsfar Ch. 62 acceptance fixture

The two historical cases contain minimal excerpts of the starting files, exact reviewed or observed changes, and citations in [sources.md](sources.md). Their expected results can serve as an oracle for a later persistence runner. The test replay performs exact text replacements on temporary copies. It exercises the fixture and expected results without assuming the new persistence behavior exists.

- Select `mother` for the dated nearby-horizon answer while the move stays pending.
- Select `heist_window` for the changed closing condition and its dependent uses. The synthetic prose sample tests exact preservation while review remains open.
- Select any named file under `synthetic/` for a separate travel, commitment or offscreen firing case. These files describe test inputs and expected observations, not campaign events.

Run `python -m pytest tests/test_hillsfar_prep_replay.py -q` from CampaignGenerator. Each run starts from clean temporary copies. Never apply the fixture changes to a working campaign.

For a new baseline measurement, export the pinned Hillsfar arc and notes inputs to a fresh disposable directory. Run the pinned checker's Day 9 horizon query with Elanil's breach as the assumed predecessor, present A4 and A7, and use the documented verdicts. Apply the exact historical changes to the corresponding original paths in [sources.md](sources.md), then check the same-date pending move using `check --asked maerimydra.mother.1 --asked-on 2026-11-27`. For diagnostics, repeat with the pre-fix checker and then the corrected checker using a later date. Compare affected text against the fixture and record observations under the same boundaries as the [baseline](baseline.md).
