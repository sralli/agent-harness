"""Output schema per model purpose. `OUTPUT_SCHEMAS[purpose]` is what `ModelPort.decide` returns."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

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


class CallTool(BaseModel):
    kind: Literal["call_tool"] = "call_tool"
    tool: str
    args: dict[str, Any]  # Any: JSON arguments, validated by the tool door


class FinishSkill(BaseModel):
    kind: Literal["finish"] = "finish"
    result: str = ""  # what the skill would hand back, as in code mode's finish()
    error: str | None = None  # set when the job cannot be done; the step then fails


class ToolCallDecision(BaseModel):
    """Tool mode: one tool call, or finish."""

    action: Annotated[CallTool | FinishSkill, Field(discriminator="kind")]


OUTPUT_SCHEMAS: dict[Purpose, type[BaseModel]] = {
    Purpose.ROUTE: RouteDecision,
    Purpose.NEXT_ACTION: NextActionDecision,
    Purpose.EXTRACT_INVENTION: ExtractInventionOut,
    Purpose.TYPE_FINDING: TypeFindingOut,
    Purpose.VERIFY_RESULTS: VerifyResultsOut,
    Purpose.SUMMARIZE: SummarizeOut,
    Purpose.WRITE_CODE: WriteCodeOut,
    Purpose.TOOL_CALL: ToolCallDecision,
}
