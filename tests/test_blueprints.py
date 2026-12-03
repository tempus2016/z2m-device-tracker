"""The blueprints in blueprints/automation/shepherd: well-formed, every input wired up, and linked from the guide."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "blueprints" / "automation" / "shepherd"
SOURCE = "https://github.com/tempus2016/z2m-device-tracker/blob/main/blueprints/automation/shepherd/"
FILES = sorted(FOLDER.glob("*.yaml"))


class Loader(yaml.SafeLoader):
    pass


Loader.add_constructor("!input", lambda loader, node: Input(node.value))


class Input(str):
    """A value that was `!input name` in the file."""


def load(path: Path) -> dict:
    return yaml.load(path.read_text(encoding="utf-8"), Loader)


def inputs(spec: dict) -> dict[str, dict]:
    """Input names to their definitions, looking inside sections."""
    out: dict[str, dict] = {}
    for name, item in spec.items():
        if "input" in item:
            out.update(inputs(item["input"]))
        else:
            out[name] = item
    return out


def used(value: object) -> set[str]:
    if isinstance(value, Input):
        return {str(value)}
    if isinstance(value, dict):
        return set().union(*(used(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(used(v) for v in value)) if value else set()
    return set()


def test_there_are_blueprints() -> None:
    assert len(FILES) == 4


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_blueprint(path: Path) -> None:
    data = load(path)
    meta = data["blueprint"]
    assert meta["domain"] == "automation"
    assert meta["name"].startswith("Shepherd: ") and meta["description"]
    assert meta["source_url"] == SOURCE + path.name
    assert meta["homeassistant"]["min_version"]
    defined = inputs(meta["input"])
    body = {key: value for key, value in data.items() if key != "blueprint"}
    assert used(body) == set(defined), "every input is used, and every !input is defined"
    for name, item in defined.items():
        assert item.get("name") and item.get("selector"), name
    # Modern keys only.
    assert "triggers" in body and "actions" in body and "trigger" not in body and "action" not in body
    text = path.read_text(encoding="utf-8")
    assert "service:" not in text and "platform:" not in text
    # An input can't be read inside a template: it has to come through a variable.
    assert not re.search(r"\{\{[^}]*!input", text)


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_blueprint_has_an_import_link_in_the_guide(path: Path) -> None:
    guide = (ROOT / "docs" / "guide" / "Blueprints.md").read_text(encoding="utf-8")
    assert "blueprint_url=" + quote(SOURCE + path.name, safe="") in guide
