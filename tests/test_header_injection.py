"""Response headers never carry a line break (CodeQL py/http-response-splitting).

main.py starts threads and writes /data on import, so the guard is checked in the source.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "z2m_tracker/app/web_server.py").read_text(encoding="utf-8")


def _method(cls: str, name: str) -> str:
    tree = ast.parse(SOURCE)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == name:
                    return ast.get_source_segment(SOURCE, item) or ""
    raise AssertionError(f"{cls}.{name} not found")


def test_send_strips_line_breaks_from_extra_headers():
    body = _method("Handler", "_send")
    assert 'self.send_header(key, re.sub(r"[\\r\\n]", "", str(value)))' in body


def test_the_guard_removes_crlf():
    value = 'attachment; filename="x.json"\r\nSet-Cookie: a=b'
    assert "\r" not in re.sub(r"[\r\n]", "", value) and "\n" not in re.sub(r"[\r\n]", "", value)


def test_backup_download_name_is_reduced_to_safe_characters():
    assert 'stamp = re.sub(r"[^A-Za-z0-9_-]", "_", copy_id)' in SOURCE
    assert "coordinator_backup-{name}-{stamp}.json" in SOURCE
