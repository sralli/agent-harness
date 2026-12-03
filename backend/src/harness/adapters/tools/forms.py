"""forms.fill and forms.validate. A form is saved as a versioned artifact.

The `form` argument is `<template>` or `<template>:<candidate>`; the template names a file in
fixtures/forms/. Field status is computed here, in code.
"""

from __future__ import annotations

import json

from harness.adapters.tools.base import ToolHandler
from harness.adapters.tools.world import FixtureWorld
from harness.adapters.tools.write_tools import artifact_id_for, save_version
from harness.domain.context import StepContext
from harness.domain.errors import NotFound, ToolFailure
from harness.domain.tools import FormIn, FormOut, IdIn, ValidateOut
from harness.domain.types import FieldStatus, VersionRef
from harness.ports import ArtifactStore, Clock

FORM_KIND = "form"


def split_form(form: str) -> tuple[str, str | None]:
    template, _, candidate = form.partition(":")
    return template, (candidate or None)


class FormsFill(ToolHandler[FormIn, FormOut]):
    name = "forms.fill"

    def __init__(self, world: FixtureWorld, store: ArtifactStore, clock: Clock) -> None:
        self._world = world
        self._store = store
        self._clock = clock

    async def handle(self, ctx: StepContext, args: FormIn) -> FormOut:
        template, candidate = split_form(args.form)
        try:
            known = {f.name for f in self._world.form_fields(template)}
        except NotFound as exc:
            raise ToolFailure(f"unknown form {template}") from exc
        extra = sorted(set(args.fields) - known)
        if extra:
            raise ToolFailure(f"fields not in the form: {', '.join(extra)}")
        # Only what was given is stored: a field nobody filled stays absent, never "".
        fields = {k: v for k, v in sorted(args.fields.items()) if v.strip()}
        content = json.dumps({"form": args.form, "fields": fields}, sort_keys=True)
        ref = await save_version(
            self._store,
            self._clock,
            ctx,
            artifact_id_for(ctx, FORM_KIND, args.form),
            FORM_KIND,
            content,
            # lineage: the form is made from this invention's facts
            [VersionRef(id=candidate, version=1)] if candidate else [],
        )
        return FormOut(form_id=ref.artifact_id, fields=fields)


class FormsValidate(ToolHandler[IdIn, ValidateOut]):
    name = "forms.validate"

    def __init__(self, world: FixtureWorld, store: ArtifactStore) -> None:
        self._world = world
        self._store = store

    async def handle(self, ctx: StepContext, args: IdIn) -> ValidateOut:
        row = await self._store.get(ctx.user_id, args.id)
        if row is None or row.kind != FORM_KIND:
            raise ToolFailure(f"no form {args.id}")
        body = json.loads(row.content)
        return ValidateOut(status=field_statuses(self._world, body["form"], body["fields"]))


def field_statuses(world: FixtureWorld, form: str, fields: dict[str, str]) -> dict[str, str]:
    template, _ = split_form(form)
    out: dict[str, str] = {}
    for f in world.form_fields(template):
        if f.name in fields:  # filled; counsel must still confirm some fields
            confirm = f.counsel_confirm
            out[f.name] = (FieldStatus.NEEDS_COUNSEL if confirm else FieldStatus.COMPLETE).value
        elif f.required:
            out[f.name] = FieldStatus.MISSING.value
    return out
