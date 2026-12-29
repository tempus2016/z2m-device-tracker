"""Filling values into a sentence, in the sidebar and in the cards."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
FILES = ("z2m_tracker/app/www/js/core.js", "custom_components/z2m_tracker/www/z2m-tracker-i18n.js")

CASES = r"""
console.log(JSON.stringify([
  fill("Обновлено {date}.", { date: "28 дек. 2026 г." }),
  fill("Updated {date}.", { date: "28 Dec 2026" }),
  fill("{date}. Next", { date: "2026. dec. 28." }),
  fill("{a}.{b}", { a: 4, b: 3 }),
  fill("Wait {n}...", { n: "a." }),
  fill("Hello {who}.", {}),
  fill("Empty {x}.", { x: null }),
]));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("path", FILES)
def test_a_value_that_ends_in_a_dot_does_not_get_a_second_one(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    start = text.index("  const fill = ")
    source = text[start : text.index("}) : s);", start) + len("}) : s);")]
    done = subprocess.run(["node", "-e", source + CASES], capture_output=True, text=True, check=True)
    assert json.loads(done.stdout) == [
        "Обновлено 28 дек. 2026 г.",
        "Updated 28 Dec 2026.",
        "2026. dec. 28. Next",
        "4.3",
        "Wait a....",
        "Hello {who}.",
        "Empty .",
    ]
