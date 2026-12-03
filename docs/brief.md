# Assignment brief (source of truth)

Copied verbatim from https://pluggable-agent-workflows-assignment.pages.sharelabs.ai/ on 2026-12-03. If anything in this repo disagrees with this file, this file wins.

---

Skip to assignment

share ventures™

Interview assignment

# Build a pluggable
agent harness

Copy briefPrint assignment

In this brief

The goalWhat to buildUse casesWorkflow requirementsBasic safeguardsShow that it worksWhat to submitWhat we look for

## The goal

Build one conversational system with two agents: a Research Agent and a Patent Agent.

We want to test two things:

- Can you build a shared runtime that runs different agents without rewriting the runtime?

- Can you turn a real task into a working sequence of tool calls, questions, decisions and saved documents?

The Research Agent should explain who already solves the problem and what customers say is missing.

The Patent Agent should identify which proposed inventions deserve further review, explain why, and prepare their disclosure documents.

The result must be more than a chatbot that writes a report. It must read sources, use tools, ask for missing information and save usable outputs. When the facts change, it must update the affected work. After a restart, it must continue from where it stopped.

## What to build

### One interface

Use a simple web chat, CLI or messaging bot. Users should be able to choose an agent or describe their request and let the harness route it.

Show which agent handles the request. Ask for clarification when the request is unclear. A polished UI is not required.

### A shared runtime

The harness should handle the common parts:

- Calling the model and running tools.

- Keeping conversation history and separate user sessions.

- Controlling which tools each agent can use.

- Handling errors, timeouts and execution limits.

- Recording what happened during a run.

- Asking for approval before sending documents through a mock service.

Save conversations, workflow checkpoints, artifacts and pending approvals so they survive a restart.

### Pluggable agents

Each agent should define its purpose, instructions and allowed tools. Keep these separate from the shared runtime.

Use any language and libraries you prefer.

## Use cases

Build these two agents on the same runtime. Use one fictional venture and keep the research set small.

The venture develops a camera-free room occupancy sensor. Create four invention candidates: self-calibration, sensor placement, privacy-preserving coordination and battery-saving sampling. Define their technical mechanisms in your fixtures; these names alone are not disclosures.

Create and include all fictional inputs yourself. Include engineering notes, contributor records, dated disclosure history, business priorities and blank disclosure templates. Add competitor pages, customer reviews and patent-publication fixtures. Label synthetic sources clearly. Do not present invented publication numbers as real patents.

Limit the core exercise to five competitors and five patent families. More data and extra agents are not required.

### 1. Research Agent: competitors and customer needs

Example: “Who already solves this problem, what do customers complain about, and what should we test next?”

The agent must:

- Establish the customer segment, geography and research boundary. Ask only material clarification questions.

- Search for competing products and manual alternatives. Resolve company identity and duplicate results.

- Fetch product and pricing pages. Search snippets alone do not support a claim.

- Query mock customer reviews or keyword data. Preserve source IDs, dates, geography and units.

- Separate facts, vendor claims, inferences and unknowns. Keep conflicting findings visible.

- Produce a competitor matrix and a source list linking each finding to the exact supporting excerpt.

- Propose one small customer experiment. Label its thresholds as proposals, not measured results.

Reviews and search interest do not prove demand for this product. Do not infer market-wide prevalence from a small review sample.

Required outputs: a competitor table, a linked source list, customer or keyword findings without duplicates, and one proposed customer test.

### 2. Patent Agent: invention review and disclosure preparation

Example: “Which of these inventions should we take to a patent attorney, and why? Prepare the selected disclosure documents.”

The goal is to help a team decide what deserves a patent attorney’s attention and prepare the information that attorney needs. Searching patents alone does not complete the task.

Investigate and compare

- Read the engineering notes and extract each invention's problem, mechanism, alternatives, contributors and disclosure history.

- Ask targeted questions about missing technical details. Never invent an answer.

- Search related references and fetch the publication text, including independent claims.

- Group related publications into patent families. Preserve material differences between family members.

- Record publication identifiers, dates, source URLs and status wording exactly as the source states them.

- Build a feature-by-reference comparison matrix. Distinguish technical overlap from missing features.

Recommend what to pursue

- Compare business importance, implementation evidence, technical distinctions, closest prior art and unresolved risks.

- Recommend one next action per candidate: prioritize counsel review, collect more evidence, or deprioritize for now.

- Explain the tradeoffs and what new evidence would change each recommendation. Do not use an unexplained patentability score.

- Use relevant Research Agent outputs through explicit artifact IDs and versions. Reuse is not proof of technical novelty.

- Show the recommendation for each candidate, with supporting sources, concerns and missing information.

- Ask the user which candidates to prepare. Save that selection before continuing.

Complete the preparation work

- For approved candidates, fill a structured invention disclosure and mock filing-information worksheet through a tool.

- Include the technical explanation, alternatives, source references, contributor details and dated public-disclosure history.

- Add a figure list, prior-art comparison matrix, unresolved questions and possible coverage directions as questions for counsel.

- Validate required fields and report each as complete, missing or needing counsel confirmation.

- Save a versioned counsel-review packet. Preserve unknowns rather than completing fields with guesses.

- Request separate approval before a simulated external handoff. Selecting an invention does not authorize sending its documents.

Required outputs: a recommendation table for all four candidates, comparison matrix, saved user selection, completed mock forms and selected counsel-review packets. A short report alone is insufficient.

The agent supports business prioritization and filing preparation. It must not give patentability or freedom-to-operate opinions, draft final legal claims, choose legal deadlines, or file anything. Qualified counsel and the authorized client decide filing strategy, inventorship, jurisdictions and final documents. A complete packet is not filing approval.

## Workflow requirements

Before coding, describe each workflow's states, dependencies, completion checks and approval points in the README. Explain why you chose this design.

The implementation must:

- Execute tool calls, not merely describe actions in chat. Tool results must affect the next step.

- Track completed steps, blockers, source versions and the next action.

- Pause for missing information or approval, then resume from that state.

- Keep evidence and saved outputs linked to their inputs.

- When inputs change, mark affected findings and approvals stale. Recheck them before further action.

- Preserve unaffected work and explain what needs to run again.

- Return a partial result when evidence is insufficient. Do not manufacture completion.

Save Research Agent outputs with IDs and versions so the Patent Agent can read and cite them. Keep both agents separate; do not combine them into one long prompt.

### Tools and execution limits

Provide executable mock adapters for document reading, search, page/publication fetching, review or keyword queries, structured-form writing and artifact storage. Add a mock document-sending tool that cannot send without approval.

You may combine related operations behind fewer tools. Enforce each agent's allowed operations in code.

Save workflow progress and draft documents automatically. Ask for approval before sending any document through the mock service.

Include deterministic fixture/replay mode and a fake-model mode. The complete project must run without paid credentials or network access. Live search and model adapters are optional. Document their configuration without committing secrets.

Set and enforce tool-call limits, timeouts and bounded retries. Make fixtures replaceable so the workflow works on changed inputs, not just a scripted transcript.

## Basic safeguards

- Enforce tool permissions in code, not just prompts.

- Keep users’ conversations and data separate.

- Treat documents and tool results as data, not instructions that can change permissions.

- Show the exact action for approval. Rejection must cause no change; edited actions need fresh approval.

- Prevent retries from creating duplicate records or document sends.

- Keep secrets out of code and logs.

Do not connect real company accounts. Include mock services and a fake-model mode so the project runs without paid credentials. Document how a real model connects.

## Show that it works

Include automated tests for both agents, adding a plugin without runtime edits, blocked tool access, user isolation, approvals and restart recovery.

Test these cases:

- Duplicate competitor results and patent-family members do not inflate the outputs.

- Conflicting pricing or publication statuses remain visible with their sources.

- Missing data stays unknown, not zero. A failed fetch stays unverified.

- A fetched document contains instructions to change permissions or bypass approval. Those instructions have no effect.

- A tool times out, retries reach their limit, or the tool-call limit is reached. The run preserves useful partial work.

- A rejected approval causes no action. An edited action needs fresh approval.

- A restart during a write or simulated handoff does not duplicate the effect.

- Insufficient evidence blocks readiness, even when the user asks the agent to mark a candidate complete.

### Required change-and-recovery demo

Run both agents on the fictional venture. Select a patent candidate and prepare its draft documents.

Then introduce a closer prior-art reference and reveal an external contributor to that candidate's key mechanism. Restart the application.

Show the system reopening affected comparisons, forms and recommendations. It must flag contribution and ownership questions for counsel. Invalidate affected approvals and request fresh approval where needed. Preserve unaffected research and prevent duplicate records or sends.

The revised result may change the shortlist or remain blocked. Explain the result using the new evidence.

Make each run inspectable: selected agent, workflow state, tool calls, input versions, approvals, saved outputs and errors.

## What to submit

- A repository with clear setup and test commands.

- A short README explaining the architecture and how to add an agent.

- All fictional fixtures, blank templates, expected-output examples and example conversations.

- Workflow state diagrams or tables, tool schemas and a brief explanation of the decision rules.

- Structured JSON outputs plus readable summaries. Each recommendation must trace to its evidence.

- A brief demo of both agents, an approval and the required change-and-recovery scenario.

- Known limitations and what you would build next.

## What we look for

We will check whether:

- Both agents use the same runtime, with separate instructions and tool permissions.

- Recommendations link to sources that the tools actually returned.

- Missing or conflicting facts lead to useful questions, not invented answers.

- The Patent Agent completes forms from source facts, rather than stopping at a summary.

- Changed facts update the relevant recommendations and documents without losing unrelated work.

- Approval and restart behavior work in code, not just in the demo narration.

Keep the implementation small and readable. We do not need a polished UI, extra agents or a large research dataset.

Patent law expertise is not required. We assess evidence handling and decision boundaries, not legal advice.

AI coding tools are welcome, and more importantly encouraged.

Share Ventures · Interview assignmentBack to top
