# Replay Observation Contract

This is the interchange between the current workflow baseline and later persistence work. A run supplies observations from actual outputs. The fixture supplies expectations from cited records and separately labeled synthetic inputs.

| Measurement | Counting rule |
| --- | --- |
| GM questions | Count distinct decisions presented and report repeated asks separately. Capture verdicts and record unexpected new questions. |
| Model file reads | Count model-issued reads per targeted path, including rereads. Record implicit reads by tooling separately if observable. |
| Model file edits | Count issued write/edit operations per targeted path and record changed paths separately. A multi-file action may touch several paths. |
| Tool calls | Count issued invocations at a consistent observation boundary. Separate manual preparation and reset from the replay totals. |
| Output differences | Compare expected and observed state and relevant view values by case. Compare approved passages as exact bytes and report any divergence. |
| Tokens and elapsed time | Use comparable start and end points where available. Identify the runtime, measurement source and unavailable values. |

Start each run from the same identified state. Start counting when the workflow accepts the selected case and stop when its expected outputs are available or the run reports a blocker. Labels distinguish archival pilot observations, measured baseline observations and a pending later run. Record refusals, errors or manual interventions with the relevant case. An empty metric means unavailable or pending only when it has an explicit status. Zero is an observed count.
