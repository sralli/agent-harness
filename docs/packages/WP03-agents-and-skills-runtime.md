# WP03: Agents and skills runtime

Wave 1 · Spec reviewer: SR2 · Migration: 0301 · Depends on: WP00

## Goal
Load agent folders and skill folders; list skills to the model; load a skill on demand; record skill versions.

## Owns (only edit these)
- `backend/src/harness/core/skills/`
- `backend/src/harness/adapters/plugins/`
- `scripts/new_agent.py`

## Build
- Manifest schema for agent.yaml: name, description, phases, tools, skills, limits. Fail loudly on bad manifests.
- Skill loader for SKILL.md (Agent Skills frontmatter: name, description, version, tools) plus scripts/.
- Skill index per agent (name + one line) for prompts; full load on demand.
- Effective tool list = agent tools intersected with skill tools.
- `scripts/new_agent.py <name>` creates a working agent folder from a template.

## Acceptance tests (write these first)
- [ ] A third agent folder created by the scaffold loads and runs with no change to harness code.
- [ ] A skill asking for a tool its agent lacks cannot call it.
- [ ] Every StepRecord that ran a skill stores name@version.

## Brief asks covered
R12, R52, R59 (see docs/asks.yaml)

## Not in this package
- The skills themselves (WP16 to WP20).
