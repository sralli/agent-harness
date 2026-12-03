"""Read a YAML mapping from a file or a `---` front matter block. Bad input is ManifestInvalid."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import yaml

from harness.domain.errors import ManifestInvalid


def parse_mapping(text: str, where: str) -> dict[str, object]:
    try:
        data: object = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ManifestInvalid(f"{where}: not valid YAML ({exc})") from exc
    if not isinstance(data, dict):
        raise ManifestInvalid(f"{where}: expected a mapping")
    return {str(k): v for k, v in cast(dict[object, object], data).items()}


def read_yaml(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise ManifestInvalid(f"{path}: file is missing")
    return parse_mapping(path.read_text(), str(path))


def split_front_matter(path: Path) -> tuple[dict[str, object], str]:
    if not path.is_file():
        raise ManifestInvalid(f"{path}: file is missing")
    parts = path.read_text().split("---", 2)
    if len(parts) != 3 or parts[0].strip():
        raise ManifestInvalid(f"{path}: SKILL.md must start with front matter between --- lines")
    return parse_mapping(parts[1], str(path)), parts[2].strip()
