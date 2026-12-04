"""REF31 (D41): the steps that fill and send the counsel forms run the tested script, and a
model-written save about one invention never lists another invention's work as an input.

Live run on 2026-12-05: the model's form code filled 4 of 16 fields and named the invention as
its contributor, so INV-1's packet was a draft and no send was asked for; and INV-4's forms listed
INV-1's record, so a change to INV-1 would have made INV-4's work stale.
"""

from __future__ import annotations

from pathlib import Path

from tests.support import ALICE, app_agents
from tests.unit.ref29.test_lineage_at_the_door import Rig

from harness.adapters.plugins.skills import PluginSkills
from harness.core.gateway.lineage import invention_of, save_subject

ROOT = Path(__file__).resolve().parents[3]
COUNSEL_STEPS = (
    "fill-disclosure-forms",
    "validate-fields",
    "build-counsel-packet",
    "request-handoff",
)

TWO_INVENTIONS = """import json
from harness_sdk import artifacts, docs, finish
one = artifacts.save(kind="invention-record-inv-1", content=json.dumps({"invention_id": "INV-1"}))
docs.read(id="notes/INV-4-battery-saving-sampling")
four = artifacts.save(kind="invention-record-inv-4", content=json.dumps({"invention_id": "INV-4"}))
artifacts.save(kind="feature-matrix", content=json.dumps({"rows": []}))
finish("saved")
"""


def test_the_counsel_steps_are_script_only_and_the_rest_are_written_by_the_model() -> None:
    skills = PluginSkills(ROOT / "skills", app_agents())
    for name in COUNSEL_STEPS:
        assert skills.load(name).script_only, name
    for name in ("type-findings", "feature-matrix", "recommend-next-action"):
        assert not skills.load(name).script_only, name


def test_the_subject_of_a_save() -> None:
    assert invention_of("invention-record-inv-4") == "INV-4"
    assert invention_of("feature-matrix") is None
    assert invention_of("INV-1 and INV-4") is None  # about both: no one subject
    assert save_subject({"form": "disclosure_form:INV-4"}) == "INV-4"
    assert save_subject({"kind": "form", "content": {"candidate": "INV-1"}}) == "INV-1"


async def test_a_save_about_one_invention_leaves_out_the_others_work() -> None:
    rig = Rig(TWO_INVENTIONS)
    await rig.run()
    rows = {r.kind: r for r in await rig.artifacts.list_for_user(ALICE)}
    one, four = rows["invention-record-inv-1"], rows["invention-record-inv-4"]
    four_ids = {i.id for i in four.inputs}
    assert one.artifact_id not in four_ids  # INV-1's record is not an input of INV-4's
    assert "INV-4" in four_ids and "INV-1" not in four_ids
    assert "INV-4" in {i.id for i in rows["feature-matrix"].inputs}  # no subject: keeps reads


def test_the_subject_is_read_from_json_content() -> None:
    assert save_subject({"kind": "form", "content": '{"candidate": "INV-4"}'}) == "INV-4"
    assert save_subject({"kind": "form", "content": "not json"}) is None


def test_a_fallback_reason_is_one_line() -> None:
    from harness.api.code_summary import one_line

    trace = 'run.failed: le "<sandbox>", line 82\n  File "x"\nToolError: failed: bad input\n'
    assert one_line(trace) == "run.failed: ToolError: failed: bad input"
    assert one_line("contract.rule: rows is empty") == "contract.rule: rows is empty"


def test_the_recording_names_no_local_folder() -> None:
    text = (ROOT.parent / "recordings" / "claude_run.json").read_text()
    assert "/Users/" not in text and "/home/" not in text
