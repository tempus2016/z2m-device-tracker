#!/usr/bin/env python3
"""Fill missing translations by machine and keep a record of what still needs a human check.

Shepherd has three sets of language files, each with an English source:

    sidebar      z2m_tracker/app/www/i18n/<lang>.json            (flat keys, some plural objects)
    options      z2m_tracker/translations/<lang>.yaml            (configuration.<option>.name|description)
    integration  custom_components/z2m_tracker/translations/<lang>.json   (nested, named with dots here)

Every key this script fills is added to a record, a sorted JSON array of keys:

    sidebar      z2m_tracker/app/www/i18n/machine/<lang>.json
    options      z2m_tracker/app/www/i18n/machine/options/<lang>.json
    integration  z2m_tracker/app/www/i18n/machine/integration/<lang>.json

The app never loads a record as a language; it only counts the sidebar one. A key leaves the
record only with `reviewed`: editing the text does not remove it.

    python scripts/i18n_fill.py status
    python scripts/i18n_fill.py status --check        (fails when a string is missing; run before every pull request)
    python scripts/i18n_fill.py export de --set sidebar --chunk 200 --index 0 --out de-0.json
    python scripts/i18n_fill.py import de de-0.json --set sidebar
    python scripts/i18n_fill.py reviewed de devices.title tabs.health
    python scripts/i18n_fill.py reviewed de --all

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETS = ("sidebar", "options", "integration")
LANG_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
PLACEHOLDER = re.compile(r"\{(\w+)\}")
TAG = re.compile(r"</?([A-Za-z][A-Za-z0-9-]*)[^<>]*>")
PLURAL_FORMS = {"zero", "one", "two", "few", "many", "other"}
OPTION_FIELDS = ("name", "description")


# ------------------------------------------------------------------ paths


def folder(root: Path, area: str) -> Path:
    return {
        "sidebar": root / "z2m_tracker/app/www/i18n",
        "options": root / "z2m_tracker/translations",
        "integration": root / "custom_components/z2m_tracker/translations",
    }[area]


def language_path(root: Path, area: str, lang: str) -> Path:
    return folder(root, area) / f"{lang}{'.yaml' if area == 'options' else '.json'}"


def record_path(root: Path, area: str, lang: str) -> Path:
    base = root / "z2m_tracker/app/www/i18n/machine"
    return (base if area == "sidebar" else base / area) / f"{lang}.json"


def languages(root: Path, area: str) -> list[str]:
    suffix = ".yaml" if area == "options" else ".json"
    return sorted(p.stem for p in folder(root, area).glob(f"*{suffix}") if p.stem != "en" and LANG_RE.match(p.stem))


# ------------------------------------------------------------------ the options YAML subset


def _yaml_value(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        try:
            return json.loads(raw)
        except ValueError:
            return raw[1:-1]
    if len(raw) >= 2 and raw[0] == raw[-1] == "'":
        return raw[1:-1].replace("''", "'")
    return raw


_PLAIN_START = re.compile(r"^[A-Za-z0-9À-\uffff(]")
_YAML_WORD = re.compile(r"^(true|false|yes|no|on|off|null|~|[-+]?[0-9.][0-9._eE+-]*)$", re.IGNORECASE)


def yaml_scalar(text: str) -> str:
    """The text as a one-line YAML value: plain when that is safe, double-quoted otherwise."""
    plain = (
        _PLAIN_START.match(text)
        and text == text.strip()
        and ": " not in text
        and " #" not in text
        and not text.endswith(":")
        and not _YAML_WORD.match(text)
        and not re.search(r"[\x00-\x1f\x7f\u2028\u2029]", text)
    )
    return text if plain else json.dumps(text, ensure_ascii=False)


class OptionsFile:
    """An app options file as text blocks, so untouched lines stay exactly as they are.

    Reads only the shape those files have: `configuration:`, then `  <option>:`, then
    `    name: text` and `    description: text`. Anything else raises ValueError.
    """

    def __init__(self, text: str) -> None:
        self.head: list[str] = []
        self.blocks: dict[str, list[str]] = {}
        self.values: dict[str, str] = {}
        option = None
        seen_top = False
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip() or line.lstrip().startswith("#"):
                (self.blocks[option] if option else self.head).append(line)
                continue
            match = re.match(r"^( *)([A-Za-z0-9_.-]+):(?: +(.*))?$", line)
            indent = len(match.group(1)) if match else -1
            value = (match.group(3) or "") if match else ""
            if indent == 0 and match.group(2) == "configuration" and not value and not seen_top:
                seen_top = True
                self.head.append(line)
            elif indent == 2 and seen_top and not value:
                option = match.group(2)
                self.blocks[option] = [line]
            elif indent == 4 and option and value and value[0] not in "|>&*":
                self.blocks[option].append(line)
                self.values[f"configuration.{option}.{match.group(2)}"] = _yaml_value(value)
            else:
                raise ValueError(f"line {number}: not a line this tool can read: {line.strip()[:60]}")
        if not seen_top:
            self.head.append("configuration:")

    def set(self, key: str, text: str, english_order: list[str]) -> None:
        """Add or replace one `configuration.<option>.<field>` value."""
        _, option, field = key.split(".")
        line = f"    {field}: {yaml_scalar(text)}"
        if option not in self.blocks:
            before = english_order[: english_order.index(option)] if option in english_order else []
            after = next((o for o in reversed(before) if o in self.blocks), None)
            items = list(self.blocks.items())
            at = [name for name, _ in items].index(after) + 1 if after else 0
            items.insert(at, (option, [f"  {option}:"]))
            self.blocks = dict(items)
        block = self.blocks[option]
        fields = [re.match(r"^    ([A-Za-z0-9_.-]+):", row) for row in block]
        names = [m.group(1) if m else None for m in fields]
        if field in names:
            block[names.index(field)] = line
        elif field == "name":
            block.insert(1, line)
        else:
            last = max(i for i, row in enumerate(block) if row.strip())
            block.insert(last + 1, line)
        self.values[key] = text

    def text(self) -> str:
        lines = list(self.head)
        for block in self.blocks.values():
            lines.extend(block)
        return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ reading and writing a set


def flatten(data: dict, prefix: str = "") -> dict[str, object]:
    out: dict[str, object] = {}
    for key, value in data.items():
        if isinstance(value, dict):
            out.update(flatten(value, f"{prefix}{key}."))
        else:
            out[f"{prefix}{key}"] = value
    return out


def read_flat(root: Path, area: str, lang: str) -> dict[str, object]:
    """The language's strings as {key: text or plural object}, in file order. Empty when no file."""
    path = language_path(root, area, lang)
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    if area == "options":
        return dict(OptionsFile(text).values)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: top level is not an object")
    return data if area == "sidebar" else flatten(data)


def _ordered_like(english: dict, other: dict, nested: bool) -> dict:
    """`other` with its keys in English order; keys English lacks stay at the end."""
    out = {}
    for key, value in english.items():
        if key not in other:
            continue
        if nested and isinstance(value, dict) and isinstance(other[key], dict):
            out[key] = _ordered_like(value, other[key], nested)
        else:
            out[key] = other[key]
    for key, value in other.items():
        out.setdefault(key, value)
    return out


def write_merged(root: Path, area: str, lang: str, new: dict[str, object]) -> None:
    """Merge `new` into the language file, in English key order and the files' own style."""
    path = language_path(root, area, lang)
    en_path = language_path(root, area, "en")
    if area == "options":
        english_order = list(OptionsFile(en_path.read_text(encoding="utf-8")).blocks)
        file = OptionsFile(path.read_text(encoding="utf-8") if path.exists() else "configuration:\n")
        for key, text in new.items():
            file.set(key, str(text), english_order)
        path.write_text(file.text(), encoding="utf-8")
        return
    english = json.loads(en_path.read_text(encoding="utf-8"))
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if area == "sidebar":
        data.update(new)
    else:
        for key, text in new.items():
            node = data
            *parents, leaf = key.split(".")
            for part in parents:
                node = node.setdefault(part, {})
            node[leaf] = text
    data = _ordered_like(english, data, nested=area == "integration")
    # Every language file but en.json is written this way: two spaces, real characters.
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_record(root: Path, area: str, lang: str) -> list[str]:
    path = record_path(root, area, lang)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(key, str) for key in data):
        raise ValueError(f"{path}: not a list of keys")
    return data


def write_record(root: Path, area: str, lang: str, keys: set[str] | list[str]) -> None:
    """Sorted and without duplicates. An empty record is no file at all."""
    path = record_path(root, area, lang)
    keys = sorted(set(keys))
    if not keys:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(keys, indent=0, ensure_ascii=False) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ validation


def _texts(value: object) -> list[str]:
    return [str(v) for v in value.values()] if isinstance(value, dict) else [str(value)]


def placeholders(value: object) -> set[str]:
    return {name for text in _texts(value) for name in PLACEHOLDER.findall(text)}


def tags(value: object) -> set[str]:
    return {name.lower() for text in _texts(value) for name in TAG.findall(text)}


def problem(english: object, got: object, plurals: bool) -> str | None:
    """Why this translation can't go in, or None when it is fine."""
    if plurals and isinstance(english, dict):
        if not isinstance(got, dict):
            return "English has plural forms, this is a plain string"
        if "other" not in got:
            return 'plural forms need "other"'
        if set(got) - PLURAL_FORMS:
            return f"unknown plural forms {sorted(set(got) - PLURAL_FORMS)}"
        if not all(isinstance(v, str) and v.strip() for v in got.values()):
            return "a plural form is empty or not text"
    elif not isinstance(got, str):
        return "not a string"
    elif not got.strip():
        return "empty"
    if placeholders(english) != placeholders(got):
        return f"placeholders {sorted(placeholders(got))}, English has {sorted(placeholders(english))}"
    extra = tags(got) - tags(english)
    if extra:
        return f"HTML that English does not have: {sorted(extra)}"
    return None


# ------------------------------------------------------------------ commands


def missing(root: Path, area: str, lang: str) -> dict[str, object]:
    """{key: English} for every key the language lacks, in English order."""
    have = read_flat(root, area, lang)
    return {key: value for key, value in read_flat(root, area, "en").items() if key not in have}


def export(root: Path, area: str, lang: str, chunk: int = 0, index: int = 0) -> dict[str, object]:
    todo = missing(root, area, lang)
    if chunk > 0:
        keys = list(todo)[chunk * index : chunk * (index + 1)]
        todo = {key: todo[key] for key in keys}
    return todo


def import_strings(root: Path, area: str, lang: str, incoming: dict) -> tuple[list[str], list[str]]:
    """Merge the valid strings, mark them machine-filled. Returns (keys added, rejects with reasons).

    A key that already has a translation is left alone, unless it is in the machine record:
    a machine string may be replaced by a better machine string.
    """
    english = read_flat(root, area, "en")
    have = read_flat(root, area, lang)
    record = set(read_record(root, area, lang))
    good: dict[str, object] = {}
    rejects: list[str] = []
    for key, value in incoming.items():
        if key not in english:
            rejects.append(f"{key}: not in English")
        elif area == "sidebar" and key == "language.name":
            rejects.append(f"{key}: the language's own name is set by hand")
        elif key in have and key not in record:
            rejects.append(f"{key}: already translated, left as it is")
        elif area == "options" and (len(key.split(".")) != 3 or key.split(".")[2] not in OPTION_FIELDS):
            rejects.append(f"{key}: not a configuration.<option>.name or .description key")
        else:
            why = problem(english[key], value, plurals=area == "sidebar")
            if why:
                rejects.append(f"{key}: {why}")
            else:
                good[key] = value
    if good:
        write_merged(root, area, lang, good)
        write_record(root, area, lang, record | set(good))
    return list(good), rejects


def status(root: Path) -> list[dict]:
    """One row per language and set: total, translated (machine included), machine, missing."""
    rows = []
    for area in SETS:
        english = read_flat(root, area, "en")
        for lang in languages(root, area):
            have = set(read_flat(root, area, lang)) & set(english)
            machine = set(read_record(root, area, lang)) & have
            rows.append(
                {
                    "lang": lang,
                    "set": area,
                    "total": len(english),
                    "translated": len(have),
                    "machine": len(machine),
                    "missing": len(english) - len(have),
                }
            )
    return sorted(rows, key=lambda row: (row["lang"], SETS.index(row["set"])))


def reviewed(root: Path, area: str, lang: str, keys: list[str] | None) -> tuple[list[str], list[str]]:
    """Take keys (None = all) out of the record. Returns (removed, keys that were not in it)."""
    record = read_record(root, area, lang)
    if keys is None:
        write_record(root, area, lang, [])
        return record, []
    removed = [key for key in keys if key in record]
    write_record(root, area, lang, set(record) - set(removed))
    return removed, [key for key in keys if key not in record]


# ------------------------------------------------------------------ command line


def _lang(value: str) -> str:
    if not LANG_RE.match(value) or value == "en":
        raise argparse.ArgumentTypeError(f"not a language code other than en: {value}")
    return value


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one_set = {"choices": SETS, "default": "sidebar", "help": "which set of language files (default sidebar)"}

    p = sub.add_parser("export", help="write the missing strings as JSON {key: english}")
    p.add_argument("lang", type=_lang)
    p.add_argument("--set", dest="area", **one_set)
    p.add_argument("--out", help="file to write (default: standard output)")
    p.add_argument("--chunk", type=int, default=0, help="strings per part; 0 = all in one")
    p.add_argument("--index", type=int, default=0, help="which part, from 0")

    p = sub.add_parser("import", help="merge translated strings and mark them machine-filled")
    p.add_argument("lang", type=_lang)
    p.add_argument("file")
    p.add_argument("--set", dest="area", **one_set)

    p = sub.add_parser("status", help="table per language and set")
    p.add_argument("--check", action="store_true", help="exit with 1 when any language misses a string")

    p = sub.add_parser("reviewed", help="take checked keys out of the machine record")
    p.add_argument("lang", type=_lang)
    p.add_argument("keys", nargs="*")
    p.add_argument("--all", action="store_true", help="every key of the set")
    p.add_argument("--set", dest="area", choices=SETS, help="one set (default: every set that has the key)")

    args = parser.parse_args(argv)

    if args.command == "export":
        todo = export(root, args.area, args.lang, args.chunk, args.index)
        text = json.dumps(todo, indent=2, ensure_ascii=False) + "\n"
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            print(f"{len(todo)} strings written to {args.out}", file=sys.stderr)
        else:
            sys.stdout.write(text)
        return 0

    if args.command == "import":
        incoming = json.loads(Path(args.file).read_text(encoding="utf-8"))
        if not isinstance(incoming, dict):
            print("the file must be a JSON object {key: translation}", file=sys.stderr)
            return 2
        added, rejects = import_strings(root, args.area, args.lang, incoming)
        print(f"{args.lang} {args.area}: {len(added)} added and marked machine-filled, {len(rejects)} rejected")
        for line in rejects:
            print(f"  rejected  {line}")
        return 1 if rejects else 0

    if args.command == "status":
        print(f"{'lang':<9}{'set':<13}{'total':>7}{'translated':>12}{'machine':>9}{'missing':>9}")
        rows = status(root)
        for row in rows:
            print(
                f"{row['lang']:<9}{row['set']:<13}{row['total']:>7}{row['translated']:>12}"
                f"{row['machine']:>9}{row['missing']:>9}"
            )
        if args.check and any(row["missing"] for row in rows):
            print("some languages miss strings: fill them with export and import", file=sys.stderr)
            return 1
        return 0

    if not args.all and not args.keys:
        parser.error("reviewed needs keys or --all")
    removed_total, unknown = 0, set(args.keys)
    for area in [args.area] if args.area else SETS:
        removed, _ = reviewed(root, area, args.lang, None if args.all else args.keys)
        removed_total += len(removed)
        unknown -= set(removed)
    print(f"{args.lang}: {removed_total} keys marked as reviewed")
    for key in sorted(unknown) if not args.all else []:
        print(f"  not in the machine record: {key}")
    return 1 if unknown and not args.all else 0


if __name__ == "__main__":
    sys.exit(main())
