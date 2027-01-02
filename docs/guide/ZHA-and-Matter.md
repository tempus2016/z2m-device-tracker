# ZHA and Matter

The app reads Zigbee2MQTT by default. It can also read Home Assistant's ZHA integration and its Matter integration. Both are in beta, so please [report anything that looks wrong](https://github.com/tempus2016/z2m-device-tracker/issues).

## Choosing what the app reads

The switches in **Settings → Sources** choose the sources. Any mix can be on. Press **Save and restart** after changing one. The same switches are on the app's **Configuration** tab, as the options below.

![Settings → Sources: Zigbee2MQTT on with its base topic, and switches for ZHA, Matter, Bluetooth, Wi-Fi, Z-Wave and picked devices](../images/settings-sources.png)

| Option | Default | What it reads |
| --- | --- | --- |
| `zigbee2mqtt` | `true` | Your Zigbee2MQTT networks, one per entry in `base_topics`, over MQTT. |
| `zha` | `false` | Home Assistant's ZHA integration. |
| `matter` | `false` | Home Assistant's Matter integration, over Thread or Wi-Fi. |
| `zwave` | `false` | Home Assistant's Z-Wave JS integration (beta). See [Z-Wave](Z-Wave.md). |
| `wifi` | `false` | The devices of Home Assistant integrations you tick, such as ESPHome and Shelly (beta). See [Wi-Fi and Bluetooth devices](Wi-Fi-and-Bluetooth.md). |
| `bluetooth` | `false` | Home Assistant's Bluetooth devices and receivers (beta). See [Wi-Fi and Bluetooth devices](Wi-Fi-and-Bluetooth.md#bluetooth-beta). |
| `hue` | `false` | Read the devices of a Philips Hue bridge from Home Assistant (beta). See [Philips Hue and deCONZ](Hue-and-deCONZ.md). |
| `deconz` | `false` | Read the devices of a deCONZ gateway from Home Assistant (beta). See [Philips Hue and deCONZ](Hue-and-deCONZ.md). |
| `picked` | `false` | Watch devices and entities you pick from Home Assistant yourself (beta). See [Picked devices](Picked-Devices.md). |

Each source shows as its own network: ZHA as **ZHA**, Matter as **Matter**, next to your Zigbee2MQTT networks. The tools that need Zigbee2MQTT stay available for the Zigbee2MQTT devices.

![The Devices tab with several sources on: each device has a badge such as Zigbee, Bluetooth or Matter](../images/all-networks.png)

ZHA and Matter are read through Home Assistant, not MQTT. If you turn off `zigbee2mqtt` and only read ZHA or Matter, no MQTT broker is needed.

Both are read-only by default. The app sends something only when you ask for it: **Identify** and, for Matter, **Ping** on a device's page. With [Allow changes to ZHA](#allow-changes-to-zha) on, it can also ask ZHA for a routing scan and a coordinator backup, open pairing, change groups and bindings, and update, reconfigure, rename and ping its devices when you press the button for it.

Older installs had a single `zigbee_stack` option. It is replaced by these switches. An install set to `zigbee_stack: zha` keeps reading ZHA only until you change one of the switches.

## ZHA (beta)

Turn on **ZHA** in **Settings → Sources** and press **Save and restart**. Turn off **Zigbee2MQTT** as well if you don't run Zigbee2MQTT.

### What works with ZHA

- The device list and its history: added, removed, renamed and rejoined.
- Last seen, and online and offline with offline alerts. ZHA's own availability timeouts decide when a device is offline; the offline alert delay applies on top.
- Link quality, with the weak and dropping signal checks, and the **Link quality stuck** check.
- Battery level, low battery alerts and battery predictions.
- Readings, from the sensors ZHA adds to Home Assistant, with the **Reading not changing**, **Measurement stuck**, **Impossible reading**, **Sensors that disagree** and **Freezer or fridge too warm** checks. See [Readings with ZHA](#readings-with-zha).
- **Device joined** and **Device left** alerts. ZHA sends no join or leave events, so the app raises them when a device appears in or goes from ZHA's device list.
- The mesh map, from ZHA's neighbour scans. ZHA runs these by itself every few hours. The app takes a new map when the mesh has changed and settled, or once a day. See [Network map](Network-Map.md).
- The radio channel view.
- **Network → Coordinator**: outages, devices that left this week, and ZHA's [coordinator backups](#coordinator-backups).
- The learned rhythm and **Stopped reporting**. The timing is to the nearest minute, because the app polls ZHA.
- ZHA's [groups](#groups-with-zha), with their members and history, and the **Group members offline** check.
- Which devices can control which, and [bindings](Bindings.md#with-zha) made from Shepherd.
- Matching devices to Home Assistant areas and names.
- Shepherd's sensors on each device's page in Home Assistant, added by the integration. See [ZHA devices](Home-Assistant-Entities.md#zha-devices).

ZHA doesn't report RSSI on every coordinator.

### Readings with ZHA

The app reads each device's temperature, humidity, pressure, CO₂, VOC, PM2.5, soil moisture, power, energy, current and voltage from its Home Assistant sensors, and converts units where it needs to (°F to °C, kW to W). If you change a sensor's unit in Home Assistant, the checks still work.

- **"Still reporting" means ZHA still hears the device.** ZHA tells Home Assistant only when a value changes. So a value counts as reported again each time ZHA has heard anything from the device since the last look, once a minute at most. A device ZHA hasn't heard from never counts as stuck: that is a job for the offline and stopped reporting checks.
- **A value that comes back** after ZHA or Home Assistant restarts isn't taken as a new reading.
- **A plug with several outlets** gets one reading per outlet, named after its endpoint: `power_1`, `power_2`. Of several temperature or humidity sensors on one device, only the one on the lowest endpoint is checked.
- **Left out:** disabled sensors, diagnostic sensors such as the chip's own temperature, the second and third phase of a three-phase meter, and the temperature inside a thermostat's climate entity.
- **To fix a stuck reading,** use **Reconfigure** on the device's page. It needs [Allow changes to ZHA](#allow-changes-to-zha). Calibration isn't offered.
- **Learning starts from scratch.** Measurement stuck needs a day or more of changing values before it can alert, and Sensors that disagree needs 7 days.

These readings don't count as messages, so they don't change **Reports per day**, the learned rhythm or the device's last seen.

### Allow changes to ZHA

**Settings → Sources → Allow changes to ZHA** (`zha_actions`) is off by default. While it is off, the app only reads ZHA. With it on you get:

- **Run routing scan** for the ZHA network, and [Scan after a change](Network-Map.md#scan-after-a-change);
- **Back up now** under **Network → Coordinator**;
- **Pair device** on the **Devices** tab, also for [devices with an install code](#pairing-with-zha);
- **firmware updates** for ZHA devices. See [Firmware updates](Firmware-Updates.md#zha-devices);
- **Reconfigure**, **Rename** and **Ping** on a ZHA device's page;
- **New group**, **Change members** and **Delete** under **Network → Groups**;
- **Bind** and **Unbind** on a device's page. See [Bindings with ZHA](Bindings.md#with-zha).

A scan and a backup change no device. A scan adds radio traffic for a few minutes. Pairing lets new devices join your network while it is open. Nothing is sent to a device until you press its button, and a lock, an alarm or a device marked critical gets a warning of its own before an update, a reconfigure, or a change to a group or binding.

- **Reconfigure** has ZHA interview the device again and set up its bindings and reporting. It takes up to 90 seconds, and the device's entities may be unavailable for a moment. Shepherd counts what the device confirmed: it says so when some parts weren't, and calls it failed when nothing was. Don't pair another device meanwhile, because ZHA doesn't say which device an answer came from.
- **Rename** changes the device's name in Home Assistant, which ZHA shows too. Entity IDs stay as they are, unlike a rename in Zigbee2MQTT.
- **Ping** reads one value from the device and times the answer, including the way through Home Assistant. It is there for devices ZHA lists as mains powered. ZHA devices aren't pinged at night, so they have no reply time chart.

### Pairing with ZHA

**Pair device** works as it does [for Zigbee2MQTT](Pairing-and-Moving-Devices.md#pairing-a-new-device): pick the **ZHA** network, how long to keep pairing open, and the whole network or one router. Each device that joins goes through **Joined**, **Interviewing**, **Setting up** and **Ready**. Once it is ready, set its area and battery type there. To rename it, use **Rename** on its page or do it in Home Assistant.

- **Not finished** means ZHA hadn't said the device was ready when Shepherd stopped waiting, 2 minutes after pairing closed. ZHA doesn't report a failed interview, so look for the device in ZHA before you pair it again.
- **A device that is already in ZHA** may come back without ZHA announcing it, and then it isn't listed in the dialog.
- **One router:** if that router can't be reached, ZHA still answers that all is well. If nothing joins, try the whole network.
- **Install codes:** type the 32 or 36 characters of the code and the device's address (IEEE, EUI64 or MAC on the label), or paste the text of its QR code, which holds both. ZHA doesn't take shorter codes. With a code, pairing always opens on the whole network. Shepherd checks the code first and sends nothing if it has a mistake.
- **"Hasn't answered yet":** with an install code, coordinators with a Texas Instruments chip only answer when the time is up. Devices can join meanwhile. Until then, such a coordinator may only accept devices with an install code.
- **Home Assistant's log:** Home Assistant turns on ZHA's debug log while Shepherd listens for new devices, as its own page for adding a device does. That log can hold Zigbee keys, so look through it before you share it.

Shepherd doesn't keep the install code. **Activity** only says that one was added.

### Groups with ZHA

**Network → Groups**, in Advanced mode, lists ZHA's groups with their members. The app reads them every 5 minutes, also with **Allow changes to ZHA** off, so a change made in ZHA itself shows within that time.

**Next release:** each group starts closed. Tap it to see and change its members.

When you add or remove a member, the device itself has to answer. Shepherd reads the group back afterwards and names every device that didn't. An offline device can't be added.

**Delete** first asks every member to leave, then deletes the group. A member that didn't answer may still listen to the old group. ZHA has no command to rename a group.

### Coordinator backups

ZHA makes a backup of its coordinator every day by itself. The app reads them once an hour, also with **Allow changes to ZHA** off, and keeps the last 10 versions under **Network → Coordinator**, with what changed between them. **Download** gives you the file in ZHA's own format, for restoring in Home Assistant.

A backup holds your Zigbee network key, so keep a downloaded file private. The key itself is never shown on the page or written to the log.

The [Coordinator backup](Health-Checks.md#coordinator-backup) check warns when ZHA has no backup, or none from the last 3 days.

### Moving between ZHA and Zigbee2MQTT

**Upkeep → Maintenance → Move between ZHA and Zigbee2MQTT** makes a checklist for moving devices, in either direction, and carries their history over. It pairs nothing and removes nothing: you do both, and Shepherd follows.

![Move between ZHA and Zigbee2MQTT: what to know first, the direction, and the devices to move with routers first](../images/migration.png)

Before you start:

- ZHA and Zigbee2MQTT can't use the same coordinator at the same time. To move devices bit by bit you need a second coordinator. With only one, you switch it over completely, and devices you haven't paired again yet stop working until you do.
- A Zigbee device can be on one network only, so each one has to be reset and paired again.
- Shepherd has to read both. See [Choosing what the app reads](#choosing-what-the-app-reads).

How it goes:

1. Pick the direction and the devices, then **Make the plan**. Routers come first, the ones nearest the coordinator at the top when a routing scan knows the way, then other mains devices, then battery devices.
2. Open a device in the plan to see what it needs: the groups, bindings and settings Shepherd knows of, and the automations that use it. Shepherd can't see ZHA's groups and bindings, or read dashboards, and says so.
3. Press **I'm moving it now**, open pairing on the new side, and reset the device. The device's offline alerts are held back for 2 hours, or longer if you press **More time**. A critical, smoke, gas, CO or leak device keeps its alerts. Your own ignored checks aren't touched.
4. When the new side lists the device, the plan says **Seen**. Until you confirm, its record stays with the old side.
5. **Carry over** moves the record with its history, notes, battery record and limits. You choose whether the name, the area and the Home Assistant entity IDs go along. You can also carry over all the seen devices at once.
6. Remove the device from the old side yourself. When it is gone from that list, the plan marks it **Done**. If the old side is switched off for good, use **Mark as done**.

An entity ID is only carried over when there is one sure match, for example one switch on both sides. The rest are listed so you can rename them by hand. If the old entity still exists, it gets `_old` at the end of its ID. Automations that pick the device itself, and not an entity, have to be pointed at the new one; the plan lists those it finds.

The plan is kept when the app restarts and is part of a [backup](Backup-and-Data.md#backup-and-restore). You can skip a device, pause the move, or end it. Ending changes nothing on either network, and devices you carried over stay where they are.

### Zigbee2MQTT only

These parts need Zigbee2MQTT. They don't work for ZHA devices, and are hidden when the app reads no Zigbee2MQTT network:

- reporting settings, moving a device to another router and replacing a device;
- overnight firmware updates, nightly pings and sending commands;
- the **Broker** section, Zigbee2MQTT health and settings, retained messages and broker statistics;
- the **Messages** tab on a device's page;
- importing Zigbee2MQTT history.

When the app reads ZHA only, `base_topics` and `z2m_panels` are ignored, and **Settings → Checks** lists only the checks that can fire with ZHA.

The first time the app starts with ZHA only, it removes the sensors it made over MQTT while it read Zigbee2MQTT, so they don't stay in Home Assistant as unavailable. That is the only time it talks to the broker. If there is no broker any more, it skips this.

## Matter (beta)

Turn on **Matter** in **Settings → Sources** and press **Save and restart**. The app reads Home Assistant's Matter integration once a minute.

For each Matter device you get:

- its history: added, removed and renamed;
- when it last reported, and online and offline with offline alerts;
- battery level and forecasts;
- the learned rhythm and **Stopped reporting**;
- its own page, with a link to its Home Assistant device page, where its area, name, Battery Notes and the automations that use it are.

A device's last report is the newest time any of its sensors or switches reported to Home Assistant. It counts as offline when every one of its entities is unavailable. A light or plug that only reports when it is used will look quiet. If it shouldn't be checked for silence, set its reporting profile to **Off** on its page.

With a recent Matter server (Home Assistant's Matter Server app 9 or newer), the app also reads each device's role and, for Thread, the links between devices for the map. A new map is stored when the links change, or once a day. If the Matter server returns an error, the app asks again ten minutes later.

### Thread networks and border routers

With the Matter network picked, **Network → Thread** shows your Thread networks and border routers, and three checks watch them. See [Thread](Thread.md).

Matter devices have no IEEE address, so the app gives each one a tracker ID made from its Matter ID. It starts `0xff4d` and shows on the device's page.

Zigbee2MQTT's tools (firmware updates, reporting settings, pairing, bindings, replacing and reconfiguring) aren't available for Matter devices.

## Other sources

These have their own pages: [Z-Wave](Z-Wave.md), [Wi-Fi and Bluetooth devices](Wi-Fi-and-Bluetooth.md), [Philips Hue and deCONZ](Hue-and-deCONZ.md) and [Picked devices](Picked-Devices.md).

## Networks the app no longer listens to

Turn a source off, or remove a base topic from `base_topics`, and its devices are frozen. They keep their history and stay in **Devices** under **Removed or not listened to**, marked **Not listened to**.

A frozen device gets no checks, alerts, MQTT sensors or requests. It is left out of Upkeep, the weekly summary, the [Prometheus metrics](Prometheus-Metrics.md) and the integration's counts and cards.

If the app listens to that network again, its devices pick up where they left off. A device you re-pair onto another stack, from Zigbee2MQTT to ZHA for example, moves across and keeps its history.

The **Forget all N removed devices** bar on the **Removed or not listened to** chip doesn't touch frozen devices. Forget one by hand if you don't want it any more.

## Integration actions

The integration finds ZHA and Matter devices in Home Assistant's device list, so its cards and sensors include them.

| Action | ZHA and Matter devices |
| --- | --- |
| `z2m_tracker.battery_replaced` | Yes |
| `z2m_tracker.mute_device` | Yes |
| `z2m_tracker.add_note` | Yes |
| `z2m_tracker.reconfigure` | ZHA only, with [Allow changes to ZHA](#allow-changes-to-zha) on |
| `z2m_tracker.ota_update` | ZHA only, with that setting on and the device named |

The last two refuse a ZHA lock, alarm or device marked critical, because nobody is there to confirm. Without a device, `z2m_tracker.ota_update` leaves ZHA devices out. See [Assist and actions](Assist-and-Actions.md#actions).

