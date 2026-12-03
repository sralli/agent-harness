"""Output schema per model purpose. `OUTPUT_SCHEMAS[purpose]` is what `ModelPort.decide` returns."""

from __future__ import annotations

from pydantic import BaseModel

from harness.domain.loop import GateResult, TurnAction
from harness.domain.types import FindingKind, Purpose


class RouteDecision(BaseModel):
    agent: str
    reason: str


class NextActionDecision(BaseModel):
    action: TurnAction


class Invention(BaseModel):
    name: str
    summary: str
    missing_details: list[str]


class ExtractInventionOut(BaseModel):
    inventions: list[Invention]


class TypeFindingOut(BaseModel):
    kind: FindingKind
    rationale: str


class VerifyResultsOut(BaseModel):
    gate: GateResult
    problems: list[str]


class SummarizeOut(BaseModel):
    text: str


class WriteCodeOut(BaseModel):
    code: str
    sdk_modules: list[str]


OUTPUT_SCHEMAS: dict[Purpose, type[BaseModel]] = {
    Purpose.ROUTE: RouteDecision,
    Purpose.NEXT_ACTION: NextActionDecision,
    Purpose.EXTRACT_INVENTION: ExtractInventionOut,
    Purpose.TYPE_FINDING: TypeFindingOut,
    Purpose.VERIFY_RESULTS: VerifyResultsOut,
    Purpose.SUMMARIZE: SummarizeOut,
    Purpose.WRITE_CODE: WriteCodeOut,
}
