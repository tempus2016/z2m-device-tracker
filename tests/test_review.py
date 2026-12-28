"""review.build: the month, three months or year summed up from the stored history."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import review

UTC = timezone.utc
DAY = 86400
NOW = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC).timestamp()


def at(day: str, hour: int = 12) -> str:
    return f"{day}T{hour:02d}:00:00+00:00"


def dev(n: int, name: str, first: str = "2026-01-01", **extra) -> dict:
    base = {
        "ieee": f"0xf00dcafe{n:08x}",
        "instance": "zigbee2mqtt",
        "friendly_name": name,
        "type": "EndDevice",
        "status": "active",
        "power_source": "Mains (single phase)",
        "first_seen": at(first),
        "removed_at": None,
        "outages": [],
        "battery_info": {},
        "asset": {},
    }
    base.update(extra)
    return base


def battery(n: int, name: str, btype: str, changes: list[str], installed: str = "", **extra) -> dict:
    info = {"type": btype, "installed": installed, "replacements": [{"date": d} for d in changes]}
    return dev(n, name, power_source="Battery", battery_info=info, **extra)


def outage(day: str, hours: float, hour: int = 0) -> dict:
    start = datetime.fromisoformat(at(day, hour))
    return {"start": start.isoformat(), "end": (start + timedelta(hours=hours)).isoformat()}


def history(*devices: dict, **extra) -> dict:
    return {"devices": {d["ieee"]: d for d in devices}, "events": [], **extra}


def build(data: dict, period: str = "month", now: float = NOW) -> dict:
    return review.build(data, period, now, UTC)


# ------------------------------------------------------------ periods


def test_month_is_the_last_full_calendar_month():
    r = build(history(dev(1, "Sim Plug Lounge")))
    assert (r["start"], r["end"], r["since"], r["days"], r["enough"]) == ("2026-11-01", "2026-11-30", None, 30, True)


def test_quarter_is_the_last_three_full_months():
    r = build(history(dev(1, "Sim Plug Lounge")), "quarter")
    assert (r["start"], r["end"], r["days"]) == ("2026-09-01", "2026-11-30", 91)


def test_year_runs_from_january_until_now():
    r = build(history(dev(1, "Sim Plug Lounge", first="2025-06-01")), "year")
    assert (r["start"], r["end"], r["since"]) == ("2026-01-01", "2026-12-03", None)
    assert r["days"] == 336


def test_january_looks_back_into_last_year():
    now = datetime(2027, 1, 10, tzinfo=UTC).timestamp()
    assert review.bounds("month", now, UTC) == (datetime(2026, 12, 1).date(), datetime(2027, 1, 1).date())
    assert review.bounds("quarter", now, UTC)[0] == datetime(2026, 10, 1).date()


def test_an_unknown_period_is_refused():
    assert build(history(dev(1, "Sim Plug Lounge")), "decade") is None


def test_history_that_starts_inside_the_period_says_since_when():
    r = build(history(dev(1, "Sim Plug Lounge", first="2026-11-11")))
    assert r["since"] == "2026-11-11" and r["days"] == 19 and r["enough"]


def test_history_that_starts_on_the_first_day_of_the_period_is_the_whole_period():
    r = build(history(dev(1, "Sim Plug Lounge", first="2026-11-01")))
    assert r["since"] is None and r["days"] == 29 and r["devices"]["added"] == 0


def test_under_a_week_in_the_period_is_not_enough():
    r = build(history(dev(1, "Sim Plug Lounge", first="2026-11-26")))
    assert r["enough"] is False and r["days"] == 4 and r["min_days"] == 7
    assert "online" not in r and "best" not in r


def test_nothing_stored_or_history_newer_than_the_period_is_not_enough():
    assert build(history())["enough"] is False
    assert build(history(dev(1, "Sim Plug Lounge", first="2026-12-01")))["enough"] is False
    # The same install has enough for the year view only once a week has passed.
    assert build(history(dev(1, "Sim Plug Lounge", first="2026-11-20")), "year")["enough"] is True


# ------------------------------------------------------------ tiles


def test_time_online_is_shared_over_all_devices():
    plug = dev(1, "Sim Plug Lounge")
    door = dev(2, "Sim Garage Door", outages=[outage("2026-11-10", 72), outage("2026-11-20", 72)])
    r = build(history(plug, door))
    # 6 of 60 device-days offline.
    assert r["online"] == {"percent": 90.0, "devices": 2, "dropouts": 2}


def test_an_outage_only_counts_for_the_part_inside_the_period():
    door = dev(1, "Sim Garage Door", outages=[outage("2026-10-30", 72), {"start": at("2026-11-30", 0), "end": None}])
    r = build(history(door))
    # 1 day at the start, 1 day still open at the end; only the second one started in November.
    assert r["online"]["percent"] == round(100 * 28 / 30, 2) and r["online"]["dropouts"] == 1


def test_coordinator_stored_and_removed_devices():
    coordinator = dev(1, "Coordinator", type="Coordinator", outages=[outage("2026-11-02", 240)])
    lights = dev(
        2,
        "Sim Xmas Lights",
        stored={"since": at("2026-11-16", 0), "group": None, "away": None},
        outages=[{"start": at("2026-11-16", 1), "end": None}],
    )
    gone = dev(3, "Sim Old Plug", status="removed", removed_at=at("2026-11-11", 0), outages=[outage("2026-11-05", 24)])
    r = build(history(coordinator, lights, gone))
    # Lights: 15 days until stored, no time offline. Old plug: 10 days until removed, 1 offline.
    assert r["online"] == {"percent": 96.0, "devices": 2, "dropouts": 1}
    assert r["devices"] == {"tracked": 2, "added": 0, "removed": 1, "replaced": 0}
    assert r["best"] == [] and r["worst"] == []


def test_devices_added_removed_and_replaced():
    data = history(
        dev(1, "Sim Plug Lounge"),
        dev(2, "Sim Bulb Dining", first="2026-11-12"),
        dev(3, "Sim Old Sensor", status="removed", removed_at=at("2026-11-20")),
        dev(4, "Sim Dead Sensor", status="removed", removed_at=at("2026-11-21"), successor="0xf00dcafe00000002"),
        dev(5, "Sim Long Gone", status="removed", removed_at=at("2026-03-01")),
        dev(6, "Sim December Plug", first="2026-12-02"),
    )
    assert build(data)["devices"] == {"tracked": 4, "added": 1, "removed": 1, "replaced": 1}


def test_a_new_install_does_not_count_its_first_devices_as_added():
    data = history(
        dev(1, "Sim Plug Lounge", first="2026-11-11"),
        {**dev(2, "Sim Bulb Dining"), "first_seen": at("2026-11-11", 13)},
        dev(3, "Sim Bulb Hall", first="2026-11-20"),
    )
    r = build(data)
    assert r["since"] == "2026-11-11" and r["devices"]["added"] == 1


def test_batteries_changed_by_type_with_a_cost():
    data = history(
        battery(1, "Sim Door Front", "CR2032", ["2026-11-03", "2026-11-04", "2026-11-25", "2026-10-01"]),
        battery(2, "Sim Remote", "AAA", ["2026-11-15"], asset={"price": "£12.50"}),
        battery(3, "Sim Motion Desk", "CR2450", []),
        battery_prices={"cr2032": 0.5, "AAA": 1.0},
    )
    data["devices"]["0xf00dcafe00000002"]["battery_info"]["quantity"] = 2
    r = build(data)["batteries"]
    # 3 and 4 November are one change logged twice.
    assert r == {
        "count": 4,
        "types": [{"type": "AAA", "count": 2}, {"type": "CR2032", "count": 2}],
        "cost": 3.0,
        "currency": "£",
    }


def test_no_cost_when_a_changed_type_has_no_price():
    data = history(
        battery(1, "Sim Door Front", "CR2032", ["2026-11-03"]),
        battery(2, "Sim Remote", "AAA", ["2026-11-15"]),
        battery_prices={"CR2032": 0.5},
    )
    r = build(data)["batteries"]
    assert r["count"] == 2 and r["cost"] is None


def test_no_battery_tile_without_battery_devices():
    r = build(history(dev(1, "Sim Plug Lounge")))
    assert r["batteries"] is None
    # No monthly totals yet: nothing to say, not zero.
    assert r["messages"] is None and r["solved"] is None


# ------------------------------------------------------------ network score


def test_score_by_month_averages_days_and_networks():
    scores = {
        "zigbee2mqtt": [["2026-10-30", 80], ["2026-10-31", 90], ["2026-11-01", 70], ["2026-12-01", 10]],
        "zha": [["2026-11-01", 90], ["2026-11-02", 100], ["2026-11-03", None]],
    }
    r = build(history(dev(1, "Sim Plug Lounge"), mesh_scores=scores), "quarter")["score"]
    assert r["months"] == [{"month": "2026-10", "score": 85, "days": 2}, {"month": "2026-11", "score": 90, "days": 2}]
    assert r["days"][-1] == ["2026-11-02", 100.0]
    # Scores go back 90 days, so they start later than the period: say so.
    assert r["since"] == "2026-10-30"
    assert build(history(dev(1, "Sim Plug Lounge")))["score"] is None


# ------------------------------------------------------------ most and least reliable


def test_ranking_needs_most_of_the_period():
    data = history(
        dev(1, "Sim Plug Lounge"),
        dev(2, "Sim Bulb Dining", outages=[outage("2026-11-05", 3)]),
        dev(3, "Sim Garage Door", outages=[outage("2026-11-10", 72), outage("2026-11-20", 1)]),
        # Tracked for 5 of the 30 days and offline for 2 of them: the worst, but too new to rank.
        dev(4, "Sim New Sensor", first="2026-11-25", outages=[outage("2026-11-26", 48)]),
    )
    r = build(data)
    assert r["rank_days"] == 24
    assert [d["name"] for d in r["best"]] == ["Sim Plug Lounge", "Sim Bulb Dining", "Sim Garage Door"]
    assert r["worst"] == []
    assert r["best"][0] == {
        "ieee": "0xf00dcafe00000001",
        "name": "Sim Plug Lounge",
        "model": "",
        "n": 1,
        "online": 100.0,
        "dropouts": 0,
        "days": 30,
        "batteries": 0,
    }
    assert r["best"][2]["dropouts"] == 2


def test_worst_lists_only_devices_that_dropped_and_are_not_in_best():
    devices = [dev(n, f"Sim Plug {n}") for n in range(1, 5)]
    devices.append(battery(5, "Sim Garage Door", "CR2032", ["2026-11-02", "2026-11-22"]))
    devices[-1]["outages"] = [outage("2026-11-10", 72)]
    devices.append(dev(6, "Sim Desk Motion", outages=[outage("2026-11-12", 24)]))
    r = build(history(*devices))
    assert [d["name"] for d in r["best"]] == ["Sim Plug 1", "Sim Plug 2", "Sim Plug 3"]
    assert [(d["name"], d["online"], d["batteries"]) for d in r["worst"]] == [
        ("Sim Garage Door", 90.0, 2),
        ("Sim Desk Motion", 96.67, 0),
    ]


def test_a_full_outage_list_is_judged_from_its_oldest_outage():
    many = [outage("2026-11-21", 1, hour=n % 24) for n in range(review.MAX_OUTAGES)]
    r = build(history(dev(1, "Sim Flapper", outages=many), dev(2, "Sim Plug Lounge")))
    # Earlier outages were dropped, so nothing is claimed about 1 to 20 November.
    assert r["online"]["devices"] == 2
    assert [d["name"] for d in r["best"]] == ["Sim Plug Lounge"]


# ------------------------------------------------------------ what happened


def test_firmware_updates_and_upgrades():
    data = history(dev(1, "Sim Plug Lounge"))
    ieee = "0xf00dcafe00000001"
    data["events"] = [
        {"time": at("2026-11-05"), "instance": "zigbee2mqtt", "ieee": ieee, "kind": "firmware updated"},
        {"time": at("2026-11-25"), "instance": "zigbee2mqtt", "ieee": ieee, "kind": "firmware updated"},
        {"time": at("2026-12-01"), "instance": "zigbee2mqtt", "ieee": ieee, "kind": "firmware updated"},
    ]
    stats = {"days": 7, "offline_per_day": 0.0, "lqi": 120, "msg_per_hour": 100}
    data["upgrades"] = {
        "zigbee2mqtt": [
            {"at": at("2026-11-08"), "changes": [{"what": "zigbee2mqtt"}], "before": stats, "after": stats},
            {
                "at": at("2026-11-18"),
                "changes": [{"what": "zigbee2mqtt"}],
                "before": stats,
                "after": {**stats, "offline_per_day": 6.0},
            },
            {"at": at("2026-12-01"), "changes": [{"what": "firmware"}], "before": stats, "after": None},
        ]
    }
    happened = build(data)["happened"]
    assert happened["firmware"] == {"count": 2, "devices": 1}
    assert happened["upgrades"] == {"count": 2, "judged": 2, "worse": 1}


def test_power_cuts_come_from_the_incidents():
    plugs = [dev(n, f"Sim Plug {n}", type="Router", area="Lounge") for n in range(1, 4)]
    sensor = battery(4, "Sim Door Lounge", "CR2032", [], area="Lounge")
    data = history(*plugs, sensor)
    for day, minutes in (("2026-11-05", 20), ("2026-11-15", 130)):
        start = datetime.fromisoformat(at(day))
        for plug in plugs:
            event = {"instance": "zigbee2mqtt", "ieee": plug["ieee"], "name": plug["friendly_name"]}
            data["events"].append({**event, "time": start.isoformat(), "kind": "offline"})
            data["events"].append({**event, "time": (start + timedelta(minutes=minutes)).isoformat(), "kind": "online"})
    data["events"].sort(key=lambda e: e["time"])
    r = build(data)
    assert r["happened"]["power_cuts"] == {"count": 2, "longest_start": at("2026-11-15"), "longest_seconds": 7800}
    assert r["log_since"] == "2026-11-05"


def test_longest_battery_and_hungriest_device():
    data = history(
        battery(1, "Sim Window Hall", "CR2032", [], installed="2025-10-01"),
        battery(2, "Sim Garage Door", "CR2450", ["2026-09-01", "2026-11-24"], installed="2026-06-09"),
        battery(3, "Sim Remote", "AAA", ["2026-11-10"], installed="2025-11-10"),
        battery(4, "Sim No Dates", "AAA", []),
    )
    happened = build(data)["happened"]
    assert happened["longest_battery"] == {
        "ieee": "0xf00dcafe00000001",
        "name": "Sim Window Hall",
        "model": "",
        # The three ranked devices took 1 to 3.
        "n": 4,
        "days": 425,
        "type": "CR2032",
        "ongoing": True,
    }
    assert happened["hungriest"]["name"] == "Sim Garage Door"
    assert happened["hungriest"]["every_days"] == 84 and happened["hungriest"]["changes"] == 2


def test_rows_without_data_are_left_out():
    r = build(history(dev(1, "Sim Plug Lounge")))
    assert r["happened"] == {} and r["log_since"] is None


# ------------------------------------------------------------ hiding names


def test_every_named_device_has_one_number_for_hiding_names():
    data = history(
        dev(1, "Sim Plug Lounge"),
        battery(2, "Sim Garage Door", "CR2450", ["2026-09-01", "2026-11-24"], installed="2026-06-09"),
        battery(3, "Sim Window Hall", "CR2032", [], installed="2025-10-01"),
    )
    data["devices"]["0xf00dcafe00000002"]["outages"] = [outage("2026-11-10", 72)]
    r = build(data)
    named = [*r["best"], *r["worst"], r["happened"]["longest_battery"], r["happened"]["hungriest"]]
    numbers = {}
    for item in named:
        assert numbers.setdefault(item["ieee"], item["n"]) == item["n"]
    assert sorted(numbers.values()) == [1, 2, 3]
    assert r["happened"]["hungriest"]["n"] == next(d["n"] for d in r["best"] if d["name"] == "Sim Garage Door")


# ------------------------------------------------------------ years, models, months, outages


def test_an_earlier_year_is_a_whole_year():
    data = history(dev(1, "Sim Plug Lounge", first="2024-11-14", outages=[outage("2025-03-01", 48)]))
    r = review.build(data, "year", NOW, UTC, "2025")
    assert (r["start"], r["end"], r["since"], r["days"]) == ("2025-01-01", "2025-12-31", None, 365)
    assert r["years"] == [2026, 2025, 2024]
    assert "now" not in r["devices"]
    assert r["happened"]["longest_outage"]["seconds"] == 48 * 3600
    assert r["happened"]["first_seen"] == "2024-11-14"
    # The first year says from when it counts.
    assert review.build(data, "year", NOW, UTC, "2024")["since"] == "2024-11-14"
    # This year can be asked for by number too, and a month ignores the year.
    assert review.build(data, "year", NOW, UTC, "2026") == build(data, "year")
    assert build(data, "year")["devices"]["now"] == 1


def test_years_that_are_not_offered():
    data = history(dev(1, "Sim Plug Lounge", first="2025-12-29"))
    for year in ("2027", "1999", "20x5", "2025\n", "-1", "202"):
        assert review.build(data, "year", NOW, UTC, year) is None, year
    # Three days of 2025 are not enough to sum up.
    assert build(data)["years"] == [2026]
    assert review.build(data, "year", NOW, UTC, "2025")["enough"] is False


def test_models_put_their_devices_together():
    plug = {"vendor": "Sim", "model": "SW-PLUG-01"}
    door = {"vendor": "Sim", "model": "SW-DOOR-04"}
    data = history(
        dev(1, "Sim Plug Lounge", **plug),
        dev(2, "Sim Plug Hall", outages=[outage("2026-11-05", 72)], **plug),
        dev(3, "Sim Garage Door", outages=[outage("2026-11-05", 12)], **door),
        dev(4, "Sim Mystery"),
    )
    models = build(data)["models"]
    assert models["best"] == [{"model": "Sim SW-DOOR-04", "devices": 1, "dropouts": 1, "online": 98.33}]
    assert models["worst"] == [{"model": "Sim SW-PLUG-01", "devices": 2, "dropouts": 1, "online": 95.0}]
    # One model has nothing to be compared with.
    assert build(history(dev(1, "Sim Plug Lounge", **plug)))["models"] == {"best": [], "worst": []}


def test_a_model_that_would_give_the_home_away_is_left_out():
    for model in ("Sim Tablet", "Cam 192.0.2.7", "ESP_f0:0d:ca:fe:00:01", "plug-f00dcafe0001"):
        record = dev(1, "Sim Tablet", vendor="Sim", model=model, outages=[outage("2026-11-05", 5)])
        assert build(history(record))["happened"]["longest_outage"]["model"] == "", model


def test_best_and_worst_month():
    data = history(dev(1, "Sim Plug Lounge", outages=[outage("2026-10-05", 24 * 3)]))
    months = build(data, "quarter")["happened"]["months"]
    assert months["best"] == {"month": "2026-09", "online": 100.0}
    assert months["worst"] == {"month": "2026-10", "online": 90.32}
    # Nothing to tell apart: no row. A month alone has no best.
    assert "months" not in build(history(dev(1, "Sim Plug Lounge")), "quarter")["happened"]
    assert "months" not in build(data)["happened"]


def test_longest_outage_counts_the_part_in_the_period():
    going = {"start": at("2026-10-20", 0), "end": None}
    r = build(history(dev(1, "Sim Plug Lounge", outages=[going])))["happened"]["longest_outage"]
    assert (r["seconds"], r["ongoing"]) == (30 * 86400, False)  # the month is over, whatever came after
    r = build(history(dev(1, "Sim Plug Lounge", outages=[going])), "year")["happened"]["longest_outage"]
    assert r["ongoing"] and r["start"].startswith("2026-10-20")


def test_messages_and_solved_problems_say_from_when():
    totals = {
        "months": {"2026-10": {"messages": 5, "solved": 1}, "2026-11": {"messages": 700, "solved": 3}},
        "since": {"messages": at("2026-10-14"), "solved": at("2026-09-01", 0)},
        "upto": {"messages": 1, "solved": 1},
    }
    data = history(dev(1, "Sim Plug Lounge", first="2025-01-01"), month_totals=totals)
    assert build(data)["messages"] == {"count": 700, "since": None}
    assert build(data, "year")["messages"] == {"count": 705, "since": "2026-10-14"}
    assert build(data, "quarter")["solved"] == {"count": 4, "since": None}
    assert review.build(data, "year", NOW, UTC, "2025")["messages"] is None
