"""The two change files (CH-1, CH-2), parsed into models and merged into a fixtures folder."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, JsonValue, TypeAdapter, ValidationError

from harness.core.changes import ImpactedInput
from harness.domain.errors import HarnessError, NotFound
from harness.domain.records import CollectionMember

FAMILY_FILE, CONTRIBUTOR_FILE = "new_family_E.json", "new_contributor.json"
PUBLICATIONS, CONTRIBUTORS = "patents/publications.json", "people/contributors.json"
_FIXTURE = TypeAdapter(dict[str, JsonValue])
_ROWS = TypeAdapter(list[dict[str, JsonValue]])


class ChangeFileInvalid(HarnessError):
    """A change file or the fixture it merges into is not shaped as expected."""


class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")  # the rest of the row is kept as it came


class Family(_Open):
    family_id: str
    relates_to: list[str]


class Publication(_Open):
    publication_id: str


class FamilyChange(BaseModel):
    model_config = ConfigDict(extra="ignore")
    change_id: str
    description: str
    family: Family
    publications: list[Publication]


class Contributor(_Open):
    person_id: str
    inventions: list[str]


class ContributorChange(BaseModel):
    model_config = ConfigDict(extra="ignore")
    change_id: str
    description: str
    contributor: Contributor


def _load[T: BaseModel](path: Path, model: type[T]) -> T:
    if not path.is_file():
        raise NotFound(f"change file {path}")
    try:
        return model.model_validate_json(path.read_text())
    except ValidationError as exc:
        raise ChangeFileInvalid(f"{path}: {exc.error_count()} problem(s): {exc}") from exc


class Fixture:
    """One fixture file: any top-level keys are kept; the row lists we touch are checked."""

    def __init__(self, path: Path) -> None:
        self.path = path
        try:
            self._data = _FIXTURE.validate_json(path.read_text())
        except ValidationError as exc:
            raise ChangeFileInvalid(f"{path}: {exc.error_count()} problem(s): {exc}") from exc
        self._rows: dict[str, list[dict[str, JsonValue]]] = {}

    def rows(self, key: str) -> list[dict[str, JsonValue]]:
        if key not in self._rows:
            try:
                self._rows[key] = _ROWS.validate_python(self._data.get(key))
            except ValidationError as exc:
                raise ChangeFileInvalid(f"{self.path}: '{key}' is not a list of rows") from exc
        return self._rows[key]

    def save(self) -> None:
        for key, rows in self._rows.items():
            self._data[key] = [dict(r) for r in rows]
        self.path.write_text(json.dumps(self._data, indent=2))


class ChangeFiles:
    def __init__(self, changes: Path) -> None:
        self._family = _load(changes / FAMILY_FILE, FamilyChange)
        self._person = _load(changes / CONTRIBUTOR_FILE, ContributorChange)

    def headlines(self) -> list[tuple[str, str]]:
        """(change id, one-line description) for each file, as the files say it."""
        return [(c.change_id, c.description) for c in (self._family, self._person)]

    def merge(self, fixtures: Path) -> None:
        """Add the new family, publications and contributor to `fixtures`, once."""
        fam, person = self._family, self._person.contributor
        pubs = Fixture(fixtures / PUBLICATIONS)
        if all(f["family_id"] != fam.family.family_id for f in pubs.rows("families")):
            pubs.rows("families").append(fam.family.model_dump())
            pubs.rows("publications").extend(p.model_dump() for p in fam.publications)
            pubs.save()
        people = Fixture(fixtures / CONTRIBUTORS)
        if all(c["person_id"] != person.person_id for c in people.rows("contributors")):
            people.rows("contributors").append(person.model_dump())
            people.save()

    def members(self, fixtures: Path) -> list[CollectionMember]:
        """The watched collection as it stands in `fixtures`, for the version record."""
        out: list[CollectionMember] = []
        for path, key, ident in (
            (PUBLICATIONS, "families", "family_id"),
            (CONTRIBUTORS, "contributors", "person_id"),
        ):
            for row in Fixture(fixtures / path).rows(key):
                out.append(
                    CollectionMember(
                        member_id=str(row[ident]), member_hash=json.dumps(row, sort_keys=True)
                    )
                )
        return out

    def impacts(self) -> dict[str, list[ImpactedInput]]:
        """Which inventions each new member touches (the same table `make demo` builds)."""
        fam, person = self._family, self._person.contributor
        closer = [
            ImpactedInput(
                input_id=inv, reason=f"{self._family.change_id}: closer prior art to {inv}"
            )
            for inv in fam.family.relates_to
        ]
        table = {fam.family.family_id: closer}
        table.update({p.publication_id: closer for p in fam.publications})
        table[person.person_id] = [
            ImpactedInput(
                input_id=inv,
                reason=f"outside contributor {person.person_id} on {inv}; agreement unknown",
                counsel_question=(
                    f"Counsel: confirm {person.person_id}'s contribution and ownership of {inv}"
                ),
            )
            for inv in person.inventions
        ]
        return table
