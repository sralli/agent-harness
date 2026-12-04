"""write_code: the skill's tested reference script (code mode), or a fixed template.

Code mode gives the rule `inputs.reference`, the skill's script, and the rule answers with it, so a
fake run takes the same path as a live one and produces the same artifacts as the script.

Templates: values are inserted as JSON literals, never as code. Facts: `template` and its
parameters.
* `save_artifact`: `kind`, `content`.
* `fetch_and_save`: `urls` (list), `kind`; fetches each page and saves one artifact of the texts.
"""

from __future__ import annotations

import json
from typing import Any

from harness.adapters.models.fake_rules.facts import require, strings
from harness.domain.context import StepContext
from harness.domain.errors import NotFound
from harness.domain.results import ModelInputs

_SAVE = """from harness_sdk import artifacts, finish

ref = artifacts.save(kind={kind}, content={content})
finish(f"{{ref['artifact_id']}}@{{ref['version']}}")
"""

_FETCH = """import json

from harness_sdk import artifacts, finish, pages

fetched = []
for url in {urls}:
    page = pages.fetch(url=url)
    fetched.append({{"url": url, "source_id": page["source_id"], "text": page["text"]}})
ref = artifacts.save(kind={kind}, content=json.dumps(fetched))
finish(f"{{ref['artifact_id']}}@{{ref['version']}}")
"""


def write_code_rule(inputs: ModelInputs, ctx: StepContext) -> dict[str, Any]:  # Any: JSON answer
    facts = inputs.facts
    template = facts.get("template")
    if template is None and inputs.reference:
        return {"plan": "Run the skill's tested reference script.", "code": inputs.reference}
    if template == "save_artifact":
        code = _SAVE.format(
            kind=json.dumps(str(require(facts, "kind"))),
            content=json.dumps(str(require(facts, "content"))),
        )
        return {"plan": "Save one artifact.", "code": code}
    if template == "fetch_and_save":
        code = _FETCH.format(
            urls=json.dumps(strings(require(facts, "urls"))),
            kind=json.dumps(str(require(facts, "kind"))),
        )
        return {"plan": "Fetch the pages and save them as one artifact.", "code": code}
    raise NotFound(f"no write_code template named {template!r}")
