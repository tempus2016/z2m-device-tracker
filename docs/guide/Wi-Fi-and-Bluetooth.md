# Wi-Fi and Bluetooth devices

Shepherd can track more than Zigbee. Two sources read devices that Home Assistant already knows about: **Wi-Fi** for ESPHome, Shelly, WLED and any other integration you tick, and **Bluetooth** for BLE sensors and the receivers that hear them. Both are in beta, so please [report anything that looks wrong](https://github.com/tempus2016/z2m-device-tracker/issues).

Both are read-only. Shepherd reads Home Assistant's devices and sensors and never sends anything to your devices. Zigbee2MQTT's tools (firmware updates from the app, reporting settings, pairing, bindings, replacing and reconfiguring) aren't available for them.

## Wi-Fi (beta)

![Network → Signal for the Wi-Fi network: each device's integration, signal, IP address, reboots and when it was last seen, weakest first](../images/wifi-signal.png)

Turn on **Wi-Fi and other devices** in **Settings → Sources** and press **Save and restart**. The devices show as their own network, named **Wi-Fi**.

### Choosing the integrations

**Settings → Sources** lists every Home Assistant integration that has devices, with a tick box each. ESPHome and Shelly are ticked to start with. Tick the ones whose devices are on your network. A change counts from the next minute, without a restart. The same list is the `wifi_integrations` option.

- ESPHome, Shelly and WLED give the most: signal, restarts and the IP address.
- Any other integration gives online and offline, last report, battery when it has a battery sensor, firmware updates and history.
- **Other integrations**, folded at the bottom, are the ones whose devices have no MAC or local address: cars, accounts and cloud services, but also cloud Wi-Fi devices such as Tuya plugs or Echo speakers. Tick one if its devices are on your network.
- A router integration (UniFi, FRITZ!Box, TP-Link, Omada, ASUSWRT and similar) adds the devices only your router sees. A phone or watch using a private Wi-Fi address is left out unless you have named it in Home Assistant. A device that both your router and its own integration know is listed once, as the integration's device.

Zigbee2MQTT, ZHA, Matter, Z-Wave and Bluetooth devices are never listed here; their own sources cover them.

Unticking an integration freezes its devices: their history is kept and they get no checks until you tick it again. See [Networks the app no longer listens to](ZHA-and-Matter.md#networks-the-app-no-longer-listens-to).

### What you get

For each device: its history, when it last reported, online and offline with alerts, battery level when it has a battery sensor, firmware updates, the [learned rhythm](Devices-and-History.md#learned-rhythm) and its own page.

A device's last report is the newest time any of its sensors reported to Home Assistant. It counts as offline when every one of its entities is unavailable. A device only your router sees is online while the router lists it as home.

The device's page has a **Connection** card instead of **Link quality**: signal and its change this week, IP address (a link to the device's own web page), MAC, the band and link speed when the router reports them, rejoins this week, last reboot, reboots this week and firmware.

### Signal

**Signal** comes from a signal strength sensor in dBm that is on in Home Assistant, from any ticked integration:

- ESPHome: add the `wifi_signal` sensor to the device.
- Shelly: enable its RSSI entity in Home Assistant.
- WLED: enable its Wi-Fi RSSI entity in Home Assistant.
- Tasmota: its "Signal" sensor is in dBm and is used. Its "RSSI" sensor is a 0 to 100 percentage and is not.
- A device only your router sees uses a signal sensor the router integration gives it.

A device with more than one dBm signal sensor uses the one named for Wi-Fi or RSSI, otherwise the first.

**Network → Signal**, with the Wi-Fi network picked, lists every device weakest first, with its integration, signal, IP address, reboots in the last 7 days and when it was last seen. A device without signal data says how to turn it on.

### Restarts

ESPHome, Shelly and WLED devices also report restarts, from the device's uptime or last-restart sensor. For ESPHome add the `uptime` sensor; for Shelly enable the last restart entity; for WLED enable the Uptime entity (all off by default).

### Free memory, loop time and restart reasons

When a Wi-Fi device has these sensors in Home Assistant, its **Connection** card shows them too. A device without one shows nothing for it.

| Row | Read from | What it shows |
| --- | --- | --- |
| **Free memory** | A sensor in bytes (B, kB, KiB, MB) named for free heap, free memory or free RAM: ESPHome's `debug` "Heap Free", WLED's "Free memory" | The value now. A **Falling** pill appears when the lowest value of the last 7 days is at least 25% below the lowest of the 7 days before. That can be a memory leak; it can also be new firmware or a new feature using more memory. Shepherd keeps one lowest value a day for 30 days. |
| **Loop time** | A sensor in ms named "Loop Time" (ESPHome `debug`) | The value now. |
| **Last restart reason** | A text sensor named reset, restart or boot reason (ESPHome `debug` "Reset Reason", Tasmota "Restart reason") | The reason in plain words: power on, software or update, watchdog, brownout, crash, woke from deep sleep, or other. Hover to read the device's own text. |

For ESPHome, add the [`debug` component](https://esphome.io/components/debug/) with its `free` and `loop_time` sensors and its `reset_reason` text sensor. WLED's "Free memory" entity is off by default: turn it on in Home Assistant.

Each time Shepherd sees the device restart (see Restarts above) it keeps the reason the device gives afterwards. Under the card it then says, for example, "Restart reasons, last 30 days: power on 2, software or update 1, watchdog 4." Restarts from before the reason sensor existed have no reason and are not counted there.

When 3 or more restarts in 7 days were brownouts, watchdog resets or crashes, the card adds a line saying which and what it usually means:

- **Brownout**: a weak or overloaded power supply, or a long thin cable.
- **Watchdog**: code that blocks for too long, or Wi-Fi trouble.
- **Crash**: a fault in the firmware or its configuration.

The **Rebooting a lot** check says the same in its text when it fires.

### Wi-Fi checks

| Check | When |
| --- | --- |
| **Weak signal** | The 24-hour average signal is below -75 dBm. |
| **Signal dropping** | Today's signal is 10 dB or more below the previous week's. |
| **Rebooting a lot** | 3 or more restarts in 24 hours. Usually a power supply or a weak signal. |
| **Reconnecting a lot** | The device rejoined the router 5 or more times in 24 hours without restarting: a weak signal, a mesh extender or roaming between access points. Needs a router integration that reports connection time. Not raised for devices only the router sees. |

See [Health checks](Health-Checks.md) for the full list.

## Bluetooth (beta)

![Network → Signal for the Bluetooth network: the Receivers card with three receivers online, and the Coverage per room card with its advice and rooms](../images/bluetooth-receivers.png)

Turn on **Bluetooth** in **Settings → Sources** and press **Save and restart** to track your Bluetooth devices too: BTHome, Xiaomi BLE, SwitchBot, Govee, Inkbird and any other device Home Assistant has a Bluetooth address for. They show as their own network, named Bluetooth. The app reads Home Assistant and never sends anything to your devices.

Phones, watches and beacons (Private BLE Device, iBeacon Tracker) are never tracked, and nor is Bluetooth traffic Home Assistant has no device for. An ESPHome or Shelly Bluetooth proxy is a Wi-Fi device: turn on Wi-Fi to track it as one.

What you get for each device: its history, when it was last heard, online and offline with alerts, battery level, firmware updates where Home Assistant has an update entity, and its own page. The app also shows:

- **Signal** in dBm, from the adverts Home Assistant hears. A 24-hour average below -90 dBm is a weak signal, and a day 10 dB below the previous week is a drop.
- **Heard by**: which receiver heard the device best over the last 7 days, the share of time and the average signal.
- **Receivers** (**Network → Signal** with the Bluetooth network picked): each built-in adapter and Bluetooth proxy, whether it is online, how many devices it hears best and its free connection slots. An offline receiver has a **Forget** button that removes it from the list, for example a proxy's old address after a firmware update. It comes back if Home Assistant hears it again.

Three checks are Bluetooth's own: **Bluetooth receiver offline** (a proxy or adapter stopped for 5 minutes; the alert names the devices only it was hearing), **Receiver out of connections** (no free connection slots for an hour) and **Heard by one receiver only** (over 7 days only one receiver heard the device, and that receiver carries 3 or more others; not used with a single receiver).

Signal, receivers and connection slots come from Home Assistant's Bluetooth websocket commands, which need an administrator account. The app has one. With the Docker image the token must belong to an administrator. Without them the app still tracks the devices, and takes the signal from the device's own signal strength sensor in dBm when it has one that is on.

Zigbee2MQTT's tools aren't available for Bluetooth devices.

A device's page has a **Heard by** card instead of **Link quality**. When the receiver that usually hears it is offline, the card says the other receivers hear it now.

![A Bluetooth sensor's page: status, battery and signal at the top, and the Heard by card with two proxies and their signal](../images/bt-device.png)

The **Network** tab for the Bluetooth network has **Signal** (the receivers, the coverage per room, then every device weakest first with the receiver that hears it best) and **Floor plan**.

### Coverage per room

**Network → Signal** has a **Coverage per room** card for the Bluetooth network. It says whether another proxy would help, and where. Under that is one line per Home Assistant area: the usual signal, the receiver most devices use, and how many devices are weak. Choose **Devices** to see each device, the receivers Home Assistant used for it and how strongly, and how many readings that is based on.

| Advice | When |
| --- | --- |
| **Garage: 3 devices, all heard at -90 dBm or worse** | At least two devices in the room are weak, and they are half of those judged or more. If a receiver is in that room already, the card asks you to check where it stands first. |
| **One weak device** | Only one device in the room is weak: it can be the device itself. |
| **The only receiver used for 6 devices** | Home Assistant used no other receiver for three devices or more. |
| **Adds little at the moment** | Home Assistant used the proxy for less than 2 % of the readings in a full week. Not said for a proxy that was new or away that week, that has a connection open, or while another receiver has no connections left. |

How it is worked out:

- Each device is judged on the middle value of its readings of the last 7 days, at most one a minute. It needs readings on 3 days and 100 readings in all. Until enough devices have that, there is no advice, and the card says on which day to expect it.
- **Home Assistant names one receiver per device: the one it uses.** It only switches to another when that one is much stronger (about 16 dB). So "the only receiver used" doesn't mean that no other hears the device.
- A device whose signal swings by 25 dB or more is taken as one that is carried around, and counts for no room. Choose **Count it** if it does stay in place, or **Leave out** for any other device that shouldn't count.
- Devices without an area have their own line. Set their area in Home Assistant to count them for a room.
- A receiver that is offline is left out until it is back. After you add a receiver, only the days since then count. A proxy that changed its name or address keeps its readings.
- If you move a proxy, give it a few days: the readings from its old place stay in the count for up to a week.
- Home Assistant can scan in active or passive mode. Shepherd doesn't take that into account.

A receiver's room is the area of its device in Home Assistant.
