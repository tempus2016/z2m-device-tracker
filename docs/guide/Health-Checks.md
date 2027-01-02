# Health checks

The app runs its checks every minute. Everything it finds is listed on the **Health** tab, one inbox for the whole app.

## The Health tab

![The Health tab: the problem count, the mesh score, problems grouped under Offline and Signal and range with their fix, This week, Recent and Elsewhere](../images/health-issues.png)

The card at the top says how many problems need attention, how many are new since you last looked, and how many other devices are fine. The count matches the Health tab's badge. It also shows each network's score as a small ring with the change since last week. Press a ring for the four parts of the score and its 30-day trend.

### Do these first

With four or more problems, a **Do these first** card sits above the list. It names up to three actions that clear the most problems, with a line of why, a "fixes N" count and a button to the place where you make the fix. Its heading says how much they cover, for example "3 actions clear 7 of 11 problems".

An action is one fix that several problems share:

- a router that is offline with the devices that connect through it, or a likely power loss in one area
- a network that is down, with the devices on it
- low batteries of the same type, with how many you have in stock if you keep a count on **Upkeep > Batteries** (rechargeable devices are one "charge" action)
- devices that run a firmware you wrote a note about and have an update waiting, when that clears a problem

Problems are counted the way the card at the top and the tab's badge count them: one per row in the list. A device with several warnings is one problem, and a router with the devices behind it is one problem too, so the "of 11" in the heading is the same 11 the top card shows. An action's "fixes N" counts the rows it clears completely.

An action is listed when it clears two problems or more, or when it holds a problem as severe as the worst one on the page. The most problems cleared comes first. When the best plan is a single action that clears one problem, the card is left out. The problems an action covers stay in the list below, with all their buttons.

### Grouped by cause

The list is grouped by cause: **Offline**, **Signal and range**, **Batteries**, **Readings**, **Updates**, **Settings worth a look**, **Tidy-up** and **Other**. Each heading shows a count and the first few names. Press a heading to open or close its group. A group with a problem in it starts open, a group with only things worth a look starts closed, and your browser remembers what you opened or closed. In a group, problems come first, with the ones that turned up since you last looked at the top, and things only worth a look follow.

### Since you last looked

Open Shepherd after six hours or more away and a note at the top of Health tells you what changed in between, for example: "Since Friday 18:40: 2 new problems, 1 cleared, Sim Plug Hall updated its firmware, 1 battery changed."

It counts:

- problems that started and are still open, and problems that cleared;
- devices that updated their firmware;
- batteries changed;
- devices added, removed or renamed.

Anything with a count of zero is left out. When nothing changed, there is no note.

**Show** opens Activity for that time span, on every network. **Dismiss** hides the note; until then it stays, even after a reload.

The "last looked" time is kept in each browser, so your phone and your laptop each get their own note. Shepherd looks back 30 days at most. It notes when each problem starts and ends from the version that added this, so a problem that was already open when you updated never counts as new.

### What changed before a bad day

![An opened mesh score: devices online, average link quality, backup routes, open problems, the 30-day trend, and the likely cause of a drop](../images/mesh-score.png)

When a score went down, its ring also lists what changed: everything Shepherd recorded on that network in the 24 hours before the drop. Shepherd picks the most recent day in the last 7 days when the score fell and something was recorded, and the header gives the exact window. Without a fall it shows the last 24 hours.

The list has two parts:

- **Likely causes**: Zigbee2MQTT or coordinator firmware updates, Zigbee2MQTT setting changes, Zigbee2MQTT restarts, a firmware update on a router, and a router that went offline, left or was removed. Each says how many devices dropped out after it: for a router, the devices that routed through it in the last routing scan before it. The one with the most devices dropped comes first, then the newest.
- **Also changed**: everything else, newest first, such as joins, renames and firmware on end devices. Route changes between two routing scans are one row ("5 devices changed route"), devices that went offline are one row, and a power cut in a room is one row.

**Copy as text** copies the list, for a forum post or an issue. **Open Activity for this window** opens Activity with only that network's events in that window. **Show all** there clears the filter.

### What a row shows

![The menu of an offline light on Health, with Replace, Snooze 7 days, Ignore and Give to](../images/issue-menu.png)

Each device has one row, led by its main problem, with one main action. The ⋮ menu holds the other actions, including **Snooze 7 days** and **Ignore** (see [Ignoring a problem](#ignoring-a-problem)). A device's other problems fold under "+1 more" (or "+2 more" and so on); open it to see them, each with its own actions. A router that is offline with devices behind it is one row, with **Show N** to list those devices. A power loss in a room is one row too. See [Alerts and notifications](Alerts-and-Notifications.md).

The main action is the fix where there is one: **Review settings** for a chatty device, **Show on map** for a weak link on a Zigbee2MQTT network, **History** for a device that keeps dropping out or rebooting. On the device's own page the fix is the filled button, with **Snooze 7 days** and **Ignore** in the ⋮ menu beside it.

Each group lists its first 25 problems. **Show all** below them opens the rest.

Beside the inbox, or below it on a phone:

- **This week** sums up outages, joins, devices that left, renames and batteries due.
- **Recent** shows the latest events, with a flapping network folded into one line. **All activity** opens the full Activity page.
- **Other homes** is there when you added another Shepherd in Settings. It shows that home's problems.
- **Elsewhere** has one line for each section on another tab that has something to show, such as **Coordinator**, **Broker**, **Radio**, **Groups**, **Batteries**, **Maintenance**, **Models** and **Community**, so a glance says whether anything there needs a look. Below them are how alerts are sent, when each network was last scanned, **Alert settings**, **Rename to pattern** when devices fail the [Naming](#naming) check, and **Run routing scan**.

Firmware updates aren't listed on Health. They're under **Upkeep → Updates**. See [Firmware updates](Firmware-Updates.md).

### Activity, incidents and problems

**All activity** on the **Recent** card opens the Activity page. It lists every event by day:

![The Activity page with All events chosen: firmware updates, a binding, a settings change and a routing scan, by day](../images/activity.png)

**Incidents** groups devices that dropped together, with the likely cause. See [Incidents](Devices-and-History.md#incidents).

![The Incidents view: one incident with a router as its likely cause, how long it lasted and how many devices it touched](../images/incidents.png)

**Problems** lists past and open problems with when each one opened and how long it lasted. See [Problem history](Devices-and-History.md#problem-history).

![The Problems view: open problems with the day each one opened and how long it has lasted](../images/problems.png)

### On a phone or a wall tablet

On a phone the tabs are at the bottom and each problem's button sits under its text.

![The Health tab on a phone, with the problem count, the mesh score and the first problems](../images/health-phone.png)

The wall view shows the same problems in large type for a tablet on the wall. See [Wall view for a tablet](Integration-and-Card.md#wall-view-for-a-tablet).

![The wall view: 4 things need you, with a large tile for each problem, the Zigbee network and the next battery](../images/wall-view.png)

### Severity

Each problem has a severity:

- **Warning**: something is wrong now. Warnings count towards the integration's **Issues** sensor and the device's **Needs attention** entity.
- **Info**: worth knowing, nothing broken yet.

Checks skip the coordinator, removed devices, [stored devices](Devices-and-History.md#stored-devices), devices [off on purpose](Devices-and-History.md#devices-off-on-purpose) and [devices not listened to](Devices-and-History.md#devices-not-listened-to).

## The checks

| Key | Name | Severity | Flags a device when… |
| --- | --- | --- | --- |
| `offline` | Offline | Warning | Its network reports it unavailable for longer than `offline_alert_minutes` (default 60), or `critical_offline_minutes` (default 5) for a [critical device](Devices-and-History.md#critical-devices). Devices behind an offline router are grouped under it. |
| `silent` | Not heard from | Warning | It has sent nothing for 2 days, and Zigbee2MQTT doesn't track its availability. |
| `late` | Stopped reporting | Warning | It has sent nothing for longer than its reporting profile or [learned rhythm](Devices-and-History.md#learned-rhythm) allows, even while it still shows online. See [Expected reporting](Devices-and-History.md#expected-reporting). |
| `frozen` | Reading not changing | Warning | A temperature, humidity, pressure, CO₂, VOC, PM2.5 or soil moisture reading has stayed the same for `frozen_alert_hours` (default 24) across at least 20 reports. A device can have its own limit. |
| `stuck_measurement` | Measurement stuck | Warning | A power, energy, current, voltage or temperature reading that used to change has held one value for `stuck_measurement_days` (default 5) while the device keeps reporting. Power, energy and current on a switchable device count only while switched on, and only if they showed load while on before. Try **Reconfigure** first. See [Measurement stuck](#measurement-stuck). |
| `impossible_reading` | Impossible reading | Warning | A temperature outside `impossible_temp_min` to `impossible_temp_max`, humidity or battery outside 0 to 100 %, or humidity stuck at exactly 0 or 100 % for longer than `humidity_stuck_hours`. |
| `battery_low` | Low battery | Warning | Its battery is at or below `battery_alert_percent` (default 15), or it reports low battery. A device can have its own limit. |
| `battery_soon` | Battery running down | Info | Its battery is expected to reach 10 % within 45 days. See [Batteries](Batteries.md). |
| `weak_signal` | Weak signal | Warning | Its average link quality over the last 24 hours is below `weak_signal_lqi` (default 30), unless it answered every command in that time quickly (see below). |
| `signal_drop` | Signal dropping | Info | Its link quality today is below 60 % of the previous week's average, and below 80. |
| `lqi_stuck` | Link quality stuck | Info | Its link quality has read the same value on 50 reports in a row across two days or more, when it showed at least three different values in the two weeks before, and none of its other readings changed either. Never at 255, the top of the scale. |
| `unidentified` | Never identified | Warning | It joined but its interview never completed, so the model is unknown. |
| `update` | Firmware update available | Info | Zigbee2MQTT reports a firmware update is available. Listed under **Upkeep → Updates**, not on Health. |
| `replacement` | Possible replacement | Info | It has the same name as a removed device it isn't linked to (see [Replacements](Devices-and-History.md#replacements)), or it is the same model as a device that went offline or was removed while it joined (see [Suggested replacements](Replacing-a-Device.md#suggested-replacements)). |
| `network_offline` | Network offline | Warning | The network or its coordinator has stopped responding for 2 minutes. An outage at the usual time of a daily one shows as **Expected outage** instead. See [Expected outage](#expected-outage). |
| `restart_required` | Restart needed | Info | Zigbee2MQTT says it needs a restart to apply a settings change. **Next release:** **Restart Zigbee2MQTT** does it from here. |
| `pairing_open` | Pairing left open | Warning | Pairing (permit join) has been open for 10 minutes, or something other than Shepherd opened it. One per network. |
| `flapping` | Keeps dropping out | Warning | It went offline 4 or more times, or left the network twice, in the last 24 hours, even if each drop was too short for the Offline check. |
| `chatty` | Chatty device | Warning or Info | Warning when it averages more than `chatty_per_hour` messages an hour (default 1200) over 6 hours. Info when it sends 5 times its usual rate, and at least 360 an hour. |
| `battery_drain` | Battery draining fast | Warning | Its battery fell at least 3 times faster over the last 14 days than its rate since the last battery change. Needs about 5 weeks of history. |
| `binding_lost` | Binding lost | Warning | A binding (to another device, a group, or the coordinator for reporting) disappeared and didn't come back within 10 minutes. After the coordinator's address changes, Reconfigure (or **Restore** on the warning) re-creates the reporting bindings to the new coordinator, and the warning then clears by itself. |
| `binding_removed_target` | Bound to a removed device | Info | A binding still points at a device that was removed from Zigbee2MQTT. Zigbee2MQTT stops listing it, but it stays on the device, takes a slot in its binding table and sends commands to nobody. |
| `single_point` | Single point of failure | Info | In the latest routing scan, it's a router that is the only path to the coordinator for other routers. |
| `ghost_router` | Ghost router | Warning | A router that is not in the device list shows as a neighbour of your devices in 2 routing scans in a row. Usually one you removed that is still plugged in. One per router. Zigbee2MQTT and ZHA only. See [Ghost router](#ghost-router). |
| `router_filling` | Router filling up | Info | A router or coordinator carries at least 90 % as many end devices as its limit, or will reach it within about 30 days at the current pace. The limit is a guide until you set your own. Zigbee2MQTT, ZHA and Matter over Thread. See [End devices per router](Network-Map.md#end-devices-per-router). |
| `router_hopping` | Changes router often | Info | It's an end device whose parent router changed 3 or more times across the routing scans of the last 7 days. Scans it's missing from don't count. Routers aren't checked. |
| `slow_router` | Router getting slower | Info | It's a router whose nightly reply time over the last 3 days is more than 3 times its median over the 14 days before, and above 150 ms. See [Ping](Devices-and-History.md#ping). |
| `slow_commands` | Slow to respond | Info | Its typical reply to commands over the last 24 hours is above 1 s, or at least 3 times its usual over the 7 days before and above 300 ms. Needs 10 commands in the 24 hours. See [Commands](Devices-and-History.md#commands). |
| `missed_commands` | Misses commands | Warning | At least 20 % of the commands sent to it over the last 24 hours got no reply within 10 s, out of at least 10. Commands sent while Zigbee2MQTT marks it offline don't count. |
| `coordinator_backup` | Coordinator backup | Warning | Zigbee2MQTT's `coordinator_backup.json` is missing, has no network key, doesn't match the running channel or PAN ID, or is more than 3 days old while Zigbee2MQTT has been running for over a day. Only checked when the Zigbee2MQTT data folder is inside the Home Assistant config folder. With ZHA: it has no backup, or none from the last 3 days. |
| `coordinator_hot` | Coordinator running hot | Warning | The coordinator's temperature has stayed at or above `coordinator_hot_celsius` (default 70 °C) for 3 hours. One per network. Needs a coordinator with a temperature sensor in Home Assistant. Zigbee2MQTT and ZHA only. See [Coordinator running hot](#coordinator-running-hot). |
| `adapter_restarts` | Adapter keeps restarting | Warning | **Next release:** A network adapter restarted 3 times or more in the last 24 hours, not counting its firmware updates. One per network. SMLIGHT adapters on Zigbee2MQTT or ZHA. See [Adapter health](#adapter-health). |
| `adapter_dropping` | Adapter connection keeps dropping | Warning | **Next release:** The connection to a network adapter was lost 5 times or more in the last 24 hours while the adapter kept running. One per network. SMLIGHT adapters on Zigbee2MQTT. See [Adapter health](#adapter-health). |
| `adapter_wifi` | Adapter moved to Wi-Fi | Warning | **Next release:** A network adapter that used Ethernet for at least a day now uses Wi-Fi. One per network. SMLIGHT adapters on Zigbee2MQTT or ZHA. See [Adapter health](#adapter-health). |
| `z2m_memory` | Zigbee2MQTT memory climbing | Info | Zigbee2MQTT's own memory use grew more than 50 % over the last 7 days, with at least 5 days of readings. One per network. Needs Zigbee2MQTT 2.5 or newer. |
| `thread_split` | Thread network split | Warning | Matter devices are on more than one Thread network, so they can't route for each other. One per Matter network. Needs a Matter server that reports its network topology. |
| `thread_mesh_pieces` | Thread mesh in pieces | Warning or Info | The Thread links on one network fall into groups with no link between them. Warning when a group has no border router, so its devices can't reach Home Assistant; Info when every group has one. From the Matter server's last reports, which can be out of date. One per Thread network. |
| `thread_single_border_router` | One border router | Info | A Thread network with Matter devices on it has a single border router. One per Matter network. Needs Home Assistant's Thread integration. |
| `signal_dip` | Daily signal dip | Info | Average link quality across a network drops at least 25 % below that day's median in the same 1 to 4 hours on at least 4 of the last 7 days, and at least 30 % of its devices dip then too. One per network. |
| `channel_overlap` | Zigbee channel overlaps Wi-Fi | Info | A Zigbee network's channel sits inside one of the 2.4 GHz Wi-Fi channels you entered (`wifi_channels`). One per network. Zigbee2MQTT and ZHA only. |
| `sensor_disagree` | Sensors that disagree | Info | It reads a steady 1.0 °C or more above another device in the same Home Assistant area (5 % for humidity), over at least 7 of the last 14 days. One row per pair. See [Sensors that disagree](#sensors-that-disagree). |
| `upgrade_worse` | Worse since the upgrade | Info | After a Zigbee2MQTT or coordinator firmware upgrade, the week after looks clearly worse than the week before, once at least 2 days of it have passed. Shown for 30 days, or until you dismiss it. One per network. See [Effect of an upgrade](#effect-of-an-upgrade). |
| `router_missing` | Router the adapter forgot | Info | **Next release:** An adapter with a Texas Instruments chip no longer has a router in its memory. Asked once a week. One per network. See [Router the adapter forgot](#router-the-adapter-forgot). |
| `custom_code` | Added code after an update | Info | **Next release:** Zigbee2MQTT was updated in the last 14 days and still loads converters or extensions you added. One per network. See [Added code after an update](#added-code-after-an-update). |
| `group_missed` | Doesn't follow its group | Info | **Next release:** A device missed at least 3 of the last 10 commands to a Zigbee2MQTT group. Only for groups with **Check that everyone follows** on. One per group. See [Doesn't follow its group](#doesnt-follow-its-group). |
| `group_member_offline` | Group members offline | Info | A Zigbee2MQTT or ZHA group has members that have been offline for longer than `offline_alert_minutes`. One per group, listing the offline members. Members whose Offline check is ignored don't count. |
| `reliability_goal` | Reliability goal at risk | Info | A [reliability goal](Monthly-Review.md#reliability-goals) you set has at most a fifth of its offline time left this month and is behind, or it was missed. One per goal, until the month ends. |
| `left_open` | Open longer than usual | Info | A door or window has been open for at least 3 times as long as is usual for it at that time of day, and at least 30 minutes. Zigbee2MQTT contact sensors only. See [Open longer than usual](#open-longer-than-usual). |
| `motion_blind` | Motion sensor not seeing right | Info | A motion or presence sensor still reports, but no longer sees anybody while the rest of its area does, or it always sees motion. Zigbee2MQTT only. See [Motion sensor not seeing right](#motion-sensor-not-seeing-right). |
| `cold_storage` | Freezer or fridge too warm | Warning | A sensor you marked as being in a freezer or fridge reads too warm, or has gone quiet. A slow rise is Info. See [Freezer or fridge too warm](#freezer-or-fridge-too-warm). |
| `appliance_power` | Appliance not running as usual | Info or warning | What you said is plugged into a metering plug uses more than its own normal, runs without a break, or has stopped drawing power. Zigbee2MQTT only. See [Appliance not running as usual](#appliance-not-running-as-usual). |
| `stand_in` | Stand-in in use | Info | A sensor with a [stand-in](Devices-and-History.md#stand-in) stopped working, so its entity shows the stand-in. Warning when the stand-in doesn't work either. Zigbee2MQTT only. |
| `settings_drift` | Settings changed by themselves | Info | Settings of a device changed without a command after it was paired again, got new firmware or came back on the network, or two or more changed at once. Zigbee2MQTT only. See [Settings that changed by themselves](Devices-and-History.md#settings-that-changed-by-themselves). |
| `maintenance_due` | Maintenance overdue | Info | One of its [maintenance tasks](Devices-and-History.md#maintenance-tasks) is past its due date. |
| `warranty_ending` | Warranty ending | Info | The warranty date in its asset details (**Notes** tab) is 30 days away or less. |
| `replacement_silent` | Not heard from since replacing | Warning | It replaced another device with the [Replace wizard](Replacing-a-Device.md) and has sent nothing since: 10 minutes for a mains device, 4 hours for a battery one. Watched for 2 days after replacing. |
| `reporting_config` | Reporting settings | Info | Its attribute reporting drains its battery, floods the mesh, or may never report a measurement. See [Reporting](Devices-and-History.md#reporting). |
| `odd_behaviour` | Not like itself | Warning | The device is far from its own normal: 4 times its usual messages for 6 hours, a battery falling 4 times faster over the last week, or link quality that dropped by a third and stayed down for a day. Needs 7 days of history. See [Not like itself](#not-like-itself). |
| `payload_changed` | Sends different data | Info | It stopped sending a value it always sent (often after a firmware update), and an automation or script uses that value's entity. Shown for 30 days. |
| `naming` | Naming | Info | It's still named by its IEEE address (`0x…`), or, when a [naming pattern](Pairing-and-Moving-Devices.md) is set, its name doesn't follow it. |
| `firmware_note` | Runs firmware you noted | Info | It runs a firmware version you wrote a firmware note about. See [Firmware updates](Firmware-Updates.md). |
| `stale_retained` | Stale retained messages | Info | The broker holds retained messages under an old device name, of a removed device, or Home Assistant discovery for a device no longer in Zigbee2MQTT. One line for the whole broker. |
| `broken_automation` | Broken automations | Info | An automation, script or scene in Home Assistant points at a device or entity that is no longer there, or that is disabled. One line for all of them. Needs Home Assistant. See [Broken automations](#broken-automations). |
| `retained_command` | Retained command | Warning | A command (`<name>/set`) is retained on the broker, so the device repeats it every time the broker or Zigbee2MQTT restarts. |
| `availability_mismatch` | Availability and messages disagree | Info | Zigbee2MQTT says it's offline while it keeps sending messages (3 in 10 minutes), or online while it has sent nothing for far longer than usual. |
| `community_avoid` | Rated poorly by others | Info | Other Shepherd users rate its model **Avoid** in the community ratings, from at least 5 reports. See [Community ratings](Community-Ratings.md). |
| `reboots` | Rebooting a lot | Warning | A Wi-Fi device restarted 3 or more times in 24 hours. ESPHome, Shelly and WLED only, from their uptime or last-restart sensor. See [Wi-Fi and Bluetooth devices](Wi-Fi-and-Bluetooth.md#restarts). |
| `reconnects` | Reconnecting a lot | Warning | A Wi-Fi device rejoined the router 5 or more times in 24 hours without restarting. Needs a router integration that reports connection time. |
| `zwave_dropped` | Dropping commands | Warning | A Z-Wave node dropped `zwave_dropped_percent` (default 5 %) or more of the commands sent to it since Z-Wave JS started, out of at least 20. See [Z-Wave](Z-Wave.md). |
| `receiver_offline` | Bluetooth receiver offline | Warning | A Bluetooth adapter or proxy has stopped for 5 minutes. The alert names the devices only it was hearing. One per receiver. |
| `receiver_full` | Receiver out of connections | Info | A Bluetooth receiver has had no free connection slots for an hour. Devices that need a connection may fail. One per receiver. |
| `single_receiver` | Heard by one receiver only | Info | Over 7 days a Bluetooth device was heard by one receiver only, and that receiver also carries 3 or more others. Not used with a single receiver. |

Three more are events rather than ongoing problems. They never show on the Health tab, only as alerts:

| Key | Name | Fires when… |
| --- | --- | --- |
| `joined` | Device joined | A device joins one of your networks. The alert names the radio maker, so a stranger joining stands out. |
| `left` | Device left | A device leaves one of your networks. |
| `interview_failed` | Interview failed | A newly joined device couldn't be identified. |

### Choosing which checks alert

On **Settings → Checks**, set each check to **Off**, **Show in Health** or **Show and notify**. Only Offline, Not heard from, Stopped reporting, Reading not changing, Measurement stuck, Low battery, Weak signal, Never identified, Network offline, Pairing left open and the three events notify by default. The others show on the Health tab but don't send alerts until you set them to **Show and notify**. See [Configuration](Configuration.md).

![Settings → Checks: switches for learned rhythm and grouping, then Off, Show in Health or Show and notify for each check](../images/checks.png)

A device with a problem also shows **Used by**: the Home Assistant automations, scripts and scenes that use it, each linked to its editor. That tells you what stops working while the problem lasts. See [Alerts and notifications](Alerts-and-Notifications.md).

### With ZHA or Matter

Many checks need what only Zigbee2MQTT provides: bindings, commands, its own settings and health, and the broker. When Zigbee2MQTT is not one of your sources, **Settings → Checks** lists only the checks that can fire: Offline, Stopped reporting, Low battery, Battery running down, Weak signal, Signal dropping, Link quality stuck, Possible replacement, Network offline, Keeps dropping out, Battery draining fast, Single point of failure, Router filling up, Changes router often, Daily signal dip, Not like itself, Reliability goal at risk, Maintenance overdue, Warranty ending, Naming, Broken automations, Rated poorly by others, Device joined and Device left. With Matter also Thread network split, Thread mesh in pieces and One border router. With ZHA also Ghost router, Zigbee channel overlaps Wi-Fi, Coordinator backup, Coordinator running hot, Group members offline, Firmware update available, Runs firmware you noted, Reading not changing, Measurement stuck, Impossible reading, Sensors that disagree and Freezer or fridge too warm, the last five from [its Home Assistant sensors](ZHA-and-Matter.md#readings-with-zha). See [ZHA and Matter](ZHA-and-Matter.md).

## What to do about each

### Help me fix this

![Help me fix this for an offline light, step 1 of 4: press Ping and wait for an answer](../images/help-me-fix.png)

A device that is offline, not heard from, stopped reporting, or has a weak or dropping signal has a **Help me fix this** button, on its Health row and on its own page. It opens a window with one thing to try at a time.

The order comes from what Shepherd knows about the device:

- **What it shares with others comes first**: the network is down, other devices in the room went offline at about the same time, or the router it last connected through is offline.
- **Then the device itself**: a low battery, waking a battery device up, a ping, power, distance. When its last signal was weak, the distance step moves up.
- **For a weak signal**: what changed when the signal fell, moving the device a little, a router in between, letting it pick another router, and the place of the coordinator. Wi-Fi and Bluetooth devices get steps about the access point or the receiver instead.

While a step is open, Shepherd looks every few seconds whether it worked. A device that was silent counts as fixed when a message comes in, when it is back online, or, for an offline device, when it answers a ping. For a weak signal it compares each new reading with the average from before. One reading can be lucky, so there you decide when it is good enough. The problem itself goes away once the average over 24 hours is over the limit.

Some steps can't be seen from the app, such as a look at your router's list of Wi-Fi devices. Then the window says so and asks whether you did it.

Nothing is sent to a device unless you press the button on a step (**Ping**, **Identify**, **Reconfigure** or, for a Z-Wave node, **Rebuild routes**). Those buttons are only there when the device can take them: most need Zigbee2MQTT. For ZHA, Z-Wave, Matter, Wi-Fi and Bluetooth devices the steps point to Home Assistant where the app can't act.

When all steps are done and it still doesn't work, the window lists what is left: pairing the device again, replacing it, or a [report for a helper](Troubleshooting.md#report-for-a-helper). Your place in the steps isn't saved: closing the window ends it.

### Keep a note of what you tried

The **Repair log** on a device's **Notes** tab keeps what you tried and whether it helped. See [Repair log](Devices-and-History.md#repair-log).

![A device's repair log with one entry, Moved it, marked Worked](../images/repair-log.png)

### Offline

Check the device has power. For a battery device, check the battery. If it's a router, devices that route through it may go offline too. If it comes back and drops again, look at its signal on the [network map](Network-Map.md). If it has died, [replace it](Replacing-a-Device.md). **Upkeep → Models** keeps count of the spare devices you have, and names models with a device offline and none on the shelf. See [Spares](Replacing-a-Device.md#spares).

![The Spares card: a bulb model with none on the shelf, 1 offline now and 7 devices that use it](../images/spares.png)

If the tracker has no record of when a device went offline, it counts from when it first sees the device offline, so the alert still comes. A recorded time is kept across app restarts.

When a router goes offline, the devices that route through it are listed under it as one row. Fix the router first: check its power. The row says which router a device last connected through, or that its battery was nearly flat when last heard.

A seasonal device that is unplugged on purpose belongs in [storage](Devices-and-History.md#stored-devices), so it doesn't sit here all season.

Once nothing has been heard from the device for 14 days, the row asks what became of it:

- **Put away** stores it. It keeps its history and is checked again once it's back.
- **Replace…** opens the [replacement steps](Replacing-a-Device.md).
- **Remove…** takes it out of Zigbee2MQTT, after asking. Its history stays in Shepherd until you forget it. Only Zigbee2MQTT devices have this button.

Change the number of days, or set it to 0 so it never asks, in **Settings → Stored devices → Ask after days offline** (`long_offline_days`).

The device's **When it alerts** card shows how long it takes to alert. See [When this device alerts](Devices-and-History.md#when-this-device-alerts).

### Not heard from

Battery devices without availability tracking only show up as silent. Press a button on the device or replace its battery. If it still says nothing, re-pair it, or [replace it](Replacing-a-Device.md) with a new one.

### Stopped reporting

The device has gone quiet for longer than its reporting profile or learned rhythm allows. Treat it like an offline device: check its power or battery, and its signal on the [network map](Network-Map.md).

When the limit was learned, the problem says how long its longest normal silence is. If this silence is normal for the device (it was switched off for the evening, say), choose **Normal for this device**. That accepts the silence until the device reports again, then learns it as normal for that time of week. After 7 days without a message the device is checked again.

If the limit is one you set and the device just reports less often than you thought, pick another profile or raise its Custom time. The **When it alerts** card shows how often it usually reports. See [Expected reporting](Devices-and-History.md#expected-reporting).

A device that reports only when something happens, such as a motion sensor in a quiet room, is flagged only after a silence longer than its longest normal one (`late_from_history`). While a new device is still being learned, how long others of the same model are normally silent is used instead (`learn_from_model`). Both can be turned off in **Settings → Checks**.

When five or more devices of one network (and at least a tenth of it) were last heard within 11 minutes of each other, Health shows one problem, such as "6 devices went quiet together", with the devices listed under it, and one alert is sent. The cause is then most likely the coordinator or the network. Turn off **Group devices that go quiet together** (`group_silences`) for one problem each.

The check is skipped while that device's network is offline, so a network outage raises one alert, not one per device. After the network comes back, or the app reconnects to the broker or restarts, a device is only flagged once a whole limit has passed without a message.

### Reading not changing

The device is still talking but one reading has stopped changing. That usually means its reporting setup was lost. Choose **Reconfigure** on the problem. For a battery device, wake it first (press its button) so it hears the request. Reconfiguring resets the report count, so the warning clears and the check starts again.

### Measurement stuck

A reading that used to move, such as a plug's power, has held one value (usually 0) for days while the device still switches and reports. The device has most likely lost its reporting setup, or its meter has failed. Choose **Reconfigure** on the problem: it sets the reporting up again, and the problem clears as soon as the reading moves. For a ZHA device the button needs [Allow changes to ZHA](ZHA-and-Matter.md#allow-changes-to-zha); without it, use **Reconfigure** on its page in Home Assistant. If it stays stuck after a Reconfigure, check the device on its Zigbee2MQTT page (Reporting tab), or re-pair it.

What counts:

- Power, energy, current, voltage (also per outlet or phase, such as `power_left`) and temperature or `local_temperature`.
- Only readings that have changed before, at least 20 times with a non-zero value, over a day or more. A socket that has never drawn power doesn't alert.
- Power, energy and current on a switchable device only while it's switched on (an hour in total, or switched on twice, during the flat stretch), and only if they showed load while on before. A socket that is off reads 0 W for good reason.
- Not a load reading at 0 while the device's voltage or another outlet's power still changes. The meter works, and something small like a night light can read 0 W.
- The device must have reported at least 20 times in the flat stretch, and in the last day.
- Not the voltage of a battery device: a healthy battery holds the same voltage for weeks. **Settings → Thresholds → Check battery voltage for being stuck** (`stuck_battery_voltage`) includes it.

After an upgrade, the app reads up to 30 days of Home Assistant's long-term statistics for each reading, so a reading that stopped before the upgrade can be caught on day one. ZHA devices always learn from scratch. Without statistics it learns from scratch, so nothing alerts in the first days. `stuck_measurement_days` (default 5) and `stuck_measurement_enabled` are on the [Configuration](Configuration.md#thresholds) page.

### Impossible reading

The device reported a value that can't be real: a temperature far outside your limits, a humidity or battery level below 0 or above 100 %, or humidity stuck at exactly 0 or 100 %. The problem shows the value, how many times in 24 hours, and the range of its other readings. It's often a failing battery or a bad contact. Battery values outside 0 to 100 % are never stored and never count towards battery estimates.

### Sensors that disagree

Two devices in the same Home Assistant area that both report temperature are compared hour by hour over the last 14 days. A draught, sunlight or a radiator moves the gap between them around through the day. A gap that stays the same size is an offset in one of the sensors.

The row appears on the device that reads higher, for example "Reads 1.4 °C above Sim TRV Lounge. Steady for 14 days, so it is an offset, not a draught." It needs:

- a mean gap of at least 1.0 °C (5 % for humidity),
- a gap that barely moves: a standard deviation under 0.4 °C (2 % for humidity),
- at least 7 days of history, with 72 or more hours in which both devices reported, the latest within 2 days.

Shepherd keeps one average an hour per device for 14 days for this, so the first rows can appear a week after you install it. A thermostat's `local_temperature` counts as its temperature. Devices without an area are not compared.

Two buttons:

- **Set calibration to −1.4** sends the correction to Zigbee2MQTT as the device's `temperature_calibration` option (`humidity_calibration` for humidity). The number on the button is what the option ends up as: the correction is added to any calibration already set, so a device at +0.5 that reads 1.4 °C high gets −0.9. When the device that reads high has no such option but the other one has, the other one is raised instead. After the change both devices start a fresh history, so the pair is compared again from new readings. The button is hidden when neither device has the option, which includes every ZHA, Matter and Wi-Fi device: correct those in their own integration.
- **Not a problem** hides that pair for good, for two sensors that are meant to differ (one by a window, one on an outside wall).

With three or more sensors in an area, a device appears in one row at a time, the largest gap first. The check only shows on the Health tab unless you set it to **Show and notify** on **Settings → Checks**.


### Weak signal and signal dropping

The device is too far from its router, or something has changed nearby. The [network map](Network-Map.md#advice) suggests a better router where it can. You can [move the device](Pairing-and-Moving-Devices.md) to it, or add a mains-powered Zigbee plug closer by.

Link quality is only an estimate. A device that answered at least 10 commands in the last 24 hours, missed none and has a typical reply of 300 ms or less gets no Weak signal warning, whatever its link quality: it clearly gets through. A sensor that's never sent commands, or a device that misses one, is still checked on link quality alone.

### Link quality stuck

The device has probably stopped measuring its link quality and keeps sending the last value. Until the value changes, Weak signal and Signal dropping can't be trusted for it. Power-cycling or re-pairing the device usually brings it back. Devices that always report one fixed value aren't flagged.

A steady value alone is no problem, so these aren't flagged either:

- A device that reads 255, the top of the scale. Close to the coordinator or a router that is normal.
- A device that still sends news: a door that opened, a new temperature or any other reading that changed in the last two days.

### Never identified

The interview didn't finish. Remove the device and pair it again, close to the coordinator or a router. **Pair again** on the problem opens the pairing helper.

**Next release:** Choose **Interview again** first; wake a battery device by pressing a button on it. Pair it again only if that fails.

### Firmware update

Install it from **Upkeep → Updates**, or let the overnight run do it. See [Firmware updates](Firmware-Updates.md).

### Possible replacement

Choose **Link** if the new device really does replace the removed one. Otherwise **Ignore** it.

### Network offline

Every device on that network is unreachable. Check the Zigbee2MQTT app is running and the coordinator has power and, for a network coordinator, a network connection. The alert clears itself when the network comes back.

### Expected outage

Some setups take the network down on a schedule: a nightly Zigbee2MQTT restart, a backup that stops it, a router that reboots at 03:00. When a network has gone offline for under two hours, starting within the same 90 minutes of the day, on at least 4 of the last 7 days, an outage that begins in that window is an expected one.

An expected outage still shows on Health, as **Expected outage** with its usual time and length, but sends no alert. If it runs on more than 30 minutes past the end of that window, it becomes a normal **Network offline** alert. An outage at any other time of day alerts as usual.

Nothing is set by hand, and it stops applying within a week of the schedule stopping. Turn off **Settings → Checks → Expected outages** (`expected_outages`) to be alerted every time.

### Pairing left open

While pairing is open, any nearby Zigbee device can join your network. If you're not pairing anything, choose **Close now** on the problem. The detail says who opened it (the Zigbee2MQTT frontend, or Home Assistant or an automation), whether it's open only through one device, and when it closes by itself.

The check sends an alert by default. Turn it off on **Settings → Checks** if you don't want it.

### Keeps dropping out

A device that keeps dropping out usually has a weak or unstable link, a failing power supply, or a router nearby that keeps restarting. Check its signal on the [network map](Network-Map.md), and check whether the router it uses is flapping too.

### Chatty device

A device sending hundreds of messages an hour slows the whole mesh. Raise its reporting interval, or set `debounce` or `throttle` for it in Zigbee2MQTT. If it's only chattier than usual, something changed: a stuck sensor, a reporting setting, or an automation sending it commands in a loop.

### Battery draining fast

The problem names the router the device connects through and its link quality. A weak link makes the device keep retrying, which drains the battery. Move it to a closer router, or check for a sensor stuck reporting.

A device in a cold place loses battery level without anything being wrong. When the device's own temperature averaged under 10 °C over the last week, the problem says that the cold may be why. The level comes back when it warms up. Turn this off with **Settings → Batteries → Name the cold as a cause** (`battery_cold_cause`).

### Binding lost

A switch or remote that stopped controlling its light has usually lost its binding. Choose **Restore** to re-create it. That works for bindings to another device, to a group, or to the coordinator (re-created with a reconfigure). If the device runs on battery, press a button on it just before you confirm. You can also restore one binding at a time from the device's bindings list; see [Restoring lost bindings](Devices-and-History.md#restoring-lost-bindings). If you removed it on purpose, choose **It was intended** to dismiss it. Bindings you remove with Zigbee2MQTT's Unbind are logged but never flagged.

### Bound to a removed device

When you remove a device from Zigbee2MQTT, the switches and remotes bound to it keep those bindings. Zigbee2MQTT stops listing them, so they don't show as lost, but they take slots in the device's binding table (often only 8 to 16) and send commands to nobody. **Clear** removes them from the device. For a battery device, press a button on it just before you confirm. Pairing the removed device again? Leave them: they work again once it's back, and the problem clears by itself. Clearing needs Zigbee2MQTT 2.7 or newer.

### Single point of failure

Other routers reach the coordinator only through this one. If it loses power, they and the battery devices behind them have to find another way in. A router placed between them and the rest of the mesh gives them a second path. **Map** on the problem opens the network map, where the same advice is listed. See [Advice](Network-Map.md#advice).

### Ghost router

A router you removed from Zigbee2MQTT keeps relaying for as long as it has power. Your other devices still list it as a neighbour and may send messages through it, but nothing watches it any more: if it fails or is unplugged later, the devices behind it drop off with no warning.

After each routing scan, Shepherd looks for addresses in the scan that are not in your device list and are not the coordinator. One that shows in 2 scans in a row is reported, so a device you removed a few minutes ago isn't flagged while its neighbours still remember it. When Shepherd's history knows the address, the problem names the device and the day it was removed. Otherwise it says Shepherd has never seen the address on your network: a router paired to an earlier setup, or one that joined and was never listed.

**Which devices** lists the devices that reported it as a neighbour, which tells you roughly where it is. Then unplug it, or choose **Pair it again** to open the [pairing helper](Pairing-and-Moving-Devices.md) and bring it back into the list. The problem clears when a later scan no longer shows the address, or as soon as it joins again.

An address that only one device lists, and only as its child, is left out: that is usually a removed battery device its old router hasn't forgotten yet, and it relays nothing. So is a router that every device lists with a link quality of 0: that is usually an old entry for a router with no power. With ZHA, **Pair it again** isn't offered; add the device from Home Assistant.

A router you moved to a Zigbee network Shepherd doesn't read, such as a deCONZ gateway, can be reported too while your devices still hold an old entry for it. It no longer relays for this network, so leave it plugged in and don't pair it again. If it stays on the list after a few scans, choose **Ignore**.

If you know about a router and want it off the list, **Snooze 7 days** and **Ignore** in the ⋮ menu hide that one router. Others are still reported. See [Ignoring a problem](#ignoring-a-problem).

### Changes router often

A battery device that keeps switching router usually has no single good link. **History** on the problem opens the device's **Timeline**, which lists its router in each scan and the one with the best link. A mains-powered router close to it gives it one steady route, or [move it](Pairing-and-Moving-Devices.md) to the router with the best link.

### Router getting slower

The router takes much longer to answer than it used to. That's often a failing plug or too many devices on one router. Check the router's nightly reply times in its **Trends** card. Power-cycle it, or move some devices to another router.

### Coordinator backup

Without a current `coordinator_backup.json`, a replacement coordinator can't take over the network and every device has to be re-paired. Zigbee2MQTT writes the file itself and normally refreshes it at least daily, so an old one means writing it is failing: check the Zigbee2MQTT log. A backup for a different channel or PAN ID is left over from an older network. Restarting Zigbee2MQTT writes a fresh one. **How to back up** on the problem opens **Network → Coordinator**.

With ZHA the app reads the backups ZHA makes itself, normally one a day. If there is none, or the newest is over 3 days old, check that ZHA is running and look for backup errors in Home Assistant's log. With [Allow changes to ZHA](ZHA-and-Matter.md#allow-changes-to-zha) on, **Back up now** makes one.

### Coordinator running hot

Some coordinators report their own temperature to Home Assistant. Network coordinators such as the SMLIGHT SLZB-06 do it through the SMLIGHT integration, and some USB or ESPHome-based ones have a temperature sensor too. When Shepherd knows that sensor, **Network → Coordinator** shows **Temperature**, and **Radio chip temperature** when the coordinator has a second sensor, with a **Hot** mark at or above the limit. A network without a known sensor shows nothing about temperature.

- **SMLIGHT coordinators are found by themselves.** Shepherd matches the address Zigbee2MQTT connects to (`tcp://<address>:6638`) with the SMLIGHT device's address in Home Assistant. With exactly one SMLIGHT device and one Zigbee network it uses that device without matching.
- **Any other coordinator:** open **More details** on the network's card, choose **Choose a sensor** under **Coordinator temperature sensor**, pick the Home Assistant temperature sensor and save. **Automatic** goes back to finding it. A sensor you pick always wins.

Shepherd reads the sensor every 5 minutes and keeps the lowest and highest reading of each hour for 7 days. When every reading has been at or above the limit for 3 hours, the card says for how long ("Above 70 °C for 3 hours") and the **Coordinator running hot** check fires. The hour in which the temperature first crossed the limit doesn't count, so it can take up to 4 hours. A sensor in °F is shown in °F and compared in °C.

Heat shortens a coordinator's life and can make the radio unstable. Give it some air: move it away from other warm equipment, out of a closed cabinet, or off the top of a router. Set the limit in **Settings → Limits → Coordinator hot at** (40 to 100 °C). Like most checks it shows in the app only; set it to **Show and notify** on **Settings → Checks** if you want an alert.

### Adapter health

**Next release:** this section describes something that comes in version 4.6.0.

A network adapter such as the SMLIGHT SLZB-06 is a small computer of its own: it can restart, lose its network cable or get new firmware, and each of those takes the Zigbee network down for a moment. With the adapter in Home Assistant (the SMLIGHT integration), **Network → Coordinator** shows an **Adapter** block with its model, firmware and waiting update, how long it has been running, and whether it is connected by Ethernet or Wi-Fi. Shepherd finds the adapter the same way as for its [temperature](#coordinator-running-hot), and never contacts it itself.

**Why this network dropped**, under **More details**, gives the cause of each drop of the last 30 days:

| Cause | What it means |
| --- | --- |
| Adapter firmware updated | The adapter restarted for new firmware of its own. |
| Adapter restarted | The adapter restarted for another reason. Once in a while is harmless. If it keeps happening, check its power supply and cable first. |
| Zigbee2MQTT updated, Coordinator firmware updated | A new version was running when the network came back. |
| Connection lost, adapter kept running | The adapter was fine, but Zigbee2MQTT's connection to it was made again. Look at the network cable, the switch and Zigbee2MQTT's log. Restarting Zigbee2MQTT yourself looks the same. |
| Adapter not involved | The connection to the adapter never broke. Zigbee2MQTT probably lost the MQTT broker. |
| Cause not known | There was no reading from the adapter that could tell. Drops from before this version stay like this. |

Restarts and firmware updates are also in **Activity**, and the network's **online** line there names the cause.

- **Enable the uptime sensors.** Home Assistant adds **Core uptime** and **Zigbee uptime** switched off. Open the adapter's device page in Home Assistant and enable both. Until then the card says that Shepherd can't tell why the network drops.
- **The cause comes later than the drop.** Home Assistant reads the adapter every 5 minutes and Shepherd reads Home Assistant every 5 minutes, so it takes some minutes, 15 at most. A firmware update started on the adapter's own page can take a day to be seen: until then the drop says **Adapter restarted**.
- **The warnings** show in the app only. Set them to **Show and notify** on **Settings → Checks** if you want an alert. With ZHA, lost connections are not counted, because every restart of Home Assistant would look like one.

### Zigbee2MQTT memory climbing

Zigbee2MQTT's memory keeps growing, which usually ends in a crash. Restarting Zigbee2MQTT frees it. If it keeps climbing, check its log for an extension or converter that leaks. **Network → Coordinator → More details** shows its memory over the last 14 days.

The check uses the `bridge/health` messages Zigbee2MQTT 2.5 and newer sends, every 10 minutes by default (its `health.interval` setting).

### Router the adapter forgot

**Next release:** this section describes something that comes in version 4.6.0.

Adapters with a Texas Instruments chip (CC2652, CC1352 and the like) keep a list of the routers that joined them. A router can be missing from it, for example after the adapter was swapped or its backup restored. It may work for months, or messages through it may get lost. Pair it again without removing it first: its name, settings and history stay.

Shepherd asks for the list once a week, and **Network → Coordinator → More details → Check now** asks at once. It only reads. Other adapters keep no such list, so the check isn't there for them. **Dismiss** hides the problem until a different router goes missing.

### Added code after an update

**Next release:** this section describes something that comes in version 4.6.0.

You added converters or extensions to Zigbee2MQTT, and Zigbee2MQTT was updated. Code written for the old version can stop working with the new one, and a device that needed a converter may be supported by now. See whether the devices it is for still work, then look in Zigbee2MQTT whether you can remove it. **Network → Coordinator → More details** lists the files and the devices that use one. Shepherd reads the names only, never the code.

The problem goes away after 14 days, or when you dismiss it, and comes back with the next update.

### Thread network split

Your Matter devices are on more than one Thread network. Each border router maker tends to start its own network, and devices on different Thread networks can't route for each other. Move the border routers onto one network: in Home Assistant, **Settings → Devices & services → Thread** shows the networks and which one is preferred. **Network → Thread** lists which device is on which network. See [Thread](Thread.md).

### Thread mesh in pieces

The links the Matter server reports for one Thread network fall into groups that don't reach each other. Devices in a group with no border router can't get to Home Assistant until something joins the groups up, usually a Thread router (a mains-powered Matter plug or bulb) placed between them. Thread rejoins the pieces by itself once a link exists. The Matter server's reports can be out of date, so if the devices work, wait for the next report before moving anything. **Network → Thread** shows the same note.

### One border router

A Thread network with Matter devices has a single border router, so there is one way out. If that border router loses power or its network connection, none of the devices can be reached. A second border router on the same Thread network removes the risk. The check only runs when Home Assistant's Thread integration lists the border routers.

### Doesn't follow its group

**Next release:** this section describes something that comes in version 4.6.0.

A device missed at least 3 of the last 10 commands to a group that has [Check that everyone follows](#check-that-everyone-follows) on. First use **Ask the devices** on **Network → Groups**: it may have forgotten the group, and **Add again** settles that. If it knows the group, it doesn't hear the command. A group command is sent once and nobody confirms it, so a weak link shows here first: look at its signal and at the routers near it. **Dismiss** hides the problem until another member starts to miss commands.

### Group members offline

A light or plug in a group is offline, so the group won't switch it. Check the members listed in the problem, the same way as an [offline](#offline) device. **Network → Groups** shows every member.

A member whose Offline check you ignored is left out of the count and the names, so a light that is switched off at the wall every day doesn't keep the problem open. If no other member is offline, there is no problem. **Network → Groups** still shows that member as offline. To hide the problem for one whole group, use **Snooze 7 days** or **Ignore** in the row's ⋮ menu (see [Ignoring a problem](#ignoring-a-problem)).

### Daily signal dip

![Network → Radio: the Zigbee channel between two Wi-Fi channels, link quality by hour with a dip in the evening, and the daily signal dip note](../images/radio.png)

Something switches on at the same time most days and drowns out the Zigbee signal: busy Wi-Fi on an overlapping channel, a microwave, or a USB 3 device near the coordinator. The detail says when it happens. **Network → Radio** shows the hourly chart once a network has a week of link quality from at least 3 devices. See [Radio channels](Network-Map.md#radio-channels).

**Likely cause.** Under the problem, Shepherd says what the devices that dip have in common. It is a pointer to where to look, never proof, so it says "Likely" or "Possibly":

- **One router.** At least 60 % of the devices that dip route through the same router in the latest routing scan. Look at that router and what is near it. Devices that talk straight to the coordinator don't count here.
- **One area.** At least 60 % of the devices that dip are in the same Home Assistant area. Look for something in that room.
- **Wi-Fi overlap.** Your Zigbee channel overlaps a Wi-Fi channel you listed in **Network → Radio**. Next to a router or an area this is only something that may add to it. It leads only when no router or area stands out.
- **Nothing stands out.** The devices share no router or area and no listed Wi-Fi channel overlaps. Shepherd says so.

"Likely" needs at least 3 devices and 80 % of those that dip. Anything less is "Possibly". The last line gives the hours of the dip. The same time every day points at something that runs on a schedule or a routine; Shepherd does not guess what.

**See the N devices** lists the devices that dip, each with its area and router. Press one to open it. A router is known only after a routing scan, and an area only when the device has one in Home Assistant.

**Mark something** in the interference log on the same page notes when a microwave ran or an access point was added, so you can compare it with the signal. See [Interference log](Network-Map.md#interference-log).

![Mark something: what happened, whether it lasts a while or stays, and its start and end](../images/interference-add.png)

### Zigbee channel overlaps Wi-Fi

Your Zigbee network shares its part of the 2.4 GHz band with one of your Wi-Fi channels. That is common and often fine. If devices drop out, busy Wi-Fi may be why. The detail lists the Zigbee channels that are clear of all your Wi-Fi channels. Moving your Wi-Fi is usually easier than moving Zigbee. **How to change** explains both. **Snooze** hides the problem for 7 days. See [Zigbee channel and Wi-Fi](Network-Map.md#zigbee-channel-and-wi-fi).

If you do move Zigbee, **Network → Radio → Plan a channel change** shows which devices may not follow, then who came back. See [Changing the channel or the coordinator](Network-Map.md#changing-the-channel-or-the-coordinator).

![Change the Zigbee channel: channels clear of your Wi-Fi, the state of the coordinator backup and the devices to keep an eye on](../images/channel-change.png)

### Slow to respond

Commands to the device take longer than they should, or longer than they used to. That's usually a weaker link or a busy router on the way. Check its signal and router on the [network map](Network-Map.md), and its **Commands** chart in the device's **Readings and reporting** card. A reply is the device's next state message showing what was asked.

### Misses commands

A light or plug that ignores one command in five usually has a weak link, or a router on the way that drops messages. Check its signal on the [network map](Network-Map.md), [move it](Pairing-and-Moving-Devices.md) to a better router, or add a router closer by. The device's **Commands** section lists its missed commands for the last 7 days. For a thermostat fed an external temperature (`external_temperature_input`), the reply is the device reporting that temperature as its own `local_temperature`; a value it already shows can't be checked, so that command isn't counted.

### Reporting settings

**Review settings** on the problem opens the device's **Reporting** section, with each setting that needs a change and the recommended values. **Use recommended** sends the fix to Zigbee2MQTT after you confirm. For a battery device, press its button just before you confirm. See [Reporting](Devices-and-History.md#reporting).

### Not like itself

Shepherd learns each device's own normal from the history it already keeps and tells you when the device moves sharply away from it and stays there. It looks at three things:

- **Messages.** Every one of the last 6 full hours had at least 4 times the device's usual hourly rate (the median day of the last 14), at least 30 messages an hour, and more than its busiest 6 hours before. Example: "Sending 9 times its usual messages. Usually 40 an hour, 365 an hour for the last 9 h."
- **Battery.** Over the last 7 full days the battery fell at least 8% and at least 4 times faster than over the weeks before (up to 60 days, since the last battery change). One low reading does not count, and neither does today's level, which still moves up and down. Change the 8% in **Settings → Thresholds** (`odd_battery_drop`); `0` turns this part off.
- **Signal.** Link quality stepped down by at least 30% (and 20 points) and every hourly reading has stayed below the old level for 24 hours or more. A short dip is not reported.

Nothing shows until the device has 7 days of history from before the change. If the new behaviour goes on for about a week, it becomes the device's normal and the message and signal rows clear on their own.

The check never repeats another one. When [Chatty device](#chatty-device), [Battery draining fast](#battery-draining-fast), or [Weak signal or Signal dropping](#weak-signal-and-signal-dropping) already reports the same device, this check stays quiet for that measure. A device shows one row: messages first, then battery, then signal.

What to do: open the device and look at **Trends** (or **Battery**) for when the change began, then check what happened then: a firmware update, a changed reporting setting, an automation sending commands in a loop, or something moved or unplugged near it. It shows on Health only; switch its notification on in **Settings → Checks** if you want an alert.

### Sends different data

After a firmware update or a converter change, the device renamed or dropped a value, and an automation or script still uses that value's entity. **History** on the problem opens the device's **Timeline**, which shows the values that are new and gone. Update the automation or script to use the new entity.

### Naming

The device still has the name it joined with, or a name that doesn't follow your pattern. **Rename to pattern** in the **Elsewhere** card lists each device with its suggested name. Untick any you want to keep, then confirm. They're renamed one at a time, in Home Assistant too. See [Pairing and moving devices](Pairing-and-Moving-Devices.md).

### Open longer than usual

Shepherd learns how long each door or window stays open from its contact sensor, for the night, morning, afternoon and evening apart. The usual time is what the longest opening of the day stays under on most days. It says nothing until it has seen 20 openings on 7 different days, and a part of the day with too few openings of its own uses the usual time of the whole day.

The line shows when the door has been open for at least 3 times its usual time, and never before 30 minutes. It clears within a minute of the sensor reporting closed. A door that is often left open for 4 hours or more is not checked.

Only what the sensor really sent counts. After a restart of Shepherd, a lost MQTT connection or the sensor being offline, the time open starts again at its next message, and that opening is not learned from. An offline or silent sensor is never listed. Turn on `last_seen` in Zigbee2MQTT, so messages it repeats after a Home Assistant restart can be told from new ones.

The device page shows what was learned under **Time open** in the **When it alerts** card. If a door has a new habit, ignore the line on that device for a while: the last 45 days count, so the usual time follows.

This check doesn't notify unless you turn that on. It is no alarm: use a Home Assistant automation for a door that must never be open.

### Motion sensor not seeing right

A motion sensor can go blind and still look healthy: it keeps sending its battery level and link quality. Shepherd compares each motion and presence sensor with the others in its area. When another motion sensor sees somebody, a door contact opens or closes, or a button is pressed, the sensor should see motion within 15 minutes, before or after. How often it does is learned for the night, morning, afternoon and evening apart. It says nothing until it has seen 20 such times on 7 different days.

- **Doesn't see motion any more**: it missed at least 6 of these times in a row, over more than a day, and more than twice as many as it ever missed in a row before. The less often it usually sees motion, the more misses it takes. Check that nothing blocks its view and that it still points the right way, then take the battery out for a minute.
- **Always sees motion**: it has reported motion for 24 hours without a break, nothing else in its area noticed anybody in that time, and it used to clear within 4 hours. Look for a fan, a heater or a curtain moving in front of it, or lower its sensitivity.

An empty room or a holiday can't trigger the first one: without anybody in the area there is nothing to miss. At most one time an hour counts, and only when a third device somewhere in the home noticed somebody in the 3 hours before it, so one rattling door contact in an empty house doesn't count either. Lights and switches are never counted, because an automation may have switched them. Messages Zigbee2MQTT repeats don't count, and neither does what happened while the sensor couldn't be heard. Turn on `last_seen` in Zigbee2MQTT, so repeated messages can be told from new ones.

The device page shows what was learned, and which devices it is compared with, under **Seeing motion** in the **When it alerts** card. It also says when a sensor can't be checked: it has no area in Home Assistant, nothing else in its area notices people, or it often sees nothing when the others do because it looks at another spot. That is no problem and isn't listed. Moving a sensor to another area starts the learning again.

The line goes away at the next motion. This check doesn't notify unless you turn that on. ZHA devices aren't checked.

### Freezer or fridge too warm

Only for sensors you [marked as being in a freezer or fridge](Devices-and-History.md#freezer-or-fridge). The row says which of these it is:

- **Too warm**: above its limit for at least 2 hours. The limit is -12 °C (10 °F) for a freezer and 8 °C (46 °F) for a fridge until you set your own. Check that the door is shut and the appliance is running.
- **Warmer than usual**: under the limit, but for at least 4 hours at least 3 °C above its own normal in a freezer, 2 °C in a fridge. An appliance whose temperature swings a lot needs a bigger step. A door that isn't quite closed often starts like this. So does a big load of warm food, which clears by itself.
- **Slowly getting warmer**: its typical temperature rose step by step over two weeks, by 2 °C or more in a freezer and 1.5 °C in a fridge. Look for ice on the back wall, a dusty condenser or a worn door seal. A single jump, such as a thermostat you turned, isn't shown.
- **Not being watched**: no temperature for more than 6 hours. The freezer may be fine, but Shepherd can't tell. A metal door weakens the signal and cold drains a battery, so check both. Not shown when the device is already listed as offline or not heard from.

Shepherd works with one average an hour, so these can take an hour longer to show than the times above. A defrost or an open door for a few minutes doesn't trigger them. A setting you change for good becomes the new normal after about a week.

It only watches the temperature the sensor reports. It can't tell you whether food is still good.

### Appliance not running as usual

Only for outlets where you set [what is plugged in](Devices-and-History.md#what-is-plugged-in). Everything is compared with what that appliance normally does, never with a fixed number of watts. The row says which of these it is:

- **Doesn't stop**: a fridge or freezer that has run for at least 24 hours without a break, a pump, washing machine, dishwasher or dryer for at least 6, and at least 3 times its usual longest run. For a fridge, check the door and its seal, the back wall for ice and the condenser for dust. A warning for a fridge, freezer or pump, otherwise info. A fridge that has always run without a break isn't flagged for it.
- **Has stopped**: no real power for at least 6 hours (2 for something always on) and at least 3 times its usual longest pause, while the outlet is on. For fridges, freezers, pumps and things that are always on. Check the appliance's own switch, its plug and its thermostat. Info for a pump, which may have nothing to do; otherwise a warning.
- **Uses more than usual**: on both of the last two days at least half as much again as normal, at least 5 W more, and more than it usually varies. For a heater or something else only the power while running counts, since how long it runs follows the weather or you. For a washing machine, dishwasher or dryer, each of the last 3 runs. Always info: a hot week, a fuller fridge or a hotter programme can do it too.

A change that stays becomes the new normal by itself, after 28 days at most. An appliance that stopped for good isn't listed any more after about three weeks.

Nothing is checked while the outlet is switched off, while no message came in for 2 hours, or when the meter itself has the [Measurement stuck](#measurement-stuck) problem. This check doesn't notify unless you turn that on.

It only sees the power a plug reports. Don't rely on it to keep food or a cellar safe: use a temperature or leak sensor for that.

### Maintenance overdue

![Upkeep → Maintenance: one overdue alarm test and three jobs due soon, each with Mark done](../images/maintenance.png)

A job you set on the device, such as testing a smoke alarm, is due. Do it, then choose **Mark done** under **Upkeep → Maintenance** or on the device's **Notes** tab. See [Maintenance tasks](Devices-and-History.md#maintenance-tasks).

### Warranty ending

The device's warranty runs out within 30 days. If it's been unreliable, now is the time to claim. **Upkeep → Maintenance** lists the warranties.

### Runs firmware you noted

You wrote a note against the firmware version this device runs, for example that it drains batteries. The noted version is held back from **Update all** and the overnight window. See [Firmware updates](Firmware-Updates.md).

### Stale retained messages

The broker is holding messages that belong to no current device. **Review** opens **Network → Broker**, where you can clear them. Clearing deletes the message from the broker; nothing is sent to the device.

### Retained command

A `/set` command is retained on the broker, so a light switches back on or a valve opens by itself every time the broker or Zigbee2MQTT restarts. It's usually an automation or Node-RED flow that publishes with retain on: fix that first. **Clear** deletes the retained message from the broker.

### Availability and messages disagree

Zigbee2MQTT's availability for the device contradicts its messages. That's usually a stale retained `<name>/availability` topic on the broker, for example one left from when availability was turned on. While the device keeps talking, the Offline check stays quiet for it and this shows instead. Delete the retained topic (in MQTT Explorer, for example), and the tracker forgets the stale state.

### Rated poorly by others

Other users rate this model **Avoid**. Nothing is wrong with your device yet, but keep an eye on it, and look at the reasons on its **Community** tab before buying more. The check never notifies unless you turn that on.

### Worse since the upgrade

The week since a Zigbee2MQTT or coordinator firmware upgrade looks clearly worse than the week before. The detail lists what changed. **Network → Coordinator → More details** shows the before and after numbers. If devices keep dropping, check the release notes for the version and consider going back to the one before. See [Effect of an upgrade](#effect-of-an-upgrade).

**Dismiss** removes the warning for this upgrade for good. It comes back only if a later upgrade also makes the network worse. The before and after numbers stay on the Coordinator page.

### Rebooting a lot

The device keeps restarting. The usual causes are a weak power supply (a cheap USB adapter, a long thin cable) or a weak Wi-Fi signal that makes the firmware reset itself. Check the device's **Connection** card for its signal, and try another power supply. See [Wi-Fi and Bluetooth devices](Wi-Fi-and-Bluetooth.md#restarts).

### Reconnecting a lot

The device keeps dropping off Wi-Fi and joining again, without restarting. A weak signal, a mesh extender or roaming between access points is usually why. Move the device or the access point, or lock the device to one access point in your router.

### Dropping commands

The Z-Wave controller sent commands to the node and got no acknowledgement for too many of them. Look at the node's route and signal on **Network → Signal**. A repeater (any mains Z-Wave device) between the node and the controller usually helps. The figure counts since Z-Wave JS last started. See [Z-Wave](Z-Wave.md).

### Bluetooth receiver offline

A Bluetooth adapter or an ESPHome or Shelly Bluetooth proxy has stopped. The devices only it was hearing go quiet with it. Check the proxy's power and Wi-Fi. See [Wi-Fi and Bluetooth devices](Wi-Fi-and-Bluetooth.md#bluetooth-beta).

### Receiver out of connections

A receiver has used every connection slot it has for an hour. Devices that need a connection, rather than only sending adverts, may fail to update. Add another proxy near them, or move some devices to another receiver.

### Heard by one receiver only

The device depends on one receiver that is already busy. If that receiver stops, the device goes quiet. Add a proxy that can hear it, or move the device closer to another receiver.

## Checks you start yourself

These are on **Upkeep → Maintenance**.

### Before a holiday

**Holiday check** lists what could fail while you are away. See [Holiday check](Devices-and-History.md#holiday-check).

![The Holiday check result: safety sensors to test, devices to fix before you leave and what is worth a look](../images/holiday-check.png)

### Smoke, gas and leak sensors

**Safety tests** checks that a sensor's signal gets through to Shepherd. It can't tell whether the sensor detects smoke, gas or water. See [Safety tests](Devices-and-History.md#safety-tests).

![The Safety tests card: two smoke alarms and two leak sensors, one test overdue](../images/safety-tests.png)

### What comes on after a power cut

**After a power cut** shows which lights and switches come on when the power is back. See [After a power cut](Devices-and-History.md#after-a-power-cut).

![The After a power cut card: 7 of 12 lights and switches come on, the others go back to what they were](../images/power-cut.png)

## Ignoring a problem

The ⋮ menu on a problem has two ways to stop flagging it for that device:

- **Snooze 7 days** hides it for a week. It comes back if it's still wrong. The message that confirms it has an **Undo** button for a few seconds, and so does **Ignore**.
- **Ignore** asks for how long: 1 day, 7 days, 30 days or forever.

Other devices and other checks aren't affected. **Settings → Ignored alerts** lists everything you've ignored, with a button to stop ignoring each one. A device's **Readings and reporting** card lists its own ignored checks, each with **Stop ignoring**.

A [ghost router](#ghost-router) is in no device list, so on its row **Snooze 7 days** and **Ignore** apply to that one router. It is listed in **Settings → Ignored alerts** under its old name, or its address when Shepherd has no name for it.

A [group with members offline](#group-members-offline) works the same way: **Snooze 7 days** and **Ignore** on its row apply to that one group, and other groups are still checked. It is listed in **Settings → Ignored alerts** under the group's name. If you delete the group in Zigbee2MQTT while Shepherd is running, its entry goes too.

## Who is dealing with it

In a house with more than one person, a problem can carry a name, so nobody wonders whether someone is already on it.

- **Give to…** on a problem (in its ⋮ menu) asks for a name and, if you want one, a reminder: tomorrow, in 3 days or in a week.
- The row then shows **Sam is on it**, and **reminder on Monday** when a reminder is set.
- **Change who has it** picks another person or reminder. **Done: clear the name** takes the name off.

Giving a problem to someone doesn't hide it, snooze it or stop its alerts. Clearing the name doesn't either.

Names are typed, not picked from Home Assistant's users: Shepherd can't tell who is looking at the sidebar, so it doesn't guess. It keeps up to 12 names (30 characters each) and offers them next time; the × next to a name takes it off that list to make room. Nobody is told they were given a problem.

When the reminder day arrives and the problem is still open, the pill turns amber and reads **Sam, since Tuesday: reminder due**. If the [daily summary](Alerts-and-Notifications.md#daily-summary) is on, the problem is listed in it once, under **Waiting on someone**. No separate alert is sent.

A name stays with its problem while the problem comes and goes. It is dropped 24 hours after the problem last cleared. Names and reminders are part of the [backup](Backup-and-Data.md). Up to 200 problems can have a name at once.

Problems folded under **+N more** on a row can't be given out from there yet; the first problem of the row can.

## Network tab sections

Network-wide details are on the **Network** tab, and the automations lists are on **Upkeep → Maintenance**. Health's **Elsewhere** card links to the sections that have something to show.

### Coordinators

![Network → Coordinator with the details open: versions, outages, backup copies, connection, memory and Zigbee2MQTT settings changes](../images/coordinators.png)

**Network → Coordinator** shows five facts for each network: the Zigbee2MQTT version, the coordinator type and firmware, outages and restarts in the last 7 days, **Leaves this week**, and the coordinator backup's age and device count. A coordinator with a temperature sensor in Home Assistant also shows its **Temperature** there; see [Coordinator running hot](#coordinator-running-hot). **Next release:** an SMLIGHT network adapter has a block of its own, with its firmware, running time and connection, and why the network dropped; see [Adapter health](#adapter-health).

**More details** opens the rest:

- **Connection**: how Zigbee2MQTT reaches the coordinator, **Network (TCP)**, **mDNS** or **USB serial**, with the address or port;
- **Channel / PAN ID**, **Running for**, **Memory**, **MQTT messages since start** and **Last outage**;
- **Adapter driver**, **Coordinator IEEE**, **Extended PAN ID**, **Zigbee libraries** (herdsman and converters versions), **Serial settings**, **Log level**, **MQTT server** and **Frontend**;
- **Memory, last 14 days**, a bar chart of Zigbee2MQTT's own memory use.

A network that is offline, or has a [Zigbee2MQTT memory climbing](#zigbee2mqtt-memory-climbing) problem, opens with the details already showing.

Memory, MQTT traffic and the memory chart come from the `bridge/health` messages that Zigbee2MQTT 2.5 and newer sends. With an older version, or before the first message, the section says there's no health data yet.

More details also shows the [effect of the latest upgrade](#effect-of-an-upgrade) and the [Zigbee2MQTT settings changes](#zigbee2mqtt-settings-changes). The same page keeps the last 10 copies of each network's coordinator backup, with what changed between them and a **Download** button.

**Swap the coordinator** helps when you get a new adapter: it says whether your devices can stay paired, then follows who came back. See [Changing the channel or the coordinator](Network-Map.md#changing-the-channel-or-the-coordinator).

![Swap the coordinator: choose the new adapter, the state of the backup and the devices to keep an eye on](../images/swap-coordinator.png)

#### What an update changes

**Next release:** this section describes something that comes in version 4.6.0.

**More details → What an update changes** reads Zigbee2MQTT's release notes for every version newer than yours and shows only what is about your home: notes to everyone, lines that name one of your models, and lines about your kind of adapter. If you load converters or extensions of your own, it says so, because an update can break those. Each line links to where it comes from, in English.

The notes are fetched from GitHub when you press the button, at most once an hour. The request says nothing about your home: the comparison is done by Shepherd. A newly supported device counts when its line names a model you already own. A line is only found when it names the model the way Zigbee2MQTT does, so a change that is described in general words is counted under the other changes. The full release notes are linked below the list.

**The card on Health.** While a newer Zigbee2MQTT is waiting, Health shows the same list without being asked: the devices it changes, marked **New** or **Fix**, then your adapter, with notes to everyone first.

![The card on Health for a waiting Zigbee2MQTT update: your own code, two device models with what is new or fixed, and the adapter](../images/z2m-update.png)

- It appears when Home Assistant offers the Zigbee2MQTT update, so you can install it right away. Skip the update in Home Assistant and the card goes too.
- It goes by itself as soon as Zigbee2MQTT runs the new version. With two networks, it stays for the one that isn't updated yet.
- **Hide until the next version** puts it away until a newer one is out. **Settings → Zigbee2MQTT updates → Show again** brings it back sooner.
- If Zigbee2MQTT runs somewhere else, such as in Docker, Home Assistant has no update to offer. Shepherd then looks on GitHub once a day.

**A notification too.** When the waiting update changes one of your devices or your adapter, Shepherd also sends a notification, in case you miss the card. It names up to five of the devices and opens Shepherd.

- It goes to the same places as your [alerts](Alerts-and-Notifications.md), once for each version. An update that changes nothing of yours sends none.
- During [quiet hours](Alerts-and-Notifications.md#quiet-hours) or a [pause](Alerts-and-Notifications.md#pause-alerts) it waits until they end.
- In Home Assistant's notification list it goes by itself once Zigbee2MQTT runs the new version, or when you hide the card.
- **Settings → Zigbee2MQTT updates → Notify me about it** turns it off.

**Looking back.** **Settings → Zigbee2MQTT updates** keeps the last update of each network, with its date. **Show the changes** lists what it changed for your devices, also long after the card is gone. The same section turns the card off. The same list is there as a [dashboard card](Integration-and-Card.md#zigbee2mqtt-update-card).

#### Changes made in Shepherd

**Next release:** this section describes something that comes in version 4.6.0.

**Network → Coordinator → Changes made in Shepherd** lists what you changed from Shepherd on a Zigbee2MQTT network: names, options, settings, bindings and groups, with what it was before. Only changes Zigbee2MQTT accepted are listed, the newest 200.

**Undo** puts back what it was before. Anything that was changed again since is left alone, and when nothing of a change is left the button is gone. An undo is a change too, so it has its own **Undo**. Some things don't come back:

- a deleted group returns with its name, number, members and settings, but without its scenes, which were deleted from the devices;
- a device you removed has to be paired again. See [what it had before](Pairing-and-Moving-Devices.md);
- a setting whose old value Shepherd never received, and settings of locks or ones that make a device do something;
- a scene you changed: scenes aren't in this list.

Changes made on Zigbee2MQTT's own page aren't listed. A snapshot finds those.

#### Setup snapshots

**Next release:** this section describes something that comes in version 4.6.0.

**Setup snapshots**, below it, keeps what your whole Zigbee2MQTT setup looks like: device names, options, bindings, the devices' own settings, groups with members and scenes, and Zigbee2MQTT's settings. Save one before a big change. Shepherd also saves one a week when something changed, and keeps the last 4 of those next to 10 of your own.

**Compare** shows what is different now, or in another snapshot. **Put back…** next to a device offers what differs for that device. It never takes a device out of a group or removes a binding that was added since. Groups and Zigbee2MQTT's own settings are only compared.

A setting a device had not reported yet when the snapshot was made is not compared. Passwords and keys are never in a snapshot, only whether they changed. The snapshots are in the app's data folder, so a Home Assistant backup of the app has them, and Shepherd's own backup file does not.

### Effect of an upgrade

When a network's Zigbee2MQTT version or coordinator firmware changes, the app records the upgrade and compares the week before it with the week after. **More details** shows the latest upgrade, the before and after numbers, and a short list of earlier upgrades. The last 20 upgrades per network are kept.

| Compared | Marked worse when |
| --- | --- |
| Devices going offline per day | Up by at least 1 a day and at least doubled |
| Average link quality | Down by at least 10 |
| Messages per hour | Down by at least 30 % and at least 10 an hour |
| Devices leaving per day | Up by at least 0.5 a day and at least doubled |
| Parent router changes per routing scan | Up by at least 2 per scan and at least 1.5 times |

The same rules the other way round mark a number better.

- Numbers appear once there's at least a day of data on both sides. Until the week is over, the section says how many days the "after" side has so far.
- The first hour after the upgrade is left out, because the restart itself drops devices for a moment.
- Two changes within an hour (firmware flashed, then Zigbee2MQTT updated) count as one upgrade.
- A number is left out when its data isn't there. Devices going offline needs availability on in Zigbee2MQTT; parent changes need 2 routing scans on each side.
- The "before" side only covers what the app saw. An app installed three days before an upgrade compares three days.

A clearly worse week raises [Worse since the upgrade](#worse-since-the-upgrade).

### Zigbee2MQTT settings changes

Changes to Zigbee2MQTT's own settings are listed on **Network → Coordinator → More details** under **Zigbee2MQTT settings changes**, with the old and new value, and written to the Activity page as "settings changed". Changes to one device's options in Zigbee2MQTT go in that device's logbook instead.

Passwords, the network key, the PAN ID and tokens are never stored or shown. A change to one of them shows as **Changed (value hidden)**. The last 200 changes are kept.

### Groups

**Network → Groups** lists every Zigbee2MQTT and ZHA group with how many of its members are online. ZHA groups always show their members, and can be [made and changed here](ZHA-and-Matter.md#groups-with-zha). A group with offline members shows each member, with the offline ones in red.

**Next release:** Zigbee2MQTT groups can be made and changed here too: see [Change Zigbee2MQTT groups](#change-zigbee2mqtt-groups). Every group then starts closed. Its row still says when members are offline or have left. Tap it to see the members.

A device that dropped out of a group but is still on the network (for example after it left and was re-paired) is shown for 30 days, until it's back in the group, or until the group is deleted. Leaving a group is only noticed while the app is running.

#### Change Zigbee2MQTT groups

**Next release:** this section describes something that comes in version 4.6.0.

![Network → Groups with one group open: On, Off and Set, its members, a scene, Check that everyone follows, Settings and Delete](../images/groups.png)

**New group** makes one. Give it a name and tick its members. A group number is optional: leave it empty and Zigbee2MQTT picks a free one. Tap a group to open it:

- **On**, **Off** and **Set…** control the whole group. **Set…** has brightness, white or a colour, and the transition time. Groups of blinds have **Open**, **Stop**, **Close** and a position. You only see what the members can do.
- **Change members** adds and removes devices. A device with several buttons or sockets is listed once for each, so you can add just one of them. The device itself has to answer, so an offline one fails and Shepherd names it. Wake a battery device first by pressing one of its buttons.
- **Scenes** lists the group's scenes. The play button starts one, the pencil changes it and the bin deletes it. **New scene** either saves the devices as they are now or lets you choose the values, for the whole group or for one member.
- **Settings** has the name, a description, the default transition, when the group counts as off, whether the group shows in Home Assistant, and under **Advanced** the MQTT settings. Changing when the group counts as off needs a restart of Zigbee2MQTT.
- **Delete** asks every member to leave first. If one doesn't answer, Shepherd says so and offers **Delete anyway**. That member may then still listen to the old group until it is reset or paired again.

![The New group window: a name, an optional number and the devices to tick](../images/group-new.png)

**Leave all groups**, on a device's page under **Bindings**, takes the device out of every group it is in.

Shepherd asks for a confirmation when a group has a lock, an alarm or a device you marked critical in it.

Devices don't answer a command sent to a group. From Zigbee2MQTT 2.15 Shepherd shows when Zigbee2MQTT couldn't send the command. With an older version it can only say that it asked. To know whether each device followed, turn on the check below.

#### Check that everyone follows

**Next release:** this section describes something that comes in version 4.6.0.

Zigbee2MQTT normally assumes that every member did what the group was told, and shows that as their state. Open a group and press **Turn on** under **Check that everyone follows** to have Shepherd look for itself. A few seconds after the group is switched on or off, by anyone, it asks each member whether it is on, and asks once more before it says that one didn't follow. The open group shows the last result and how often each member missed the last 10 checks. A member that missed 3 of them is listed on **Health** as [Doesn't follow its group](#doesnt-follow-its-group).

It is off for every group until you turn it on, because each check is a message to every member. A group is checked at most once a minute. Only switching on and off is checked, not a toggle, a colour or a scene. Devices on batteries, devices that are offline and a light that was switched by itself in the meantime are left out.

#### Groups from your rooms

**Next release:** this section describes something that comes in version 4.6.0.

**From rooms** lists the Home Assistant areas with two or more Zigbee2MQTT lights. For each you can make a group of all its lights, add the lights that an existing group of that room doesn't have yet, or leave it. Nothing is made until you press **Make groups**. Rooms that already have a group with exactly these lights are only named.

#### Ask the devices

**Next release:** this section describes something that comes in version 4.6.0.

Each device keeps its own list of the groups it is in, and that list decides what it listens to. It can differ from Zigbee2MQTT's list, for example after a reset or a failed change. **Ask the devices** asks every mains-powered device on the network which groups it remembers, and which scenes for them, and shows what differs:

![What the devices remember: one light has forgotten its group, with Add again](../images/group-ask.png)

| Row | What it means | What you can do |
|---|---|---|
| Has forgotten a group | Zigbee2MQTT lists it as a member, but the device doesn't follow the group. | **Add again** |
| Still follows a group, but isn't on its list | The device reacts to the group although Zigbee2MQTT doesn't show it there. | **Add to group** or **Take out** |
| Follows a group Zigbee2MQTT doesn't know | Left from an earlier network or group, or used by a remote that was paired straight to the lamp. | **Take out**, if no remote needs it |
| Has no scene | The group has the scene, but this device never stored it, so it stays as it is when the scene starts. | Set the device the way you want it in the scene, then press **Store** |

Asking changes nothing. Devices on batteries sleep and aren't asked. The result is kept until Shepherd restarts. It needs Zigbee2MQTT 2.7 or newer.

#### Out of step

When a group no longer matches the device list, an **Out of step** card appears above the groups, with a count such as "2 of 14 group members". It shows nothing when everything is in step. It is a view only: it is not a health check and sends no alerts.

Shepherd compares what Zigbee2MQTT already publishes. It sends nothing to your devices to find out, so battery devices are never woken for it.

| Row | What it means | What you can do |
|---|---|---|
| Still in a group, but no longer a device | Zigbee2MQTT lists a group member that is not in its device list any more. | **Remove from it** asks Zigbee2MQTT to take that member out of the group. Shepherd asks you first. If Zigbee2MQTT refuses, its answer is shown. |
| Cannot store scenes | The group has scenes, but this member has no Scenes cluster, so recalling a scene skips it. | Open the group in Zigbee2MQTT and decide whether the device belongs there. |
| Bound to a group that no longer exists | A switch or remote has a binding to a group ID that Zigbee2MQTT no longer lists, so that binding controls nothing. | **Bindings** opens the device's bindings, where you can bind it to a group that exists. |
| Has no members | The group is empty, so switching it does nothing. | Add members or delete the group in Zigbee2MQTT. **Next release:** do it in the group below. |

Which member is missing one of a group's scenes, and which groups a device itself still remembers, isn't published by Zigbee2MQTT, so they aren't compared here. Shepherd never stores a scene by itself: storing a scene saves the device's state at that moment, which may not be what you want.

**Next release:** [Ask the devices](#ask-the-devices) finds both.

### Broken automations

After a device is removed, replaced or renamed, an automation can go on naming the old one. Home Assistant says little about it: the automation just stops working. Shepherd reads your automations, scripts and scenes and lists the ones that point at something that is gone, for every device and entity in Home Assistant, not only the ones Shepherd tracks.

Health shows one line, **Broken automations**. **Review** opens **Upkeep → Maintenance**, where the **Broken automations** card lists each one with what is wrong:

- **this device is no longer in Home Assistant**, with the device's name when Shepherd has seen it before, otherwise the start of its ID;
- **this entity no longer exists**;
- **now called …**: the entity was renamed after Shepherd first saw it in that automation;
- **this entity is disabled** or **this device is disabled**: it is still there, but switched off in Home Assistant.

**Open** goes to the automation in Home Assistant's own editor. Shepherd never changes an automation. One written in YAML without an `id` has no editor to open. An automation that is turned off is listed last, marked **Turned off**, and doesn't count on Health.

**Ignore** hides one automation, for some days or for good, with Undo. It then stays hidden even if something else in it breaks. Ignored ones are listed under **Settings → Ignored alerts**.

Home Assistant is read a few minutes after the app starts, when its device or entity registry changes (at most every 30 minutes), and at least once a day. Editing an automation doesn't start a check: press **Check again** after a fix. Nothing is judged while Home Assistant is starting, and something new is only listed when a second check about 5 minutes later finds it too.

It leaves out whatever it can't be certain about, so it can miss some:

- entities inside templates, such as `{{ states('sensor.hall') }}`, and in trigger limits such as `above: sensor.x`;
- event data, variables, and steps that are disabled;
- areas, floors, labels and zones;
- scenes and groups an automation makes itself with `scene.create` or `group.set`;
- blueprint inputs that aren't clearly an entity.

An entity that only exists some of the time, such as one made by a Python script, can be listed by mistake. Use **Ignore** for it.

### Automations at risk

An automation is only as reliable as the devices in it. Below the broken ones, **Upkeep → Maintenance → Automations at risk** lists the automations, scripts and scenes that depend on a device with a real problem, worst first. Each row names the weakest device, why, and what to do about it.

| Mark | Reasons |
|---|---|
| **Not working now** | The device is offline or stopped reporting. |
| **Likely to fail** | It keeps dropping out, its battery is low, it was offline at least twice and for more than 5% of the last 30 days, its reading is stuck or impossible, it stopped sending a value, or it misses commands. |
| **May fail** | Its battery is running down, its signal is weak, it was offline at least twice and for more than 1% of the last 30 days (or four or more times, however short), or it can only be reached through a router that has problems itself. |

It matters how the automation uses the device. When a trigger, a condition or a wait names it, the automation doesn't start or decides wrongly, so that ranks higher. When only an action names it, the rest still runs. A stuck reading only counts for the first, missed commands only for the second. A blueprint input doesn't say which it is, so both count. The **Used by** list on a device with a problem also says when an automation's trigger or condition goes by that device.

Under the list you see how many use devices Shepherd tracks and how many of those have no known risk. **Not known yet** means nothing was found, but a device in it has been watched for less than 7 days or doesn't report whether it is online. Automations that are turned off are left out, and so are devices in storage or off duty. In Simple mode, the **May fail** ones are only counted.

Automations are read together with the broken automations check, at the same times, so after turning that check off this list no longer notices changed automations. The state of the devices is always current. What that check can't read, listed above, is missing here too, and members of a Home Assistant group aren't followed. A problem type you turned off under **Settings → Checks** doesn't count here either. Shepherd keeps only which devices an automation uses, not its contents.

### Leftover in Home Assistant

![Network → Broker: the MQTT broker, Stale retained messages and Leftover in Home Assistant, with nothing left behind](../images/broker.png)

A device removed from Zigbee2MQTT can stay in Home Assistant with all its entities unavailable, for example when Zigbee2MQTT was stopped or its Home Assistant integration was off at the time. **Network → Broker** lists these under **Leftover in Home Assistant**, and the **Broker** line in Health's **Elsewhere** card counts them.

A Home Assistant device is listed when all of these are true:

- It came from Zigbee2MQTT's MQTT discovery (identifier `zigbee2mqtt_<ieee>`). The Zigbee2MQTT bridge device is never listed.
- Its IEEE address is not an active device on any network the app tracks: the app has it as removed, or has never seen it.
- The MQTT integration owns it, and none of its MQTT entities has a live state. A device from a Zigbee2MQTT network the app doesn't track still has live entities, so it isn't listed.

The list is checked once every tracked network has sent its device list, then whenever Home Assistant's device or entity registry changes.

Nothing is removed until you press **Review and remove**, tick the devices and confirm. Devices used by an automation or script start unticked, with a warning. The app checks every ticked device again before removing it, and skips any that is no longer a leftover.

Each device is removed from the MQTT integration only, which deletes the device and its entities from Home Assistant. Zigbee2MQTT is not changed. If another integration such as Battery Notes is also attached to the device, Home Assistant may keep the device for that integration. Automations and scripts that use a removed device show errors until you edit them.

## Uptime

A device's uptime is the share of the last 30 days (or since it was first seen, if that's sooner) that it wasn't offline. It's shown in the device's **Link quality** card and as the **Uptime (30 days)** entity.
