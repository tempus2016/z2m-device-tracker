"""The photo of where a device is: what is accepted, what is stripped, the files, the routes and what never holds one."""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import device_photo
import pytest
import tracker_photos
from conftest import coordinator, send, z2m_device
from device_photo import BadPhoto, clean_jpeg

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
SENSOR = "0xf00dcafe00000e01"
SPARE = "0xf00dcafe00000e02"
NEW = "0xf00dcafe00000e03"
CAPTION = "behind the loose brick"
GPS = b"GPS-55.95-3.19"


def part(marker: int, body: bytes) -> bytes:
    return bytes((0xFF, marker)) + (len(body) + 2).to_bytes(2, "big") + body


def frame(width: int = 40, height: int = 30, marker: int = 0xC0, extra: bytes = b"") -> bytes:
    size = height.to_bytes(2, "big") + width.to_bytes(2, "big")
    return part(marker, b"\x08" + size + b"\x01\x01\x11\x00" + extra)


QUANT = part(0xDB, b"\x00" + b"\x01" * 64)
HUFF = part(0xC4, b"\x00" + b"\x01" + b"\x00" * 15 + b"\x05")
SCAN = part(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x12\xff\x00\x34\xff\xd0\x56"
EOI = b"\xff\xd9"


def jpeg(*extra: bytes, width: int = 40, height: int = 30, tail: bytes = b"", scan: bytes = SCAN) -> bytes:
    return b"\xff\xd8" + b"".join(extra) + QUANT + frame(width, height) + HUFF + scan + EOI + tail


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


@pytest.fixture
def home(tracker):
    send(
        tracker,
        "bridge/devices",
        [coordinator(), z2m_device(SENSOR, "Sim Leak"), z2m_device(SPARE, "Sim Door"), z2m_device(NEW, "Sim Spare")],
    )
    return tracker


def photo_of(tracker, ieee: str = SENSOR) -> dict | None:
    return tracker.data["devices"][ieee].get("photo")


def add(tracker, ieee: str = SENSOR, data: bytes | None = None, caption: str = CAPTION) -> str:
    assert tracker.set_photo(ieee, b64(data or jpeg()), caption) == {"ok": True}
    return photo_of(tracker, ieee)["id"]


def files(data_dir) -> list[str]:
    folder = data_dir / "photos"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


# ------------------------------------------------------------------ the file


def test_everything_but_the_picture_is_left_out():
    hidden = [
        part(0xE1, b"Exif\x00\x00" + GPS + jpeg()),
        part(0xE1, b"http://ns.adobe.com/xap/1.0/\x00" + GPS),
        part(0xE2, b"ICC_PROFILE\x00" + GPS),
        part(0xED, b"Photoshop 3.0\x00" + GPS),
        part(0xFE, GPS),
    ]
    out, width, height = clean_jpeg(jpeg(*hidden, tail=GPS + b"a film clip"))
    assert (width, height) == (40, 30)
    assert GPS not in out and b"Exif" not in out and b"ICC" not in out and b"film" not in out
    # The picture itself is untouched, and cleaning it again changes nothing.
    assert out.endswith(QUANT + frame() + HUFF + SCAN + EOI)
    assert clean_jpeg(out)[0] == out == clean_jpeg(jpeg())[0]


def test_metadata_between_the_scans_goes_too():
    scans = SCAN + part(0xE1, GPS) + HUFF + b"\xff\xff" + SCAN
    out = clean_jpeg(jpeg(scan=scans))[0]
    assert GPS not in out and out.count(SCAN) == 2


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 40,
        b"GIF89a" + b"\x00" * 40,
        b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 40,
        b"<html>" + jpeg(),
    ],
)
def test_only_a_jpeg_is_taken(data):
    with pytest.raises(BadPhoto, match="Only JPEG"):
        clean_jpeg(data)


@pytest.mark.parametrize(
    "data",
    [
        b"\xff\xd8\xff",
        b"\xff\xd8\xff\xff\xff",
        jpeg()[:-2],
        jpeg()[:40],
        b"\xff\xd8" + EOI,
        b"\xff\xd8" + QUANT + frame() + HUFF + EOI,
        b"\xff\xd8" + QUANT + SCAN + EOI,
        jpeg(frame()),
        jpeg(width=0),
        jpeg(height=0),
        jpeg(b"text between"),
        # Something tucked in behind a table, a frame header or a scan header.
        jpeg(part(0xDB, b"\x00" + b"\x01" * 64 + GPS)),
        jpeg(part(0xC4, b"\x00" + b"\x01" + b"\x00" * 15 + b"\x05" + GPS)),
        jpeg(part(0xDD, b"\x00\x08" + GPS)),
        jpeg(part(0xDB, b"")),
        b"\xff\xd8" + QUANT + frame(extra=GPS) + SCAN + EOI,
        jpeg(scan=part(0xDA, b"\x01\x01\x00\x00\x3f\x00" + GPS) + b"\x12"),
        jpeg(scan=part(0xDA, b"") + b"\x12"),
        jpeg(scan=SCAN * 101),
        # A length that points past the end, and one that is too short to be a length.
        b"\xff\xd8\xff\xe1\xff\xff" + GPS,
        b"\xff\xd8\xff\xe1\x00\x01" + jpeg(),
        # Kinds of JPEG browsers don't draw, and a segment nobody knows.
        b"\xff\xd8" + QUANT + frame(marker=0xC3) + HUFF + SCAN + EOI,
        jpeg(part(0xF0, GPS)),
    ],
)
def test_a_broken_or_odd_file_is_refused(data):
    with pytest.raises(BadPhoto):
        clean_jpeg(data)


def test_the_limits(monkeypatch):
    side = device_photo.MAX_SIDE
    assert clean_jpeg(jpeg(width=side, height=side))[1:] == (side, side)
    for size in ({"width": side + 1}, {"height": 65535}):
        with pytest.raises(BadPhoto, match="too many pixels"):
            clean_jpeg(jpeg(**size))
    for raw in (None, "", 5, ["x"], "not base64 !!", "data:image/jpeg;base64," + b64(jpeg())):
        with pytest.raises(BadPhoto):
            device_photo.read_upload(raw)
    monkeypatch.setattr(device_photo, "MAX_BYTES", 300)
    with pytest.raises(BadPhoto, match="too large"):
        device_photo.read_upload(b64(jpeg() + b"\x00" * 300))
    with pytest.raises(BadPhoto, match="too large"):
        device_photo.read_upload("A" * 10_000)


def test_caption_and_stored_entry_are_checked():
    assert device_photo.clean_caption("  behind\n the \x07washer\u202e ") == "behind the washer"
    assert len(device_photo.clean_caption("x" * 500)) == device_photo.MAX_CAPTION
    assert device_photo.clean_caption(None) == device_photo.clean_caption({"a": 1}) == ""
    good = {"id": "a" * 32, "caption": "x", "w": 40, "h": 30, "bytes": 200, "at": "2026-01-01"}
    assert device_photo.clean({**good, "path": "/etc/passwd"}) == good
    for bad in ("../../etc/passwd", "a" * 31, "a" * 32 + "\n", "A" * 32, "a" * 30 + "/x", None, 7):
        assert device_photo.clean({**good, "id": bad}) is None
    for bad in ({"w": 0}, {"h": 10**9}, {"bytes": True}, {"w": "40"}):
        assert device_photo.clean({**good, **bad}) is None
    assert device_photo.clean([]) is None


# ------------------------------------------------------------------ storing


def test_the_file_name_is_shepherds_own(home, data_dir):
    old = os.umask(0o022)
    try:
        ident = add(home, data=jpeg(part(0xE1, GPS)), caption="../../x.svg")
    finally:
        os.umask(old)
    assert re.fullmatch(r"[0-9a-f]{32}", ident) and files(data_dir) == [f"{ident}.jpg"]
    path = data_dir / "photos" / f"{ident}.jpg"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert GPS not in path.read_bytes()
    assert home.photo_file(SENSOR) == path.read_bytes() == clean_jpeg(jpeg())[0]
    page = next(d for d in json.loads(home.snapshot_json())["devices"] if d["ieee"] == SENSOR)
    assert page["photo"]["id"] == ident and (page["photo"]["w"], page["photo"]["h"]) == (40, 30)


def test_only_a_known_device_gets_or_has_one(home, data_dir):
    for ieee in ("../../etc/passwd", "0xf00dcafe0000ffff", "", None, 5, ["x"]):
        assert home.set_photo(ieee, b64(jpeg()), "")["error"] == "Unknown device"
        assert home.photo_file(ieee) is None
        assert home.remove_photo(ieee)["error"] == home.set_photo_caption(ieee, "x")["error"] == "Unknown device"
    assert files(data_dir) == [] and home.photo_file(SENSOR) is None


def test_a_file_that_is_not_a_photo_is_not_served(home, data_dir):
    ident = add(home)
    (data_dir / "photos" / f"{ident}.jpg").write_bytes(b"<script>alert(1)</script>")
    assert home.photo_file(SENSOR) is None
    (data_dir / "photos" / f"{ident}.jpg").unlink()
    assert home.photo_file(SENSOR) is None


def test_replace_caption_and_remove(home, data_dir):
    first = add(home)
    second = add(home, data=jpeg(width=50), caption="above the panel")
    assert first != second and files(data_dir) == [f"{second}.jpg"]
    # On disk at once: a crash now would not leave the entry pointing at the deleted file.
    saved = json.loads((data_dir / "history.json").read_text(encoding="utf-8"))
    assert saved["devices"][SENSOR]["photo"]["id"] == second
    assert home.set_photo_caption(SENSOR, " under  the sink ") == {"ok": True}
    assert photo_of(home) == {**photo_of(home), "id": second, "caption": "under the sink", "w": 50}
    assert home.remove_photo(SENSOR) == {"ok": True}
    assert photo_of(home) is None and files(data_dir) == []
    assert home.remove_photo(SENSOR) == {"ok": False, "error": "This device has no photo"}
    assert home.set_photo_caption(SENSOR, "x")["error"] == "This device has no photo"


def test_a_refused_photo_changes_nothing(home, data_dir):
    ident = add(home)
    assert not home.set_photo(SENSOR, b64(b"<svg/>"), "new")["ok"]
    assert photo_of(home)["id"] == ident and photo_of(home)["caption"] == CAPTION
    assert files(data_dir) == [f"{ident}.jpg"]


def test_all_photos_together_have_a_limit(home, monkeypatch):
    ident = add(home)
    size = photo_of(home)["bytes"]
    monkeypatch.setattr(device_photo, "MAX_TOTAL", size * 2 - 1)
    answer = home.set_photo(SPARE, b64(jpeg()), "")
    assert answer["full"] and "Remove a photo first" in answer["error"] and photo_of(home, SPARE) is None
    # Replacing one counts the one that goes.
    assert add(home) != ident


def test_a_full_disk_is_refused_before_writing(home, data_dir, monkeypatch):
    monkeypatch.setattr(tracker_photos.shutil, "disk_usage", lambda _path: SimpleNamespace(free=1000))
    answer = home.set_photo(SENSOR, b64(jpeg()), "")
    assert answer["full"] and "too little free space" in answer["error"]
    assert files(data_dir) == [] and photo_of(home) is None


def test_a_failed_write_leaves_everything_as_it_was(home, data_dir, monkeypatch):
    ident = add(home)
    history = (data_dir / "history.json").read_bytes()

    def full(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(tracker_photos, "_write_bytes", full)
        assert home.set_photo(SENSOR, b64(jpeg(width=60)), "new") == {
            "ok": False,
            "full": True,
            "error": tracker_photos.NOT_SAVED,
        }
    # The photo was written but the history was not: the old photo stays, the new file goes.
    with monkeypatch.context() as patch:
        patch.setattr(home, "save", full)
        assert home.set_photo(SENSOR, b64(jpeg(width=60)), "new")["error"] == tracker_photos.NOT_SAVED
        assert home.set_photo(SPARE, b64(jpeg(width=60)), "new")["full"]
    assert photo_of(home)["id"] == ident and photo_of(home)["caption"] == CAPTION and photo_of(home, SPARE) is None
    assert files(data_dir) == [f"{ident}.jpg"]
    assert (data_dir / "history.json").read_bytes() == history


# ------------------------------------------------------------------ devices that change


def test_a_rename_and_a_reload_keep_it(home, data_dir, make_tracker):
    ident = add(home)
    send(home, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Sim Leak Kitchen")])
    assert photo_of(home)["id"] == ident
    home.save(force=True)
    again = make_tracker()
    again.load()
    assert again.photo_file(SENSOR) and again.data["devices"][SENSOR]["photo"]["caption"] == CAPTION


def test_a_bad_entry_in_the_history_is_dropped(home, data_dir, make_tracker):
    add(home)
    home.data["devices"][SENSOR]["photo"]["id"] = "../../history"
    home.save(force=True)
    again = make_tracker()
    again.load()
    assert "photo" not in again.data["devices"][SENSOR]


def test_the_replacement_gets_it(home, data_dir):
    ident = add(home)
    assert "photo" not in home.carry_over(SENSOR, NEW, notes=False, battery=False)
    assert "photo" in home.carry_over(SENSOR, NEW, notes=True, battery=False)
    assert photo_of(home, NEW)["id"] == ident and home.photo_file(NEW)
    # One file for both: it stays until neither has it.
    assert home.remove_photo(SENSOR)["ok"] and home.photo_file(NEW)
    assert home.remove_photo(NEW)["ok"] and files(data_dir) == []


def test_a_replacement_with_its_own_photo_keeps_it(home):
    add(home)
    own = add(home, NEW, jpeg(width=80), "on the shelf")
    assert "photo" not in home.carry_over(SENSOR, NEW, notes=True, battery=False)
    assert photo_of(home, NEW)["id"] == own


def test_linking_by_hand_copies_it(home):
    ident = add(home)
    assert home.link(SENSOR, NEW)["ok"] and photo_of(home, NEW)["id"] == ident


def test_forget_and_undo(home, data_dir, clock):
    ident = add(home)
    home.forget(SENSOR)
    clock.advance(minutes=9)
    assert home.sweep_photos(clock.time()) == 0
    assert home.restore_forgotten([SENSOR])["restored"] == [SENSOR]
    assert photo_of(home)["id"] == ident and home.photo_file(SENSOR)
    home.forget(SENSOR)
    clock.advance(minutes=11)
    assert home.sweep_photos(clock.time()) == 1 and files(data_dir) == []


def test_the_sweep(home, data_dir, clock):
    ident = add(home)
    folder = data_dir / "photos"
    (folder / f"{'b' * 32}.jpg").write_bytes(jpeg())
    (folder / f"{ident}.jpg.12.34.tmp").write_bytes(b"half")
    (data_dir / "outside.jpg").write_bytes(b"x")
    (folder / "link.jpg").symlink_to(data_dir / "outside.jpg")
    assert home.sweep_photos(clock.time()) == 2
    assert files(data_dir) == [f"{ident}.jpg", "link.jpg"] and (data_dir / "outside.jpg").exists()
    # Not again within ten minutes.
    (folder / f"{'c' * 32}.jpg").write_bytes(jpeg())
    clock.advance(minutes=5)
    assert home.sweep_photos(clock.time()) == 0
    clock.advance(minutes=6)
    assert home.sweep_photos(clock.time()) == 1


def test_a_damaged_history_file_does_not_cost_the_photos(home, data_dir, clock, make_tracker):
    add(home)
    add(home, SPARE)
    for name in ("history.json", "history.json.bak"):
        (data_dir / name).write_text("{half", encoding="utf-8")
    again = make_tracker()
    assert again.load() == "corrupt"
    assert again.sweep_photos(clock.time()) == 0 and len(files(data_dir)) == 2


# ------------------------------------------------------------------ what never holds a photo


def test_the_backup_has_none_and_a_restore_leaves_them(home, data_dir):
    before = json.loads(home.backup())
    assert home.set_photo(SENSOR, b64(jpeg()), CAPTION)["ok"]
    ident = photo_of(home)["id"]
    text = home.backup().decode("utf-8")
    assert ident not in text and CAPTION not in text and "photo" not in json.loads(text)["history"]["devices"][SENSOR]
    # Making the backup took nothing from the device itself.
    assert photo_of(home)["id"] == ident
    before["history"]["devices"][SPARE]["photo"] = {"id": "d" * 32, "caption": "", "w": 1, "h": 1, "bytes": 1}
    assert home.restore(before)["ok"]
    assert photo_of(home)["id"] == ident and home.photo_file(SENSOR) and photo_of(home, SPARE) is None


def test_no_report_or_log_holds_it(home, caplog):
    caplog.set_level(logging.DEBUG)
    ident = add(home)
    home.set_photo_caption(SENSOR, CAPTION)
    home.set_photo(SENSOR, b64(b"nonsense"), CAPTION)
    texts = [
        home.helper_report({"app_version": "1"}, [], ieee=SENSOR, instance=""),
        json.dumps(home.settings_export()),
        json.dumps(home.community_report(SENSOR, {}) if home.community else None),
        json.dumps(home.prometheus_snapshot()),
        json.dumps(home.data["events"]),
        home.export_csv().decode("utf-8-sig"),
        caplog.text,
    ]
    for text in texts:
        assert CAPTION not in (text or "") and ident not in (text or "") and "loose brick" not in (text or "")


# ------------------------------------------------------------------ the web server


@pytest.fixture
def web(home, monkeypatch):
    """Requests through the real Handler, without a socket: (status, headers, body)."""
    import main  # web_server reads the state main builds, so main loads first
    import routes_devices
    import web_server

    monkeypatch.setitem(web_server.Handler._get.__globals__, "tracker", home)
    monkeypatch.setattr(routes_devices, "tracker", home)

    def ask(path: str, body: dict | None = None, signed_in: bool = True, **headers) -> tuple[int, dict, bytes]:
        raw = json.dumps(body).encode() if body is not None else b""
        handler = object.__new__(web_server.Handler)
        handler.path, handler.command = path, "GET" if body is None else "POST"
        handler.client_address = ("192.0.2.9", 1)
        handler.headers = {"Content-Type": "application/json", "Content-Length": str(len(raw)), **headers}
        if signed_in:
            handler.headers["Authorization"] = f"Bearer {main.API_TOKEN}"
        handler.rfile, handler.wfile = io.BytesIO(raw), io.BytesIO()
        status, sent = [], {}
        handler.send_response = lambda code, message=None: status.append(code)
        handler.send_error = lambda code, *args: status.append(code)

        def send_header(key, value):
            assert key not in sent, f"{key} sent twice"
            sent[key] = value

        handler.send_header, handler.end_headers = send_header, lambda: None
        handler.do_GET() if body is None else handler.do_POST()
        return status[0], sent, handler.wfile.getvalue()

    return ask


def test_upload_and_view_through_the_server(web, home):
    status, _, body = web("/api/photo", {"ieee": SENSOR, "data": b64(jpeg(part(0xE1, GPS))), "caption": CAPTION})
    assert (status, json.loads(body)) == (200, {"ok": True})
    status, headers, body = web(f"/api/photo?ieee={SENSOR}&v=1")
    assert status == 200 and body == home.photo_file(SENSOR) and GPS not in body
    assert headers["Content-Type"] == "image/jpeg" and headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"].startswith("private") and "default-src 'none'" in headers["Content-Security-Policy"]
    assert web("/api/photo/caption", {"ieee": SENSOR, "caption": "x"})[0] == 200
    assert web("/api/photo/remove", {"ieee": SENSOR})[0] == 200
    assert web(f"/api/photo?ieee={SENSOR}")[0] == 404
    # Every other answer still may not be kept at all.
    assert web("/api/version")[1]["Cache-Control"] == "no-store"


def test_what_the_server_refuses(web, home, data_dir):
    good = {"ieee": SENSOR, "data": b64(jpeg()), "caption": ""}
    # Behind the same door as the rest of the page.
    assert web(f"/api/photo?ieee={SENSOR}", signed_in=False)[0] == 403
    assert web("/api/photo", good, signed_in=False)[0] == 403
    assert web("/api/photo", good, **{"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert web("/api/photo", good, **{"Content-Type": "text/plain"})[0] == 403
    status, _, body = web("/api/photo", good, **{"Content-Length": str(device_photo.BODY_LIMIT + 1)})
    assert status == 413 and "too large" in json.loads(body)["error"]
    assert web("/api/photo", {**good, "data": b64(b"<svg/>")})[0] == 400
    assert web("/api/photo", {**good, "ieee": "../../x"})[0] == 404
    assert web("/api/photo/remove", {"ieee": SENSOR})[0] == 404
    assert web("/api/photo?ieee=..%2F..%2Fhistory.json")[0] == 404
    assert files(data_dir) == []


def test_no_room_has_its_own_status(web, monkeypatch):
    monkeypatch.setattr(device_photo, "MAX_TOTAL", 1)
    assert web("/api/photo", {"ieee": SENSOR, "data": b64(jpeg()), "caption": ""})[0] == 507


def test_a_photo_of_the_largest_size_fits_in_a_request():
    body = json.dumps({"ieee": SENSOR, "data": "A" * (device_photo.MAX_BYTES * 4 // 3 + 4), "caption": "é" * 120})
    assert len(body) < device_photo.BODY_LIMIT < device_photo.MAX_BYTES * 2


# ------------------------------------------------------------------ the page


def test_page_and_app_agree_on_the_limits():
    script = (WWW / "js" / "photo.js").read_text(encoding="utf-8")
    side, size = re.search(r"PHOTO_SIDE = (\d+), PHOTO_BYTES = (\d+)", script).groups()
    assert int(side) <= device_photo.MAX_SIDE and int(size) == device_photo.MAX_BYTES
    assert f'maxlength="{device_photo.MAX_CAPTION}"' in script


def test_every_place_that_sends_someone_looking_shows_it():
    def read(name: str) -> str:
        return (WWW / "js" / name).read_text(encoding="utf-8")

    device = read("device.js")
    page = device[device.index("const pageHtml =") : device.index("const renderPage =")]
    assert 'pageCard("photo"' in page
    assert "photoBody(d)" in device[device.index("const tabAsset =") : device.index("const MSG_KINDS")]
    assert "photoThumb(d)" in device[device.index("const tabInfo =") : device.index("const BIND_CAPS")]
    assert "photoThumb(d)" in read("guided.js") and "photoLink(" in read("batteryday.js")
    actions = read("actions.js")
    assert "photoThumb(d)" in actions[actions.index('async "battery-replaced"') : actions.index("    stock(b)")]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_what_the_page_writes():
    device = (WWW / "js" / "device.js").read_text(encoding="utf-8")
    code = device[
        device.index("  const photoSrc") : device.index(
            "  // ------------------------------------------------------------ repair log"
        )
    ]
    photo = (WWW / "js" / "photo.js").read_text(encoding="utf-8")
    sums = photo[photo.index("  const PHOTO_SIDE") : photo.index("  const photoShrink")]
    texts = json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8"))
    script = f"""const EN = {json.dumps({k: v for k, v in texts.items() if k.startswith("photo.")})};
    const esc = (v) => String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
    const t = (k, v = {{}}) => {{ if (!EN[k]) throw new Error(k); return EN[k].replace(/{{(\\w+)}}/g, (_, x) => v[x]); }};
    const th = t, ic = () => "", nameOf = (d) => d?.name;
    {code}{sums}
    const bad = '"><script>x</script>';
    const d = {{ ieee: "0x1", name: bad, status: "active", photo: {{ id: "ab", caption: bad, w: 4, h: 3 }} }};
    const bare = {{ ieee: "0x2", name: "Sim", status: "active" }};
    console.log(JSON.stringify({{
      all: photoThumb(d) + photoLink(d) + photoBody(d), none: photoThumb(bare) + photoLink(bare) + photoThumb(undefined),
      add: photoBody(bare), gone: photoBody({{ ...bare, status: "removed" }}),
      alt: photoAlt({{ ...bare, photo: {{ id: "a", caption: "" }} }}),
      fit: [photoFit(4000, 3000), photoFit(300, 200), photoFit(100000, 10)], bytes: photoBytes("data:image/jpeg;base64,AAAA"),
    }}));"""
    run = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    out = json.loads(run.stdout)
    assert "<script>" not in out["all"] and out["all"].count('src="api/photo?ieee=0x1&amp;v=ab"') == 2
    assert out["none"] == "" and out["gone"] == ""
    assert "Add a photo of where it is" in out["add"] and out["alt"] == "Photo of where Sim is"
    assert out["fit"] == [[1280, 960], [300, 200], [1280, 1]] and out["bytes"] == 3


def test_the_page_policy_is_as_strict_as_before():
    import main  # noqa: F401 - web_assets reads the state main builds
    import web_assets

    policy = web_assets.page_csp("n")
    assert "img-src 'self' data:;" in policy and "blob:" not in policy
