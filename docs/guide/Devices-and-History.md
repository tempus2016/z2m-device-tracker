# Devices and history

The **Devices** tab lists every device the tracker knows about, including ones that have left the network and ones on a network the app no longer listens to.

## The device list

![The device list with the search box, filter chips, List and Rooms, and a row per device with its area, status, battery, signal and last seen](../images/devices.png)

Search matches a device's name, former names, Home Assistant name, area, network, IEEE address, note and asset details. It also matches the vendor and model as the list shows them (Tuya for `_TZ` manufacturers), the Zigbee model ID, the device type (router or end device) and the kind of device (bulb, plug, door and so on). Type several words to find devices that match all of them.

The filter chips narrow the list. **All**, **Needs attention**, **Offline** and **Battery** are always shown. The others are under **More filters**, along with a protocol filter when the app tracks more than one kind of network (such as Zigbee, Matter, Wi-Fi or Z-Wave). A filter picked there appears as a chip at the front of the row, and the **More filters** button shows the protocol you picked. Each count follows the search, so you can see where the matches are:

| Filter | Shows |
| --- | --- |
| **All** | Every device still on a network the app listens to. |
| **Needs attention** | Devices that are offline, unidentified or have a warning. Stored devices and those [off duty](#devices-off-on-purpose) are left out. |
| **Offline** | Devices their network reports as unavailable. |
| **Battery** | Devices that report a battery level. |
| **Never identified** | Devices that joined but whose interview never completed. |
| **Critical** | Devices marked as [critical](#critical-devices). Only shown when you have one. |
| **Stored** | Devices put away in [storage](#stored-devices). Only shown when you have one. |
| **Removed or not listened to** | Devices that are no longer in their network, and devices of a network the app doesn't listen to. See [Removed devices](#removed-devices). |

The filter and protocol you pick are remembered the next time you open the app in that browser. A search is not.

The filter, protocol and search in use are also part of the page address (for example `#devices?show=offline&q=kitchen`), so a filtered list can be bookmarked or reloaded and comes back the same.

If a search finds nothing under the chip you're on but finds devices under **All**, the empty list offers **Show N matches in All**.

**Group by area** splits the list by room. Click a column heading to sort by name, area, model, status, battery, signal or last seen. When the list is too narrow for every column (a smaller window, long names or a longer language), the Model column is dropped first. If that is still not enough, the status and headings wrap onto two lines, then **Last seen** moves under the status, and last the columns sit closer together with long names cut short, so nothing is pushed off the side. With the [side panel](#side-panel-and-pop-up) open, the arrow keys move up and down the list.

On a phone, the battery and signal columns are hidden and shown in each row's second line instead. The sidebar's four tabs (**Health**, **Devices**, **Network** and **Upkeep**) move to a bar at the bottom of the screen.

![The device list on a phone: battery, signal and last seen in each row's second line, and the four tabs at the bottom](../images/devices-phone.png)

The list follows the theme, light or dark:

![The same device list in the dark theme](../images/devices-dark.png)

### Rooms

![The Rooms view: a card per area with its problems, how many devices are fine and how many updates are waiting](../images/devices-rooms.png)

**List** and **Rooms**, above the list, switch between the table and one card for each Home Assistant area. Shepherd remembers the choice in the browser. The switch is only there when at least one device has an area, so it is missing without Home Assistant.

Each card shows the room's name, how many devices it has and a mark for the worst thing in it: red when a device has stopped working (offline, silent, never identified, or a battery at 5 % or less), amber for any other problem, green when all is fine. Under that come up to three problems, worst first, with a count of the rest, then how many devices are fine and how many firmware updates are waiting. Rooms with trouble come first, then the others by name.

Click a problem to open that device. Click the room's name to open the card and list every device in it; click again to close it. Devices with no area are in a last card, **No area**: give them an area in Home Assistant and they move to their room.

The search box, the filter chips and the protocol filter work as in the list: the rooms are made from the devices that match, so a room with no match is not shown. Ticking devices is done in the list, so **Select devices** switches back to **List**.

### Saved views

A view is a search, a filter, a protocol, a sort order and **List** or **Rooms** saved under a name, for lists you come back to: batteries upstairs, routers with the weakest signal first, everything offline.

Set the list up the way you want it, click **Save this view** beside **List** and **Rooms** (after your first view it moves to the row of views above the search box) and give it a name. The view appears as a chip under **Your views**, with the number of devices it lists right now. Click the chip to apply it. Click it again to clear the search and filters. The chip is marked while the list shows exactly what the view saved, so changing a filter by hand unmarks it.

The **⋮** button beside a view renames or deletes it. To change what a view shows, set the list up again and save it under the same name: that replaces the view.

Shepherd keeps the views itself, not the browser, so they are there on every device you open it from. You can save up to 20, each with a name of up to 40 characters. They are part of the [Settings only file](Backup-and-Data.md#settings-only), in the **Settings** group, so they come back after a restore; importing that group replaces the views you have.

If a view uses a filter or protocol your Shepherd doesn't have (a file from another version, or a network you no longer track), the view still works and leaves that part out.

### Ticking devices

![Two devices ticked in the list, and the bar with Snooze 7 days, Set area, Store and More](../images/devices-select.png)

Each row starts with a checkbox. On a phone the checkboxes are hidden to leave room for the names: tap the **Select devices** button beside the filters to show them, then tap a row to tick it. The close button on the bar, or **Select devices** again, unticks everything and hides them. Tick devices to get a bar of actions for them:

- **Snooze 7 days** hides every problem the ticked devices show now.
- **Set area** moves them all to one Home Assistant area. A device Home Assistant doesn't list is skipped and stays ticked.
- **Store** puts them in storage (see [Stored devices](#stored-devices)).
- **More** holds **Ignore problems** (hide every open problem for 1, 7 or 30 days, or for good), **Compare** (exactly two devices), **Print labels**, **Add to group** and the actions below.

Snooze, Set area, Store and Ignore problems each confirm with a message that has an **Undo** button.

**Compare** puts two devices side by side: model and firmware, link quality, parent router, battery life, uptime and messages an hour. The worse value is red where the gap is big enough to matter.

![Compare devices: two sensors side by side, with link quality, parent router, uptime and messages an hour](../images/compare.png)

#### More actions for ticked devices

The **More** menu also changes a setting on every ticked device at once:

- **Stop ignoring** brings back every problem you had ignored on them.
- **Mark critical** and **Not critical** turn **Critical device** on or off.
- **Reporting profile** sets one profile for them all: the default for each device's type, Auto, Reports on change, Regular, Chatty or Off. Nothing is sent to the devices.
- **Maintenance task** adds one of the suggested recurring tasks, such as **Test smoke alarm**. The list shows the tasks suggested for the ticked devices and how many devices each one suits.

A device the action doesn't apply to is skipped, and the message at the end says how many were changed, how many were skipped and why: for example "Skipped 2: 1 removed from the network, 1 already set that way". A maintenance task goes only to the devices it suits, and not to one that already has a task with that name. Changed devices are unticked; skipped ones stay ticked.

Shepherd changes the devices one after another, and shows how far it is when there are more than five. The message at the end has an **Undo** button for 10 seconds. Undo puts each device back to what it had before: its own reporting profile and custom interval, its critical mark, each ignored problem with the end time it had, and it removes the tasks it just added.

**Unbind** on a device's Bindings card has the same **Undo**: it binds the same controls to the same light or group again. Removing a device and clearing retained messages can't be undone, so they have no Undo.

## Jump to anything

![The search opened over the Health tab, with "kitchen" typed and the matching devices listed](../images/search.png)

Press **Ctrl+K** (**Cmd+K** on a Mac) on any screen, or **/** when you are not typing in a field, to open a search over the whole of Shepherd. The magnifying glass beside the Settings button at the top opens the same search on a phone or tablet.

It finds three kinds of thing:

- **Devices**, by name, area, vendor, model or address. Opening one goes to its page.
- **Pages**: every tab and the sections inside Network and Upkeep, plus the sections of Settings. In [Simple mode](Configuration.md#simple-and-advanced-mode) the pages it hides are left out. The Settings sections are listed once you have opened Settings in that browser.
- **Actions** from the menu: Run routing scan, Pause alerts, Walk test, Export CSV, the theme, Pair a new device, **Should I buy it?** and the switch between Simple and Advanced mode.

Every word you type has to match, in any order, and upper or lower case makes no difference. Names that start with what you typed come first. The best eight matches are shown.

**Up** and **Down** move through the list, **Enter** opens the marked result and **Esc** closes the search and puts you back where you were.

## A device's page

![A device's page: name, network and model, the facts line, its main problem with Battery replaced, and the Overview cards](../images/device-page.png)

Open a device and it gets its own full-width page. The top shows its name, area, network, model and IEEE address (with a copy button), then one line of facts: **Status**, **Last message**, **Battery** (with days left, when there's an estimate) and **Link quality** with its unit, for example "110 of 255 · good".

If the device has a problem, the main one is next, with what it means and its main action. A low battery shows **Battery replaced** straight away, a frozen reading shows **Reconfigure**. Any other problems are listed under it, each with its own actions.

### At a glance

Under the header, above the tabs, up to three small tiles answer "how is this device doing" before you open anything:

- **Battery, 90 days**: the level now, its line over 90 days and the estimate ("About 3 weeks left"). A rechargeable device says "Needs charging in about 3 weeks". Mains devices have no battery tile.
- **Signal, 7 days**: the average now (link quality for Zigbee and Thread, dBm for Wi-Fi, Bluetooth and Z-Wave), its line over the week with the weak signal limit as a dashed line, and one sentence: "Steady", "Lower than earlier this week", "Fell on Friday, below the limit since", "Weak for 3 days". The limit is the device's own when it has one (see [Limits for one device](#limits-for-one-device)).
- **Reports per day, 7 days**: today's count so far, a bar for each of the last 7 days (today's is paler, the day isn't over) and, once the device's [rhythm is learned](#learned-rhythm), its usual count as a dashed line with one sentence: "As usual", "A little fewer than usual", "Quiet since Tuesday". The usual count is the middle value of its complete days over the last two weeks. A day counts as quiet under a quarter of that.

A number turns red or amber only when Shepherd already lists that problem for the device (low battery, weak signal, offline or not heard from, chatty). A tile with nothing recorded yet is left out, and a device with no tiles has no strip. Click the battery or signal tile to jump to its card on the page (its tab in the side panel and pop-up). The reports tile opens the [Reports tab](#reports-tab), hour by hour. On a phone the tiles stack.

**Devices** at the top left, Esc, or any of the main tabs takes you back to where you were in the list. The address in the browser links straight to the device, so you can bookmark it. On a phone the sections stack.

![A device's page on a phone: the facts, the low battery problem and the three tiles under each other](../images/device-phone.png)

The page's tabs are **Overview**, **Timeline**, **Reports**, **Messages**, **Community** and **Notes**.

A tab only shows when it has something for this device: **Reports** needs at least one message in the last 7 days, **Messages** is left out for devices that don't come from Zigbee2MQTT, **Battery** (side panel and pop-up) for mains devices, and **Community** for a device with no known model. **Overview**, **Timeline** and **Notes** are always there. In [Simple mode](Configuration.md#simple-and-advanced-mode), where a new install starts, a device's page also leaves out **Messages**, commands, reporting, bindings, the route and the traffic. **Show them** at the bottom of the page brings them back for that device. When the tabs don't fit on one row, the last ones move into a **More** menu at the end of the row; the open tab always stays in the row. Shepherd remembers the tab you opened last in this browser and opens the next device on it, or on **Overview** when that device doesn't have the tab. A button elsewhere in the app that leads to one tab, such as **Notes**, still opens that tab.

**Overview** shows the device's sections as cards side by side:

| Card | What's on it |
| --- | --- |
| **When it alerts** | How long this device takes to alert, step by step, and its [expected reporting](#expected-reporting). See [When this device alerts](#when-this-device-alerts). |
| **Link quality** | Link quality now, its 24-hour average and the previous week's, a chart, the route through the mesh to the coordinator from the last [routing scan](Network-Map.md#routing-scans), and availability: 30-day [uptime](Health-Checks.md#uptime) and the latest outages. |
| **Battery** | Only for battery devices. See [Batteries](Batteries.md). |
| **Readings and reporting** | [Commands](#commands), [Reporting](#reporting), monitored readings with when each last changed, [Limits for this device](#limits-for-one-device), and any checks you've ignored for it, each with **Stop ignoring**. |
| **About** | Model, description, type, power source, firmware, first seen, IEEE address, Zigbee model ID, radio maker (worked out from the address, useful for devices Zigbee2MQTT couldn't identify), Home Assistant name and interview state. Then the **Critical device** and **Stored** switches, a firmware update when one is available, **Traffic and bindings** and **Capabilities** (folded), and the device's [actions](#actions). |
| **Trends** | Link quality and battery over time. See [Trends](#trends). |

The other tabs:

| Tab | What's on it |
| --- | --- |
| **Timeline** | The logbook first: joins, leaves, renames, interviews, reconfigures, firmware updates, battery changes, maintenance done, reporting changes, changes to its options in Zigbee2MQTT, and bindings added, removed, restored or unbound. Repeats are folded into one line, so eleven scans through the same router are one entry. Then every name the device has had, and its [replacements](#replacements). For an end device, the logbook also shows the router it connected through in each recent routing scan, and the one with the best link. |
| **Reports** | A heatmap of messages per hour over the last 7 days, and what changed in each hour. See [Reports tab](#reports-tab). |
| **Messages** | The last 50 messages to and from the device, live. Filter them by **State**, **Availability** and **Commands**, or **Pause** and **Copy** them. Nothing is kept after a restart. Zigbee2MQTT devices only. |
| **Community** | What other users think of this model. See [Community ratings](Community-Ratings.md). |
| **Notes** | Free-text notes, asset details, the [repair log](#repair-log) and [maintenance tasks](#maintenance-tasks). **Forget device** is at the bottom. |

**Next release:** below the messages, the **Messages** tab shows what [Zigbee2MQTT's log](Troubleshooting.md#zigbee2mqtts-log) says about the device.

![The Timeline tab: the logbook with a rename, the names the device has had and the router it connects through](../images/device-timeline.png)

![The Messages tab: the latest messages of a plug with their time, and the State, Availability and Commands filters](../images/device-messages.png)

![The Community tab: how other users rate this model and what their trackers measured](../images/device-community.png)

Other cards show only when they apply: **Where it is** ([photo](#photo-of-where-it-is)), **Bindings** ([Bindings](Bindings.md)), [Repair log](#repair-log), [Device settings](#device-settings), [Freezer or fridge](#freezer-or-fridge), [What is plugged in](#what-is-plugged-in) and [Stand-in](#stand-in).

![The Link quality card: now, the 24-hour average, the previous week, a chart, the route and the availability](../images/device-signal.png)

A link elsewhere in the app that points at a device's health, trends, info or battery opens **Overview** at that card.

### Reports tab

![The Reports tab: a square for each hour of the last 7 days, coloured by how busy the device was](../images/device-reports.png)

Shows when a device was busy or quiet, and what it was sending. The last 7 days are laid out by hour, today last. On a wide page each day is a row; in the side panel, the pop-up and on a phone each day is a column.

- **Colour** compares an hour with the device's own usual hour, the middle value of its hours with messages: **Less than usual** (under half), **Usual**, **More** (from 1.5 times) and **Far more** (from 4 times). An hour with no messages is grey. An hour with a dashed outline has no record: it is still to come, it was before the device's first message, or the clocks skipped it.
- **A dot** marks an hour in which something happened: the device went offline or came back, joined, left, moved or was re-paired, got new firmware, its reporting or its payload changed, or a routing scan found it on another router. A scan sees a router change some time after it happened.

Choose an hour to see its number of messages, how many only repeated the values before them, which readings changed and how often, and the events. With the keyboard, the arrow keys move between hours and Enter chooses one.

Good to know:

- What changed is recorded for Zigbee2MQTT devices only, from the version that added this tab, and kept for 8 days. Other devices show the counts and events.
- A message where only the link quality differs counts as a repeat. A button's action always counts as a change, also when it is the same button twice.
- The first message after Shepherd starts has nothing to be compared with, so an hour can have messages that could not be compared.
- A state Zigbee2MQTT sends again from its cache, for example after Home Assistant restarts, is not counted: the device sent nothing. Shepherd recognises it by its old `last_seen`, so this needs `last_seen` turned on in Zigbee2MQTT.
- At most 12 different readings are counted per hour.
- Hours when Shepherd was not running look quiet.

### Side panel and pop-up

If you'd rather keep the list in view, choose **Side panel** or **Pop-up dialog** under **Settings → Appearance & data → Device details** instead of **Full page**. The side panel sits next to the list on wide screens; phones get the pop-up. Both show the same sections as tabs: **Info**, **Health**, **Trends**, **History**, **Battery**, **Reports**, **Messages**, **Community** and **Notes**.

### Actions

From a device you can:

- **Reconfigure** it. Asks Zigbee2MQTT to re-send the device's reporting setup. This is the first fix for a [reading that is not changing](Health-Checks.md#reading-not-changing).
- **Rename or set area.** Renames the device in Zigbee2MQTT (and its Home Assistant entities with it), and sets its area in Home Assistant. Names can't contain `+` or `#` or end with `/`.
- **Update** its firmware over the air when an update is available. See [Firmware updates](Firmware-Updates.md).
- **Identify** it, when it can blink or beep. See [Identify](#identify).
- **Ping** it (mains devices only). See [Ping](#ping).
- **Change router**: move it to another router. See [Pairing and moving devices](Pairing-and-Moving-Devices.md).
- **What if it goes?** (routers only): see what would happen to the mesh if it lost power. See [What if a router goes](Network-Map.md#what-if-a-router-goes).
- **Can I do without it?** (Zigbee routers only): unplug it for a day and see how the other devices cope. See [Can I do without this router](Network-Map.md#can-i-do-without-this-router).
- **Walk test** (Zigbee2MQTT devices you can carry): take it from room to room with your phone and see where the network hears it. See [Walk test](Network-Map.md#walk-test).
- **Replace…** it with a new device, working or not, of the same or another model. See [Replacing a device](Replacing-a-Device.md).
- **Help me fix this** (offline, silent or weak devices): one thing to try at a time, checked live. See [Help me fix this](Health-Checks.md#help-me-fix-this).
- **Report for a helper**: a summary of the device to post when you ask for help, with the names left out. See [Report for a helper](Troubleshooting.md#report-for-a-helper).
- **Forget** it. See [Forgetting a device](#forgetting-a-device).
- **Next release:** **Zigbee2MQTT options** (Advanced mode): how Zigbee2MQTT treats this device's messages. See [Zigbee2MQTT options](#zigbee2mqtt-options).
- **Next release:** **Interview again** and **Set up again** (Advanced mode). See [Interviewing again](Pairing-and-Moving-Devices.md#interviewing-again) and [Putting everything back](Pairing-and-Moving-Devices.md#putting-everything-back-after-pairing-again).
- **Next release:** **Remove from Zigbee2MQTT**. See [Removed devices](#removed-devices).

The first actions that fit are buttons at the bottom of the **About** card. The rest are in its **More** menu.

**Next release:** the menu with the new actions in it:

![The More menu of a router in Advanced mode, from Reconfigure, Ping and Replace to Zigbee2MQTT options, Interview again and Remove from Zigbee2MQTT](../images/device-more-menu.png)

**Walk test**, **Can I do without it?** and **Report for a helper** each open a window of their own:

![Walk test: pick the device you will carry round the house](../images/walk-test.png)

![Can I do without this router: the three steps, what to expect and how the network is now](../images/do-without.png)

![Report for a helper: a summary of one device without names, areas or addresses, with Download and Copy](../images/helper-report.png)

Change router, replace and the Messages tab need Zigbee2MQTT. Reconfigure, rename, firmware updates and ping work for ZHA devices too, once you [allow changes to ZHA](ZHA-and-Matter.md#allow-changes-to-zha). See [ZHA and Matter](ZHA-and-Matter.md).

### Restoring lost bindings

A device's **Bindings** card lists its current bindings and any it has lost. A device without that card has them under **About → Traffic and bindings**. In Simple mode, press **Show them** at the bottom of the page first. Each lost binding has a **Restore** button, and **Restore all** appears when there are several. The same button is on the [Binding lost](Health-Checks.md#binding-lost) problem.

Restoring asks Zigbee2MQTT to re-create the binding. It works for bindings to another device, to a group, or to the coordinator (which it does with a reconfigure). It asks you first, and can take up to a minute per binding. A battery device may be asleep, so press a button on it just before you confirm. The result shows at the bottom of the screen.

**About → Traffic and bindings** also shows the device's traffic: messages an hour over the last 6 hours, its usual rate, messages in the last 24 hours, and Zigbee2MQTT's own message, leave and address-change counters.

## Critical devices

![The About card on a device's page: model, firmware, addresses, and the Critical device and Stored switches](../images/device-info.png)

Turn on **Critical device** in a device's **About** card for devices that must never fail quietly, such as smoke and leak sensors or the freezer plug. A critical device alerts sooner when it goes offline (after `critical_offline_minutes`, default 5), sends high-priority phone alerts, and alerts straight away during quiet hours. It has a red **Critical** tag and its own filter in the device list. See [Alerts and notifications](Alerts-and-Notifications.md).

## Freezer or fridge

In the **About** card of a device that sends a temperature, **Freezer or fridge** tells Shepherd where the sensor sits. It then gets its own **Freezer or fridge** card, with:

- **Now**: close to its normal, warmer than usual, above the limit, or not being watched because no temperature came in for hours;
- **Normal**: the typical temperature of the last two weeks, learned from 5 days of history. If the sensor was already in there, it is known at once;
- **Too warm above**: the limit, from the first day. -12 °C for a freezer and 8 °C for a fridge, or your own;
- **Alerts**: whether you get a message. The check only shows on Health until you turn alerts on; **Send alerts** does that for every freezer and fridge you watch.

A sensor that has been steadily cold for two days gets the card with a question. Shepherd never turns the watch on by itself, because a cold shed reads the same.

Temperatures are in °C, with °F behind them. Works for Zigbee2MQTT and ZHA sensors. Shepherd keeps one average an hour, so it can't show how often the compressor runs. What each problem means is in [Health checks](Health-Checks.md#freezer-or-fridge-too-warm).

When you [replace](Replacing-a-Device.md) the sensor, the new one takes over the watch and learns its own normal.

## Stand-in

Two motion sensors in one hallway, or two thermometers outside: one can fill in when the other fails. **Add a stand-in** in a Zigbee2MQTT sensor's **About** card (Advanced mode) names the other sensor. Home Assistant then gets **one new entity** for the two. Use that one in your automations and dashboards.

The entity shows the first sensor. It switches to the stand-in at once when the first sensor:

- is offline, has stopped reporting, has left Zigbee2MQTT, or is stored or off duty;
- sends an impossible reading; or
- has a reading that Shepherd's checks call stuck or not changing.

It switches back when the first sensor has been fine for 15 minutes and has sent a new reading, or sooner when the stand-in fails. If neither works, the entity is **unavailable**. It never shows an old value as the current one.

The **Stand-in** card on both devices' pages shows which one is in use, since when, and what is wrong with the other. Each switch is in the first sensor's history, and [Health](Health-Checks.md) lists it as **Stand-in in use**.

Good to know:

- Only the same reading in the same unit can be paired: motion, presence, door, vibration, leak, temperature, humidity, pressure, illuminance, CO₂, PM2.5, PM10 and soil moisture. A device can have a stand-in for each of its readings.
- **Leak sensors:** the entity is wet when either sensor says so, whichever is in use. The alarm stays when the wet sensor then goes quiet.
- **Smoke, gas and CO alarms** are never offered. Keep every one of them in your automations.
- The switch is only as quick as the failure is noticed. Zigbee2MQTT calls a battery device offline after about a day unless you set a shorter time, so a motion sensor with a dead battery can be missed for that long. Shepherd's **Stopped reporting** check is often quicker.
- A check you ignore on a sensor, or switched off, doesn't cause a switch either.
- When you [replace](Replacing-a-Device.md) one of the two, the new device takes its place and the entity stays the same. Forgetting one of them removes the entity.
- It needs `ha_entities` on. See [Home Assistant entities](Home-Assistant-Entities.md#sensors-with-a-stand-in).

## What is plugged in

In the **About** card of a Zigbee2MQTT plug that measures power, **What is plugged in** tells Shepherd what the outlet feeds: a fridge, freezer, washing machine, dishwasher, tumble dryer, pump, heater, something that is always on, or something else. You can add your own name for it. A double socket has one choice per outlet.

Shepherd then learns the normal power of that appliance and shows it in its own **What is plugged in** card. Each outlet has one row with its name, how it is doing and the power it draws now. Open the row for its normal and to change what it is or its name.

- **How it is doing**: as usual, uses more than usual, running without a break, no real power drawn, or why it isn't checked;
- **Normal**: the usual power while it runs and in between. For a washing machine, dishwasher or dryer the energy and time of one run;
- **Running**: for a fridge, freezer or pump, how much of the time it runs and how often it starts;
- **Learning**: how far it is, with a bar. It takes 7 days, or 8 runs of a washing machine, dishwasher or dryer. Nothing is flagged before that;
- **Alerts**: whether you get a message. The check only shows on Health until you turn alerts on; **Send alerts** does that for every appliance you set.

Picking another appliance starts the learning over. So does **Learn again**, for a new fridge in place of the old one. Changing only the name keeps what was learned.

When you [replace](Replacing-a-Device.md) the plug, the new one takes over the appliance and its normal.

Good to know:

- Shepherd only watches. It never switches the outlet.
- While the outlet is switched off, or the device is stored or off duty, nothing is checked or learned.
- It keeps sums of 6 hours for 28 days and the last 40 runs, not every power reading. That stays small, also for a plug that sends every second.
- What the plug sent while Shepherd was stopped is lost. After a power cut, up to 10 minutes more. After more than 2 hours without a message, a run or pause is timed from the start again.
- Anything above 10 W counts as running (5 W for something else, 0.5 W for always on). A fridge that uses more than that between its runs looks like one that always runs, so Shepherd can't tell when it doesn't stop.
- A plug that measures poorly at low power may show 0 W for a small load. That is then its normal.

What each problem means is in [Health checks](Health-Checks.md#appliance-not-running-as-usual).

## Stored devices

Some devices are only used for part of the year: Christmas lights, summer garden lights, a fan. While they're unplugged they would show as offline all season. Put them in storage instead.

A stored device keeps its history and its Home Assistant entities, but no check runs on it: no problem on Health, no alert. Its time offline doesn't count against its model's reliability or the community stats. A **Stored** tag marks it in the list, and the **Stored** filter lists every stored device.

- **One device:** turn on **Stored** in its **About** card. Turn it off to bring the device back.
- **Several at once:** tick them in the list, then **Store** in the bar.
- **Storage groups:** in **Settings → Stored devices**, make a group with **New group**, such as "Christmas lights". Tick its devices in the list, then **Add to group**. **Store all** and **Bring back all** act on the whole group. Deleting a group leaves its devices as they are.

**Settings → Stored devices** also lists every device in storage now, each with **Bring back**.

With **Come back by themselves** on (`storage_auto_resume`, the default), a stored device is checked again by itself once it's online after being away: plug the lights back in and they're watched again. A device stored while it's still online must go offline first, so storing lights before you take them down doesn't undo itself. Devices whose availability isn't tracked never come back by themselves. Turn the option off to keep devices stored until you bring them back.

## Devices off on purpose

[Off Duty](https://github.com/tempus2016/off-duty) is an integration for Home Assistant that knows when a device is meant to be off: its plug is switched off, it is out of season, or the house is on holiday. When it is installed, Shepherd asks it once a minute, and there is nothing to set up. Devices that follow another device's rule, such as the filament units of a printer, count as off duty with it.

While a device is off duty, no check runs on it: no problem on Health and no alert, also when it is critical. Going offline is not counted as an outage, so its uptime stays right. The list shows **Off duty** instead of **Offline**, and the device's page says since when and why.

Once it is back on duty, Shepherd watches it again. A device that then stays offline alerts after the usual time, counted from that moment. A device Off Duty has set to must stay on is watched as normal.

This works for every device Shepherd can link to its Home Assistant device: Zigbee, Matter, Z-Wave, Wi-Fi and Bluetooth.

## Expected reporting

![The When it alerts card: each step to an alert, and the expected reporting learned from the device's rhythm](../images/device-health.png)

Zigbee2MQTT decides when a device is offline: by default after 10 minutes for mains devices and 25 hours for battery devices. The [Stopped reporting](Health-Checks.md#stopped-reporting) check is quicker: it flags a device that has sent nothing for longer than its **reporting profile** allows, even while Zigbee2MQTT still shows it online. You'll find it in the **When it alerts** card, under **Expected reporting**.

### Learned rhythm

The app learns how often each device reports and how long it normally sleeps, by time of week. A device counts as learned after 7 days and 30 reports. Until then the card says **Learning this device** with how far it has got. What applies meanwhile is how long your other devices of the same model are normally silent (**Learn from the same model**, `learn_from_model`), or else the profile below.

Once learned, the card shows:

- **Rhythm**: how many days it was learned from.
- **Reports**: how often it usually reports, for example "every 5–10 min".
- **Sleeps**: its longest normal silence, and when that usually starts if it's always at the same time of day.
- **Alert**: how long a silence it takes to raise Stopped reporting, and whether that limit was learned ("auto") or set by you.

Only a device that reports on a steady timer gets a learned limit. A device that reports only when something happens, like a button or a remote, has no silence that says anything is wrong, and the card says so. If its type has a default profile that applies to it, the device may stay silent for as long as it normally does before it is flagged.

**Set my own** lets you pick the profile yourself. **Forget** clears everything learned for the device, and learning starts again.

A **Stopped reporting** alert based on the learned rhythm has a **Normal for this device** button. It accepts the current silence until the device reports again, then learns it as normal for that time of week.

Learning works for Zigbee2MQTT, ZHA and Matter devices. Turn it off with **Learn each device's rhythm** in **Settings → Checks** (`learn_rhythm`). Gaps keep being recorded while it's off, so turning it back on needs no new learning period.

### Time open

For a Zigbee2MQTT contact sensor the card also shows how long its door or window usually stays open, by time of day, and how long it takes before Health lists it as [open longer than usual](Health-Checks.md#open-longer-than-usual).

### Reporting profiles

| Profile | Flagged after |
| --- | --- |
| **Auto (learned)** | A silence longer than it normally is at that time of week. Not flagged until it has been learned. |
| **Reports on change** | 3 hours. For door and window sensors, leak and smoke alarms, buttons: events plus a regular check-in. |
| **Regular** | 1 hour. For sensors that report every few minutes. |
| **Chatty** | 15 minutes. For plugs and bulbs that report all the time. |
| **Custom…** | Your own time, from 30 seconds to 7 days, in seconds, minutes or hours. The card shows how often the device usually reports; set it a little above that. |
| **Off** | Never. |

A device without a profile of its own uses the **Default** for its type, set in **Settings → Checks → Default reporting profile by device type**. A default only starts once the device has shown, over a week, that it reports often enough for it. Until then the card says the default is waiting. Once a device is learned, its learned limit takes over from the default, but never makes it stricter.

A profile you set on a device, and a type default you changed by hand, always win over the learned limit.

The check is skipped while that device's network is offline, so a network outage raises one alert, not one per device. To set a Custom time for many devices at once, see [Configuration](Configuration.md).

## When this device alerts

The **When it alerts** card shows how long this device takes to alert, step by step: its last message, when Zigbee2MQTT marks it offline (with where that timeout comes from: the mains or battery default, set in Zigbee2MQTT, or set for this device), the offline alert delay, and its expected reporting. See [Alerts and notifications](Alerts-and-Notifications.md).

## Limits for one device

A device can have its own **Low battery at** level (battery devices) and **Reading unchanged for** time (devices with monitored readings) and **Weak signal below** link quality (Zigbee devices), under **Limits for this device** in the **Readings and reporting** card. Each row shows the value from Settings for comparison. A router or coordinator with devices on it also has **Most end devices**, used by [End devices per router](Network-Map.md#end-devices-per-router). **Use Settings values** removes the device's own limits.

## Identify

**Identify**, under **More** on a device's page, makes the device blink, beep or flash for a few seconds so you can find it. A Zigbee2MQTT device gets it when its definition supports identify; Shepherd sends `{"identify": "identify"}` to its `set` topic. A ZHA or Matter device gets it when Home Assistant has an **Identify** button for it, which Shepherd presses. Devices without either have no **Identify**. A battery device may be asleep and only react the next time it wakes.

## Ping

Mains devices have a **Ping** button. It reads one attribute (the Basic cluster's ZCL version, the same read Zigbee2MQTT's availability check uses) and shows how long the reply took, for example "Replied in 42 ms", or "No reply in 10 s". Nothing is written to the device. Battery devices sleep, so they have no Ping button.

Every night, the hour after the [routing scan](Network-Map.md#routing-scans) (04:00 when `networkmap_hour` is `-1`), the app pings each online router once, one at a time, 2 seconds apart. A router's **Trends** card shows the last 14 nights as **Nightly reply time, last 14 days**, and the [Router getting slower](Health-Checks.md#router-getting-slower) check uses them. 30 nights are kept.

Ping uses Zigbee2MQTT's `bridge/request/action` API, so it needs Zigbee2MQTT 2.7 or newer. The time includes the trip through MQTT and Zigbee2MQTT, a few milliseconds.

Matter devices have a **Ping** button too, once Home Assistant has linked the device. It asks Home Assistant's Matter integration to ping each of the device's addresses and shows how long the whole check took. Hover the result to see which addresses replied. Matter devices are not in the nightly router pings.

## Commands

Every command sent to a device is timed: any `<name>/set` message, from Home Assistant, an automation, a script or anything else. The time runs until the device sends a state message showing what was asked (on, off, a brightness and so on). Commands within 2 seconds of each other count as one. No reply within 10 seconds, or none before the next command, counts as missed.

The **Commands** section of the **Readings and reporting** card shows, for the last 7 days, how many commands were sent, the typical (median) reply time and how many were missed, with a chart of the typical reply per day. Commands sent while Zigbee2MQTT marks the device offline aren't counted.

The [Slow to respond](Health-Checks.md#slow-to-respond) and [Misses commands](Health-Checks.md#misses-commands) checks use these times.

## Reporting

Zigbee2MQTT tells each device when to report its values: no more often than a minimum interval, at least once per maximum interval, and whenever the value changes by a set amount. The **Reporting** section of the **Readings and reporting** card lists these in plain words, for example "Temperature: at least every 10 s, at most every 1 h, on a 0.1 °C change".

Settings that need a change are flagged, with the reason and the recommended values:

| Flag | When | Recommended |
| --- | --- | --- |
| **Drains the battery** | A battery device with any maximum interval under 5 minutes, or a minimum interval of 0 on a measurement that changes often (temperature, humidity, pressure, illuminance, CO₂, PM2.5, soil moisture). Every report wakes the radio. | Maximum 1 h, minimum 30 s, and a 0.2 °C or 1 % change instead of 0. Battery level: 1 h to 12 h. |
| **Floods the mesh** | A mains device reporting power, energy, current or voltage with a maximum interval of 5 seconds or less, or on every change with a minimum interval under a minute. Every router has to carry that traffic. | Maximum 1 h, minimum 10 s, and a small change instead of 0. |
| **May go silent** | A measurement with reporting turned off (maximum interval 65535), or a measurement the device has but no reporting set for it. The second only counts on devices that use configured reporting for something else: many (Aqara, most Tuya) send values without it. A value that changed in the device's other messages over the last 7 days isn't flagged: the section lists it as coming with the device's other reports. | Maximum 1 h. For missing reporting, **Reconfigure** asks Zigbee2MQTT to set up its defaults again. |

Recommended values change only the part that's wrong and keep the rest. **Use recommended** asks first, then sends the change to Zigbee2MQTT and logs a "reporting changed" event. A battery device may be asleep: press its button just before you confirm. When the device's message rate over the last 6 hours backs up a finding, the problem says so.

The [Reporting settings](Health-Checks.md#reporting-settings) check lists every device with a flag. Its **Review settings** button opens this section. Reporting settings are a Zigbee2MQTT feature.

### Reading it from the device

**Next release:** this section describes something that is finished but not out yet.

The list shows what Zigbee2MQTT once asked for. A device can have lost that, for example after a reset or a flat battery. **Read from the device** asks it for the settings it has now and corrects the list. If anything differs, Shepherd shows both and offers **Reconfigure**. Keep a battery device awake by pressing a button on it. If the device gives no answer at all, nothing changes.

![The Readings and reporting card: how often the battery and occupancy are reported, Read from the device, and Limits for this device](../images/reporting.png)

## Zigbee2MQTT options

**Next release:** this section describes something that is finished but not out yet.

**Zigbee2MQTT options**, in the **More** menu in Advanced mode, changes how Zigbee2MQTT treats one device's messages. Zigbee2MQTT keeps these, not the device:

- **For this model**: what Zigbee2MQTT offers for it, such as a calibration or the number of decimals.
- **For every device**: when it counts as offline, combining quick messages, a shortest time between messages, keeping the last message on the broker, and a few more under **Advanced**.

An empty field or **Default** uses Zigbee2MQTT's own default. Only what you changed is sent. Combining messages, the shortest time and **Ignore this device** need a restart of Zigbee2MQTT, which Shepherd then offers.

![The Zigbee2MQTT options window of a plug: when it counts as offline, combining quick messages, the shortest time between messages and more](../images/z2m-options.png)

## Device settings

The **Device settings** card lists the settings a Zigbee2MQTT device keeps itself, such as its motion sensitivity, its LED or what it does after a power cut, with the value Shepherd last heard. In Simple mode the card is there only when something changed by itself.

### Settings that changed by themselves

Pairing a device again, new firmware or a fault can put its settings back to the factory values without telling you. Shepherd remembers each value, and lists a setting here and on Health when it changed without a command:

- within 6 hours of the device being paired again or getting new firmware,
- within 10 minutes of it coming back on the network, or of **Check now**, or
- together with at least one other setting, at the same moment.

**Put back** sends the old value, after asking. **Keep the new value** makes the new one the value to compare with. The line also goes when the setting gets its old value back, or is changed with a command.

A change you make in Home Assistant, in an automation or in Shepherd is a command, so it is never listed. Zigbee2MQTT's own page sends no command that Shepherd can see. A single change made there is taken as the new normal, but one made soon after pairing, or several that arrive together, are listed: choose **Keep all**. Values that keep changing in normal use (a countdown), the first day of a new device, and changes made while Shepherd wasn't running are not listed.

Many devices report a setting only when asked. **Check now** asks for the settings that can be read; press a button on a battery device just before, so it is awake.

**Next release:** with Zigbee2MQTT 2.15 or newer, Shepherd waits for the answer and says when the device gave none, or which settings it left out.

Shepherd never sends settings to a lock, and never those that decide how a cover moves. They are listed, but change them in Zigbee2MQTT.

### Copy settings to others

**Copy to others** gives settings of one device to others of the same model. Tick the settings and the devices. **What changes** shows the old and new value for each device before anything is sent, and only values that differ are sent.

The result says for each device which settings it confirmed within a few seconds. A battery device sleeps most of the time, so its settings are often sent but not confirmed: press its button and use **Check now** on its page.

**Next release:** with Zigbee2MQTT 2.15 or newer, the result also says which settings failed and why, such as a device that is out of range or a value it doesn't take. **Put back**, **After a power cut** and the **Replace…** wizard do the same. An older Zigbee2MQTT doesn't say, so there a setting that failed shows as not confirmed.

Devices marked critical, locks and offline devices can't be ticked. Calibration and offsets belong to one device and aren't offered, nor are settings that make a device do something.

## Trends

![The Trends card: link quality over 30 days with a daily min–max band, and battery with a replacement marked](../images/trends.png)

The **Trends** card shows how a device's signal and battery have changed. Pick **24 h**, **7 d**, **30 d** or **90 d**.

- **Link quality (LQI)**: the hourly average for 24 h and 7 d, or the daily average for 30 d and 90 d, over a shaded band from each day's lowest to highest reading. A line marks the weak level (below 50).
- **Battery** (battery devices only): the daily readings, a mark for each battery replacement, and a dashed projection to when it reaches 10 %. The 24 h range shows the last 7 days of battery, because devices report it about once a day.

Point at a chart, or touch it on a phone, to see the date and value at that spot. This works on every chart in the sidebar.

Under the charts are the average LQI for the range, the LQI trend (change per month, or **Steady**), and for battery devices the drain per month and the month it reaches 10 %. The projection uses the same estimate as the **Battery** card, so it needs two weeks of falling readings since the last battery change. See [Batteries](Batteries.md).

## Names and areas from Home Assistant

The tracker links each device to its device in Home Assistant. For a linked device, the area and the name you gave it in Home Assistant come from Home Assistant.

The tracker follows Home Assistant's device, area and entity registries as they change. Rename a device or change its area in Home Assistant, or pair a new one, and the tracker shows it within about 5 seconds. You don't need to restart the app.

A device you've only just paired can have its area set straight away, from **Rename or set area** or the pairing dialog.

## What is recorded

For each device the tracker keeps:

- **Names.** The current name, every earlier name with the date it changed, and the Home Assistant name if you renamed it there.
- **Hardware.** Model, manufacturer, firmware version and date, power source, device type (router or end device).
- **Membership.** First seen, last seen, joins, leaves and the date it was removed.
- **Availability.** Online and offline changes, and outages used for the 30-day uptime.
- **Signal.** Hourly averages of link quality (LQI), kept for 14 days, and a daily average, minimum and maximum, kept for 90 days.
- **Battery.** One reading a day, kept for 400 days, plus your replacement records.
- **Bindings.** The current bindings Zigbee2MQTT reports, and any that disappeared. A binding removed with Zigbee2MQTT's Unbind is logged as unbound rather than lost. See [Binding lost](Health-Checks.md#binding-lost).
- **Traffic.** Hourly message counts, for the message rates, the [chatty device](Health-Checks.md#chatty-device) check and the usual gap shown under [Expected reporting](#expected-reporting). For Zigbee2MQTT devices also which fields changed in each hour, and how many messages repeated the same values, kept for 8 days for the [Reports tab](#reports-tab).
- **Rhythm.** The gaps between its messages, by time of week, for the [learned rhythm](#learned-rhythm).
- **Time open.** For Zigbee2MQTT contact sensors: per day and part of the day, how often the door was opened and its longest time open, kept for 45 days. See [Open longer than usual](Health-Checks.md#open-longer-than-usual).
- **Seeing motion.** For Zigbee2MQTT motion and presence sensors with an area: per day and part of the day, how often others in the area noticed somebody and how often the sensor did too, kept for 45 days. See [Motion sensor not seeing right](Health-Checks.md#motion-sensor-not-seeing-right).
- **Reply times.** For routers, the nightly [ping](#ping) time, kept for 30 nights.
- **Readings.** For temperature, humidity, pressure, CO₂, VOC, PM2.5 and soil moisture: the last value and when it last changed, for the frozen-reading check.
- **Commands.** How long the device took to answer each command, and which it missed. See [Commands](#commands).
- **Settings.** The last value of each of its own settings, at most 40, and the old value of those that [changed by themselves](#settings-that-changed-by-themselves).
- **Reporting.** The attribute reporting Zigbee2MQTT set up for it. See [Reporting](#reporting).

The **Activity** page shows the same events across all devices, newest first, grouped by day. Open it with **All activity** on the **Health** tab. It keeps the latest 3,000 events. When that is full, room is made first from devices with more than 50 events of one kind, such as a device that keeps going offline and online, so one noisy device doesn't push out the history of the others. After that, room is made from the networks that hold more than an equal share, so a restless Wi-Fi network doesn't push out the history of your Zigbee devices. **Settings → History → Share the history between networks** turns that off, and the oldest events of all go instead.

![The Activity page with all events: firmware updates offered, a binding added, settings changed and a routing scan](../images/activity.png)

## Incidents

![The Incidents view of the Activity page: one incident with its likely cause, a router that went offline, and the devices affected](../images/incidents.png)

The **Activity** page can show **Incidents** instead of **All events**. Your browser remembers the choice. An incident groups related problems on one network into one row, for example "Likely cause: router Garage plug offline · 23:10–23:40 · 14 devices affected, all back". Open a row to see its events and jump to the devices.

- Problem events are a device going offline, a device leaving, an interview failing, and Zigbee2MQTT going offline or restarting.
- A problem event starts an incident, or joins the open one on the same network if it comes within 10 minutes of that incident's last problem. Devices coming back are added to it later too.
- Only incidents with 3 or more devices, or with Zigbee2MQTT going offline or restarting, are shown. One device going offline on its own isn't an incident.
- A restart that touched no device and was over at once isn't listed. Turn off **Settings → History → Hide incidents that touched nothing** to see those too.
- An incident is **Ongoing** while one of its devices is still offline or Zigbee2MQTT is still down.

The likely cause is the first of these that fits:

| Likely cause | When |
| --- | --- |
| **Zigbee2MQTT or coordinator down** | Zigbee2MQTT went offline or restarted. |
| **The … network went down** | The same on a network that isn't Zigbee2MQTT (ZHA, Matter, Wi-Fi, Z-Wave, Bluetooth): the whole network went offline. |
| **Router … offline** | A router in the incident went down no later than devices that route through it (from the last routing scan), and at least one of them followed. |
| **Power loss in …** | 3 or more mains devices in one Home Assistant area went offline within 11 minutes of each other, while a battery device there stayed online. Skipped when a router that went offline explains all of them. |
| **Network-wide drop (interference or coordinator)** | 3 or more devices dropped within a minute of the start, through 2 or more different routers. |
| **Cause unknown** | None of the above. |

The last 50 incidents are kept. Incidents don't send notifications.

## Problem history

![The Problems view of the Activity page: the open problems with when each one opened and for how long](../images/problems.png)

**Activity** can also show **Problems**: every warning of the last 31 days with when it opened, when it cleared and how long it lasted, the open ones first. **Keep coming back** at the top lists a warning that opened three times or more on the same device, with the total time, so you can see what to fix for good or which limit to change. Press a row to open the device. At most 400 cleared problems are kept. A problem that was open before the app started keeping this list has no start time. Turn the view off with **Settings → History → Problem history** (`problem_history`).

## Effect of an upgrade

When Zigbee2MQTT or the coordinator firmware is upgraded, the tracker compares the network's week before with the week after: devices going offline and leaving, link quality, messages and router changes. The result is on **Network → Coordinator** under **More details**. See [Effect of an upgrade](Health-Checks.md#effect-of-an-upgrade).

The same section lists changes to Zigbee2MQTT's own settings. See [Zigbee2MQTT settings changes](Health-Checks.md#zigbee2mqtt-settings-changes).

## Reliability by model

![Reliability by model: each model with its devices, uptime, dropouts and battery life](../images/models.png)

**Upkeep → Models** (Advanced mode) groups your own devices by vendor and model, over the last 30 days. Each model shows:

- how many devices you have;
- uptime;
- dropouts a month;
- battery life, from devices with at least two recorded battery dates;
- failed interviews and re-pairs.

The worst models come first. **Sort models** also sorts by most devices or shortest battery life. Tap a model to list its devices. A model with just one device can't show a pattern, so it's never flagged. Time a device spent in [storage](#stored-devices) doesn't count.

### Device age

**Upkeep → Models → By device age** lists your devices oldest first, with their firmware and when it last changed. The age counts from the purchase date on the device's **Notes** tab, or else from when Shepherd first saw it. **Not updated in 2+ years** marks a device whose firmware hasn't changed for two years or more. Shepherd notices firmware changes only while it runs, so older ones are missing.

![By device age: each device with its purchase date, age, firmware and last firmware change](../images/device-ages.png)

## What your devices cost

**Upkeep → Costs** (Advanced mode) adds up what you paid for your devices, from the price on each **Notes** tab, what their batteries cost over the last 12 months and are expected to cost in the next 12, and what devices with a meter use in electricity. See [Battery costs](Batteries.md#battery-costs).

![Running costs: devices bought, batteries over the last and next 12 months, cost a year for each model and the electricity of metered plugs](../images/costs.png)

## Review of a month, three months or the year

**Upkeep → Review** sums up a month, three months or the year: time online, devices added and removed, batteries changed, messages, problems solved, the network score and the most and least reliable devices. See [Monthly review](Monthly-Review.md).

## Notes and asset details

![The Notes tab of a plug: Where it is with Add a photo, and Maintenance](../images/device-notes.png)

The **Notes** tab has a free-text note (up to 2000 characters) and asset fields: purchase date, shop, price, warranty end date, location and serial number. The note is saved when you leave the field, or with **Save note**, and a background refresh never clears what you're typing. Notes are a good place for "what is this, where is it, why was it removed?". They are included in the [CSV export](Backup-and-Data.md).

## Photo of where it is

A sensor behind the washing machine or above a ceiling panel is hard to find two years later. Add one photo per device that shows where it is, with a caption of up to 120 characters if you like. Use **Add a photo of where it is** on the device's **Notes** tab or in its **More** menu. On a phone or tablet you can take the photo there and then, or pick one you have; on a computer you pick a file.

Once a device has a photo, you see it where you are about to go looking. Press it to open it large:

- on the device's own page, under **Where it is**
- in [Help me fix this](Health-Checks.md#help-me-fix-this)
- in the **Battery replaced** dialog
- on a [battery day](Batteries.md#battery-day), as **See where it is** under the device

**Change photo** replaces the photo or only its caption. **Remove photo** deletes it at once.

A photo shows the inside of your home, so:

- It stays in Shepherd's own data folder. Shepherd never sends it anywhere. It is not in a copied report, a report for a helper, a community rating, the integration's diagnostics or the app's log.
- The page makes the photo smaller before it is sent to the app (at most 1280 pixels on the long side). Shepherd then keeps only the picture itself: the place it was taken, the time, the camera and everything else a phone writes into the file are removed.
- Anyone who can open Shepherd can see the photos. A browser may keep a copy for up to an hour after showing one.
- Shepherd's own backup file and settings file don't have the photos. Home Assistant's backup of the app does. See [Backup and data](Backup-and-Data.md#photos-of-devices).

A photo may be 1 MB after it is made smaller, and all photos together 60 MB, which is room for about 300. If that is full, or the disk has less than 100 MB free, the app says so and keeps what it has.

Renaming a device doesn't change its photo. When you [replace](Replacing-a-Device.md) a device with **Notes and asset details** ticked, the new one gets the photo, unless it has its own. A device you [forget](#forgetting-a-device) loses its photo: the file is deleted within about 20 minutes, once **Undo** is no longer possible.

## Maintenance tasks

![The Maintenance card under Upkeep: an overdue task and three that are due soon, each with Mark done](../images/maintenance.png)

Maintenance tasks are recurring jobs for a device, such as "Test smoke alarm" every month or "Check door sensor magnet alignment" every year. Add them on the device's **Notes** tab: a title, how often (1 day to 10 years), when it was last done and an optional note. Smoke, leak, door, motion and radiator devices offer a few suggestions; any text works. A device can have up to 20 tasks.

- The next due date is the last done date plus the interval. A task that was never done counts from the day it was added.
- **Mark done** sets today and adds a "maintenance done" entry to the device's logbook.
- **Upkeep → Maintenance** lists every task, with overdue ones and those due in the next 14 days first.
- An overdue task raises [Maintenance overdue](Health-Checks.md#maintenance-overdue).
- When you [replace](Replacing-a-Device.md) a device, its tasks move to the new one with its notes.

With the integration, the tasks are also a to-do list and a calendar. See [Integration and card](Integration-and-Card.md).

Tasks are part of the device's history, so they are in backups.

## Repair log

![The Repair log card: a sensor that was moved, marked Worked, with its date and note](../images/repair-log.png)

The repair log of a device lists what was tried when it had a problem, and whether that helped. It is on the device's **Notes** tab, and on its **Overview** while the device has a warning or has entries.

Shepherd adds these by itself, marked **Added by Shepherd**, when the device has a problem at that moment or had one in the last day:

- a battery change, recorded by you or detected
- the device paired again
- **Reconfigure** pressed in Shepherd
- a finished firmware update

A battery you change as a routine, on a device with no problem, isn't a repair and gets no entry. Add anything else with **Add a repair**: a new battery, paired again, moved, switched off and on, reconfigured, a firmware update, or something else in your own words. Each entry has a date and an optional note of up to 200 characters. If Shepherd already added the same thing that day, yours completes that entry.

Leave **Did it work?** on **Let Shepherd work it out** and Shepherd compares the problems the device had at the time with what its health checks find afterwards:

| Result | Meaning |
|---|---|
| **Works so far** | The problem has been gone for 3 days. |
| **Worked for 4 months** | It was gone for 3 days or more, then came back. |
| **Did not help** | It was still there after 3 days, came back within 3 days, or was still there when you tried the next thing. Two things done within half an hour of each other share one result. |
| **Too early to tell** | Less than 3 days have passed, or the check is ignored or switched off, so Shepherd can't tell. |
| **No result** | Shepherd knew of no problem at that time. Say yourself whether it worked. |

Your own answer always wins, and you can change it with the pencil button. A result is a good hint, not proof: a problem can also go away by itself.

When the same problem returns, the device's page says what helped before, such as **Last time: New battery, worked for 4 months**. If nothing has worked yet, it names the last thing that did not help.

- A device keeps its 30 newest entries. They are part of the app's backups.
- When you [replace](Replacing-a-Device.md) a device with **Notes and asset details** ticked, the new device gets a copy, with the results fixed as they were.
- Removing a battery entry here leaves the battery change itself on the Battery tab.
- Your notes stay in Shepherd. They are not in a report you share, a community rating, the metrics or the app's log.
- Problems from more than a month ago can't be looked up, so an entry with an older date has no result unless you give one.

## Safety tests

**Upkeep → Maintenance** has a **Safety tests** card when Zigbee2MQTT has smoke, gas, CO or water leak sensors. It lists each one with its last test, the result and when the next test is due.

![The Safety tests card: smoke alarms and leak sensors with their last test and when the next one is due](../images/safety-tests.png)

A test checks that the sensor's signal gets through to Shepherd over your Zigbee network. **It doesn't check that the sensor detects smoke, gas or water.** Follow the maker's instructions for that.

1. Tick the sensors and choose **Start test**. Pick how long Shepherd should listen: 5 to 60 minutes.
2. Press the test button on each sensor, or put a damp cloth on a leak sensor.
3. A sensor whose signal arrives is ticked off with the time. When the time is up, the others are noted as "No signal" and stay due.

**Your automations and sirens react to a test as they do to a real alarm.** Shepherd only listens: it doesn't silence, delay or change any alarm.

- An alarm outside a test never counts as one. During a test Shepherd can't tell a real alarm from a test, so check that each signal is the one you set off.
- A test doesn't start for a sensor whose alarm is on already. Check that alarm first.
- Old states that the broker or Zigbee2MQTT sends again don't count.
- Some models don't send anything when their test button is pressed. They always show "No signal": test those another way.
- If Shepherd restarts during a test, it carries on. A sensor not heard by the end is then noted as "Not known", because its signal may have come while Shepherd was away.
- **Stop the test** ends it early. Sensors not heard by then get no result.

**Set reminder** adds a recurring [maintenance task](#maintenance-tasks) to the ticked sensors, every 30 days unless you change it. A test ticks the task off when the signal arrives. **Mark done** works too, but adds no result here.

The last 24 tests of each sensor are kept with its history and are in backups.

## Holiday check

**Upkeep → Maintenance → Holiday check** answers "what will fail while we are away?". Choose **Check my dates**, pick when you leave and when you are back, and Shepherd lists what may need attention first:

- **Safety sensors** (leak, smoke, gas and CO) with any problem come first.
- **Fix before you leave**: devices or networks that are offline, batteries that are low, and batteries expected to be nearly empty before you are back.
- **Worth a look**: devices that dropped out 4 times or more in the last 30 days, weak or falling signal, batteries that only just last, a router that is the only way to the coordinator for 5 or more devices, and [maintenance tasks](#maintenance-tasks) due before you are back.
- **Batteries that can't be judged**: no estimate yet, no level, a level that can't be trusted, or a new battery with no reading since. Shepherd doesn't call these fine.

It uses the same battery estimates, health checks and routing scan as the other pages. Rechargeable devices are included, with a note to charge them. The end of the report says what was checked and what wasn't, such as a check you switched off, a network without a routing scan, or a problem you ignored. An empty report means nothing was found today; a device can still fail without a warning.

![A holiday check: safety sensors first, then what to fix before you leave and what is worth a look](../images/holiday-check.png)

The return can be up to a year away. Past 90 days the report says that battery estimates are rough.

Shepherd doesn't save your dates. They are used for that one report and are not in the app's log, its history, backups, notifications or MQTT.

## After a power cut

**Upkeep → Maintenance** has an **After a power cut** card: what each mains-powered light, plug and switch does when the power comes back. It answers the question before the next cut does, such as whether every bulb in the house will come on at 3 in the morning. Devices are listed by room in these groups:

- **Comes on**, **Stays off** and **Goes back to what it was**.
- **Something else**: a value that is none of these, such as `toggle`, or a memory setting that is switched off. The value is shown as Zigbee2MQTT sends it.
- **Not known**: the device has the setting but has never sent its value. **Ask the devices** requests it, for up to 30 devices at a time and not twice within a minute.
- **Can't be set**: Zigbee2MQTT offers no such setting for the model.

A device with several outlets has one line for each.

![The After a power cut card: seven lights that come on when the power is back, and five devices that go back to what they were](../images/power-cut.png)

To change what devices do, tick them and choose **Stay off**, **Go back to what it was** or **Come on**. A message first says how many change. Shepherd then sends each device its setting (`power_on_behavior`, or the name its model uses) and waits a few seconds for it to answer. Nothing switches on or off. **Undo** puts back the values they had. A ticked device that doesn't offer the choice is left as it is, and offline devices can't be ticked.

The card covers Zigbee2MQTT devices. It isn't there when none of them has the setting, and battery devices are left out.

## Replacements

The easiest way to swap a device for a new one is the [replacement wizard](Replacing-a-Device.md). It moves the name, area, bindings and notes for you, and links the two histories.

If you replace a device yourself and give the new one the same name, the tracker notices that a removed device had that name and shows **Possibly replaces …** with a **Link** button on the **Timeline** tab. Linking:

- shows the old device's history on the new one;
- copies the note, asset details and [photo](#photo-of-where-it-is) across if the new device has none;
- adds a "linked" entry to both logbooks.

You can unlink them again from the new device.

## Removed devices

A device that leaves stays in the tracker with status **Removed**, along with its names, notes and history. That's how a device that rejoins later as `0x…` can still be recognised: its IEEE address doesn't change, so it picks up its old record. A removed device's page says **Removed from Zigbee2MQTT** with the date, and has a **Forget** button right there.

**Next release:** **Remove from Zigbee2MQTT**, in the **More** menu of a device's page, takes a device off the network from Shepherd. See [Removing a device](Pairing-and-Moving-Devices.md#removing-a-device).

![The question before a device is removed, with Keep its settings, Don't let it join again and Clear what Zigbee2MQTT learned about it](../images/remove-device.png)

### Devices not listened to

When the app stops listening to a network, its devices are frozen and marked **Not listened to**. That happens when you switch from Zigbee2MQTT to ZHA or back, or remove a base topic from `base_topics`. They keep their history and show under **Removed or not listened to**. They get no checks, alerts, MQTT sensors or requests, and they're left out of Upkeep, the weekly summary, the Prometheus metrics and the integration's counts and cards. If the app listens to that network again, they pick up where they left off. A device you re-pair onto the other stack moves across and keeps its history. See [ZHA and Matter](ZHA-and-Matter.md).

### Forgetting a device

**Forget** deletes a device and all its history from the tracker. It's on the **Removed from Zigbee2MQTT** notice of a removed device, and as **Forget device** at the bottom of the **Notes** tab. It asks first and says what goes: former names, events, the note and the photo. If the device is still in Zigbee2MQTT, it reappears straight away with an empty history, so only forget a device you never want to see again.

The message that confirms it has an **Undo** button, which brings the device back with its history, notes and replacement links. The app holds a forgotten device for 10 minutes, or until it restarts; after that it is gone for good.

To clear out many removed devices at once, pick **Removed or not listened to** under **More filters**. A bar above the list offers **Forget all N removed devices**. It follows the search, so you can narrow the list first, and asks before it deletes anything. It only covers devices removed from their network, not devices of a network the app doesn't listen to.

A forgotten device stays forgotten: a later [history import](Backup-and-Data.md) skips it. If it joins the network again, it's tracked as a new device.
