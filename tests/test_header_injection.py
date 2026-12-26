"""Response headers never carry a line break (CodeQL py/http-response-splitting).

main.py starts threads and writes /data on import, so the method is taken from the source and run on its own.
"""

import ast
import textwrap
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "z2m_tracker/app/web_server.py").read_text(encoding="utf-8")


def _method(cls: str, name: str) -> str:
    tree = ast.parse(SOURCE)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == name:
                    return ast.get_source_segment(SOURCE, item, padded=True) or ""
    raise AssertionError(f"{cls}.{name} not found")


def test_send_strips_line_breaks_from_extra_headers():
    scope: dict = {}
    exec(textwrap.dedent(_method("Handler", "_send")), scope)
    sent: dict[str, str] = {}
    handler = SimpleNamespace(
        command="GET", send_response=lambda status: None, send_header=sent.__setitem__, _finish=lambda body: None
    )
    value = 'attachment; filename="x.json"\r\nSet-Cookie: a=b\nX-One: 1\rX-Two: 2'
    scope["_send"](handler, 200, b"{}", extra={"Content-Disposition": value})
    assert sent["Content-Disposition"] == 'attachment; filename="x.json"Set-Cookie: a=bX-One: 1X-Two: 2'


def test_backup_download_name_is_reduced_to_safe_characters():
    assert 'stamp = re.sub(r"[^A-Za-z0-9_-]", "_", copy_id)' in SOURCE
    assert "coordinator_backup-{name}-{stamp}.json" in SOURCE
