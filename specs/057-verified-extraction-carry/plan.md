# Implementation plan

Add a repeatable range argument to the existing extract command. A carry candidate
must have a checked manifest entry and compatible original extraction run
metadata. Match its stored prompt, exact source digests, checker revision and
reconstructed producer cache key before checking the saved raw response again.
Persist the carry identity on the destination chunk and in its manifest and run
record, retaining the original producer key so a regular exact-key lookup cannot
mistake it for an inference by the requested model. Keep corpus and restricted
audience authority checks at the existing extraction boundary.

The existing scheduler receives the remaining chunks, so no separate service or
model call is needed for verification.
