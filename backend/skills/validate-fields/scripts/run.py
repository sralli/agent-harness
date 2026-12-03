"""validate-fields: statuses from the tool, readiness from code."""

import json
from typing import Any

from harness_sdk import artifacts, finish, forms

type Rec = dict[str, Any]  # Any: JSON records from tools and artifacts


def readiness(statuses: list[str]) -> str:
    if "missing" in statuses:
        return "draft"
    if "needs_counsel" in statuses:
        return "needs_counsel"
    return "ready"


params: Rec = globals().get("PARAMS") or {}
if "forms" not in params:
    finish(json.dumps({"status": "blocked", "reason": "missing input: PARAMS['forms']"}))
else:
    form_ids: dict[str, list[str]] = params["forms"]
    result: dict[str, Rec] = {}
    for inv in sorted(form_ids):
        fields: dict[str, str] = {}
        for form_id in form_ids[inv]:
            for name, status in forms.validate(id=form_id)["status"].items():
                fields[name if name not in fields else form_id + "/" + name] = status
        result[inv] = {
            "fields": fields,
            "blockers": sorted(n for n, s in fields.items() if s == "missing"),
            "needs_counsel": sorted(n for n, s in fields.items() if s == "needs_counsel"),
            "readiness": readiness(list(fields.values())),
        }
    ref = artifacts.save(kind="field-validation", content=json.dumps(result, sort_keys=True))
    finish(
        json.dumps(
            {
                "artifact_id": ref["artifact_id"],
                "version": ref["version"],
                "readiness": {k: v["readiness"] for k, v in result.items()},
            },
            sort_keys=True,
        )
    )
