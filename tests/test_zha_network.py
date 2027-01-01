"""ZHA groups and bindings (zha_network.py, tracker_zha_network.py) and their routes. Invented data."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import zha_network
from zha import ZHA_BLOCKED_PATHS, ZHA_UNUSED_CHECKS
from zha_network import ZhaNetwork, zha_address

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "z2m_tracker/app/www/js"
REMOTE, LAMP, BULB, LOCK, HUB = (f"0xf00dcafe0000000{n}" for n in range(1, 6))
KINDS = {REMOTE: "EndDevice", LAMP: "Router", BULB: "Router", LOCK: "Router", HUB: "Coordinator"}
NAMES = {REMOTE: "Sim Remote", LAMP: "Sim Lamp", BULB: "Sim Bulb", LOCK: "Sim Lock", HUB: "Sim Hub"}
LIGHT = [("in", 4, 1), ("in", 6, 1), ("in", 8, 1)]
CLUSTERS = {
    REMOTE: [("in", 0, 1), ("out", 6, 1), ("out", 8, 1), ("out", 6, 2)],
    LAMP: LIGHT,
    BULB: LIGHT,
    LOCK: [("in", 0x0101, 1), ("in", 4, 1), ("in", 6, 1)],
    HUB: [("in", 4, 1), ("out", 6, 1)],
}


class FakeZha:
    """Answers as Home Assistant's zha/websocket_api.py does: a silent member is left where it was, and a
    bind is a success whatever the device did."""

    def __init__(self):
        self.groups: dict[int, dict] = {}
        self.silent: set[str] = set()
        self.sent: list[dict] = []
        self.fail: Exception | None = None

    @staticmethod
    def _entry(ieee, ep):
        return {"endpoint_id": ep, "device": {"ieee": zha_address(ieee), "name": NAMES[ieee]}, "entities": []}

    def info(self, gid):
        group = self.groups[gid]
        return {"group_id": gid, "name": group["name"], "members": [self._entry(*m) for m in group["members"]]}

    def _members(self, message):
        found = [(zha_network.tracker_address(m["ieee"]), m["endpoint_id"]) for m in message.get("members", [])]
        return [m for m in found if m[0] not in self.silent]

    def call(self, messages, timeout=15):
        return [self.answer(m) for m in messages]

    def answer(self, m):
        kind = m["type"]
        if kind == "zha/groups":
            return [self.info(g) for g in self.groups]
        if kind == "zha/devices/clusters":
            rows = CLUSTERS[zha_network.tracker_address(m["ieee"])]
            return [{"type": s, "id": c, "endpoint_id": ep, "name": "X"} for s, c, ep in rows]
        if kind == "zha/devices/groupable":
            return [self._entry(i, 1) for i in (LAMP, BULB, LOCK, HUB) if i not in self.silent]
        if kind == "zha/devices/bindable":
            return [{"ieee": zha_address(i)} for i in (LAMP, BULB, LOCK)]
        self.sent.append(m)
        if self.fail:
            raise self.fail
        if kind == "zha/group/add":
            self.groups[9] = {"name": m["group_name"], "members": self._members(m)}
            return self.info(9)
        if kind == "zha/group/members/add":
            self.groups[m["group_id"]]["members"] += self._members(m)
            return self.info(m["group_id"])
        if kind == "zha/group/members/remove":
            gone = self._members(m)
            group = self.groups[m["group_id"]]
            group["members"] = [x for x in group["members"] if x not in gone]
            return self.info(m["group_id"])
        if kind == "zha/group/remove":
            for gid in m["group_ids"]:
                self.groups.pop(gid)
            return [self.info(g) for g in self.groups]
        return None


class Control:
    allowed = True

    class source:
        online = True


@pytest.fixture
def home(make_tracker):
    tracker = make_tracker(["zha"], options={"zha_actions": True, "offline_alert_minutes": 60})
    tracker.apply_device_list(
        "zha",
        [
            {
                "ieee_address": ieee,
                "friendly_name": NAMES[ieee],
                "type": KINDS[ieee],
                "interview_state": "SUCCESSFUL",
                "power_source": "Battery" if ieee == REMOTE else "Mains (single phase)",
                "model_id": "SIM",
                "manufacturer": "Sim",
                "definition": {"model": "SIM", "vendor": "Sim"},
            }
            for ieee in NAMES
        ],
    )
    zha = FakeZha()
    zha.groups[2] = {"name": "Sim Lounge", "members": [(LAMP, 1), (BULB, 1), (HUB, 1)]}
    network = ZhaNetwork(tracker, Control(), zha.call)
    assert network.read()
    return tracker, zha, network


def members(*ieees):
    return [{"ieee": i, "endpoint": 1} for i in ieees]


# ------------------------------------------------------------ shapes


def test_addresses_and_shapes_survive_junk():
    assert zha_address(REMOTE) == "f0:0d:ca:fe:00:00:00:01"
    assert zha_network.tracker_address("F0:0D:CA:FE:00:00:00:01") == REMOTE
    assert zha_network.tracker_address("nope") is None and zha_network.tracker_address(None) is None
    assert zha_network.group_entries(None) == [] and zha_network.endpoint_io({"a": 1}) == {}
    assert zha_network.group_entries([None, {"group_id": True}, {"group_id": 3, "name": "A", "members": [{}]}]) == [
        {"id": 3, "friendly_name": "A", "members": []}
    ]
    io = zha_network.endpoint_io(
        [{"type": "out", "id": 6, "endpoint_id": 1}, {"type": "in", "id": 0xFC00} | {"endpoint_id": 1}]
    )
    assert io == {"1": {"in": {"0xfc00"}, "out": {"genOnOff"}, "name": None}}


def test_requests_are_checked():
    assert zha_network.clean_members([{"ieee": LAMP, "endpoint": 1}] * 2) == [(LAMP, 1)]
    for bad in ("x", [1], [{"ieee": "0x1", "endpoint": 1}], [{"ieee": LAMP, "endpoint": True}], members(LAMP) * 101):
        assert zha_network.clean_members(bad) is None
    assert zha_network.clean_group_id("2") == 2
    assert [zha_network.clean_group_id(x) for x in ("0", "65528", "-1", "a", None, "²")] == [None] * 6
    assert zha_network.clean_name("  Sim   Hall ") == "Sim Hall"
    assert zha_network.clean_name("") is zha_network.clean_name("x" * 65) is zha_network.clean_name("a\x00b") is None


# ------------------------------------------------------------ groups


def test_groups_show_with_members_history_and_the_offline_check(home, clock):
    tracker, zha, network = home
    [group] = tracker.group_health(clock.time())
    assert (group["instance"], group["id"], group["name"], group["total"]) == ("zha", "2", "Sim Lounge", 3)
    zha.groups[2]["members"].remove((BULB, 1))
    network.read()
    [group] = tracker.group_health(clock.time())
    assert [e["kind"] for e in group["history"]] == ["removed"]
    assert "group_member_offline" not in ZHA_UNUSED_CHECKS
    tracker.apply_availability("zha", NAMES[LAMP], "offline")
    clock.advance(hours=2)
    [issue] = [i for i in tracker.evaluate_health()[0] if i["kind"] == "group_member_offline"]
    assert issue["key"] == "group_member_offline:zha:2" and "Sim Lamp" in issue["detail"]


def test_read_is_due_only_with_zha_online(home):
    _, _, network = home
    assert not network.read_due(network.read_at - 1) and network.read_due(network.read_at)
    network.control = type("C", (), {"allowed": True, "source": None})()
    assert not network.read_due(network.read_at)


def test_a_failed_read_keeps_the_groups(home, clock):
    tracker, _, network = home

    def broken(messages, timeout=15):
        raise RuntimeError("secret")

    network.call = broken
    assert not network.read() and len(tracker.group_health(clock.time())) == 1
    assert network.groupable()["ok"] is False and "secret" not in network.groupable()["error"]


def test_groupable_lists_members_first_and_offline_members_too(home):
    _, zha, network = home
    zha.silent = {BULB}
    items = network.groupable("2")["items"]
    assert [i["ieee"] for i in items] == [BULB, HUB, LAMP, LOCK]
    assert [i["member"] for i in items] == [True, True, True, False]
    assert [i["available"] for i in items] == [False, True, True, True]
    assert network.groupable("77")["refused"] and network.groupable("x")["refused"]
    assert not any(i["member"] for i in network.groupable()["items"])


def test_create_says_who_did_not_answer(home):
    tracker, zha, network = home
    real = zha._members
    zha._members = lambda m: [x for x in real(m) if x[0] != BULB]
    assert network.create_group("Sim Hall", members(LAMP, BULB)) == {
        "ok": True,
        "group": "Sim Hall",
        "failed": ["Sim Bulb"],
    }
    assert tracker.groups["zha"]["9"] == "Sim Hall" and tracker.group_members["zha"]["9"] == [LAMP]
    assert [e["kind"] for e in tracker.data["group_history"]["zha"]["9"]] == ["created", "added"]


def test_create_refuses_before_anything_is_sent(home):
    _, zha, network = home
    assert network.create_group("sim lounge", members(LAMP))["refused"]
    assert network.create_group("", members(LAMP))["refused"] and network.create_group("Sim", [])["refused"]
    zha.silent = {LAMP}
    assert "Sim Lamp" in network.create_group("Sim", members(LAMP))["error"]
    assert zha.sent == []


def test_change_members(home):
    tracker, zha, network = home
    result = network.change_members("2", members(REMOTE), [])
    assert result["refused"] and zha.sent == []  # a remote can't be in a group
    zha.groups[2]["members"] = [(LAMP, 1)]
    assert network.change_members("2", members(BULB), members(LAMP)) == {
        "ok": True,
        "group": "Sim Lounge",
        "failed": [],
    }
    assert [m["type"] for m in zha.sent] == ["zha/group/members/add", "zha/group/members/remove"]
    assert tracker.group_members["zha"]["2"] == [BULB]
    # Taken out on purpose: nothing to check. A member that leaves by itself still shows.
    assert LAMP not in [f["ieee"] for f in tracker.data["group_left"]]
    zha.groups[2]["members"] = []
    network.read()
    assert BULB in [f["ieee"] for f in tracker.data["group_left"]]
    zha.groups[2]["members"] = [(BULB, 1)]
    zha.silent = {BULB}
    assert network.change_members("2", [], members(BULB))["failed"] == ["Sim Bulb"]
    assert network.change_members("2", [], [])["refused"] and network.change_members("8", members(LAMP), [])["refused"]
    assert network.change_members("2", members(LAMP), members(LAMP))["refused"]


def test_delete_names_members_that_may_still_listen(home):
    tracker, zha, network = home
    zha.silent = {BULB}
    assert network.delete_group("2") == {"ok": True, "group": "Sim Lounge", "failed": ["Sim Bulb"]}
    assert tracker.groups["zha"] == {} and network.delete_group("2")["refused"]


def test_critical_locks_and_alarms_need_a_confirmation(home):
    tracker, zha, network = home
    result = network.create_group("Sim Hall", members(LAMP, LOCK))
    assert result["confirm"] == ["Sim Lock"] and not result["ok"] and zha.sent == []
    tracker.data["devices"][LAMP]["critical"] = True
    assert network.delete_group("2")["confirm"] == ["Sim Lamp"]
    assert network.bind(REMOTE, LAMP, "1", [])["confirm"] == ["Sim Lamp"]
    assert network.bind(REMOTE, "group:2", "1", ["genOnOff"])["confirm"] == ["Sim Lamp"]
    assert zha.sent == []
    assert network.create_group("Sim Hall", members(LAMP, LOCK), True)["ok"]


def test_nothing_is_sent_without_the_setting_or_while_busy(home):
    _, zha, network = home
    network.control = type("C", (), {"allowed": False, "source": Control.source})()
    for result in (
        network.create_group("Sim", members(LAMP)),
        network.change_members("2", [], members(LAMP)),
        network.delete_group("2"),
        network.bind(REMOTE, LAMP, "1", []),
    ):
        assert result["error"] == zha_network.NOT_ALLOWED
    network.control = Control()
    with network.busy:
        assert network.delete_group("2")["error"] == zha_network.BUSY
    assert zha.sent == []


def test_errors_are_fixed_texts(home):
    tracker, zha, network = home
    zha.fail = RuntimeError("secret")
    assert network.bind(REMOTE, LAMP, "1", [])["error"] == zha_network.REFUSED
    zha.fail = TimeoutError("secret")
    assert network.delete_group("2")["error"] == zha_network.NO_ANSWER
    assert not tracker.data["devices"][REMOTE].get("bindings")
    assert not network.busy.locked()


# ------------------------------------------------------------ bindings


def test_the_helper_offers_what_zha_can_bind(home):
    tracker, _, _ = home
    view = tracker.binding_view(REMOTE)
    assert [t["target"] for t in view["targets"]] == ["group:2", BULB, LAMP, LOCK]
    # The coordinator in the group accepts nothing itself, and doesn't rule the group out.
    assert view["targets"][0]["pairs"][0]["offer"] == ["genOnOff", "genLevelCtrl"]
    assert tracker.binding_view(LAMP)["sends"] is False


def test_bind_to_a_device_takes_everything_that_matches(home):
    tracker, zha, network = home
    assert network.bind(REMOTE, LAMP, "1", ["genOnOff"]) == {"ok": True, "asked": True}
    assert zha.sent == [
        {"type": "zha/devices/bind", "source_ieee": zha_address(REMOTE), "target_ieee": zha_address(LAMP)}
    ]
    stored = tracker.data["devices"][REMOTE]["bindings"]
    assert [b["key"] for b in stored] == [
        f"1:genLevelCtrl>{LAMP}/1",
        f"1:genOnOff>{LAMP}/1",
        f"2:genOnOff>{LAMP}/1",
    ]
    assert all(b["asked"] for b in stored)
    target = next(t for t in tracker.binding_view(REMOTE)["targets"] if t["target"] == LAMP)
    assert not any(p["offer"] for p in target["pairs"])
    assert network.bind(REMOTE, LAMP, "1", [])["ok"]  # asking again is allowed
    assert len(tracker.data["devices"][REMOTE]["bindings"]) == 3
    assert tracker.data["events"][-1]["kind"] == "binding asked"


def test_bind_to_a_group_takes_the_controls_picked(home):
    tracker, zha, network = home
    assert network.bind(REMOTE, "group:2", "2", ["genLevelCtrl"])["refused"]
    assert network.bind(REMOTE, "group:2", "1", [])["refused"] and network.bind(REMOTE, HUB, "1", [])["refused"]
    assert network.bind(REMOTE, "group:2", "1", ["genOnOff"])["ok"]
    [message] = zha.sent
    assert message["group_id"] == 2 and message["type"] == "zha/groups/bind"
    assert message["bindings"] == [{"name": "genOnOff", "type": "out", "id": 6, "endpoint_id": 1}]


def test_bind_stops_when_zha_disagrees(home):
    _, zha, network = home
    real = zha.answer
    zha.answer = lambda m: [] if m["type"] == "zha/devices/bindable" else real(m)
    assert network.bind(REMOTE, LAMP, "1", [])["refused"] and zha.sent == []


def test_unbind(home):
    tracker, zha, network = home
    network.bind(REMOTE, LAMP, "1", [])
    network.bind(REMOTE, "group:2", "1", ["genOnOff", "genLevelCtrl"])
    zha.sent.clear()
    assert network.unbind(REMOTE, f"{LAMP}/1", "1") == {"ok": True, "asked": True, "forgotten": False}
    assert network.unbind(REMOTE, "group:2", "1")["asked"]
    assert [m["type"] for m in zha.sent] == ["zha/devices/unbind", "zha/groups/unbind"]
    assert {b["id"] for b in zha.sent[1]["bindings"]} == {6, 8}
    assert tracker.data["devices"][REMOTE]["bindings"] == []
    assert network.unbind(REMOTE, "group:2", "1")["refused"]


def test_unbind_from_a_device_that_is_gone_only_clears_the_list(home):
    tracker, zha, network = home
    network.bind(REMOTE, LAMP, "1", [])
    zha.sent.clear()
    tracker.data["devices"][LAMP]["status"] = "removed"
    assert network.unbind(REMOTE, f"{LAMP}/1", "1")["forgotten"] and zha.sent == []


def test_bindings_go_when_the_device_leaves_and_survive_a_device_list(home):
    tracker, _, network = home
    network.bind(REMOTE, LAMP, "1", [])
    entry = {"ieee_address": REMOTE, "friendly_name": "Sim Remote", "type": "EndDevice"}
    tracker.apply_device_list("zha", [entry | {"interview_state": "SUCCESSFUL"}])
    assert (
        len(tracker.data["devices"][REMOTE]["bindings"]) == 3 and not tracker.data["devices"][REMOTE]["lost_bindings"]
    )
    tracker.data["devices"][REMOTE]["status"] = "removed"
    tracker.apply_groups("zha", [])
    assert tracker.data["devices"][REMOTE]["bindings"] is None


def test_a_gone_member_of_a_zha_group_offers_no_removal(home):
    tracker, _, _ = home
    tracker.data["devices"][BULB]["status"] = "removed"
    [finding] = tracker.group_audit()["findings"]
    assert finding["kind"] == "member_gone" and finding["action"] is None
    assert tracker.remove_group_member("zha", "2", BULB)["refused"]


# ------------------------------------------------------------ routes and page


def test_routes_need_the_setting(home, monkeypatch):
    import main  # noqa: F401 - the routes read the state main builds, so main loads first
    import routes_zha_network as routes
    from routes import POST_ROUTES

    _, zha, network = home
    control = Control()
    control.allowed = False
    monkeypatch.setattr(routes, "zha_control", control)
    monkeypatch.setattr(routes, "zha_network", network)
    paths = ["/api/zha/group", "/api/zha/group/members", "/api/zha/group/delete", "/api/zha/bind", "/api/zha/unbind"]
    assert [POST_ROUTES[p]({"group": "2"}, REMOTE)[0] for p in paths] == [403] * 5
    assert not ZHA_BLOCKED_PATHS & set(paths) and zha.sent == []
    control.allowed = True
    assert POST_ROUTES["/api/zha/bind"]({"target": LAMP}, "junk")[0] == 400
    assert POST_ROUTES["/api/zha/unbind"]({"target": LAMP}, REMOTE)[0] == 400
    assert POST_ROUTES["/api/zha/bind"]({"target": LOCK}, REMOTE) == (
        200,
        {"ok": False, "confirm": ["Sim Lock"], "error": "Needs a confirmation: Sim Lock"},
    )
    assert POST_ROUTES["/api/zha/bind"]({"target": LOCK, "confirm": True}, REMOTE)[0] == 200
    assert POST_ROUTES["/api/zha/group"]({"name": "Sim Hall", "members": members(LAMP)}, "")[0] == 200
    assert POST_ROUTES["/api/zha/group/members"]({"group": "9", "add": members(BULB)}, "")[0] == 200
    assert POST_ROUTES["/api/zha/group/delete"]({"group": "9"}, "")[0] == 200
    zha.fail = RuntimeError("secret")
    assert POST_ROUTES["/api/zha/group/delete"]({"group": "2"}, "")[0] == 502


def test_page_texts_exist():
    texts = json.loads((ROOT / "z2m_tracker/app/www/i18n/en.json").read_text(encoding="utf-8"))
    source = "".join(p.read_text(encoding="utf-8") for p in JS.glob("*.js"))
    used = set(re.findall(r'"((?:zhanet\.|bindings\.|groups\.)[a-z_]+)"', source)) - {"bindings.html"}
    assert len(used) > 60 and used <= set(texts)
    assert {k for k in texts if k.startswith("zhanet.")} <= used


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_groups_card_escapes_and_offers_changes_only_when_allowed():
    source = (JS / "upkeep.js").read_text(encoding="utf-8")
    part = source[source.index("  const groupListCard = () => {") : source.index("  // Reliability by model")]
    base = {"instance": "zha", "id": "2", "left": [], "since": None, "history": [], "offline": 0}
    group = base | {"name": "<b>Hall", "total": 1, "members": [{"ieee": LAMP, "name": "<i>Lamp", "offline": False}]}
    empty = base | {"id": "3", "name": "Empty", "total": 0, "members": []}
    harness = (
        'const esc=(s)=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/"/g,"&quot;");'
        "const t=(k,v)=>k+(v?JSON.stringify(v):''),th=(k,v)=>esc(t(k,v)),ic=()=>'',kindIcon=()=>'',groupName=(n)=>n;"
        "let allowed=true;const netsShown=()=>['zha'],zhaAllowed=()=>allowed,zhaAllowRow=(k)=>'ALLOW '+k;"
        "const emptyState=(i,a,b)=>a+b,fmtDate=(s)=>s,span=(s)=>s,groupSteps=()=>'',canBindNet=()=>true;"
        f"const state={{byIeee:new Map(),openGroupHist:new Set(),openGrps:new Set(),data:{{group_health:{json.dumps([group, empty])}}}}};"
        f"{part};const out=[groupListCard()];state.openGrps.add('zha:2').add('zha:3');"
        "out.push(groupListCard());allowed=false;out.push(groupListCard());state.data.group_health=[];"
        "out.push(groupListCard());process.stdout.write(JSON.stringify(out));"
    )
    run = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True)  # noqa: S603, S607
    closed, on, off, none = json.loads(run.stdout)
    # Closed until tapped: no member and no button shows, only the row.
    assert closed.count('aria-expanded="false"') == 2 and "Lamp" not in closed and "zgroup-edit" not in closed
    assert on.count('aria-expanded="true"') == 2 and "zhanet.no_members" in on
    assert "<b>Hall" not in on and "<i>Lamp" not in on and "&lt;i>Lamp" in on
    assert on.count('data-act="zgroup-edit"') == 2 and on.count('data-act="zgroup-new"') == 1
    assert "zgroup-" not in off and "ALLOW zhanet.groups_off" in off and "&lt;i>Lamp" in off
    assert "sub.empty_groups_text_zha" in none


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_bindings_card_says_what_it_can_not_know():
    source = (JS / "device.js").read_text(encoding="utf-8")
    part = source[source.index("  const BIND_CAPS = [") : source.index("  // The bind dialog:")]
    bound = {"key": "k", "ep": "1", "cluster": "genOnOff", "target": f"{LAMP}/1", "asked": "2026-01-01T00:00:00+00:00"}
    device = {"ieee": REMOTE, "instance": "zha", "status": "active", "bindings": [bound]}
    device |= {"binding": {"sends": True, "can": 1, "group_only": False, "sources": [{"ep": "1", "name": None}]}}
    view = {"targets": [{"target": BULB, "kind": "device", "pairs": [{"offer": ["genOnOff"], "bound": []}]}]}
    harness = (
        "const esc=String,t=(k,v)=>k,th=t,tx=(k,v,d)=>d,ic=()=>'',cap=(s)=>s,relTime=()=>'then',kindIcon=()=>'';"
        "const devLink=(i)=>i,nameOf=(d)=>d?.name,viaHa=()=>true,canBindNet=(d)=>d.instance==='zha',api=async()=>null;"
        "let allowed=true;const zhaAllowed=()=>allowed,zhaAllowRow=(k)=>'ALLOW '+k,restoreBindingsBtn=()=>'';"
        "const state={data:{},byIeee:new Map(),open:null};"
        f"{part};const d={json.dumps(device)};BINDV.cache.set(d.ieee,{{data:state.data,view:{json.dumps(view)}}});"
        "const out=[bindingsBody(d)];allowed=false;out.push(bindingsBody(d));out.push(bindingsBody({...d,bindings:null}));"
        "process.stdout.write(JSON.stringify(out));"
    )
    run = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True)  # noqa: S603, S607
    on, off, none = json.loads(run.stdout)
    assert all("zhanet.only_ours" in html for html in (on, off, none)) and "not_reported" not in none
    assert all(f'data-act="{act}"' in on for act in ("zbind", "zbind-again", "zunbind")) and "zhanet.asked" in on
    assert "data-act=" not in off and "ALLOW zhanet.bind_off" in off and BULB in off
    assert 'data-act="bind"' not in on and 'data-act="unbind"' not in on
