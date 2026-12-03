"""One-off: ask Opus to label every prompt and write labels.json. Needs ANTHROPIC_API_KEY.

Run once: `cd backend && PYTHONPATH=src:. uv run python -m evals.routing.label`
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path

from evals.routing.run import HERE, LabelFile, load_prompts, route_all
from harness.adapters.models.claude import ClaudeModel, anthropic_client_factory
from harness.ports import ModelPort

OPUS = "claude-opus-5-5"


async def label_all(model: ModelPort, path: Path = HERE / "labels.json") -> dict[str, str]:
    """Route every prompt with `model` and write the answers as labels.

    Answers go through `Router`, so an unknown agent name or empty question from the model is
    stored as `clarify`, the router's fallback, not as the raw answer.
    """
    labels = await route_all(model, load_prompts())
    out = LabelFile(labeler="opus", recorded=datetime.now(UTC).date().isoformat(), labels=labels)
    path.write_text(out.model_dump_json(indent=2) + "\n")
    return labels


def main() -> None:
    base = anthropic_client_factory(os.environ)  # key from the environment only
    model = ClaudeModel(factory=lambda _name: base(OPUS))  # Opus for every purpose
    labels = asyncio.run(label_all(model))
    print(f"wrote {len(labels)} labels from {OPUS}")


if __name__ == "__main__":
    main()
