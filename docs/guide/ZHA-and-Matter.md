# ZHA and Matter

The app reads Zigbee2MQTT by default. It can also read Home Assistant's ZHA integration and its Matter integration. Both are in beta, so please [report anything that looks wrong](https://github.com/tempus2016/z2m-device-tracker/issues).

## Choosing what the app reads

Three switches on the app's **Configuration** tab choose the sources. Any mix can be on. Restart the app after changing one.

| Option | Default | What it reads |
| --- | --- | --- |
| `zigbee2mqtt` | `true` | Your Zigbee2MQTT networks, one per entry in `base_topics`, over MQTT. |
| `zha` | `false` | Home Assistant's ZHA integration. |
| `matter` | `false` | Home Assistant's Matter integration, over Thread or Wi-Fi. |
| `zwave` | `false` | Home Assistant's Z-Wave JS integration (beta). |
| `bluetooth` | `false` | Home Assistant's Bluetooth devices and receivers (beta). |

Each source shows as its own network: ZHA as **ZHA**, Matter as **Matter**, next to your Zigbee2MQTT networks. The tools that need Zigbee2MQTT stay available for the Zigbee2MQTT devices.

ZHA and Matter are read through Home Assistant, not MQTT. If you turn off `zigbee2mqtt` and only read ZHA or Matter, no MQTT broker is needed.

Both are read-only. The app never sends anything to ZHA, Matter or your devices.

Older installs had a single `zigbee_stack` option. It is replaced by these switches. An install set to `zigbee_stack: zha` keeps reading ZHA only until you change one of the switches.

## ZHA (beta)

Turn on `zha` and restart the app. Turn off `zigbee2mqtt` as well if you don't run Zigbee2MQTT.

### What works with ZHA

- The device list and its history: added, removed, renamed and rejoined.
- Last seen, and online and offline with offline alerts. ZHA's own availability timeouts decide when a device is offline; the offline alert delay applies on top.
- Link quality, with the weak and dropping signal checks, and the **Link quality stuck** check.
- Battery level, low battery alerts and battery predictions.
- **Device joined** and **Device left** alerts. ZHA sends no join or leave events, so the app raises them when a device appears in or goes from ZHA's device list.
- The mesh map, from ZHA's neighbour scans. ZHA runs these by itself every few hours. The app takes a new map when the mesh has changed and settled, or once a day. See [Network map](Network-Map.md).
- The radio channel view.
- The learned rhythm and **Stopped reporting**. The timing is to the nearest minute, because the app polls ZHA.
- Matching devices to Home Assistant areas and names.

ZHA doesn't report RSSI on every coordinator.

### Zigbee2MQTT only

These parts need Zigbee2MQTT. They don't work for ZHA devices, and are hidden when the app reads no Zigbee2MQTT network:

- firmware updates, reporting settings, pairing, bindings and replacing a device;
- ping, renaming from the app, sending commands, and the network scan button;
- the **Coordinator**, **Broker** and **Groups** sections, Zigbee2MQTT health and settings, retained messages and broker statistics;
- the **Messages** tab on a device's page;
- the MQTT sensors the app adds to each device (`ha_entities`);
- importing Zigbee2MQTT history.

When the app reads ZHA only, `base_topics` and `z2m_panels` are ignored, and **Settings → Checks** lists only the checks that can fire with ZHA.

The first time the app starts with ZHA only, it removes the sensors it made over MQTT while it read Zigbee2MQTT, so they don't stay in Home Assistant as unavailable. That is the only time it talks to the broker. If there is no broker any more, it skips this.

## Matter (beta)

Turn on `matter` and restart the app. The app reads Home Assistant's Matter integration once a minute.

For each Matter device you get:

- its history: added, removed and renamed;
- when it last reported, and online and offline with offline alerts;
- battery level and forecasts;
- the learned rhythm and **Stopped reporting**;
- its own page, with a link to its Home Assistant device page, where its area, name, Battery Notes and the automations that use it are.

A device's last report is the newest time any of its sensors or switches reported to Home Assistant. It counts as offline when every one of its entities is unavailable. A light or plug that only reports when it is used will look quiet. If it shouldn't be checked for silence, set its reporting profile to **Off** on its page.

With a recent Matter server (Home Assistant's Matter Server app 9 or newer), the app also reads each device's role and, for Thread, the links between devices for the map. A new map is stored when the links change, or once a day. If the Matter server returns an error, the app asks again ten minutes later.

### Thread networks and border routers

With the Matter network picked, **Network → Thread** shows the Thread side of Matter:

- **Thread networks**: each Thread network your Matter devices are on, with its devices. The channel shows when Home Assistant's Thread integration knows the network.
- **Border routers**: the devices that join Thread to your home network, with their maker, model and Thread network, and whether Home Assistant sees them now. A speaker or hub that is a border router but not a Matter device shows here only. It is not tracked as a device.
- **No link data**: Matter devices that report no Thread network. They are on Wi-Fi or Ethernet, or they send no Thread diagnostics. The app doesn't guess where they are.

Two checks use this, both one per Matter network:

- **Thread network split**: your Matter devices are on more than one Thread network. Devices on different Thread networks can't route for each other.
- **One border router**: a Thread network with devices has a single border router. If it loses power, its devices can't be reached.

The networks come from the Matter server's topology, so they need the same recent Matter server as the map. The border router list and the channels come from Home Assistant's Thread integration, asked every 5 minutes. Without that integration the Thread view says so in one line, the networks still show, and the One border router check stays quiet. A border router that stops answering can take a while, up to an hour or so, to show as **Not seen**: Home Assistant remembers what it found on the network for some time.

Matter devices have no IEEE address, so the app gives each one a tracker ID made from its Matter ID. It starts `0xff4d` and shows on the device's page.

Zigbee2MQTT's tools (firmware updates, reporting settings, pairing, bindings, replacing and reconfiguring) aren't available for Matter devices.

## Z-Wave (beta)

Turn on `zwave` and restart the app to track your Z-Wave devices too. The app reads Home Assistant's Z-Wave JS integration and never sends anything to your devices. Z-Wave nodes show as their own network, named Z-Wave. The controller is not listed as a device.

A node's state is Z-Wave's own: alive, asleep, awake, dead or unknown. Only **dead** counts as offline. A sleeping battery node is normal and is never raised as offline, however long it sleeps. If it stops reporting altogether, the learned rhythm says so with "Stopped reporting".

What you get for each node: its history, when it was last seen, online and offline with alerts, battery level, firmware updates, the learned rhythm and its own page. From Z-Wave JS's statistics the app also shows:

- **Signal** in dBm. A 24-hour average below -85 dBm is a weak signal.
- **Reply time** in milliseconds.
- **Dropped commands**: the share of commands to the node that got no acknowledgement since Z-Wave JS last started. At `zwave_dropped_percent` (5%) or more, with at least 20 commands sent, the node gets a "Dropping commands" warning.
- **Route**: the nodes that repeat for it on the way to the controller, or Direct.

Network → Z-Wave lists every node with these. The statistics are read every 5 minutes and need an administrator account, which the app has. With the Docker image and a token of a user who is not an administrator, enable these Z-Wave JS sensors on each node in Home Assistant instead (they are off to start with): Signal strength, Round trip time, Successful commands (TX), Commands dropped (TX) and Last seen. The route is not available that way.

Not in this version: a mesh map for Z-Wave, the controller's background noise, and anything that changes the network (rebuilding routes, including, excluding). Zigbee2MQTT's tools aren't available for Z-Wave nodes.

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
| `z2m_tracker.reconfigure` | No: Zigbee2MQTT devices only |
| `z2m_tracker.ota_update` | No: Zigbee2MQTT devices only |

Given a ZHA or Matter device, the last two say they only work with Zigbee2MQTT devices. See [Integration and card](Integration-and-Card.md).

## Bluetooth (beta)

Turn on `bluetooth` and restart the app to track your Bluetooth devices too: BTHome, Xiaomi BLE, SwitchBot, Govee, Inkbird and any other device Home Assistant has a Bluetooth address for. They show as their own network, named Bluetooth. The app reads Home Assistant and never sends anything to your devices.

Phones, watches and beacons (Private BLE Device, iBeacon Tracker) are never tracked, and nor is Bluetooth traffic Home Assistant has no device for. An ESPHome or Shelly Bluetooth proxy is a Wi-Fi device: turn on Wi-Fi to track it as one.

What you get for each device: its history, when it was last heard, online and offline with alerts, battery level, firmware updates where Home Assistant has an update entity, and its own page. The app also shows:

- **Signal** in dBm, from the adverts Home Assistant hears. A 24-hour average below -90 dBm is a weak signal, and a day 10 dB below the previous week is a drop.
- **Heard by**: which receiver heard the device best over the last 7 days, the share of time and the average signal.
- **Receivers** (Network → Bluetooth): each built-in adapter and Bluetooth proxy, whether it is online, how many devices it hears best and its free connection slots.

Three checks are Bluetooth's own: **Bluetooth receiver offline** (a proxy or adapter stopped for 5 minutes; the alert names the devices only it was hearing), **Receiver out of connections** (no free connection slots for an hour) and **Heard by one receiver only** (over 7 days only one receiver heard the device, and that receiver carries 3 or more others; not used with a single receiver).

Signal, receivers and connection slots come from Home Assistant's Bluetooth websocket commands, which need an administrator account. The app has one. With the Docker image the token must belong to an administrator. Without them the app still tracks the devices, and takes the signal from the device's own signal strength sensor in dBm when it has one that is on.

Not in this version: a coverage map and proxy placement hints. Zigbee2MQTT's tools aren't available for Bluetooth devices.
