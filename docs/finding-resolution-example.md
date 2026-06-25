# Finding Resolution Example

This document shows how we work a review finding from identification to implementation. Use it as the default pattern for future backend fixes.

## Example Finding

Finding: the runtime schema could not support the trust and audit model described in `docs/architecture.md`.

Original gap:

- the app persisted documents, chunks, embeddings, conversations, and messages
- the docs promised a higher-trust backend with query traces, warnings, validations, and fact-level artifacts
- there was no schema support for replaying how an answer was produced or inspecting degraded AI behavior later

## What We Checked

Before changing code, we compared the documented architecture with the live runtime boundaries.

Files inspected:

- `docs/architecture.md`
- `docs/low-level-architecture.md`
- `app/db/connection.py`
- `app/services/chat.py`
- `app/repositories/conversations.py`
- `app/repositories/documents.py`
- existing tests under `tests/`

Questions we answered first:

- Which audit objects are already described in the architecture docs?
- Which of those objects have real tables today?
- Where should persistence live so services do not grow even larger?
- What observable behaviors should prove the new schema is actually being used?

## Test Scenarios We Defined First

We worked backward from these scenarios before tightening the implementation:

- `Given` a completed chat answer, `When` the answer is recorded, `Then` the query run should persist the question, answer mode, model, and status.
- `Given` a query run with cited evidence, `When` sources are stored, `Then` citation order and source metadata should be queryable later.
- `Given` a query run with degraded behavior or warnings, `When` warnings are recorded, `Then` the warning messages should be inspectable after the request completes.
- `Given` a query run with contract validation, `When` validation results are written, `Then` the validator name, status, and details should be persisted.

Those scenarios turned into repository and service-level tests rather than only endpoint smoke tests.

## Design Decisions

We chose to add an audit repository instead of pushing more SQL into services.

Why:

- the finding was primarily a persistence gap, so the new seam belonged in `app/repositories/`
- keeping audit SQL out of `app/services/chat.py` keeps the orchestration layer readable
- a repository gives us a clean place to add future trace tables without widening route handlers or response schemas first

We also extended the document status model so degraded embedding behavior is visible in stored records, not only in logs or exceptions.

## Implementation Steps

1. Extend `app/db/connection.py` with the missing persistence tables for:
   - query runs
   - query run sources
   - query run warnings
   - answer validations
   - future-facing fact and calculation artifacts
2. Add `app/repositories/audit.py` as the SQL boundary for creating and reading those records.
3. Wire the new repository through `app/main.py` into `app/services/chat.py`.
4. Record warnings, answer mode, sources, and validation metadata during chat execution.
5. Update tests to verify stored records instead of trusting the implementation implicitly.

## How We Verified The Fix

Checks we ran:

- targeted repository tests for audit persistence
- chat service tests to confirm query runs are created from real answer flows
- health and API tests to make sure unrelated behavior stayed stable
- full `pytest -q` before closing the task

Useful verification points:

- a query run exists after both immediate and retrieval-backed answers
- warning counts match the warnings returned to the caller
- source records can be listed in citation order
- validation records are persisted with structured details

## What This Example Teaches

For findings like this, do not start by editing implementation blindly. Start by proving:

- what the docs promise
- what the runtime actually stores
- what durable artifact would let us inspect the behavior later

Then add the smallest persistent seam that makes that contract testable.

## Reusable Pattern

For future findings, use this sequence:

1. Restate the finding as a missing or risky behavior.
2. Inspect the contract docs, runtime code, and current tests together.
3. Write `Given / When / Then` scenarios for the new expected behavior.
4. Add failing tests at the narrowest useful layer.
5. Implement the smallest structural change that satisfies the scenarios.
6. Re-run targeted checks first, then the broader suite.
7. Document the decision if the repo shape, architecture, or workflow changed.
