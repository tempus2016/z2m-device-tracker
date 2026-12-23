"""The app's change counters behind /api/wait: `version` for changes the integration must fetch at
once, `soft_revision` for the small ones (a reading, a last-seen time) it fetches now and then."""

from __future__ import annotations

import ast
from pathlib import Path

APP = Path(__file__).parent.parent / "z2m_tracker" / "app"
INTEGRATION = Path(__file__).parent.parent / "custom_components" / "z2m_tracker"


def test_a_structural_change_makes_a_new_version(tracker):
    before = tracker.version
    tracker._changed(structural=True)
    assert tracker.version != before


def test_a_small_change_keeps_the_version_and_counts_as_soft(tracker):
    version, soft = tracker.version, tracker.soft_revision
    tracker._changed(structural=False)
    assert tracker.version == version
    assert tracker.soft_revision == soft + 1


def test_the_app_says_it_can_wait():
    """The integration only opens /api/wait when /api/version carries "wait": true."""
    tree = ast.parse((APP / "web_server.py").read_text())
    payload = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "version_payload")
    keys = {k.value for node in ast.walk(payload) if isinstance(node, ast.Dict) for k in node.keys}
    assert {"version", "app", "soft", "wait"} <= keys


def test_wait_is_bounded_below_the_request_timeouts():
    """The app holds the request for at most WAIT_MAX_SECONDS: under its own socket timeout, and
    under the integration's request timeout so a quiet wait is never mistaken for a dead app."""
    source = (APP / "web_server.py").read_text()
    wait_max = float(source.split("WAIT_MAX_SECONDS = ", 1)[1].split("\n", 1)[0])
    client = (INTEGRATION / "tracker.py").read_text()
    wait_seconds = float(client.split("WAIT_SECONDS = ", 1)[1].split("\n", 1)[0])
    assert wait_seconds <= wait_max < 60


def _bounded_server_class():
    """BoundedServer from web_server.py, without importing it (it loads main.py, which starts the app)."""
    import logging
    import sys
    import threading
    from http.server import ThreadingHTTPServer

    tree = ast.parse((APP / "web_server.py").read_text())
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "BoundedServer")
    scope = {
        "ThreadingHTTPServer": ThreadingHTTPServer,
        "threading": threading,
        "sys": sys,
        "_LOGGER": logging.getLogger("z2m_tracker"),
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), "main.py", "exec"), scope)
    return scope["BoundedServer"]


def test_a_caller_that_hangs_up_leaves_no_traceback(capsys, caplog):
    """Home Assistant restarting drops its held-open /api/wait: one debug line, no traceback."""
    server_class = _bounded_server_class()
    for error in (BrokenPipeError(32, "Broken pipe"), ConnectionResetError(104, "reset")):
        try:
            raise error
        except OSError:
            with caplog.at_level("DEBUG", logger="z2m_tracker"):
                server_class.handle_error(object.__new__(server_class), None, ("172.30.32.2", 5000))
    assert "Traceback" not in capsys.readouterr().err
    assert "went away" in caplog.text


def test_other_errors_still_print_their_traceback(capsys):
    server_class = _bounded_server_class()
    try:
        raise ValueError("a real bug")
    except ValueError:
        server_class.handle_error(object.__new__(server_class), None, ("172.30.32.2", 5000))
    assert "ValueError: a real bug" in capsys.readouterr().err


def _server_with(route):
    """The real BoundedServer, with a handler that has the real do_GET and sending code and one route."""
    import json
    import logging
    import re
    import types
    from http.server import BaseHTTPRequestHandler

    tree = ast.parse((APP / "web_server.py").read_text())
    left = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ClientLeft")
    handler = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Handler")
    wanted = {"do_GET", "_send", "_finish", "_json"}
    methods = [n for n in handler.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    assert {n.name for n in methods} == wanted
    scope = {
        "json": json,
        "re": re,
        "tracker": types.SimpleNamespace(drop_snapshot=lambda: None),
        "_LOGGER": logging.getLogger("z2m_tracker"),
    }
    exec(compile(ast.Module(body=[left, *methods], type_ignores=[]), "web_server.py", "exec"), scope)
    parts = {name: scope[name] for name in wanted}
    handler_class = type("Handler", (BaseHTTPRequestHandler,), {**parts, "_get": route, "log_message": lambda *a: None})
    return _bounded_server_class()(("127.0.0.1", 0), handler_class)


def _ask(server, hang_up=None):
    """One GET. With `hang_up`, drop the connection and then set that event. Returns what came back."""
    import socket
    import struct
    import threading

    server.daemon_threads = False  # server_close() waits for the request to end
    threading.Thread(target=server.serve_forever, daemon=True).start()
    answer = b""
    with socket.create_connection(server.server_address, timeout=5) as client:
        client.sendall(b"GET /api/wait HTTP/1.0\r\n\r\n")
        if hang_up is not None:
            asked, gone = hang_up
            assert asked.wait(5)
            client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            client.close()
            gone.set()
        else:
            while part := client.recv(4096):
                answer += part
    server.shutdown()
    server.server_close()
    return answer


def test_a_held_open_wait_that_is_dropped_is_no_error(caplog, capsys):
    """Home Assistant restarts while /api/wait is open: do_GET must not log that as a failure."""
    import threading

    asked, gone = threading.Event(), threading.Event()

    def wait(handler):
        asked.set()
        gone.wait(5)
        handler._json(200, {"version": "x" * 1000})

    with caplog.at_level("DEBUG", logger="z2m_tracker"):
        _ask(_server_with(wait), (asked, gone))
    assert "went away" in caplog.text
    assert not [r for r in caplog.records if r.levelname != "DEBUG"]
    assert "Traceback" not in capsys.readouterr().err


def test_a_connection_that_breaks_elsewhere_is_still_an_error(caplog):
    """Home Assistant dropping the app's own request is a problem to log and to answer."""

    def route(handler):
        raise ConnectionResetError(104, "reset by Home Assistant")

    answer = _ask(_server_with(route))
    assert b" 500 " in answer.split(b"\r\n", 1)[0]
    assert "API /api/wait failed" in caplog.text
