# Integration and card

The integration is optional. It follows the app's changes within a second or two and adds summary sensors, battery and maintenance to-do lists and calendars, actions for automations, nine dashboard cards and Repairs issues. The app keeps working, and keeps sending alerts, without it. See [Installation](Installation.md) to install it.

## Connecting to the app

When you add the integration, it fills in the app's address for you if the app is installed from the App store. Leave **API token** empty.

The integration asks the app before it saves anything. A wrong address or token shows an error on the form:

- **The app did not answer at that address.** Check the app is started and the address is right.
- **The app refused the API token.** Leave the token empty, unless the app runs in plain Docker.
- **Enter an http:// or https:// address without a user name or password.**

### Home Assistant Container (Docker)

Without the App store, the integration can't find the app by itself. Enter:

- **App URL**: the app's address, for example `http://192.168.1.10:8099`.
- **API token**: the contents of `/data/api_token` in the app's container. Run `docker exec z2m-tracker cat /data/api_token` and paste the result.

The cards link to the app at `/app/...`, which only exists with the App store. Set each card's `panel` option to the path of the **Webpage** dashboard that shows the app, for example `/z2m-tracker`. See [The cards](#the-cards).

### Changing the address or token

Go to **Settings → Devices & services → Shepherd → ⋮ → Reconfigure**. The app is asked before the new address is saved, and the integration reloads. You can also change both under **Configure**.

The address looks like `http://<app hostname>:8099`; the default is `http://local-z2m-tracker:8099`. You might need to change it after reinstalling the app from a fork, for example.

With the App store, the app only answers Home Assistant itself and the sidebar, so the integration must run on the same Home Assistant as the app.

## Options

**Settings → Devices & services → Shepherd → Configure** has:

| Option | Default | What it does |
| --- | --- | --- |
| **App URL** | found for you | The app's address. |
| **API token** | empty | Only for the app in plain Docker. |
| **Show problems in Settings > Repairs** | on | See [Repairs](#repairs). |
| **Battery and maintenance calendars and to-do lists** | on | See [Turning the calendars and lists off](#turning-the-calendars-and-lists-off). |

The cards pick up option changes without a page reload.

## Sensors

All of them belong to a **Shepherd** service device. They count the devices of every [source](Configuration.md#sources) Shepherd reads. The coordinator isn't counted, and neither are devices marked **Not listened to**.

| Sensor | State | Attributes |
| --- | --- | --- |
| **Active devices** | Devices on a network | |
| **Offline devices** | Active devices that are offline | `devices`: their names |
| **Removed devices** | Devices no longer on any network | |
| **Issues** | Number of [warnings](Health-Checks.md) | `warnings`: up to 25, each with `device`, `issue` and `detail`; `info_count`: number of info items |
| **Last event** | The latest event, for example `joined: Hall motion` | The full event: `time`, `kind`, `ieee`, `name`, `instance`, `detail` |
| **Next battery due** | The date the next battery is due (today when one is already low) | `device`, `battery_type`, `quantity`, `days` |
| **Batteries due** | Devices that need a new battery within 30 days. Rechargeable devices are not counted | `devices`: up to 25, each with `device`, `days` and `battery_type`; `needed`: how many of each type |
| **Battery stock (type)** | Spares of one battery type, as counted in the app. One sensor per type you keep a count for | |

Three kinds of on/off sensor sit beside them:

| Binary sensor | On when | Attributes |
| --- | --- | --- |
| **Problem** (`binary_sensor.z2m_device_tracker_problem`) | At least one warning is open, the same count as **Issues** | `count`, `critical`, `devices`: up to 25 names |
| **(Network) network**, for example **Main network** | The app sees that network online. One per network whose state the app knows | |
| **Connected** (`binary_sensor.z2m_device_tracker_connected`) | The app answered the integration within the last 5 minutes. Off means the app stopped or can't be reached | |

All but **Connected** go unavailable if the app can't be reached. **Connected** stays available and turns off instead, so an automation can tell you that Shepherd stopped: the [Tell me when Shepherd stops](Blueprints.md#tell-me-when-shepherd-stops) blueprint does that.

The sensor names follow your Home Assistant language where a translation exists. The entity IDs stay the English ones, so automations keep working.

ZHA devices also get sensors of their own, on each device's page. See [ZHA devices](Home-Assistant-Entities.md#zha-devices).

### Example: a daily nudge if anything needs attention

```yaml
triggers:
  - trigger: time
    at: "18:00:00"
conditions:
  - condition: numeric_state
    entity_id: sensor.z2m_device_tracker_issues
    above: 0
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "Zigbee: {{ states('sensor.z2m_device_tracker_issues') }} need attention"
      message: >
        {% for w in state_attr('sensor.z2m_device_tracker_issues', 'warnings') %}
        {{ w.device }}: {{ w.issue }}
        {% endfor %}
```

Check the sensor's real entity ID under the service device.

## Activity event

`event.z2m_device_tracker_activity` fires each time the app records something: a device joined, left, went offline, came back, was renamed, had its battery replaced, got a firmware update, and so on. It shows in the logbook, and gives automations one trigger for all of it.

The event type says what happened: `joined`, `left`, `offline`, `online`, `renamed`, `battery_replaced`, `update_available`, `firmware_updated`, `stored`, `unstored`, `network_offline`, `network_online` and more. The entity lists them all. A kind this version doesn't know arrives as `other`.

| Attribute | What it holds |
| --- | --- |
| `event_type` | What happened |
| `device`, `ieee` | The device's name and address |
| `area`, `network` | Its area in Home Assistant and its network's name in the app |
| `critical` | Whether the device is marked critical |
| `detail`, `time` | The app's detail text and when it happened |

Nothing fires for events from before Home Assistant started. If many events arrive at once, the newest 20 fire.

For the common cases there are [blueprints](Blueprints.md) that need no YAML.

### Example: tell me when a critical device goes offline

```yaml
triggers:
  - trigger: state
    entity_id: event.z2m_device_tracker_activity
conditions:
  - condition: template
    value_template: >
      {{ trigger.to_state.attributes.event_type == 'offline'
         and trigger.to_state.attributes.critical }}
actions:
  - action: notify.notify
    data:
      message: "{{ trigger.to_state.attributes.device }} went offline"
```

## Battery to-do list

**Zigbee batteries** (`todo.z2m_tracker_batteries`) is the app's [shopping list](Batteries.md) as a Home Assistant to-do list. Open it from **To-do lists** in the sidebar.

- Each open item is one battery type, with how many you need, for example `CR2032 × 3`.
- The item's due date is the soonest any of its devices is expected to need one.
- The description lists the devices, each with its battery level and roughly how many days it has left.

**Tick an item when you've changed those batteries.** That records a replacement, dated today, for every device in the item, the same as recording it in the **Battery** card on each device's page. The devices leave the list until they next report a battery level.

Replacements from the last 30 days show as completed items. To undo one, remove it from the **Battery** card on the device's page in the app; unticking it on the list doesn't work.

## Battery calendar

**Zigbee batteries** (`calendar.z2m_tracker_batteries`) has an all-day event:

- **Replace battery: …** on each device's predicted replacement date, from its [battery estimate](Batteries.md). The date moves as new readings come in.
- **Battery replaced: …** on each recorded replacement, with where it was recorded and any note.

Use it in the calendar view, or as a calendar trigger in automations.

Installs from before 1.1.0 keep whatever entity IDs Home Assistant gave the list and calendar. Check them under the service device.

## Maintenance to-do list

**Zigbee maintenance** (`todo.z2m_tracker_maintenance`) lists the [maintenance tasks](Devices-and-History.md) you've set on your devices.

- Each open item is a task that is overdue or due in the next 14 days, titled `<task>: <device>`, for example `Test smoke alarm: Hall smoke`.
- The item's due date is the task's next due date. The description says how often it repeats, when it was last done and any note.
- **Tick an item when you've done the job.** That marks the task done today, the same as **Mark done** in the app, and moves its due date on.
- Tasks done in the last 30 days show as completed items.

## Maintenance calendar

**Zigbee maintenance** (`calendar.z2m_tracker_maintenance`) has an all-day event on each task's next due date, and a **Done: …** event on the day it was last done.

The maintenance list and calendar need app 1.5.0 or newer.

## Turning the calendars and lists off

Home Assistant adds **Calendar** and **To-do lists** to its sidebar while any integration provides them. If you don't use the tracker's, turn off **Battery and maintenance calendars and to-do lists** under **Settings → Devices & services → Shepherd → Configure**.

That removes all four entities. Restart Home Assistant to remove the sidebar items too, unless another integration still provides a calendar or to-do list. Turning the option back on brings the entities back with the same IDs.

To keep the lists and only hide the sidebar items, long-press the Home Assistant title at the top of the sidebar.

## Actions and Assist

The integration adds actions for automations and scripts, such as `z2m_tracker.battery_replaced`, `z2m_tracker.get_issues` and `z2m_tracker.store_device`, and lets you ask Shepherd questions through Assist. See [Assist and actions](Assist-and-Actions.md).

## The cards

The integration loads the cards for you; there's no dashboard resource to add. Add them from the card picker or in YAML. Each one has a visual editor. Tapping a device opens it in the Shepherd sidebar.

![A dashboard with seven Shepherd cards: batteries, health, network, device, mesh score, incidents and batteries due](../images/cards.png)

All of them take an optional `panel` option, the page they link to. With the App store, leave it out: the cards find the sidebar page themselves. With the app in Docker, set it to the path of your **Webpage** dashboard, for example `panel: /z2m-tracker`. Only a path inside Home Assistant works, not a full web address.

The cards update on their own when anything changes, and after you change the integration's options. They use your dashboard's theme, light or dark:

![The same seven cards with a dark theme](../images/cards-dark.png)

The battery, health, network and batteries due cards can be limited to one room or one floor, for a dashboard per room. Pick a **Floor** or an **Area** in the card's editor, or set `floor` or `area` in YAML to the floor's or area's ID (an area also works by its name). With an area set, the floor is ignored. On the network card the filter changes the counts at the top; the channel, backup and scan lines stay those of the whole network.

```yaml
type: custom:z2m-tracker-battery-card
title: Upstairs batteries
floor: first_floor
```

The cards follow your Home Assistant profile language, in the same languages as the sidebar (see [Configuration](Configuration.md)). They fill in issue text the same way the sidebar does. Where a language file lacks a piece, that piece shows in English. They read the app's translation files through the integration, so they need app 1.2.0 or newer as well. With an older app they stay in English.

Cards added before 1.2.0 saved an English title in their settings. To get the translated title, open the card's editor and clear the **Title** field. The defaults in the tables below are the English titles.

### Summary card

Picker name: **Shepherd summary**.

![The summary card: 32 active, 1 offline, 4 need attention and 3 batteries due, then the devices that need attention, the batteries to buy and Open Shepherd](../images/card-main.png)

```yaml
type: custom:z2m-tracker-card
title: Zigbee devices
max_items: 5
show_community: false
```

| Option | Default | What it does |
| --- | --- | --- |
| `title` | `Zigbee devices` | The card's heading. |
| `max_items` | `5` | How many problems to list before "and N more" (1 to 50). |
| `show_community` | `false` | **Show community ratings**: lists your models that other users rate Avoid or Mixed. See [Community ratings](Community-Ratings.md). |

The card shows:

- four counts: **Active**, **Offline**, **Need attention** and **Batteries due**;
- the devices that need attention, with the problem and the area;
- the [batteries to buy](Batteries.md) for devices running low in the next 60 days;
- with `show_community` on, your models other users rate Avoid or Mixed;
- a link to open Shepherd. Clicking a count opens it too.

### Battery card

Picker name: **Shepherd batteries**. Battery devices, lowest first, each with its battery type, the days left and its area. Bars turn red at the app's low-battery threshold (`battery_alert_percent`), and amber below twice that (or 30%, whichever is higher).

![The battery card: six devices, lowest first, each with a bar, its battery type, days left and room, then "and 13 more"](../images/card-battery.png)

```yaml
type: custom:z2m-tracker-battery-card
title: Batteries
max_items: 8
show_all: false
```

| Option | Default | What it does |
| --- | --- | --- |
| `title` | `Batteries` | The card's heading. |
| `max_items` | `8` | How many devices to list before "and N more" (1 to 50). |
| `show_all` | `false` | List every battery device and ignore `max_items`. |

### Health card

Picker name: **Shepherd health**. How many devices need attention, are worth a look or are fine, then the top issues.

![The health card: 4 need attention, 9 worth a look and 19 fine, then five issues with a line on each](../images/card-health.png)

```yaml
type: custom:z2m-tracker-health-card
title: Zigbee health
max_items: 5
show_info: true
```

| Option | Default | What it does |
| --- | --- | --- |
| `title` | `Zigbee health` | The card's heading. |
| `max_items` | `5` | How many issues to list before "and N more" (1 to 50). |
| `show_info` | `true` | Include "worth a look" items. Off lists only devices that need attention. |

### Network card

Picker name: **Shepherd network**. Devices, routers, offline devices and weak spots (single-point-of-failure routers), then for each Zigbee network its channel and whether it overlaps your Wi-Fi, the coordinator backup's age and the last routing scan. Networks read through Home Assistant, such as Matter, Wi-Fi, Z-Wave and Bluetooth, show how many devices are online instead. Wi-Fi adds how many have a weak signal or restarted this week, and Bluetooth how many have a weak signal and how many receivers are online.

![The network card: 32 devices, 13 routers, 1 offline and 3 weak spots, a channel that overlaps Wi-Fi, the coordinator backup, the last scan and three single points of failure](../images/card-network.png)

```yaml
type: custom:z2m-tracker-network-card
title: Zigbee network
show_weak_spots: true
```

| Option | Default | What it does |
| --- | --- | --- |
| `title` | `Zigbee network` | The card's heading. |
| `show_weak_spots` | `true` | List each [single point of failure](Health-Checks.md) under the counts. |

### Device card

Picker name: **Shepherd device**. One device, for a room dashboard: whether it is online, its battery with the days it has left, signal and when it was last heard from, its open issues, a chart of the battery (or of the signal, for a mains device) and its latest events. **Battery replaced** records a battery change after a second tap to confirm; it shows for administrators on battery devices. **Open in Shepherd** opens the device in the sidebar.

![The device card for a hall motion sensor: online, battery at 9%, signal 129, last seen just now, a Low battery issue, a battery chart and two buttons](../images/card-device.png)

```yaml
type: custom:z2m-tracker-device-card
device: "0x00158d0001a2b3c4"
```

| Option | Default | What it does |
| --- | --- | --- |
| `device` | none | The device: its IEEE address, or its name. The editor lists the tracked devices to pick from. |
| `name` | the device's name | A different heading for the card. |
| `show_chart` | `true` | Show the battery or signal chart. |
| `show_events` | `true` | Show the device's three latest events. |
| `show_actions` | `true` | Show the buttons. |

Signal and last seen refresh once a minute; everything else on the card follows changes at once.

### Mesh score card

Picker name: **Shepherd mesh score**. One network's [mesh score](Health-Checks.md) out of 100 as one big number, green from 80, amber from 60 and red below. Under it: the change since a week ago, and the one thing that pulls the score down most, such as devices offline, low link quality, devices that depend on a single router or open warnings. With more than one network it shows the one with the lowest score unless you pick one. Tapping the number opens Shepherd.

![The mesh score card: 77 out of 100, down 7 this week, with 4 open warnings as the main reason](../images/card-score.png)

```yaml
type: custom:z2m-tracker-score-card
network: zigbee2mqtt
```

| Option | Default | What it does |
| --- | --- | --- |
| `title` | `Mesh score` | The card's heading. Matter, Wi-Fi, Z-Wave, Bluetooth, Philips Hue, deCONZ and Picked devices say `Network score`. |
| `network` | the lowest score | The network to show: a Zigbee2MQTT base topic such as `zigbee2mqtt`, or `zha`, `matter`, `wifi`, `zwave`, `bluetooth`, `hue`, `deconz` or `picked`. The editor lists the networks that have a score. |

Until Shepherd has a score the card says so.

### Incidents card

Picker name: **Shepherd incidents**. The latest incidents, newest first. An incident is several devices dropping together, or a network going down. Each row says what happened (with the router or the room when Shepherd found a likely cause), how many devices were affected, how long ago it started, and either **Ongoing** or how long it took to be over. The heading counts the ones still going on. Tapping a row opens Shepherd, where the **Activity** page's [Incidents](Devices-and-History.md#incidents) view has the full story.

![The incidents card with one incident: a router went offline, 3 devices, 9 days ago, over after 13 hours](../images/card-incidents.png)

```yaml
type: custom:z2m-tracker-incidents-card
max_items: 5
```

| Option | Default | What it does |
| --- | --- | --- |
| `title` | `Incidents` | The card's heading. |
| `max_items` | `5` | How many incidents to list. The card gets the newest 20 at most. |

### Batteries due card

Picker name: **Shepherd batteries due**. The devices that need a battery soonest, as small pills: the name, the level and the days it has left. Red means low now, amber means due soon. It follows the same rule as the battery to-do list: the level is at or under the low-battery limit, the device reports its battery low, or the estimate runs out within `days`. Tapping a pill opens the device. The [battery card](#battery-card) is the full list of every battery device by level; this one is the short "what do I change next".

![The batteries due card: three pills with a device name, battery level and days left, one red and two amber](../images/card-due.png)

```yaml
type: custom:z2m-tracker-due-card
max_items: 6
days: 60
```

| Option | Default | What it does |
| --- | --- | --- |
| `title` | `Batteries due` | The card's heading. |
| `max_items` | `6` | How many pills to show. |
| `days` | `60` | List batteries estimated to run out within this many days. |
| `floor`, `area` | none | Only the devices on this floor or in this area. |

The mesh score, incidents and batteries due cards need an integration that sends them their data: after updating, restart Home Assistant once. Until then they show their empty text.

### Floor plan card

Picker name: **Shepherd floor plan**. A floor you drew in the app under **Network → Floor plan** ([Floor plans](Floor-Plans.md)), with a dot where each device sits. The dot shows the device's health by shape as well as colour: a green filled dot is fine, an amber ring has an open problem and a red dot with a cross is offline. The legend under the plan counts each kind, for example "9 fine, 1 needs a look, 1 offline".

![The floor plan card: six rooms of a ground floor with a dot for each device, and a legend with 20 fine, 12 need a look and 1 offline](../images/card-floorplan.png)

Point at a dot, or move to it with **Tab**, to see the device's name and what is wrong. Click it, or press **Enter**, to open the device in Shepherd. On a touch screen the first tap shows the name and a second tap opens the device.

```yaml
type: custom:z2m-tracker-floorplan-card
plan: Ground floor
show_names: true
```

| Option | Default | What it does |
| --- | --- | --- |
| `plan` | the first floor with an image | The floor to show. The editor lists your floors; in YAML give the floor's name as it is in the app. |
| `title` | the floor's name | The card's heading. |
| `show_legend` | `true` | Show the counts under the plan. |
| `show_names` | `false` | Write each device's name under its dot. |
| `only_problems` | `false` | Hide the dots of devices that are fine. The legend still counts them. |

Placing devices, replacing the image and adding floors stay in the app; the card follows what you change there. The image reaches your browser through Home Assistant, for signed-in users only, so the card also works away from home and with the app in Docker. A floor needs an image before the card can show it.

This card needs an integration that sends it the plans: after updating, restart Home Assistant once. Until then it says there is no floor plan yet.

### Zigbee2MQTT update card

**Next release:** this section describes something that is finished but not out yet.

Picker name: **Shepherd Zigbee2MQTT update**. What a waiting Zigbee2MQTT update changes for your devices, the same as [the card on Health](Health-Checks.md#what-an-update-changes). While no update is waiting the card takes no space on the dashboard; you only see it while editing. Tapping a device opens it.

![The Zigbee2MQTT update card: 2.15.0 is available, with one line for each change to a device model and one for the adapter](../images/card-update.png)

```yaml
type: custom:z2m-tracker-update-card
max_items: 8
```

| Option | Default | What it does |
| --- | --- | --- |
| `title` | `Zigbee2MQTT update` | The card's heading. |
| `max_items` | `8` | How many rows to list. |

## Wall view for a tablet

The wall view is one read-only page made for a tablet on the wall. It shows one large line, **All good** or **3 things need you**, how many devices are fine, a clock, and a few large tiles: the worst open problems (up to three), one tile for each network (Zigbee, ZHA, Matter, Wi-Fi, Bluetooth, Z-Wave, Philips Hue, deCONZ, picked devices) with its device count and how many are offline, and the next battery expected to run out. It has no buttons to press and does not scroll on a tablet. It keeps itself up to date like the rest of Shepherd, and if it loses the connection it says so, with the time its data is from.

To open it:

- In the Shepherd sidebar, open **More options** (the three dots) and pick **Wall view**, or search for "wall" with the magnifying glass.
- With the App store, open the address of the Shepherd sidebar page with `/wall` added, for example `/app/<slug>/wall`. The slug is in the address bar after `/app/` when Shepherd is open. Use this address in a kiosk browser or as the tablet's start page. To give the page the whole screen, hide Home Assistant's own sidebar on that tablet (your user profile, **Always hide the sidebar**).
- With the app in Docker, add `#wall` to the app's address, for example `http://<your-server>:8099/#wall`, and use that in a kiosk browser or a **Webpage** dashboard.

The page follows Shepherd's theme. To make one tablet dark whatever the theme is, add `?theme=dark` after `#wall` (`#wall?theme=dark`); `?theme=light` does the opposite.

To leave the wall view, press the small cross in the top corner, or **Esc** on a keyboard.

## Repairs

The integration copies the app's warnings, and every check you've set to **Show and notify**, into **Settings → Repairs**, next to the rest of your system's issues. Each one is titled `<radio>: <device> - <problem>`, for example `Zigbee: Back door - Offline` or `Wi-Fi: Hall plug - Weak signal`, and links to Shepherd. It clears itself when the problem is fixed.

Repairs stays empty while **Send alerts** or **Show problems in HA Repairs** is off in the app's settings. When a router goes offline, the devices behind it are grouped under the router's issue, the same as in the app. See [Alerts and notifications](Alerts-and-Notifications.md).

A [critical device](Alerts-and-Notifications.md) that goes offline gets its own issue, `<device> is offline (critical device)`. It closes itself when the device comes back.

### Fixing a problem from Repairs

A device's problem has a **Fix** button. It offers the fixes that suit the problem:

| Problem | Fixes offered |
| --- | --- |
| **Binding lost** | **Restore the binding**, or **The binding was removed on purpose** |
| **Low battery**, **Battery running down**, **Battery draining fast** | **Battery replaced today** |
| **Reading not changing**, **Measurement stuck** | **Reconfigure the device** (not for ZHA devices) |
| **Firmware update available** | **Install the firmware update** (not for ZHA devices) |
| Every device problem | **Mute this check for 24 hours**, or **Mute this check until I unmute it** |

Muting only affects that check on that device. **Restore the binding** lists the bindings it will re-create; wake a battery device first.

After a battery change or a binding restore, the problem stays out of Repairs for a while (a day for a battery, 10 minutes for bindings), so it doesn't come straight back before the device reports again.

A critical device's offline issue offers only the two mute fixes.

Network-wide problems, such as **Network offline** or **Coordinator backup problem**, have no Fix button. They close themselves when the problem is fixed.

### When the app and the integration are on different versions

The app updates from the App store and the integration from the Marketplace (or HACS), so one can get ahead of the other. When they are a feature release apart (2.8 and 2.7, say), a repair tells you which one to update. A bug-fix release apart (2.7.0 and 2.7.1) raises nothing. The repair clears by itself once both match.

## System information

**Settings → System → Repairs → ⋮ → System information** has a Shepherd block: whether the app can be reached, the app's and the integration's versions, whether live updates are running, how long ago the last update came in, how many devices are tracked and which networks.

### Turning Repairs off

It's on by default. To turn it off, go to **Settings → Devices & services → Shepherd → Configure** and turn off **Show problems in Settings > Repairs**. Turning it off removes the issues it created.

## Diagnostics

If you report a problem, attach the integration's diagnostics: **Settings → Devices & services → Shepherd → ⋮ → Download diagnostics**.

The file has the integration and app versions, the app's settings, a summary of each network (Zigbee2MQTT and coordinator versions, channel, and device, router and offline counts), problem counts by type, the last 25 event types, and a line per device (model, signal, battery, status and problems). It reads fresh data from the app, or the last data it had if the app can't be reached.

These are removed from the file: IEEE addresses, device names (Zigbee2MQTT and Home Assistant), notes, asset details, problem details, your notify action, your MQTT broker's host and user, Zigbee2MQTT panel links, the PAN ID, the API token, and the host part of the app's address.
