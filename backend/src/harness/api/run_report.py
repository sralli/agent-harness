"""The report after a Research or Patent run: findings from records, words from one model call.

Findings and their excerpts come only from the run's saved artifacts. One follow-up model call
(Purpose.REPORT) is given those findings as facts and writes the overview and the follow-up
questions; its answer is checked against the facts, and a failed or unusable call falls back to
rule-based text, so the report never blocks the run. The report is saved as a versioned
`run-report` artifact made from the run's outputs.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from uuid import UUID

from harness.api.agui.artifact_view import ArtifactDescriber
from harness.api.agui.seams import CustomSignal
from harness.api.code_summary import step_counts
from harness.api.documents.narrative import Narrative, validated_narrative
from harness.api.documents.records import Experiment
from harness.api.documents.service import DocumentService
from harness.api.legal_boundary import LegalBoundary
from harness.api.report_models import FollowUp, ReportFinding, ReportStats, RunReportBody
from harness.api.report_patent import PatentFindings
from harness.api.report_records import RunRecords
from harness.api.report_research import ResearchFindings
from harness.api.report_text import (
    ID_LIKE,
    LEGAL_WORDS,
    MAX_FOLLOW_UPS,
    caveats,
    follow_ups,
    numbered,
    overview,
    plain,
)
from harness.core.evidence.versioning import ArtifactVersioner
from harness.domain.context import StepContext
from harness.domain.decisions import ReportOut
from harness.domain.keys import stable_hash
from harness.domain.records import StepRecord
from harness.domain.results import ModelInputs
from harness.domain.types import CodeSource, EntityRef, Purpose, VersionRef
from harness.ports import AgentRegistry, ArtifactStore, Clock, ModelPort, StepStore, ToolCallLog

log = logging.getLogger("harness.report")
KIND = "run-report"  # in SNAPSHOT_KINDS: a change does not mark it stale
REPORTED = ("research", "patent")
MAX_OVERVIEW, MAX_LABEL, MAX_PROMPT, EXCERPT_IN_FACTS = 1000, 120, 240, 160
INSTRUCTIONS = (
    "Write the overview and the follow-up questions for a finished run. `overview`: the answer "
    "a person reads first. It answers the person's `request` in plain words, one short sentence "
    "for each part the request asks about: who already sells it, with the prices their pages "
    "state; what customers complain about, with the review count of each theme and that it is a "
    "small sample; and the `proposed_test` when one is given, marked as a proposal. For a "
    "patent run, lead with the suggested next step for each invention. Use only the given "
    "findings and `proposed_test`: add no fact, number or name that is not in them. Put the "
    "counts of findings in one short last sentence, never first. After each claim put the id "
    "of the finding it restates in square brackets, like [F2]; use no other id and never "
    "print a source id. "
    "`follow_ups`: three or four next research or review questions, each a short `label` "
    "and the `prompt` a person would send, inside the scope of the listed agents. You may reword "
    "`suggested_follow_ups`. Put the finding ids (F1...) and source ids you rely on in "
    "`mentions`; mention only ids that were given. Never say whether anything is patentable and "
    "never give a legal opinion. `summary`: one short paragraph (two or three sentences) for the "
    "top of the written document, and `meaning`: one short paragraph on what the findings mean "
    "for the person's next step. Both restate only the given findings, with the same [F2] "
    "markers, no links and no new facts."
)


def _text_ok(text: str, mentions: list[str], known: set[str], agent: str) -> bool:
    ids = set(ID_LIKE.findall(text)) | set(mentions)
    return not (ids - known) and not (agent == "patent" and LEGAL_WORDS.search(text))


def validated(
    out: ReportOut, findings: list[ReportFinding], agent: str
) -> tuple[str | None, list[FollowUp]]:
    """The model's overview and follow-ups that only name ids from the facts; the rest dropped."""
    known = {f.id for f in findings} | {s.id for f in findings for s in f.sources}
    text = plain(out.overview)
    shown = (
        text
        if text and len(text) <= MAX_OVERVIEW and _text_ok(text, out.mentions, known, agent)
        else None
    )
    kept: list[FollowUp] = []
    for item in out.follow_ups:
        label, prompt = item.label.strip(), item.prompt.strip()
        sized = 0 < len(label) <= MAX_LABEL and 0 < len(prompt) <= MAX_PROMPT
        if sized and _text_ok(f"{label} {prompt}", item.mentions, known, agent):
            kept.append(FollowUp(label=label, prompt=prompt))
    return shown, kept[:MAX_FOLLOW_UPS]


def fallback_lines(step_rows: list[StepRecord]) -> list[str]:
    """One line per step where the tested script ran after the model's code failed its checks."""
    return [
        f"Fallback: {r.fallback_reason} ({r.skill})"
        for r in step_rows
        if r.code_source is CodeSource.FALLBACK and r.fallback_reason
    ]


class RunReport:
    def __init__(  # noqa: PLR0913
        self,
        artifacts: ArtifactStore,
        steps: StepStore,
        tool_calls: ToolCallLog,
        model: ModelPort,
        agents: AgentRegistry,
        clock: Clock,
        documents: DocumentService,
        boundary: LegalBoundary,
    ) -> None:
        self._boundary = boundary
        self._documents = documents
        self._artifacts = artifacts
        self._steps = steps
        self._tool_calls = tool_calls
        self._model = model
        self._agents = agents
        self._versioner = ArtifactVersioner(artifacts, clock)
        self._describer = ArtifactDescriber(artifacts)

    async def signals(  # noqa: PLR0913
        self,
        user_id: UUID,
        thread_id: str,
        run_id: str,
        agent: str | None,
        status: str,
        refs: list[str],
        request: str = "",
    ) -> list[CustomSignal]:
        """`report.ready` and `artifact.saved`; empty when there is nothing to report."""
        if agent not in REPORTED:
            return []
        records = await RunRecords.load(self._artifacts, user_id, refs)
        findings = (PatentFindings if agent == "patent" else ResearchFindings)(records).build()
        if not findings:
            return []
        calls = await self._tool_calls.list_for_run(user_id, run_id)
        step_rows = await self._steps.list_for_run(user_id, run_id)
        counts = step_counts(step_rows)
        stats = ReportStats(
            steps=len(step_rows),
            tool_calls=len(calls),
            distinct_tool_calls=len({(c.tool, c.args_hash) for c in calls}),
            outputs=len(refs),
            unverified=sum(1 for f in findings if f.unverified),
            code_steps=counts.code_steps,
            model_code_steps=counts.model_steps,
            asking_steps=counts.asking_steps,
            limit_steps=counts.limit_steps,
            fallback_steps=counts.fallback_steps,
        )
        experiment = records.get("experiment", Experiment)
        test = (experiment.design or None) if experiment else None
        ctx = StepContext(
            user_id=user_id,
            run_id=run_id,
            thread_id=thread_id,
            step_id=f"{run_id}-report0",
            agent=agent,
            phase="report",
        )
        said, asked, narrative = await self.words(
            ctx, agent, status, findings, stats, request, test
        )
        written = self._boundary.clean(said or overview(agent, findings, status, test))
        shown, cited = numbered(written, findings)
        body = RunReportBody(
            title=f"{agent.capitalize()} run report",
            agent=agent,
            overview=shown,
            findings=findings,
            stats=stats,
            follow_ups=asked or follow_ups(agent, findings),
            caveats=[*caveats(agent, findings, status), *fallback_lines(step_rows)],
            citations=cited,
        )
        inputs: list[VersionRef | EntityRef] = [
            VersionRef(id=i, version=int(v))
            for i, _, v in (r.rpartition("@") for r in refs)
            if v.isdigit()
        ]
        saved = await self._versioner.save(
            user_id,
            "art_" + stable_hash([str(user_id), KIND, thread_id, agent])[:16],
            KIND,
            body.model_dump_json(),
            inputs,
        )
        summary = await self._describer.describe(user_id, saved)
        cards = await self._documents.sync(user_id, thread_id, {agent: narrative}, agent)
        return [
            CustomSignal(name="report.ready", value=body.model_dump(mode="json")),
            CustomSignal(
                name="artifact.saved", value={"run_id": run_id, **summary.model_dump(mode="json")}
            ),
            *(CustomSignal(name="document.ready", value=c.model_dump(mode="json")) for c in cards),
        ]

    async def words(
        self,
        ctx: StepContext,
        agent: str,
        status: str,
        findings: list[ReportFinding],
        stats: ReportStats,
        request: str = "",
        proposed_test: str | None = None,
    ) -> tuple[str | None, list[FollowUp], Narrative]:
        """The model's overview, follow-ups and document paragraphs after validation; the
        first two are (None, []) and the paragraphs empty when the call cannot help."""
        facts: dict[str, object] = {
            "agent": agent,
            "status": status,
            "request": request,
            "proposed_test": proposed_test,
            "agents": [
                {"name": n, "purpose": self._agents.get(n).purpose} for n in self._agents.names()
            ],
            "findings": [
                {
                    "id": f.id,
                    "kind": f.kind,
                    "text": f.text,
                    "sources": [
                        {"id": s.id, "excerpt": (s.excerpt or "")[:EXCERPT_IN_FACTS] or None}
                        for s in f.sources
                    ],
                }
                for f in findings
            ],
            "suggested_follow_ups": [f.model_dump() for f in follow_ups(agent, findings)],
            "stats": stats.model_dump(),
        }
        try:
            out = await self._model.decide(
                Purpose.REPORT, ModelInputs(facts=facts, instructions=INSTRUCTIONS), ReportOut, ctx
            )
        except Exception:  # noqa: BLE001  # the report must never fail the run: any model error falls back
            log.warning("the report model call failed; using the rule-based text", exc_info=True)
            return None, [], Narrative()
        shown, kept = validated(out, findings, agent)
        narrative = validated_narrative(out, findings, agent)
        return (
            shown,
            kept,
            replace(
                narrative,
                summary=narrative.summary and self._boundary.clean(narrative.summary),
                meaning=narrative.meaning and self._boundary.clean(narrative.meaning),
            ),
        )
