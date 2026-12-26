"""scripts/i18n_fill.py and the records of machine-filled translation keys."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("i18n_fill", ROOT / "scripts" / "i18n_fill.py")
fill = importlib.util.module_from_spec(spec)
sys.modules["i18n_fill"] = fill
spec.loader.exec_module(fill)

sys.path.insert(0, str(ROOT / "z2m_tracker" / "app"))

RECORDS = [
    (area, path) for area in fill.SETS for path in sorted(fill.record_path(ROOT, area, "xx").parent.glob("*.json"))
]


# ------------------------------------------------------------------ the records in the repo


@pytest.mark.parametrize(("area", "path"), RECORDS, ids=lambda v: v if isinstance(v, str) else v.stem)
def test_record_is_sorted_and_names_real_keys(area: str, path: Path) -> None:
    keys = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(keys, list) and all(isinstance(key, str) for key in keys)
    assert keys == sorted(set(keys)), "sorted, no duplicates: use scripts/i18n_fill.py, don't edit by hand"
    assert keys, "an empty record should be deleted"
    assert path.stem != "en" and fill.language_path(ROOT, area, path.stem).exists()
    have = fill.read_flat(ROOT, area, path.stem)
    assert [key for key in keys if key not in have] == []


def test_records_hold_nothing_but_records() -> None:
    base = fill.record_path(ROOT, "sidebar", "xx").parent
    if base.exists():
        extra = [p for p in base.rglob("*") if p.is_file() and (p.suffix != ".json" or not fill.LANG_RE.match(p.stem))]
        assert extra == []
        assert {p.name for p in base.iterdir() if p.is_dir()} <= {"integration", "options"}


def test_tool_reads_every_language_file_and_keeps_it_byte_for_byte() -> None:
    for path in sorted((ROOT / "z2m_tracker/translations").glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        file = fill.OptionsFile(text)
        assert file.text() == text
        assert file.values == fill.flatten(yaml.safe_load(text))
    for area in ("sidebar", "integration"):
        for lang in fill.languages(ROOT, area):
            path = fill.language_path(ROOT, area, lang)
            data = json.loads(path.read_text(encoding="utf-8"))
            assert json.dumps(data, indent=2, ensure_ascii=False) + "\n" == path.read_text(encoding="utf-8")


# ------------------------------------------------------------------ a small invented tree


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    sidebar = fill.folder(tmp_path, "sidebar")
    options = fill.folder(tmp_path, "options")
    integration = fill.folder(tmp_path, "integration")
    for folder in (sidebar, options, integration):
        folder.mkdir(parents=True)
    english = {
        "language.name": "English",
        "a": "Alpha",
        "b": "Hello {name}",
        "n": {"one": "{n} sheep", "other": "{n} sheep"},
        "h": "Press <b>Save</b>",
        "z": "Last",
    }
    (sidebar / "en.json").write_text(json.dumps(english), encoding="utf-8")
    (sidebar / "xx.json").write_text(
        json.dumps({"language.name": "Simlang", "z": "Zed"}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (options / "en.yaml").write_text(
        "configuration:\n  one:\n    name: One\n    description: About one\n"
        "  two:\n    name: Two\n    description: About two\n"
        "  three:\n    name: Three\n    description: About three\n",
        encoding="utf-8",
    )
    (options / "xx.yaml").write_text(
        'configuration:\n  three:\n    name: "Sim three"\n  one:\n    name: Sim one\n    description: Sim about one\n',
        encoding="utf-8",
    )
    (integration / "en.json").write_text(
        json.dumps({"config": {"step": {"user": {"title": "T", "description": "D"}}}, "title": "Shepherd"}),
        encoding="utf-8",
    )
    (integration / "xx.json").write_text(
        json.dumps({"title": "Shepherd"}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return tmp_path


def test_export_lists_missing_in_english_order_and_in_chunks(tree: Path) -> None:
    todo = fill.export(tree, "sidebar", "xx")
    assert list(todo) == ["a", "b", "n", "h"]
    assert todo["n"] == {"one": "{n} sheep", "other": "{n} sheep"}
    assert list(fill.export(tree, "sidebar", "xx", chunk=3, index=0)) == ["a", "b", "n"]
    assert list(fill.export(tree, "sidebar", "xx", chunk=3, index=1)) == ["h"]
    assert fill.export(tree, "sidebar", "xx", chunk=3, index=2) == {}
    assert list(fill.export(tree, "options", "xx")) == [
        "configuration.two.name",
        "configuration.two.description",
        "configuration.three.description",
    ]
    assert list(fill.export(tree, "integration", "xx")) == [
        "config.step.user.title",
        "config.step.user.description",
    ]


def test_import_merges_in_english_order_and_records(tree: Path) -> None:
    added, rejects = fill.import_strings(
        tree, "sidebar", "xx", {"h": "Druk <b>Sim</b>", "a": "Älpha", "n": {"other": "{n} simsheep"}}
    )
    assert (sorted(added), rejects) == (["a", "h", "n"], [])
    path = fill.language_path(tree, "sidebar", "xx")
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    assert list(data) == ["language.name", "a", "n", "h", "z"]
    assert data["z"] == "Zed" and "Älpha" in text
    assert text == json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    record = fill.record_path(tree, "sidebar", "xx")
    assert json.loads(record.read_text(encoding="utf-8")) == ["a", "h", "n"]
    assert record == fill.folder(tree, "sidebar") / "machine" / "xx.json"


@pytest.mark.parametrize(
    ("key", "value", "why"),
    [
        ("b", "Hallo {nom}", "placeholders"),
        ("b", "Hallo", "placeholders"),
        ("a", "", "empty"),
        ("a", "   ", "empty"),
        ("a", {"other": "x"}, "not a string"),
        ("n", "{n} sim", "plural forms"),
        ("n", {"one": "{n} sim"}, '"other"'),
        ("n", {"other": "{n} sim", "lots": "{n} sim"}, "unknown plural forms"),
        ("n", {"other": "{n} sim", "one": ""}, "empty"),
        ("a", "Alpha <script>x</script>", "HTML"),
        ("h", "Druk <b>Sim</b> <a href='x'>y</a>", "HTML"),
        ("nope", "x", "not in English"),
        ("z", "Other", "already translated"),
        ("language.name", "Sim", "by hand"),
    ],
)
def test_import_rejects_bad_strings(tree: Path, key: str, value: object, why: str) -> None:
    before = fill.language_path(tree, "sidebar", "xx").read_text(encoding="utf-8")
    added, rejects = fill.import_strings(tree, "sidebar", "xx", {key: value})
    assert added == []
    assert len(rejects) == 1 and rejects[0].startswith(f"{key}: ") and why in rejects[0]
    assert fill.language_path(tree, "sidebar", "xx").read_text(encoding="utf-8") == before
    assert not fill.record_path(tree, "sidebar", "xx").exists()


def test_import_keeps_good_strings_when_some_are_bad(tree: Path) -> None:
    added, rejects = fill.import_strings(tree, "sidebar", "xx", {"a": "Sim A", "b": "no placeholder"})
    assert added == ["a"] and len(rejects) == 1
    assert fill.read_record(tree, "sidebar", "xx") == ["a"]


def test_machine_string_can_be_imported_again_but_a_reviewed_one_cannot(tree: Path) -> None:
    fill.import_strings(tree, "sidebar", "xx", {"a": "Sim A"})
    assert fill.import_strings(tree, "sidebar", "xx", {"a": "Sim A2"}) == (["a"], [])
    fill.reviewed(tree, "sidebar", "xx", ["a"])
    added, rejects = fill.import_strings(tree, "sidebar", "xx", {"a": "Sim A3"})
    assert added == [] and "already translated" in rejects[0]
    assert fill.read_flat(tree, "sidebar", "xx")["a"] == "Sim A2"


def test_import_options_keeps_existing_lines(tree: Path) -> None:
    todo = {
        "configuration.two.name": "Sim: two",
        "configuration.two.description": "Sim about two #2",
        "configuration.three.description": "Sim about three",
    }
    assert fill.import_strings(tree, "options", "xx", todo) == (list(todo), [])
    text = fill.language_path(tree, "options", "xx").read_text(encoding="utf-8")
    assert text == (
        "configuration:\n"
        '  three:\n    name: "Sim three"\n    description: Sim about three\n'
        "  one:\n    name: Sim one\n    description: Sim about one\n"
        '  two:\n    name: "Sim: two"\n    description: "Sim about two #2"\n'
    )
    loaded = yaml.safe_load(text)["configuration"]
    assert loaded["two"] == {"name": "Sim: two", "description": "Sim about two #2"}
    assert fill.read_record(tree, "options", "xx") == sorted(todo)
    assert fill.missing(tree, "options", "xx") == {}
    assert fill.import_strings(tree, "options", "xx", {"configuration.one": "x"})[0] == []


@pytest.mark.parametrize(
    "text", ["plain", "yes", "12", "- dash", "a: b", "tail:", "say #1", "{code}", "'q'", '"q"', "é ü", "a\\b", "*x"]
)
def test_yaml_scalar_round_trips(text: str) -> None:
    assert yaml.safe_load(f"k: {fill.yaml_scalar(text)}\n") == {"k": text}


def test_import_integration_nests_in_english_order(tree: Path) -> None:
    todo = {"config.step.user.description": "Sim D", "config.step.user.title": "Sim T"}
    added, rejects = fill.import_strings(tree, "integration", "xx", todo)
    assert (len(added), rejects) == (2, [])
    text = fill.language_path(tree, "integration", "xx").read_text(encoding="utf-8")
    data = json.loads(text)
    assert list(data) == ["config", "title"]
    assert list(data["config"]["step"]["user"].items()) == [("title", "Sim T"), ("description", "Sim D")]
    assert fill.record_path(tree, "integration", "xx").parent.name == "integration"


def test_edited_text_stays_in_the_record_until_reviewed(tree: Path) -> None:
    fill.import_strings(tree, "sidebar", "xx", {"a": "Sim A", "b": "Sim {name}"})
    path = fill.language_path(tree, "sidebar", "xx")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["a"] = "Fixed by a person"
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Nothing the tool does on the way takes the key out: not status, export or another import.
    fill.status(tree)
    fill.export(tree, "sidebar", "xx")
    fill.import_strings(tree, "sidebar", "xx", {"h": "Druk <b>Sim</b>"})
    assert fill.read_record(tree, "sidebar", "xx") == ["a", "b", "h"]
    assert fill.read_flat(tree, "sidebar", "xx")["a"] == "Fixed by a person"
    assert fill.reviewed(tree, "sidebar", "xx", ["a", "nope"]) == (["a"], ["nope"])
    assert fill.read_record(tree, "sidebar", "xx") == ["b", "h"]
    removed, _ = fill.reviewed(tree, "sidebar", "xx", None)
    assert removed == ["b", "h"]
    assert not fill.record_path(tree, "sidebar", "xx").exists()


def test_status_counts(tree: Path) -> None:
    fill.import_strings(tree, "sidebar", "xx", {"a": "Sim A"})
    rows = {(row["lang"], row["set"]): row for row in fill.status(tree)}
    assert rows[("xx", "sidebar")] == {
        "lang": "xx",
        "set": "sidebar",
        "total": 6,
        "translated": 3,
        "machine": 1,
        "missing": 3,
    }
    assert rows[("xx", "options")]["missing"] == 3 and rows[("xx", "integration")]["machine"] == 0


def test_status_check_fails_only_when_a_string_is_missing(tree: Path, monkeypatch) -> None:
    assert fill.main(["status", "--check"], root=tree) == 1
    complete = [{**row, "missing": 0} for row in fill.status(tree)]
    monkeypatch.setattr(fill, "status", lambda root: complete)
    assert fill.main(["status", "--check"], root=tree) == 0


def test_command_line(tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    out = tmp_path / "part.json"
    assert fill.main(["export", "xx", "--chunk", "2", "--index", "0", "--out", str(out)], root=tree) == 0
    assert list(json.loads(out.read_text(encoding="utf-8"))) == ["a", "b"]
    out.write_text(json.dumps({"a": "Sim A", "b": "Sim"}), encoding="utf-8")
    assert fill.main(["import", "xx", str(out)], root=tree) == 1
    printed = capsys.readouterr().out
    assert "1 added" in printed and "rejected  b: placeholders" in printed
    assert fill.main(["status"], root=tree) == 0
    assert "xx       sidebar" in capsys.readouterr().out
    assert fill.main(["reviewed", "xx", "a"], root=tree) == 0
    assert fill.main(["reviewed", "xx", "a"], root=tree) == 1
    assert fill.main(["reviewed", "xx", "--all"], root=tree) == 0
    with pytest.raises(SystemExit):
        fill.main(["export", "en"], root=tree)


# ------------------------------------------------------------------ the app


def test_language_list_carries_a_count_and_no_record_is_a_language(tmp_path: Path, monkeypatch) -> None:
    import main  # noqa: F401 - web_assets reads the state main builds, so main loads first
    import web_assets

    folder = tmp_path / "i18n"
    (folder / "machine" / "options").mkdir(parents=True)
    (folder / "en.json").write_text(json.dumps({"language.name": "English"}), encoding="utf-8")
    (folder / "xx.json").write_text(json.dumps({"language.name": "Simlang", "a": "A"}), encoding="utf-8")
    (folder / "machine" / "xx.json").write_text(json.dumps(["a", "b", "c"]), encoding="utf-8")
    (folder / "machine" / "options" / "xx.json").write_text(json.dumps(["q"]), encoding="utf-8")
    monkeypatch.setattr(web_assets, "I18N_DIR", folder)
    assert json.loads(web_assets.i18n_file("index"))["languages"] == [
        {"code": "en", "name": "English", "machine": 0},
        {"code": "xx", "name": "Simlang", "machine": 3},
    ]
    for name in ("machine", "machine/xx", "machine/options/xx", "../i18n/machine/xx"):
        assert web_assets.i18n_file(name) is None
    (folder / "machine" / "xx.json").write_text("{broken", encoding="utf-8")
    assert json.loads(web_assets.i18n_file("index"))["languages"][1]["machine"] == 0


def test_settings_shows_the_machine_note() -> None:
    www = ROOT / "z2m_tracker/app/www"
    settings = (www / "js/settings.js").read_text(encoding="utf-8")
    assert "machineNote()" in settings and "settings.language_machine_help" in settings
    assert "translations.html" in (www / "js/core.js").read_text(encoding="utf-8")
    en = json.loads((www / "i18n/en.json").read_text(encoding="utf-8"))
    assert en["settings.language_machine"] == "Parts of this translation were made by machine."
    assert en["settings.language_machine_help"] == "Help check it."
