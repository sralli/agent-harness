"""The run report as the chat and the artifact viewer receive it (event `report.ready`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

FindingKind = Literal["fact", "vendor_claim", "inference", "unknown", "conflict"]


class ReportSource(BaseModel):
    id: str
    label: str
    excerpt: str | None  # None: no excerpt was recorded, and the card says so
    url: str | None = None
    date: str | None = None
    artifact: str | None = None  # "id@version" of the saved artifact the excerpt came from


class ReportFinding(BaseModel):
    id: str  # F1, F2 ...: the handle the follow-up model call may mention
    text: str
    kind: FindingKind
    sources: list[ReportSource]

    @property
    def unverified(self) -> bool:
        return self.kind == "unknown" or not any(s.excerpt for s in self.sources)


class ReportStats(BaseModel):
    steps: int
    tool_calls: int
    distinct_tool_calls: (
        int  # reads are answered once per run, so it equals tool_calls unless a write repeats
    )
    outputs: int
    unverified: int
    code_steps: int = 0  # skill steps that ran code in the sandbox
    model_code_steps: int = 0  # of those, the steps whose model-written code ran to the end
    asking_steps: int = 0  # of those, the steps whose model-written code stopped to ask a question
    limit_steps: int = 0  # of those, the steps a limit stopped
    fallback_steps: int = (
        0  # of those, the steps where the tested script ran after model code failed
    )


class FollowUp(BaseModel):
    label: str
    prompt: str


class ReportCitation(BaseModel):
    n: int  # the number shown in the answer as [n]
    finding_id: str  # the finding (and so the sources) that [n] points at


class RunReportBody(BaseModel):
    title: str
    agent: str
    overview: str
    findings: list[ReportFinding]
    stats: ReportStats
    follow_ups: list[FollowUp]
    caveats: list[str]
    citations: list[ReportCitation] = []  # noqa: RUF012  # [n] markers in the overview
