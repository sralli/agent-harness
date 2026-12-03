---
name: solid-review
description: Code review of any PR for SOLID, layer rules, typing, error handling, tests and secrets. Use for every PR as the code reviewer.
---

# SOLID and structure review

Check each item; cite file and line for every problem.

1. **Layers.** `uv run lint-imports` passes. No core module imports an adapter, directly or through a helper. Agents and skills import only harness_sdk and the standard library.
2. **Single responsibility.** Each class has one reason to change. Flag classes over about 200 lines or with unrelated methods.
3. **Open/closed.** New behaviour arrives as a new class or registration, not a flag or branch added to an existing class.
4. **Liskov and interfaces.** Adapters implement their Protocol fully, with the same meaning. Protocols stay small; no "god port".
5. **Dependency inversion.** Core receives ports through constructors; only `api/wiring.py` builds concrete adapters.
6. **Types.** `pyright --strict` clean. Boundaries use pydantic models. No untyped dicts crossing a layer. `Any` only with a comment.
7. **Missing values.** Unknown and Unverified are used; nothing defaults missing data to 0, "" or None.
8. **Errors.** Typed errors from harness.domain.errors; nothing swallowed; expected tool failures are typed results.
9. **State.** No globals or module-level singletons; StepContext, Clock and IdFactory passed explicitly.
10. **Tests.** Assert on records, tool-call paths and statuses, never on model prose. Offline. Deterministic.
11. **Secrets.** No keys, tokens or passwords in code, fixtures, logs or recordings; the secret scan passes.
12. **Scope.** Only the package's own folders changed.

Post one PR comment. First line exactly `CODE APPROVED`, or `CODE CHANGES REQUESTED` followed by a numbered list with file and line.
