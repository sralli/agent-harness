# WP15: Sub-agent checks

Wave 2 · Spec reviewer: SR5 · Migration: 1501 · Depends on: WP12

## Goal
Up to four parallel read-only checks via LangGraph Send, merged by id and verified.

## Owns (only edit these)
- `backend/src/harness/core/subagents/`

## Build
- Typed brief: objective, inputs, boundaries, acceptance, budget, result schema.
- Subtask id = hash(kind, canonical inputs); duplicates collapse; sorted before Send.
- Read-only SDK view; workers catch their own errors and return status failed.
- Merge sorted by id; verify step checks claims against excerpts.
- Finished subtasks saved by id and skipped on resume.

## Acceptance tests (write these first)
- [ ] Same inputs give the same ids and merged output.
- [ ] One failing worker keeps its siblings' results.
- [ ] A worker cannot request a send or ask the user.

## Brief asks covered
R51, R16, R19 (see docs/asks.yaml)
