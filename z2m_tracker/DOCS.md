# Shepherd

> Shepherd used to be called **Z2M Device Tracker**. Only the name changed: your history, settings, entity IDs and automations carry on as before.

See what it looks like: [Screenshots](https://tempus2016.github.io/z2m-device-tracker/screenshots.html).

Open **Shepherd** in the sidebar. Most settings can be changed on its **Settings** page, behind the gear at the top; the options below are the same settings. The sources and Zigbee2MQTT networks are under **Settings → Sources**, where **Save and restart** applies them.

## Options

| Option | Default | What it does |
| --- | --- | --- |
| `zigbee2mqtt` | `true` | Read your Zigbee2MQTT networks (the `base_topics`) over MQTT. |
| `zha` | `false` | Read Home Assistant's ZHA integration (beta). Can be on together with `zigbee2mqtt`. See [Using ZHA](#using-zha-instead-of-zigbee2mqtt-beta). |
| `matter` | `false` | Read Home Assistant's Matter integration (beta). See [Matter](#matter-beta). |
| `wifi` | `false` | Read the devices of chosen Home Assistant integrations, such as ESPHome and Shelly (beta). See [Wi-Fi and other devices](#wi-fi-and-other-devices-beta). |
| `wifi_integrations` | `esphome`, `shelly` | The integrations read when `wifi` is on. Also in Settings → Sources, where a change needs no restart. |
| `zwave` | `false` | Read Home Assistant's Z-Wave JS integration (beta). See [Z-Wave](#z-wave-beta). |
| `zwave_dropped_percent` | `5` | Warn when a Z-Wave node drops this share of its commands or more (1 to 100). Needs at least 20 commands. |
| `bluetooth` | `false` | Read the Bluetooth devices Home Assistant has and the receivers that hear them (beta). See [Bluetooth](#bluetooth-beta). |
| `hue` | `false` | Read the devices of a Philips Hue bridge from Home Assistant (beta). See [Philips Hue and deCONZ](#philips-hue-and-deconz-beta). |
| `deconz` | `false` | Read the devices of a deCONZ gateway from Home Assistant (beta). See [Philips Hue and deCONZ](#philips-hue-and-deconz-beta). |
| `picked` | `false` | Watch devices and entities you pick from Home Assistant yourself (beta). See [Picked devices](#picked-devices-beta). |
| `zigbee_stack` | | Replaced by `zigbee2mqtt` and `zha`. An older install set to `zha` keeps reading ZHA only until you change one of the switches. |
| `base_topics` | `zigbee2mqtt` | MQTT base topic of each Zigbee2MQTT instance to track. Spaces are kept, so a base topic that ends in a space works; in the YAML editor, quote it: `- "Z2MQTT "`. |
| `z2m_panels` | empty | Links to each Zigbee2MQTT app, as `base_topic=app_slug`, e.g. `zigbee2mqtt=45df7312_zigbee2mqtt`. The slug is in the app's URL. |
| `alerts_enabled` | `true` | Master switch for alerts. |
| `persistent_notifications` | `true` | Show alerts as Home Assistant notifications. |
| `fire_events` | `true` | Fire `z2m_tracker_alert` events for automations. |
| `ha_repairs` | `true` | With the integration installed, list problems in Home Assistant's **Settings → Repairs**. Set it in **Settings → Notifications**. See [Repairs](#repairs). |
| `notify_service` | empty | Also send alerts to a notify service, e.g. `notify.mobile_app_phone`. Only `notify.` services are accepted; a bare name gets `notify.` added. |
| `alert_actions` | `true` | Add buttons to alerts sent to `notify_service`, and open the device when the alert is tapped. See [Buttons on phone alerts](#buttons-on-phone-alerts). |
| `alert_on_join` | `true` | Alert when a new device joins. |
| `disabled_checks` | empty | Health checks to turn off completely. |
| `notify_checks` | 13 checks | Health checks that send alerts. To start with: Offline, Not heard from, Stopped reporting, Reading not changing, Measurement stuck, Low battery, Weak signal, Never identified, Network offline, Pairing left open, Device joined, Device left and Interview failed. Set them in **Settings → Checks**. |
| `offline_alert_minutes` | `60` | Extra wait after Zigbee2MQTT marks a device offline, before an alert. Zigbee2MQTT marks a device offline only after its own availability timeout (10 min for mains devices, 25 h for battery devices by default, or per device in its `configuration.yaml`). With the defaults, a mains device alerts about 70 min after its last message and a battery device about 26 h after. |
| `critical_offline_minutes` | `5` | The same for devices marked **Critical device** in the **About** card of their page. |
| `alert_repeat_hours` | `24` | After a low battery, weak signal or signal drop alert has cleared, how long before the same alert may be sent again for that device. `0` sends it every time. See [When a device alerts](#when-a-device-alerts). |
| `frozen_alert_hours` | `24` | How long a sensor reading must stay the same before it counts as frozen. A device can have its own value (**Limits for this device**, in the **Readings and reporting** card of its page). |
| `stuck_measurement_enabled` | `true` | Run the **Measurement stuck** check. See [Stuck measurements](#stuck-measurements). |
| `stuck_battery_voltage` | `false` | Let the **Measurement stuck** check judge the voltage of battery devices too. Off by default: a healthy battery holds the same voltage for weeks. See [Stuck measurements](#stuck-measurements). |
| `stuck_measurement_days` | `5` | How many days (1 to 60) a power, energy, current, voltage or temperature reading that used to change must hold one value before it counts as stuck. |
| `battery_alert_percent` | `15` | Battery level for a low battery alert. A device can have its own value (**Limits for this device**, in the **Readings and reporting** card of its page). |
| `networkmap_hour` | `3` | Hour of the nightly routing scan, or `-1` to turn it off. |
| `networkmap_timeout_minutes` | `60` | How long to wait for Zigbee2MQTT to finish a routing scan (5 to 240). A scan of a network with 100 devices can take over 20 minutes. The scan counts as running until it answers or this limit passes, so no second scan starts and the nightly router ping waits for it. An answer that comes after the limit is still saved. |
| `scan_after_change` | `true` | Run one routing scan 30 minutes after a device joins, is moved or removed, or a router goes offline or comes back. At most 4 a day for each network, and never while `networkmap_hour` is `-1`. Also in **Settings → Routing scan**. |
| `zha_actions` | `false` | Allow changes to ZHA: lets the app ask ZHA for a routing scan and a coordinator backup, open pairing, change ZHA groups and bindings, and update, reconfigure, rename and ping ZHA devices when you press the button. Also in **Settings → Sources**. |
| `zwave_actions` | `false` | Allow changes to Z-Wave: lets the app ping a Z-Wave node, rebuild the routes of one node and install its firmware update, each when you ask. Also in **Settings → Sources**. |
| `ha_entities` | `true` | Add tracker sensors to each Zigbee2MQTT device via MQTT discovery, and to each ZHA device through the integration (Home Assistant 2025.8 or newer). |
| `weekly_summary` | `true` | Send a weekly summary notification. |
| `summary_day` / `summary_hour` | `0` / `9` | When to send it (0 = Monday). The daily summary uses the same hour. |
| `daily_summary` | `false` | Send a short summary every day. See [Daily summary](#daily-summary). |
| `wifi_channels` | empty | Your 2.4 GHz Wi-Fi channels, e.g. `1, 6`. Used by **Network → Radio** and the Zigbee channel overlaps Wi-Fi check. Also editable there and in **Settings → Routing scan**. |
| `chatty_per_hour` | `1200` | Messages an hour (averaged over 6 hours) above which a device is flagged as chatty. |
| `weak_signal_lqi` | `30` | Average link quality over 24 hours (1 to 255) below which a Zigbee device is flagged as having a weak signal. A dense mesh that reads 30 to 40 everywhere can set this lower. A device that answered at least 10 commands in those 24 hours, missed none and replied in 300 ms or less (typical) is not flagged. A device can have its own value (**Limits for this device**, in the **Readings and reporting** card of its page). |
| `coordinator_hot_celsius` | `70` | Temperature in °C (40 to 100) at which a coordinator counts as hot. The **Coordinator running hot** check fires after 3 hours at or above it. Needs a coordinator with a temperature sensor in Home Assistant, such as an SMLIGHT SLZB-06. |
| `ota_window` | empty | Time window for automatic firmware updates, e.g. `02:00-05:00` (local time, may cross midnight). Empty turns automatic updates off. A failed update is retried once, the next night. |
| `ota_min_battery` | `30` | Battery devices below this level are skipped by automatic and bulk updates. **Update anyway** overrides it for one device. |
| `battery_auto_detect` | `true` | Record a battery change when a device's battery level jumps up by 25 points or more in a day. Off records changes only when you mark them. Set it in **Settings → Batteries**. See [Detected battery changes](#detected-battery-changes). |
| `battery_cold_cause` | `true` | When a battery drops fast and the device's own temperature has averaged under 10 °C over the last week, say that the cold may be why. Off names only the link and stuck reporting. Set it in **Settings → Batteries**. |
| `odd_battery_drop` | `8` | How many percent (1 to 50) a battery must lose in a week before **Not like itself** says it is falling faster than usual. `0` turns that part of the check off; messages and signal are still compared. |
| `battery_confirm_detected` | `false` | Ask before recording a detected battery change: it waits in the **Battery** card on the device's page until you confirm or dismiss it. Set it in **Settings → Batteries**. |
| `quiet_hours` | `false` | Hold alerts during quiet hours and send one summary when they end. |
| `learn_rhythm` | `true` | Set each device's Stopped reporting limit from how often it reports. See [Learned rhythm](#learned-rhythm). |
| `group_silences` | `true` | When five or more devices of one network stop reporting at the same moment, show and send one **Stopped reporting** problem instead of one for each. See [Several devices at once](#several-devices-at-once). |
| `learn_from_model` | `true` | Until a new device has been learned (7 days and 30 reports), use how long others of the same model are normally silent. Needs `learn_rhythm`. |
| `late_from_history` | `true` | For a device that reports only when something happens, such as a motion sensor in a quiet room: flag **Stopped reporting** only after a silence longer than its longest normal one. Off uses the default for its type. Needs `learn_rhythm`. |
| `expected_outages` | `true` | Don't alert when a network goes offline at the time it does most days. See [Expected outages](#expected-outages). |
| `storage_auto_resume` | `true` | A stored device is checked again by itself once it comes back online after being away. Off keeps it stored until you bring it back. Set it in **Settings → Stored devices**. See [Stored devices](#stored-devices). |
| `long_offline_days` | `14` | When a device has been offline or silent for this many days, Health asks what became of it and offers to store, replace or remove it (0 to 365, 0 never asks). Set it in **Settings → Stored devices**. |
| `problem_history` | `true` | List past problems in **Activity → Problems**: when each one opened, when it cleared and how long it lasted, for the last 31 days. Set it in **Settings → History**. |
| `history_fair_share` | `true` | The history keeps the last 3,000 events. When it is full, make room from the networks that hold more than an equal share, so a restless one can't push the others out. Off drops the oldest events of all. Set it in **Settings → History**. |
| `hide_empty_incidents` | `true` | Leave out incidents that affected no device and were over at once, such as a quick Zigbee2MQTT restart. The restart itself stays in **Activity**. Set it in **Settings → History**. |
| `quiet_start` / `quiet_end` | `23:00` / `07:00` | Quiet hours in the app's time zone, as `HH:MM`. The window can cross midnight. |
| `escalate_enabled` | `false` | Send an alert again to a second notify service when nobody answers it in time. See [Escalation](#escalation). |
| `escalate_hours` | `2` | How long an alert can go unanswered before it escalates (1 to 168 hours). |
| `escalate_service` | empty | The second notify service, e.g. `notify.mobile_app_partner_phone`. Escalation needs one. |
| `escalate_critical_only` | `true` | Only escalate alerts for devices marked **Critical device**. |
| `naming_pattern` | empty | Naming pattern for devices, e.g. `{area} {type} {n}`. Fills in the name of each device that joins in **Pair device**, and drives the **Naming** check. Empty turns it off. See [Device names](#device-names). |
| `battery_shop_url` | empty | Store search address for the cart buttons in **Batteries to buy**, with `{type}` where the battery type goes, e.g. `https://www.amazon.co.uk/s?k={type}` or `https://www.amazon.de/s?k={type}`. Any shop works. Empty hides the buttons. Set it in **Settings → Battery brands**. No affiliate tags are added. |
| `energy_price` | `0` | What one kWh of electricity costs you (0 to 100, in your own currency, for example `0.29`). **Upkeep → Costs** uses it to price what your metering plugs measured. `0` shows kWh only. Set it in **Settings → Battery brands**. |
| `retained_autoclear` | `false` | After a device is renamed, clear the retained messages the broker still keeps under its old name. Off lists them on **Network → Broker** for you to clear. See [Stale retained messages](#stale-retained-messages). |
| `broker_stats` | `true` | Read Mosquitto's `$SYS/broker/#` statistics for **Network → Broker**. See [Broker statistics](#broker-statistics). |
| `impossible_temp_min` / `impossible_temp_max` | `-30` / `60` | The believable temperature range in °C for the **Impossible reading** check. Set them in **Settings → Limits**. |
| `humidity_stuck_hours` | `6` | How long humidity must stay at exactly 0 or 100% before the **Impossible reading** check flags it. |
| `mqtt_host` | empty | Address of your MQTT broker, if it isn't the Mosquitto broker app. Empty uses the broker Home Assistant offers. See [MQTT broker](#mqtt-broker). |
| `mqtt_port` | `1883` | Port of that broker. Usually `1883`, or `8883` with TLS. |
| `mqtt_user` / `mqtt_password` | empty | Login for that broker. Leave empty if it allows anonymous connections. |
| `mqtt_ssl` | `false` | Connect to that broker over TLS. |
| `mqtt_ssl_verify` | `true` | Check the broker's TLS certificate. Turn off for a self-signed certificate. |
| `metrics_token` | empty | Token for the Prometheus endpoint, 16 characters or more. Empty keeps the endpoint off. See [Prometheus metrics](#prometheus-metrics). |
| `community_ratings_fetch` | `true` | Download the newest community device ratings from GitHub once a day. Off uses the copy that comes with the app, updated with each release. See [Community ratings](#community-ratings). |
| `z2m_update_card` | `true` | **Next release:** While a newer Zigbee2MQTT is waiting, show on **Health** what it changes for your devices. The release notes come from GitHub, and nothing about your home is sent. |
| `z2m_update_notify` | `true` | **Next release:** Send a notification, once for each version, when a waiting Zigbee2MQTT update changes one of your devices or your adapter. Needs `z2m_update_card` and `alerts_enabled`. |
| `saved_views` | empty | The views saved on the **Devices** tab: a name with its search, filter, protocol, sort order and List or Rooms. At most 20. Add, rename and delete them on the Devices tab, not here. |
| `share_summary` | `false` | Share this home's summary with another Shepherd, on port `9098/tcp`. Needs a token made in **Settings → Other homes** too. See [Other homes](#other-homes). |
| `other_home_alert` | `false` | One alert when a home added in **Settings → Other homes** hasn't answered for an hour. |
| `webhook_enabled` | `false` | Post every alert as JSON to `webhook_url`. Set these in **Settings → Where alerts go**. See [Alerts without Home Assistant](#alerts-without-home-assistant). |
| `webhook_url` | empty | The `http://` or `https://` address alerts are posted to. No user name or password in the address. |
| `webhook_secret` | empty | Optional. Sent with each post in the `X-Shepherd-Secret` header. |
| `ntfy_enabled` | `false` | Publish every alert to an ntfy topic. |
| `ntfy_url` | `https://ntfy.sh` | The ntfy server. |
| `ntfy_topic` | empty | The topic: up to 64 letters, digits, `-` and `_`. |
| `ntfy_token` | empty | Optional access token for a protected topic. |
| `telegram_enabled` | `false` | Send every alert as a Telegram message from your bot. |
| `telegram_chat_id` | empty | The chat the bot writes to: a number (negative for a group) or `@channelname`. |
| `telegram_token` | empty | The bot token from BotFather. |

## Using ZHA instead of Zigbee2MQTT (beta)

Turn on **ZHA** in **Settings → Sources** and press **Save and restart** if your Zigbee network runs on Home Assistant's ZHA integration. Turn off **Zigbee2MQTT** too if you don't run Zigbee2MQTT: the app then reads ZHA through Home Assistant and doesn't use MQTT, so no broker is needed.

With the Shepherd integration installed and `ha_entities` on, each ZHA device gets Shepherd's sensors on its own page in Home Assistant, as Zigbee2MQTT devices do. The integration adds them, not MQTT, and needs Home Assistant 2025.8 or newer.

With both on, the app reads your Zigbee2MQTT networks and ZHA side by side. ZHA shows as its own network, named ZHA, and the Zigbee2MQTT-only tools stay available for the Zigbee2MQTT devices. It only reads, unless you press **Identify** on a device or turn on **Allow changes to ZHA** (`zha_actions`), which adds a routing scan button, **Back up now** for the coordinator, pairing with install codes from **Pair device**, and firmware updates, **Reconfigure**, **Rename** and **Ping** for the devices, and buttons to change groups and bindings.

ZHA support is in beta. Please report anything that looks wrong on GitHub.

What works with ZHA: the device list and its history (added, removed, renamed, rejoined), last seen, online and offline with offline alerts, link quality and weak or dropping signal, battery level, low battery and battery predictions, readings from the sensors ZHA adds to Home Assistant with the Reading not changing, Measurement stuck, Impossible reading and Sensors that disagree checks (an unchanged value counts as reported again when ZHA has heard from the device), the mesh view once ZHA has scanned its neighbours, the radio channel view, alerts when a device joins or leaves (taken from ZHA's device list changing), and matching devices to Home Assistant areas and names. ZHA's own availability timeouts decide when a device is offline; the offline alert delay applies on top. ZHA doesn't report RSSI on every coordinator.

Zigbee2MQTT-only parts are hidden with ZHA: reporting settings, the **Pairing left open** check, Zigbee2MQTT health and settings, retained messages, broker statistics, importing Zigbee2MQTT history, nightly router pings, replacing a device, and sending commands to devices. `base_topics` and `z2m_panels` are ignored.

The first time it starts with ZHA, the app removes the sensors it made over MQTT while it read Zigbee2MQTT, so they don't stay in Home Assistant as unavailable. That is the only time it talks to the broker; if there is no broker any more, it skips this.

Switching between Zigbee2MQTT and ZHA keeps your history. Devices from the network the app no longer listens to stay in the list marked **Not listened to**, with no checks or alerts. If you switch back, they pick up where they left off. A device you re-pair onto the other network moves across and keeps its history.

With both sources on, **Upkeep → Maintenance → Move between ZHA and Zigbee2MQTT** makes a checklist for moving devices: the order, what each one needs, and which are done. You pair and remove the devices; Shepherd carries the history, and if you want the name, area and entity IDs, over once you confirm. ZHA and Zigbee2MQTT can't share one coordinator at the same time, so moving bit by bit takes a second one.

## Matter (beta)

Turn on **Matter** in **Settings → Sources** and press **Save and restart** to track your Matter devices too, over Thread or Wi-Fi. The app reads Home Assistant's Matter integration and sends something to a device only when you press **Ping** or **Identify** on its page. Matter devices show as their own network, named Matter, next to your Zigbee networks.

What you get for each Matter device: its history (added, removed, renamed), when it last reported, online and offline with offline alerts, battery level and forecasts, the learned rhythm and Stopped reporting, and its own page. When the Matter server is new enough to describe its network (Home Assistant's Matter Server app 9 or newer), the app also reads each device's role and, for Thread, the links between devices for the map.

With the Matter network picked, **Network → Thread** lists the Thread networks your Matter devices are on (with the channel when Home Assistant's Thread integration knows it), the border routers and whether Home Assistant sees them, and the Matter devices that report no Thread network (Wi-Fi, Ethernet, or no Thread diagnostics). Border routers that aren't Matter devices, such as a speaker, show there only. Two checks use it: **Thread network split** (devices on more than one Thread network can't route for each other) and **One border router** (a Thread network with a single way out). Border routers and channels need Home Assistant's Thread integration; without it the view says so and the rest of Matter works as before.

A device's last report is the newest time any of its sensors or switches reported to Home Assistant. A light or plug that only reports when it is used will look quiet; set its reporting profile to Off on its page if it shouldn't be checked for silence.

Zigbee2MQTT's tools (firmware updates, reporting settings, pairing, bindings, replacing, reconfiguring) aren't available for Matter devices.

## Wi-Fi and other devices (beta)

Turn on **Wi-Fi and other devices** in **Settings → Sources** and press **Save and restart** to track the devices of other Home Assistant integrations, such as ESPHome and Shelly. They show as their own network, named Wi-Fi. The app reads Home Assistant's devices and their sensors and never sends anything to your devices.

Choose which integrations are read in Settings → Sources (or with `wifi_integrations` here). ESPHome and Shelly are ticked to start with. A change in Settings counts from the next minute, without a restart. Unticking an integration freezes its devices: their history is kept and they get no checks until you tick it again.

What you get for each device: its history, when it last reported, online and offline with alerts, battery level when it has a battery sensor, firmware updates, the learned rhythm and its own page.

**Signal** comes from any ticked integration whose device has a signal strength sensor in dBm that is on in Home Assistant, such as Tasmota's "Signal" sensor. Tasmota's "RSSI" sensor is a 0-100 percentage, not dBm, and is not used. A device with more than one dBm signal sensor uses the one named for Wi-Fi or RSSI, otherwise the first. A 24-hour average below -75 dBm is a weak signal, and a day 10 dB below the previous week is a drop. For ESPHome add the `wifi_signal` sensor to the device; for Shelly enable its RSSI entity in Home Assistant; for WLED enable its Wi-Fi RSSI entity. A device only your router sees uses a signal sensor the router integration gives it.

ESPHome, Shelly and WLED devices also give:

- **Restarts**: from the device's uptime or last-restart sensor (for WLED its Uptime entity, which is disabled by default in Home Assistant). Three or more in 24 hours is a "Rebooting a lot" warning, usually a power supply or a weak signal.
- **IP address**, with a link to the device's own page.

Devices that Bluetooth reads are never listed here, and nor are other sources' devices (MQTT, ZHA, Matter). Zigbee2MQTT's tools aren't available for Wi-Fi devices.

## Z-Wave (beta)

Turn on **Z-Wave** in **Settings → Sources** and press **Save and restart** to track your Z-Wave devices too. The app reads Home Assistant's Z-Wave JS integration and sends nothing to your devices unless you turn on **Allow changes to Z-Wave**. Z-Wave nodes show as their own network, named Z-Wave. The controller is not listed as a device.

A node's state is Z-Wave's own: alive, asleep, awake, dead or unknown. Only **dead** counts as offline. A sleeping battery node is normal and is never raised as offline, however long it sleeps. If it stops reporting altogether, the learned rhythm says so with "Stopped reporting".

What you get for each node: its history, when it was last seen, online and offline with alerts, battery level, firmware updates, the learned rhythm and its own page. From Z-Wave JS's statistics the app also shows:

- **Signal** in dBm. A 24-hour average below -85 dBm is a weak signal.
- **Reply time** in milliseconds.
- **Dropped commands**: the share of commands to the node that got no acknowledgement since Z-Wave JS last started. At `zwave_dropped_percent` (5%) or more, with at least 20 commands sent, the node gets a "Dropping commands" warning.
- **Route**: the nodes that repeat for it on the way to the controller, or Direct.

**Network → Signal**, with the Z-Wave network picked, lists every node with these. The statistics are read every 5 minutes and need an administrator account, which the app has. With the Docker image and a token of a user who is not an administrator, enable these Z-Wave JS sensors on each node in Home Assistant instead (they are off to start with): Signal strength, Round trip time, Successful commands (TX), Commands dropped (TX) and Last seen. The route is not available that way.

With **Allow changes to Z-Wave** (`zwave_actions`, off by default, in **Settings → Sources**) a node's page also has **Ping** and **Rebuild routes**, and its firmware update can be installed from there and from **Upkeep → Updates**. Shepherd asks before a rebuild or an update. A node that sleeps can't be pinged, and gets a rebuild or an update only when it wakes up. Locks, alarms, critical devices and sleeping nodes are updated one by one, never with **Update all**, and no Z-Wave node is updated overnight. Only one node's routes are ever rebuilt, never the whole network's.

Not in this version: a mesh map for Z-Wave, the controller's background noise and firmware, and including or excluding nodes. Zigbee2MQTT's tools aren't available for Z-Wave nodes.

## Bluetooth (beta)

Turn on **Bluetooth** in **Settings → Sources** and press **Save and restart** to track your Bluetooth devices too: BTHome, Xiaomi BLE, SwitchBot, Govee, Inkbird and any other device Home Assistant has a Bluetooth address for. They show as their own network, named Bluetooth. The app reads Home Assistant and never sends anything to your devices.

Phones, watches and beacons (Private BLE Device, iBeacon Tracker) are never tracked, and nor is Bluetooth traffic Home Assistant has no device for. An ESPHome or Shelly Bluetooth proxy is a Wi-Fi device: turn on Wi-Fi to track it as one.

A device two integrations both read (a gateway integration and a direct BLE one, say) is tracked once, under its Bluetooth address.

What you get for each device: its history, when it was last heard, online and offline with alerts, battery level, firmware updates where Home Assistant has an update entity, and its own page. The app also shows:

- **Signal** in dBm, from the adverts Home Assistant hears. A 24-hour average below -90 dBm is a weak signal, and a day 10 dB below the previous week is a drop.
- **Heard by**: which receiver heard the device best over the last 7 days, the share of time and the average signal.
- **Receivers** (**Network → Signal**, with the Bluetooth network picked): each built-in adapter and Bluetooth proxy, whether it is online, how many devices it hears best and its free connection slots.

Three checks are Bluetooth's own: **Bluetooth receiver offline** (a proxy or adapter stopped for 5 minutes; the alert names the devices only it was hearing), **Receiver out of connections** (no free connection slots for an hour) and **Heard by one receiver only** (over 7 days only one receiver heard the device, and that receiver carries 3 or more others; not used with a single receiver).

Signal, receivers and connection slots come from Home Assistant's Bluetooth websocket commands, which need an administrator account. The app has one. With the Docker image the token must belong to an administrator. Without them the app still tracks the devices, and takes the signal from the device's own signal strength sensor in dBm when it has one that is on.

The same page has a **Coverage per room** card: how well each Home Assistant area is heard, which receiver Home Assistant uses there, and whether another proxy would help. Each device is judged on the middle value of 7 days, and there is no advice before it has readings on 3 days and 100 readings in all. Devices that are carried around are left out; you can leave out or count any device yourself.

Zigbee2MQTT's tools aren't available for Bluetooth devices.

## Philips Hue and deCONZ (beta)

Turn on **Philips Hue** or **deCONZ** in **Settings → Sources** and press **Save and restart** to watch the Zigbee devices behind a Philips Hue bridge or a deCONZ gateway. Each shows as its own network. When Home Assistant has such devices and the switch is off, **Settings → Sources** and the setup guide say so; without them, neither is mentioned.

Shepherd reads Home Assistant's own Philips Hue and deCONZ integrations, once a minute. It never contacts the bridge or gateway and changes nothing on it.

For each device you get:

- online and offline with its history, and offline alerts;
- battery level, low battery alerts and forecasts;
- when one of its values last changed;
- model, firmware version, area, and its real Zigbee address.

What Home Assistant doesn't have, Shepherd doesn't show:

- **No signal, routes or map.** The integrations give none. On a Hue bridge with the newer API (v2), turn on a device's **Zigbee connectivity** sensor in Home Assistant to see the state of its link on its page.
- **No firmware updates.** The installed version is shown, but neither integration has update entities.
- **"Last changed" is not "last heard".** A lamp nobody switches keeps an old time and is fine. So there is no **Stopped reporting** or **Not heard from** check here, and no learned rhythm: offline comes from the hub.
- Checks that need readings, signal, bindings or Zigbee2MQTT don't run for these devices.

Good to know:

- A lamp switched off at the wall is offline. If that is normal, mute the check on its page.
- An integration set to treat unreachable devices as available (a Hue option) hides their offline times from Shepherd too.
- When the integration isn't loaded, or five or more devices are all unavailable at once, Shepherd reports the hub as offline instead of every device.
- Hue rooms and zones, deCONZ groups and the bridge itself are not listed, nor is a device with all of its entities switched off.
- A device that was moved from Hue to Zigbee2MQTT has the same Zigbee address in both. Shepherd keeps the two apart, each with its own history.
- With `hue` or `deconz` on, that integration is no longer offered under **Wi-Fi and other devices**. If you had ticked it there, those entries are kept as **Not listened to**.

## Picked devices (beta)

For devices no other source covers: a 433 MHz sensor, a cloud thermostat, a template sensor. You pick them from Home Assistant yourself, and Shepherd keeps their history.

Turn on **Picked devices** in **Settings → Sources** and press **Save and restart**. Then, in the same place, press **Pick from Home Assistant**, and search by name, entity id, area or maker. The picks show as their own network, named **Picked devices**.

- Pick a **device** to follow all of it. It is offline when all of its own entities are.
- Pick a single **entity** when only that one matters, or when it has no device.

You can pick up to 100. Automations, scripts, scenes, zones and voice assistants aren't offered, nor is anything Shepherd itself made.

For each pick you get:

- online and offline with its history, and offline alerts;
- battery level, low battery alerts and forecasts, when it or its device has a battery entity;
- when a value last changed;
- its area, and the maker and model when it has a device.

### When a pick counts as offline

A pick is offline when Home Assistant says it is unavailable or unknown. A button nobody pressed yet is fine. A connectivity sensor that says disconnected counts as offline too.

Some entities never become unavailable, even when the device is gone: a 433 MHz sensor simply keeps its last value. For those, press the pencil next to the pick, or **Set a change limit** on its page, and say after how many hours without a change it counts as offline (1 to 720). Good to know:

- The same value sent again is no change. For a sensor in a room with a steady temperature, take a long limit.
- A changed attribute counts as a change, such as the measured temperature of a thermostat that stays on "heat".
- The usual wait before an offline alert comes on top.
- A restart of Home Assistant is no change. If Shepherd couldn't read Home Assistant for more than ten minutes, the limit counts from when it could again.

### Devices another source tracks

What a switched-on source already tracks isn't offered; the search says how many matches that was and which source has them. When a pick gets a second source later (you switch on Hue, say), the pick says so in **Settings → Sources** and on its page. It is then watched twice until you remove the pick.

### Renamed, removed or switched off

- **Renamed:** a pick follows the entity or device, not its name or entity id. Only an entity without a unique ID (some YAML ones) is followed by its entity id.
- **Removed from Home Assistant:** the pick says so in **Settings → Sources**, and its device moves to the removed ones with its history. It picks up again if it comes back.
- **Switched off in Home Assistant:** kept as **Not listened to**, without checks, until you turn it on there.

To stop watching a pick, press the bin next to it. Its history stays under the removed devices until you forget it.

The picks are in Shepherd's backup and in the settings file. An import adds the picks in the file to the ones you have. On another Home Assistant they can't be found and say so.

### What it doesn't do

This source is read-only: it reads Home Assistant once a minute and never changes anything there. Home Assistant gives no signal, routes or map for these devices, so there are none. Checks that need readings, signal, firmware updates, bindings or a learned rhythm don't run.

## Where things are

The sidebar has four tabs. On a phone they sit in a bar at the bottom of the screen.

| Tab | What it holds |
| --- | --- |
| **Health** | Problems, worst first, grouped into **New**, **Ongoing** and **Network**, with a score ring per network, **This week** and **Recent** beside them. **Activity** (the logbook and incidents) opens from **All activity**. |
| **Devices** | Every device, with its own page: **Overview** (when it alerts, link quality or connection, battery, readings and reporting, about, trends), **Timeline**, **Reports**, **Messages**, **Community** and **Notes**. |
| **Network** | **Map** (routing map as a graph or by room, what-if), **Floor plan** (devices on your own floor images, with a 30-day day slider), **Coordinator** (each Zigbee2MQTT and its coordinator, and copies of its backup), **Broker** (MQTT broker statistics, stale retained messages and devices left behind in Home Assistant), **Radio** (channels and Wi-Fi overlap), **Groups**, **Bindings** (which remotes and switches control which lights directly), and **Thread** for the Matter network. Wi-Fi, Z-Wave and Bluetooth networks have **Signal** and **Floor plan** instead; Hue, deCONZ and picked devices have **Devices** and **Floor plan**. |
| **Upkeep** | **Batteries** (what to buy, a list for changing them all on one battery day, your numbered rechargeable cells, and how long each brand lasts and what it costs a month), **Updates** (firmware updates), **Maintenance** (recurring tasks, safety tests, warranties, broken automations and the holiday check), **Models** (reliability by model and device age), **Costs** (running costs), **Community** (community ratings, and your models nobody has rated yet) and **Review** (a month, three months or the year summed up). |

**Settings** (alerts, checks, limits, sources, naming and the rest) is behind the gear at the top. The **⋮** menu next to it has **Export CSV**, **Run routing scan**, **Import history**, **Pause alerts**, the switch between Simple and Advanced mode, **Setup guide**, **Wall view**, **Walk test** and the theme.

A new install starts in **Simple mode**, which hides the expert pages: **Coordinator**, **Broker**, **Radio**, **Groups** and **Bindings** under **Network**, **Models**, **Costs** and **Community** under **Upkeep**, and the expert details of a device's page, such as its bindings and reporting settings. If you can't find something described here, choose **Switch to Advanced mode** in the **⋮** menu. Nothing is removed in either mode.

A device opens as a full page. With **Settings → Appearance & data → Device details** set to **Side panel** or **Pop-up dialog**, the cards of **Overview** are spread over the tabs **Info**, **Health**, **Trends**, **Battery** and **History** instead.

With more than one Zigbee2MQTT, **Network** starts with a network picker. **All networks** shows a card for each network (devices, how many are online, open problems, channel and Zigbee2MQTT version) and warns when the same device name is used on two networks, because Home Assistant then gives the second device's entities IDs ending in `_2`. Picking one network shows its map, coordinator, broker leftovers, radio channel and groups on their own. The app remembers the choice in this browser.

## Devices on a floor image

**Network → Floor plan** puts your devices on an image of your home. Add a floor (a name and one PNG, JPEG or WebP image, 5 MB at most; up to 10 floors), then choose **Move devices** and drag each device from the **Not placed** list to where it sits, or tap it and then tap its spot. With the keyboard, **Enter** on a device in the list puts it in the middle of the image, the arrow keys move it and **Delete** takes it off the plan. Devices from every source can be placed.

A dot's shape is its role (star: coordinator, diamond: router, circle: end device). Its colour is the signal, the health or the battery, whichever you pick under **Colour by**; an offline device is grey. Signal uses link quality for Zigbee (weak below 50) and dBm for Wi-Fi (weak below -75) and Z-Wave. The value is also in each dot's tooltip and next to the name of any dot that isn't fine. Tap a dot to open the device.

**Weak spots** lists the areas on the floor with a low average signal or offline devices, with the advice from **Where to add a router** when there is any for that area.

The images are stored in the app's data folder (`/data/floorplans`) and go into the backup file with the floors and positions (up to about 15 MB of images; a floor past that keeps its name and positions). Deleting a floor deletes its image and the positions on it. A replaced device hands its spot to the new one; a forgotten device leaves the plan.

## Live messages

A device's **Reports** tab shows its messages per hour over the last 7 days, coloured against its own usual hour. Choose an hour to see how many messages repeated the same values, which readings changed (Zigbee2MQTT devices only, kept for 8 days) and what happened to the device in it. A state Zigbee2MQTT sends again from its cache, for example after Home Assistant restarts, is not counted; this needs `last_seen` turned on in Zigbee2MQTT.

A device's **Messages** tab shows the last 50 messages to and from it, newest first, and keeps updating while it's open: its state messages, availability changes, and commands sent to its `/set` topic with how long the device took to answer (or that it didn't answer within 10 seconds). Values that changed since the previous state message are highlighted, except link quality and `last_seen`, which change every time. The chips choose which kinds show, **Pause** stops the list moving, and **Copy** puts the shown messages on the clipboard.

The messages are kept in memory only, for every device whether its tab is open or not, and nothing is saved: after a restart the lists start empty. Payloads longer than 2,000 characters are cut short.

## MQTT broker

By default the app uses the broker Home Assistant offers to apps, which is the Mosquitto broker app. To use another broker, for example Mosquitto on a separate server or in Docker, set `mqtt_host` and, if needed, `mqtt_port`, `mqtt_user` and `mqtt_password`, then restart the app. Use the same broker as Zigbee2MQTT. These options are on the app's **Configuration** tab, not on Shepherd's own Settings page.

The app's Home Assistant entities use MQTT discovery, so they appear only if Home Assistant's MQTT integration is connected to the same broker.

Without `mqtt_ssl`, the broker login and all Zigbee messages cross your network unencrypted. For a broker on another machine, turn on `mqtt_ssl` (usually port `8883`) and keep `mqtt_ssl_verify` on. Turn it off only for a self-signed certificate on a network you trust.

## Broker statistics

Mosquitto publishes statistics about itself under `$SYS/broker/` every 10 seconds (its `sys_interval` setting). With `broker_stats` on (the default; **Settings → Broker**), the app reads them and shows at the top of **Network → Broker**:

- **Clients** connected, **Retained** messages held, messages **Dropped** in the last 24 hours, and broker **Uptime**.
- **Messages per minute, last 24 h**: one bar per hour, worked out from Mosquitto's received-messages counter. Hours with dropped messages are red. The chart is kept in memory only, so it starts again when the app restarts.
- A red line when messages were dropped, with the time of the latest drop. Mosquitto drops messages when a client's queue is full (`max_queued_messages`) or it runs short of memory; `$SYS` doesn't say which client.

Health's **Broker** line shows the dropped messages too. Other brokers (EMQX, HiveMQ and others) don't publish Mosquitto's `$SYS` topics; after a minute without any the page says so. A broker whose access list doesn't let the app's login read `$SYS/#` looks the same.

## Prometheus metrics

The app can serve its device and network data for Prometheus to collect, for graphs in Grafana or similar tools. It stays off until you set it up:

1. Set `metrics_token` to a long random string (16 characters or more).
2. In the app's **Configuration** tab, under **Network**, give port `9099/tcp` a host port, for example `9099`.
3. Restart the app.

Then add a scrape job to Prometheus:

```yaml
scrape_configs:
  - job_name: z2m_tracker
    authorization:
      credentials: <your metrics_token>
    static_configs:
      - targets: ["homeassistant.local:9099"]
```

Every request must send the token, or it gets `401`. The endpoint serves only `/metrics` and changes nothing. The data includes device names and areas, so keep the token private.

Each device has gauges for whether it is online, link quality (latest and 24-hour average), battery level and days left, when it was last seen, messages in the last 24 hours, uptime over 30 days and open issues. Each sample has `ieee`, `name` and `network` labels. `z2m_tracker_device_info` adds the type, power source, vendor, model and area. There are also network totals: devices per status, open issues per check, whether each Zigbee2MQTT is online, each network's mesh score (`z2m_tracker_network_mesh_score`), and whether alerts are paused.

## Other homes

With Shepherd in two places, one can show a short summary of the other on **Health**: whether it answers, how many devices are offline or low on battery, and the open problems with their device names. It is off by default and only reads.

At the home to look at:

1. Turn on **Settings → Other homes → Share this home's summary** and press **Make a token**. The token is shown once.
2. On the **Configuration** tab, under **Network**, give port `9098/tcp` a host port and restart the app.

At the other home, press **Add a home** in **Settings → Other homes** and enter the address with that port, and the token.

The port speaks plain http. Use it over a VPN or behind a reverse proxy with https, and don't forward it on your router. What is shared, and what the messages mean, is in the [guide](https://tempus2016.github.io/z2m-device-tracker/other-homes.html).

## Mesh score

The top of **Health** shows one score from 0 to 100 for each network, worked out every few minutes from four parts:

| Part | Weight | Full marks when |
| --- | --- | --- |
| Devices online | 40 | Every device on the network is online. Scored as the share that isn't offline. |
| Average link quality | 20 | The 24-hour average link quality across the network's devices is 100 or more. Below that it scales down to 0. |
| Devices with a backup route | 20 | No device depends on a single router. From the last routing scan: a router that loses its path to the coordinator when one other router goes, and the battery devices whose parent is such a router, count as without a backup route. |
| Open problems | 20 | No open warnings on Health for that network. Each warning takes off a share, and all 20 are gone at 5 warnings or a fifth of the devices, whichever is more. Devices offline behind an offline router count once, with the router. |

A part without data yet (no link quality, or no routing scan) is left out, and the others are scaled up to 100. The coordinator isn't counted.

Each score is a ring with the change since last week under it. Press a ring to see each part with its change since a week ago and the score over the last 30 days. The app keeps one value a day (the day's last) for 90 days in `history.json`.

With `ha_entities` on, each network also gets a sensor through MQTT discovery, on a device named after the base topic, so the first network's is `sensor.zigbee2mqtt_mesh_score`. Its attributes hold the four parts and the score a week ago.

## Expected reporting

Zigbee2MQTT decides when a device is offline: by default after 10 minutes for mains devices and 25 hours for battery devices. The **Stopped reporting** check is quicker: it flags a device that has sent nothing for longer than its **reporting profile** allows, even while Zigbee2MQTT still shows it online. Pick the profile in the **When it alerts** card of the device's page, under **Expected reporting**:

| Profile | Silent after | For |
| --- | --- | --- |
| Reports on change | 3 h | Devices that send when something happens plus a regular check-in: door and window sensors, leak and smoke alarms, buttons. |
| Regular | 1 h | Sensors that report every few minutes: temperature, humidity, air quality. |
| Chatty | 15 min | Devices that report all the time, such as plugs measuring power. |
| Custom | your own time, 30 seconds to 7 days | Anything else. Devices that had an interval set before profiles existed keep it as Custom. |
| Off | never | |

A device without its own profile uses the **default for its type**, set in **Settings → Checks → Default reporting profile by device type**: door and window, leak, smoke, buttons and motion sensors report on change; temperature, humidity, air and light sensors are regular; plugs and bulbs are chatty; everything else is off. A default only starts once the device has shown it reports often enough for it: over the last week its usual gap between messages, times 3, must fit inside the profile's time. Until then the card says the default is waiting. That keeps a bulb that only reports when switched, or a remote that only sends when pressed, from being flagged by a default nobody picked for it. Picking a profile on the device itself always applies.

The card shows how often the device usually reports. The check notifies by default. It is skipped while that device's Zigbee2MQTT is offline, so a network outage raises one alert, not one per device.

To set a Custom time for many devices at once, go to **Settings → Thresholds → Expected reporting** and select **Set for many devices…**. Pick mains devices, battery devices or both, and a multiplier (2×, 3×, 5× or 10×). Each device gets its usual gap between messages times the multiplier, rounded up to a tidy value such as 3 min, 30 min or 6 h. The usual gap comes from the last week's message counts, or the last 6 hours for a device with less history. Untick any device you want to leave alone, then select **Apply**. **Turn off** sets the ticked devices to Off.

Some devices are left unticked:

- **Reports on change**: devices that only send when something happens, such as door sensors, buttons and plain switches. A device counts as this when it has no regular reading (temperature, humidity, pressure, power, energy, air quality, light level or soil moisture).
- **Not enough data**: devices with too few messages to tell how often they report.

## Learned rhythm

The app learns from the gaps between each device's messages, filed by time of week (56 slots of 3 hours). A device counts as learned after 7 days and 30 reports. The 30 are counted as they come in and never fade; until then the profile defaults apply. A learned device on the **Auto** profile, or without a profile of its own, is then flagged by **Stopped reporting** when it is silent longer than it usually is at that time of day.

Only a steady device gets a learned limit: one that reports on a timer, like most sensors, plugs and bulbs, with or without a sleep at night. A report sent as several messages within a few seconds (temperature, then humidity) still counts as one report here. A device that reports only when something happens, like a button, a remote or a door sensor without a regular check-in, has no silence that says anything is wrong. Its **Alert** row says so, and its type default still applies if it fits.

The limit is the longest silence seen at least three times at that time of day, plus half again, never under 15 minutes and never over 7 days. A Stopped reporting alert names that silence for the time of day it fired. A silence that raised an alert counts half, so a real outage does not teach the app that outages are normal. Old gaps fade by 2% a day, but only on days the device reported: a device that goes quiet keeps what was learned.

Select **Normal for this device** on the alert to accept the current silence: no Stopped reporting is raised for it until the device reports again, and the whole silence is then learned for that time of week. After 7 days without a message the device is checked again. **Forget** in the **When it alerts** card clears everything learned for the device.

After Zigbee2MQTT comes back online, or the app reconnects to the MQTT broker, the clock restarts: a device is only flagged once a whole limit has passed since then without a message. The app's own restart works the same way.

A profile set by hand on a device, and a type default set by hand, always win over the learned limit. A learned limit is never tighter than a type default that already applies.

A device that reports only when something happens has no steady rhythm. With `late_from_history` on it is flagged after a silence longer than its longest normal one, when that is longer than its type's default. A device still being learned borrows how long others of its model are normally silent (`learn_from_model`).

#### Several devices at once

When five or more devices of one network (and at least a tenth of it) were last heard within 11 minutes of each other, the cause is most likely the coordinator or the network. Health shows one problem, "6 devices went quiet together", with the devices under it, and one alert is sent. Set `group_silences` to `false` for one problem each.

With `learn_rhythm: false` learned limits stop flagging anything. Gaps keep being recorded, so switching it back on needs no new learning period.

## When a device alerts

`offline_alert_minutes` counts from the moment Zigbee2MQTT marks the device offline, not from its last message. So with the defaults, a mains device alerts about 70 minutes after it goes quiet (10 + 60), and a battery device about 26 hours later (25 h + 60 min). The **When it alerts** card on each device's page shows its own steps, from Zigbee2MQTT's availability settings: its own timeout or the mains/battery default, the offline delay, and Expected reporting if set. If Zigbee2MQTT availability is off for the device, only **Not heard from** applies, after 2 days.

A low battery, weak signal, signal drop or stuck measurement alert that has cleared is not sent again for the same device for 24 hours (`alert_repeat_hours`, **Settings → Thresholds → Hold repeated alerts for**; 0 turns this off). A reading that hovers at its limit (15 %, 16 %, 15 %) would otherwise alert each time it crosses. The issue still shows on Health the whole time. Offline alerts are not held back.

## Stuck measurements

A plug can lose its power reporting (Zigbee2MQTT then repeats the last value it has, usually 0 W, with every other message) while it still switches and shows good link quality. **Measurement stuck** catches that: a reading that used to change has held exactly one value for `stuck_measurement_days` (default 5) while the device keeps reporting. It's on and notifies by default. The fix to try first is **Reconfigure** (on the issue, or the device's menu), which sets up the device's reporting again.

- **Readings watched**: `power`, `energy`, `current` and `voltage` (also per outlet or phase, such as `power_left` or `voltage_l2`), `temperature` and `local_temperature`. Not battery, link quality, setpoints or other settings. A temperature the **Reading not changing** check already flags isn't named twice.
- **It must have changed before.** A reading counts only after it has changed 20 times, including a non-zero value, over at least a day. A socket that has read 0 W since it was paired never alerts, and neither does a single zero.
- **Power needs the outlet on.** A socket that is switched off reads 0 W for good reason, so `power`, `energy` and `current` on a device with an on/off state (`state`, or `state_left` for `power_left`) only count as stuck when the outlet was on for an hour in total, or switched on twice, during the flat stretch, and the reading showed load while on before. Voltage and temperature change on their own and need no switch.
- **A small load reads 0 W.** A night light or a charger on standby can draw too little to measure. So a load reading at 0 (or an energy total that stopped while its power reads 0) doesn't count while another meter reading of the same device, its voltage or another outlet's power, still changes: the meter is working, the outlet just has little or nothing on it.
- **The device must still be talking**: at least 20 reports in the flat stretch and one in the last day. A device that has gone quiet is a job for the offline and stopped reporting checks.
- **Learning survives restarts**: it's saved with the history in `/data`.
- **After an upgrade** the check has nothing to judge until it has learned, so there's no burst of alerts. With Home Assistant's recorder keeping long-term statistics for the reading's entity (any sensor with a state class), the app reads its last 30 days of daily statistics once per reading instead. If they show it changing on at least 3 days and then holding the current value, the flat stretch counts from the first of those flat days, so a reading that stopped before the upgrade can alert on day one (once per device). The switched-on part still has to happen after the upgrade.

Like a low battery alert, a stuck measurement alert that has cleared is held for `alert_repeat_hours` before it can be sent again.

## Pairing left open

While pairing (permit join) is open, any nearby Zigbee device can join. The **Pairing left open** check warns and notifies when pairing stays open for 10 minutes, or straight away when something other than Shepherd opened it (the Zigbee2MQTT frontend, Home Assistant or an automation). **Close now** on the Health tab closes it. Turn the alert off in **Settings → Checks** if you don't want it.

## Settings advice

When a Zigbee2MQTT instance has `advanced.last_seen` set to `disable` (read from the settings it publishes in `bridge/info`), Health shows a note under **Worth a look**. Without a `last_seen` time in each message, messages Zigbee2MQTT repeats from its cache look new to the app, so a battery device that has gone quiet can still look alive to the **Not heard from** and **Stopped reporting** checks.

**Turn on** asks you to confirm, then sets `advanced.last_seen: ISO_8601` through Zigbee2MQTT's `bridge/request/options`. Zigbee2MQTT saves it in its `configuration.yaml`, and the change shows in the network's settings log. **Dismiss** hides the note for that network for good. The note never sends a notification.

## Device names

Set a naming pattern in **Settings → Device names** (option `naming_pattern`), for example `{area} {type} {n}`. Tokens:

| Token | Becomes |
| --- | --- |
| `{area}` | The device's Home Assistant area. |
| `{type}` | A short kind worked out from what the device exposes, or else its description: Motion, Presence, Door, Leak, Smoke, Gas, CO, Vibration, Thermostat, Blind, Lock, Fan, Bulb, Button, Plug, Switch, Air, Temp, Light sensor, Repeater. |
| `{model}` | The Zigbee2MQTT model, e.g. `RTCGQ11LM`. |
| `{n}` | The lowest number from 1 that makes the name unique. Without `{n}`, a name that's taken gets ` 2`, ` 3` and so on added. |

A token with no value (no area yet, or a kind that can't be worked out) is left out, along with the space or dash next to it. `/`, `+` and `#` in an area or model are replaced or dropped, since Zigbee2MQTT treats them as part of the MQTT topic. Names are kept unique across all your networks.

While **Pair device** is open, each device that joins shows its progress: joined, interviewing, then identified or failed. Once identified, it gets a name field filled in from the pattern (it updates as you pick an area), an area picker and **Apply**, which renames it in Zigbee2MQTT and Home Assistant and sets its area. A failed interview shows the advice to re-pair it.

The **Naming** check (off for alerts until you turn it on, low priority) lists devices still named by their IEEE address (`0x…`) and, when a pattern is set, active devices whose name doesn't follow it. A device is only checked against the pattern when every token it uses has a value. **Rename to pattern** on the Health card shows each device with its suggested name; untick any you want to keep, confirm, and they're renamed one at a time, Home Assistant included.

## More checks

These checks show in Health but don't notify until you set them to **Show and notify** in Settings → Checks.

| Check | Flags |
| --- | --- |
| Impossible reading | A temperature outside `impossible_temp_min` to `impossible_temp_max` (−30 to 60 °C by default), humidity or battery outside 0–100%, at least once in the last 24 hours; or humidity stuck at exactly 0 or 100% for longer than `humidity_stuck_hours`. Shows the value, how many times in 24 hours, and the range of its other readings today and the day before. Often a failing battery or a bad contact. Battery values outside 0–100% are never stored and never count towards battery estimates. |
| Sensors that disagree | Two devices in the same area whose temperature or humidity readings have sat a steady distance apart for at least 7 days: an offset in one of them, which a calibration value corrects. |
| Keeps dropping out | A device that goes offline 4+ times or leaves the network twice in 24 hours, even when each drop is too short for the Offline alert. |
| Signal dropping | Link quality today is well below the previous week. |
| Link quality stuck | The same link quality on 50 reports in a row across two days or more, on a device whose reading showed at least three different values in the two weeks before. The device has probably stopped measuring it, so Weak signal and Signal dropping can't be trusted for it until the value changes. Devices that always report one fixed value aren't flagged, nor is one that reads 255 (the top of the scale) or one whose other readings changed in the last two days. |
| Chatty device | Message rate above `chatty_per_hour`, or 5 times its own usual rate (and at least 360 an hour). |
| Battery running down | Battery expected to reach 10% within 45 days. |
| Battery draining fast | Battery fell at least 3 times faster over the last 14 days than its rate since the last battery change (needs about 5 weeks of history). |
| Bound to a removed device | A binding still points at a device that was removed from Zigbee2MQTT. It takes a slot in the device's binding table and sends commands to nobody. |
| Binding lost | A binding (to a device, a group, or the coordinator for reporting) that disappeared and didn't come back within 10 minutes. Bindings removed with Zigbee2MQTT's Unbind are logged but not flagged. |
| Single point of failure | A router that, in the latest routing scan, is the only path to the coordinator for other routers. Also listed in the advice on **Network → Map**. |
| Ghost router | A router that is not in the device list shows as a neighbour of your devices in 2 routing scans in a row: usually one you removed that is still plugged in and relaying. One listed only at LQI 0 is left out: it has no power. One problem per router, naming the removed device when the history knows it. **Which devices** lists who reported it; **Pair it again** opens the pairing helper. Zigbee2MQTT and ZHA. |
| Router filling up | A router or coordinator that carries at least 90% as many end devices as its limit, or will reach it within about 30 days at the current pace. Routers don't report their limit, so Shepherd uses a guide (20 for a Zigbee router, 32 for a Zigbee coordinator, 10 on Thread) until you set **Most end devices** on the router's page. Needs 3 routing scans, and a week of them for the forecast. **Network → Map** lists the count per router. |
| Changes router often | An end device whose parent router changed 3+ times across the routing scans of the last 7 days (scans it's missing from don't count). The device's **Timeline** tab lists its parent per scan and the one with the best link. Routers aren't checked: their parent in the scan is only the router they joined through. |
| Router getting slower | A router whose nightly reply time (see Ping below) over the last 3 days is more than 3 times its median over the 14 days before, and above 150 ms. Often a failing plug or too many devices on one router. |
| Slow to respond | Commands to a device (any `<name>/set` message: Home Assistant, automations, scripts) whose typical (median) reply over the last 24 hours is above 1 s, or at least 3 times its usual over the 7 days before and above 300 ms. Needs 10 commands in the 24 hours. A reply is the device's next state message. |
| Misses commands | At least 20% of the commands sent to a device over the last 24 hours got no state message back within 10 s (at least 10 commands). Commands to a device Zigbee2MQTT already marks offline aren't counted. The device page (**Readings and reporting** card) shows commands, typical reply and missed ones for the last 7 days. |
| Coordinator backup | `coordinator_backup.json` missing, without a network key, not matching the running channel/PAN ID, or more than 3 days old. Only checked when the Zigbee2MQTT data folder is inside the HA config folder. With ZHA: no backup, or none from the last 3 days. |
| Coordinator running hot | The coordinator's own temperature sensor in Home Assistant has stayed at or above `coordinator_hot_celsius` (70 °C) for 3 hours. An SMLIGHT coordinator is found by itself; for others pick the sensor under **Network → Coordinator → More details**. Shows in the app only until you switch its notification on. |
| Adapter keeps restarting | **Next release:** An SMLIGHT network adapter restarted 3 times or more in 24 hours, not counting its firmware updates. Check its power supply and cable. Needs its **Core uptime** and **Zigbee uptime** sensors enabled in Home Assistant. |
| Adapter connection keeps dropping | **Next release:** The connection to an SMLIGHT network adapter was lost 5 times or more in 24 hours while the adapter kept running. Check the network cable, the switch port and Zigbee2MQTT's log. Needs the same two sensors. Zigbee2MQTT only. |
| Adapter moved to Wi-Fi | **Next release:** An SMLIGHT network adapter that used Ethernet for at least a day now uses Wi-Fi. Check the network cable and the switch port. |
| Zigbee2MQTT memory climbing | Zigbee2MQTT's own memory use grew more than 50% over the last 7 days (at least 5 days of readings). Usually a leak that ends in a crash; a restart clears it. Uses the `bridge/health` messages Zigbee2MQTT 2.5+ sends every 10 minutes by default (its `health.interval` setting). Network → Coordinator also shows its memory over the last 14 days, MQTT traffic and leaves this week. |
| Thread network split | Matter devices are on more than one Thread network, so they can't route for each other. One issue for the Matter network, naming each Thread network and its device count. Needs a Matter server that reports its network topology. |
| Thread mesh in pieces | The Thread links on one network fall into groups with no link between them, so devices in a group without a border router can't reach Home Assistant. Needs a Matter server that reports its network topology. |
| One border router | A Thread network with Matter devices on it has a single border router: if it loses power, its devices can't be reached. One issue for the Matter network. Needs Home Assistant's Thread integration, which lists the border routers. |
| Doesn't follow its group | **Next release:** A device missed at least 3 of the last 10 commands to a Zigbee2MQTT group. Only for groups with **Check that everyone follows** on. |
| Group members offline | A Zigbee2MQTT group with members that have been offline for longer than `offline_alert_minutes`. One issue per group, listing the offline members. Members whose Offline check is ignored don't count. |
| Reliability goal at risk | A reliability goal you set in **Upkeep → Review** has at most a fifth of its offline time left this month and is behind, or it was missed. One issue per goal, until the month ends. |
| Open longer than usual | A door or window that has been open for at least 3 times as long as is usual for it at that time of day, and at least 30 minutes. Learned per contact sensor from 20 openings on 7 days. Zigbee2MQTT only. Doors often left open for hours are not checked. |
| Motion sensor not seeing right | A motion or presence sensor that still reports but saw nobody at least 6 times in a row, over more than a day, when another motion sensor, a door contact or a button in its Home Assistant area noticed somebody and it usually sees them too. Also one that has reported motion for 24 hours while the rest of its area is quiet. Learned per sensor from 20 such times on 7 days. Lights and switches don't count. Zigbee2MQTT only. |
| Freezer or fridge too warm | A sensor you marked as being in a freezer or fridge (**About** card on its page) reads above its limit for 2 hours (-12 °C for a freezer, 8 °C for a fridge, or your own), well above its own normal for 4 hours, or higher and higher over two weeks. Also when it has sent no temperature for 6 hours. Zigbee2MQTT and ZHA. |
| Appliance not running as usual | What you said is plugged into a metering plug (**About** card on its page) uses clearly more than its own normal for two days, runs without a break, or has stopped drawing power. Learned over 7 days, or 8 runs of a washing machine, dishwasher or dryer. Not checked while the outlet is off. Zigbee2MQTT only. |
| Stand-in in use | A sensor you gave a stand-in (**About** card on its page) stopped working, so its one entity in Home Assistant shows the stand-in's reading. A warning when the stand-in doesn't work either. Zigbee2MQTT only. |
| Settings changed by themselves | Settings of a device that changed without a command within 6 hours of pairing it again or new firmware, within 10 minutes of it coming back on the network, or two or more at the same moment. The device's page has **Put back** and **Keep the new value**. Zigbee2MQTT only. |
| Possible replacement | An active device has the same name as a removed one, or a new device is the same model as one that went offline or was removed. |
| Not heard from since replacing | A device that replaced another with the Replace wizard has sent nothing since: 10 minutes for a mains device, 4 hours for a battery one. |
| Firmware update available | A firmware update is waiting for the device. See [Firmware updates](#firmware-updates). |
| Restart needed | Zigbee2MQTT says it needs a restart to apply settings. |
| Router the adapter forgot | **Next release:** Once a week the app asks an adapter with a Texas Instruments chip which routers it has in its memory, and lists the ones it has lost. One issue per network. |
| Added code after an update | **Next release:** Zigbee2MQTT was updated in the last 14 days and still loads converters or extensions you added. |
| Maintenance overdue | A maintenance task on the device is past its due date. See Maintenance tasks below. |
| Warranty ending | The warranty date in the device's asset details is 30 days away or less. See Warranties below. |
| Reporting settings | A device whose attribute reporting drains its battery, floods the mesh, or may never report a measurement. See Reporting settings below. |
| Daily signal dip | Average link quality across a network drops at least 25% below that day's median in the same 1 to 4 hours on at least 4 of the last 7 days, and at least 30% of its devices dip then too. Usually something that switches on at that time: busy Wi-Fi on an overlapping channel, a microwave, or a USB 3 device near the coordinator. **Network → Radio** shows the hourly chart once a network has a week of link quality from at least 3 devices. |
| Zigbee channel overlaps Wi-Fi | A Zigbee network's channel sits inside one of the 2.4 GHz Wi-Fi channels in `wifi_channels`. Info only. The detail lists the Zigbee channels clear of your Wi-Fi. Changing channel means re-pairing or a re-join, so only do it if devices drop out. |
| Worse since the upgrade | After Zigbee2MQTT or the coordinator firmware changes, the week after the upgrade looks clearly worse than the week before, once at least 2 days of it have passed (shown for 30 days, or until you choose **Dismiss**; a later upgrade that is also worse shows again). Shows only; it doesn't notify unless you add it to `notify_checks`. See **Effect of an upgrade** below for what is compared and the thresholds. |
| Broken automations | Automations, scripts and scenes in Home Assistant that point at a device or entity that is no longer there, or that is disabled. One low-priority line on Health that opens **Upkeep → Maintenance**, where each is listed with what is missing, a link to its editor and **Ignore**. Templates are not read, and Shepherd never changes an automation. Below it, **Automations at risk** ranks the ones that depend on a device that is offline, unreliable or low on battery. |
| Stale retained messages | Retained MQTT messages that belong to no current device: topics under a device's old name, topics of removed devices, and Home Assistant discovery configs for devices no longer in Zigbee2MQTT. One low-priority line on Health that opens **Network → Broker**. See [Stale retained messages](#stale-retained-messages). |
| Reconnecting a lot | A Wi-Fi device rejoined the router 5 or more times in 24 hours without restarting. Needs a router integration that reports connection time. |
| Rated poorly by others | Other Shepherd users rate the device's model **Avoid** in the [community ratings](#community-ratings), from at least 5 reports, 3 or more of them Avoid. Low priority, and never notifies unless you add `community_avoid` to `notify_checks`. |
| Retained command | A command for a current device (`<name>/set`, `<name>/set/<attribute>` or `<name>/<endpoint>/set`) that is retained on the broker. The broker sends it again every time it or Zigbee2MQTT restarts, so a light switches back on or a valve opens by itself. Usually an automation or Node-RED flow that publishes with retain on. Found when the app connects to the broker (retained messages are only marked as retained then). **Clear** publishes an empty retained message to the topic, which deletes it from the broker; nothing is sent to the device. **Ignore** mutes it for that device. |
| Availability and messages disagree | Zigbee2MQTT's availability for a device contradicts its messages. **Offline** while 3 or more live messages arrived in the last 10 minutes, all after it went offline (and it has been offline for at least 5 minutes): the device is clearly talking, so the Offline check stays quiet for it and this shows instead. **Online** while it has sent nothing for at least 6 hours and 10 times its usual gap between messages (2 days without a week of history), when either Zigbee2MQTT doesn't track its availability or it's a battery device past Zigbee2MQTT's passive timeout plus an hour. Mains devices Zigbee2MQTT pings are not checked, since a ping keeps them online without a message, and devices with their own report interval are left to **Stopped reporting**. Usually a stale retained `<name>/availability` topic, for example one left from when availability was turned on. Live messages are only counted while the app is running. |
| Not like itself | A device far from its own normal of the last 14 days: 4 times its usual messages, a battery falling 4 times faster, or link quality that dropped and stayed down for a day. Needs 7 days of history. Silent when Chatty device, Battery draining fast, Weak signal or Signal dropping already reports it. |
| Sends different data | A device stopped sending a value it always sent, and an automation or script in Home Assistant uses that value's entity. See [Payload changes](#payload-changes). |
| Naming | A device still named by its IEEE address (`0x…`), or, when `naming_pattern` is set, a name that doesn't follow it. Low priority. See [Device names](#device-names). |
| Runs firmware you noted | A device runs a firmware version you wrote a firmware note about. Low priority. See [Firmware notes](#firmware-notes). |

**Network → Groups** lists every Zigbee2MQTT and ZHA group with how many of its members are online. Groups with offline members show each member, with the offline ones in red. A device that dropped out of a group but is still on the network (for example after it left and was re-paired) is flagged for 30 days, until it's back in the group, or until the group is deleted. Leaving a group is only noticed while the app is running.

**Next release:** every group starts closed, and its row still says when members are offline or have left. Tap it to see the members.

**Next release:** Zigbee2MQTT groups are made and changed here too. **New group** makes one. Tap a group to switch it, set its brightness, colour or position, change its members, make and start scenes, rename it, change its settings or delete it. **Leave all groups** on a device's page takes it out of every group. **From rooms** makes groups from your Home Assistant areas, **Ask the devices** compares what each device remembers with Zigbee2MQTT's list, and **Check that everyone follows** asks the members after the group is switched. See [Change Zigbee2MQTT groups](https://tempus2016.github.io/z2m-device-tracker/health-checks.html#change-zigbee2mqtt-groups).

Each group also has a **History**: members added and removed (marked when the removed device was replaced), renames, and when the group was created. It starts when the app first sees the group; a group that already existed then has no "created" line. Zigbee2MQTT keeps its group list on the broker, so changes made while the app was stopped are picked up, dated when the app started again. The last 50 changes per group are kept in `history.json`, and the history of a deleted group is dropped 90 days after it was deleted.

## Payload changes

After a firmware update or a change in Zigbee2MQTT's converter for it, a device can start sending different data: a value is renamed, or one disappears. The app learns which values (keys) each device sends from its first 30 messages, then logs a change in the device's **Timeline** tab, with the keys that are new and the keys that are gone, and the firmware version when the device was updated in the week before.

- A key counts as gone when it was in at least 80% of the learning messages and then misses 20 messages in a row.
- A key counts as new when it turns up in 5 messages within 50. Keys that only appear now and then are remembered and never reported, and `action`, `update`, `last_seen`, `linkquality` and the like are ignored.
- Changes within a day of each other are one entry.

The **Sends different data** check shows on Health for 30 days when a gone key's Home Assistant entity is still used by an automation or script. The app finds the entity from Zigbee2MQTT's discovery ids, so it needs the device to be in Home Assistant through MQTT discovery, and the app to have been running (or HA's registry to still hold the entity) when the key went.

With Zigbee2MQTT's `cache_state` on (the default), Zigbee2MQTT keeps repeating the last cached value of a key the device no longer sends, and keeps it across restarts, so a gone key may only be noticed once that cached value is cleared. New keys are noticed either way.

## Coordinator backup copies

Zigbee2MQTT rewrites `coordinator_backup.json` in place, so a bad backup (a new network key after starting a fresh network, devices missing after an adapter swap) replaces the last good one. When the app can read the file (the Zigbee2MQTT data folder is inside the HA config folder) it keeps its own copies in its data folder, `coordinator_backups/`: a new copy each time the backup's devices, network key, PAN ID or channel change, and one a week when nothing changed. The last 10 copies per network are kept.

**Network → Coordinator** lists them with the date of each backup, how many devices it holds, and what changed from the copy before it: devices added or removed (by name, or IEEE address for a device the app doesn't know), and whether the network key, PAN ID or channel changed. **Download** saves that copy as a `coordinator_backup.json` you can give Zigbee2MQTT to restore the network.

The copies contain the network key, like the original file. The app never logs or shows the key: it only keeps a short hash of it to tell whether it changed, and a copy is sent only when you click Download. The copies are in the app's data folder, so they are part of Home Assistant backups of the app.

## A new channel or coordinator

**Network → Radio → Plan a channel change** and **Network → Coordinator → Swap the coordinator** check what to look at first (backup, adapter, weak or offline devices), wait for you to make the change in Zigbee2MQTT or ZHA, then follow which devices are back, not heard yet, or probably need pairing again. The app changes nothing itself. Offline and silent alerts stay off for the first 70 minutes after the change, except for critical devices.

## Effect of an upgrade

When a network's Zigbee2MQTT version or coordinator firmware changes, the app records the upgrade (the last 20 per network, kept in `history.json` and in backups) and compares the week before it with the week after. Network → Coordinator → More details shows the latest upgrade, the before and after numbers, and a short list of earlier upgrades. Numbers appear once there is at least a day of data on both sides; until the week is over the card says how many days the "after" side has so far. The first hour after the upgrade is left out, because the restart itself drops devices for a moment. Two changes within an hour (firmware flashed, then Zigbee2MQTT updated) count as one upgrade.

Only data the app already keeps is used, and a number is left out when its data isn't there:

| Compared | From | Marked worse when |
| --- | --- | --- |
| Devices going offline per day | Offline spells of the network's devices (needs availability in Zigbee2MQTT) | Up by at least 1 a day and at least doubled |
| Average link quality | Hourly link quality, each device counted once | Down by at least 10 |
| Messages per hour | Hourly message counts | Down by at least 30% and at least 10 an hour (up by that much shows as changed, not worse) |
| Devices leaving per day | "Left" events | Up by at least 0.5 a day and at least doubled |
| Parent router changes per routing scan | Routing scans, each compared with the one before (needs 2 scans on each side) | Up by at least 2 per scan and at least 1.5 times |

The same rules the other way round mark a number better. The "before" numbers are worked out when the upgrade is seen, so they only cover what the app saw then: an app installed three days before an upgrade compares three days.

## Reporting settings

Zigbee2MQTT tells each device when to report its values: no more often than a minimum interval, at least once per maximum interval, and whenever the value changes by the reportable change. The **Readings and reporting** card on the device's page lists these under **Reporting** in plain words (in Advanced mode), for example "Temperature: at least every 10 s, at most every 1 h, on a 0.1 °C change". The **Reporting settings** check flags three things:

| Rule | Flags | Recommended |
| --- | --- | --- |
| Drains the battery | A battery device with any maximum interval under 5 minutes, or a minimum interval of 0 on a measurement that changes often (temperature, humidity, pressure, illuminance, CO2, PM2.5, soil moisture). Every report wakes the radio. | Maximum 1 h, minimum 30 s, and a 0.2 °C / 1 % change instead of 0. Battery level: 1 h to 12 h. |
| Floods the mesh | A mains device reporting power, energy, current or voltage with a maximum interval of 5 seconds or less, or on every change (reportable change 0) with a minimum interval under a minute. Every router has to carry that traffic. | Maximum 1 h, minimum 10 s, and a small change instead of 0 (power 5, current 10, voltage 5, energy 10, in the device's own units). |
| May go silent | A measurement with a maximum interval of 65535 (reporting turned off), or a measurement the device has the cluster for but no reporting at all. The second only counts on devices that use configured reporting for something else: many (Aqara, most Tuya) send values without it. It also doesn't count when the value changed in the device's messages in the last 7 days: the device sends it anyway, for example a Tuya plug that sends power with its current and voltage reports. The card then lists it as coming with the device's other reports. | Maximum 1 h. For a missing reporting, **Reconfigure** asks Zigbee2MQTT to set up its defaults again. |

Recommended values change only the part that's wrong and keep the rest. **Use recommended** asks before it sends `bridge/request/device/configure_reporting` to Zigbee2MQTT, then logs a "reporting changed" event in the device's **Timeline**. A battery device may be asleep: press its button just before you confirm. When the device's message rate over the last 6 hours backs up a finding (more than 60 an hour on battery, 720 an hour on mains), the issue says so. The check is low severity and only shows in Health until you set it to notify in Settings → Checks.

**Next release:** **Read from the device** asks a Zigbee2MQTT device for the settings it really has (`bridge/request/device/reporting/read`), corrects the list and shows what was different.

## Zigbee2MQTT options of a device

**Next release:** this section describes something that comes in version 4.6.0.

In Advanced mode, **Zigbee2MQTT options** in a device's **More** menu changes the options Zigbee2MQTT keeps for it: those of its model, such as a calibration, and the common ones, such as `availability`, `debounce`, `throttle` and `retain`. Only what you changed is sent, with `bridge/request/device/options`. **Clear all bindings** in the bindings card deletes every binding the device holds and, unless you untick it, reconfigures the device so that it keeps reporting.

## Router outages

When a router goes offline, the devices that route through it often follow. The Offline check groups them: a device whose parent router in the last routing scan that saw it is offline (or that router's parent, and so on) shows under that router in Health, and the router gets one issue and one notification, e.g. "Router offline: Landing plug - 6 devices that route through it are offline too". The devices don't notify on their own while the router is down. When the router comes back, devices still offline 5 minutes later become normal issues and notify as usual. Devices that were never in a routing scan, and routers whose Offline check is ignored, aren't grouped. Repairs in Home Assistant follow the same grouping; each device's own entities still show it offline.

A power cut looks different: several mains devices in one room drop at the same moment, while the battery devices there carry on. When 3 or more mains-powered devices in the same Home Assistant area go offline within 11 minutes of each other, and at least one battery device in that area is still online, the Offline check folds them into one issue and one notification, e.g. "Power loss in Garage? - 4 mains devices in Garage went offline within 6 s of each other". Router grouping comes first: devices already shown under an offline router aren't counted again. Devices without an area, and devices whose Offline check is ignored, aren't grouped. The 11 minutes cover Zigbee2MQTT's default availability timeout for mains devices (10 minutes): after a power cut it only notices each device is gone when that device next misses a ping, so the drops spread out. With a longer `availability.active.timeout` in Zigbee2MQTT, a power cut may show as separate Offline issues.

A device's **About** card, under **Traffic and bindings** (in Advanced mode), also shows message rates, Zigbee2MQTT's own counters (messages, leaves, address changes) and the device's bindings.

## Expected outages

Some setups take the network down on a schedule: a nightly Zigbee2MQTT restart, a backup that stops it, a router that reboots at 03:00. The app notices this by itself. When a network has gone offline for under two hours, starting within the same 90 minutes of the day, on at least 4 of the last 7 days, an outage that begins in that window is an expected one.

An expected outage still shows in Health, as **Expected outage** with the usual time and length, but sends no alert. If it runs on more than 30 minutes past the end of that 90-minute window, it becomes a normal **Network offline** alert. An outage at any other time of day alerts as usual.

Nothing is set by hand, and it stops applying within a week of the schedule stopping. Set `expected_outages` to `false` to be alerted every time.

## Bindings

For Zigbee2MQTT devices, Shepherd shows which remotes, dimmers and switches can control which lights, plugs and groups directly through a Zigbee binding, so they keep working when Home Assistant or Zigbee2MQTT is down. **Bind** and **Unbind** are on the device's page, under **Bindings**, and the whole network is on **Network → Bindings**. Only pairings that can work are offered. ZHA devices have it too, with **Allow changes to ZHA** on: ZHA can't list a device's bindings or say whether it took one, so only those asked for in Shepherd show. See [Bindings](https://tempus2016.github.io/z2m-device-tracker/bindings.html).

## Stored devices

Some devices are only used for part of the year: Christmas lights, summer garden lights, a fan. While they're unplugged they would show as offline in Health all season. Put them in storage instead.

A stored device keeps its history and its Home Assistant entities, but no check runs on it: no issue, no alert, no repair. Its outages don't count towards its model's reliability, the community ratings, its network's mesh score or the incidents. A **Stored** chip marks it in Devices, and the **Stored** filter lists every stored device.

- **One device:** open it and turn on **Stored**. Turn it off to bring the device back.
- **Several at once:** tick the devices on the Devices tab, then **Store** in the selection bar.
- **Storage groups:** in **Settings → Stored devices**, make a group such as "Christmas lights". Tick its devices on the Devices tab, then **Add to group**. **Store all** and **Bring back all** act on the whole group; the pencil renames it or takes devices out. Deleting a group leaves its devices as they are.

After `long_offline_days` days offline (14, 0 = never), a device's row on **Health** asks what became of it, with **Put away** (store it), **Replace…** and, for a Zigbee2MQTT device, **Remove…** (takes it out of Zigbee2MQTT after asking and keeps its history).

**Settings → Stored devices** also lists every device in storage now, each with a **Bring back** button.

With `storage_auto_resume` on (the default), a stored device comes back by itself when it's online again after being away: plug the lights back in and they're checked again. A device stored while it's still online must go offline first, so storing lights before you take them down doesn't undo itself. Devices whose availability Zigbee2MQTT doesn't track never come back by themselves. Turn `storage_auto_resume` off to keep devices stored until you bring them back.

## Devices off on purpose

[Off Duty](https://github.com/tempus2016/off-duty) is an integration for Home Assistant that knows when a device is meant to be off: its plug is switched off, it is out of season, or the house is on holiday. When it is installed, Shepherd asks it once a minute. There is no option for it and nothing to set up.

While a device is off duty, no check runs on it: no issue and no alert, also when it is critical. Going offline is not counted as an outage. The list shows **Off duty** instead of **Offline**, and the device's page says since when and why. Devices that follow another device's rule count as off duty with it, and a device Off Duty has set to must stay on is watched as normal. See [Devices off on purpose](https://tempus2016.github.io/z2m-device-tracker/devices-and-history.html#devices-off-on-purpose).

## Incidents

**Activity** (from **All activity** on Health) can show **Incidents** instead of **All events** (the choice is remembered in the browser). An incident groups related problems on one network into one row, e.g. "Likely cause: router Garage plug offline · 23:10–23:40 · 14 devices affected, all back". Open a row to see its events and jump to the devices.

- Problem events are: a device going offline, a device leaving, an interview failing, Zigbee2MQTT going offline and Zigbee2MQTT restarting. Route changes aren't logged as events, so they don't count.
- A problem event starts an incident, or joins the open one on the same network if it comes within 10 minutes of that incident's last problem event. After 10 quiet minutes the incident takes no new problems, but its devices coming back are still added to it.
- Only incidents with 3 or more devices, or with Zigbee2MQTT going offline or restarting, are shown. One device going offline on its own isn't an incident.
- A restart that touched no device and was over at once isn't listed, unless `hide_empty_incidents` is off.
- An incident is ongoing while one of its devices is still offline or Zigbee2MQTT is still down. A device that left and wasn't re-paired counts as not back but doesn't keep the incident ongoing.
- Likely cause, first rule that fits: Zigbee2MQTT went offline or restarted: "Zigbee2MQTT or coordinator down". A router in the incident went down no later than devices that route through it (from the last routing scan) and at least one of them followed: "router X offline". 3 or more mains devices in one Home Assistant area went offline within 11 minutes of each other while a battery device in that area stayed online: "power loss in <area>" (the router rule still wins when the router and the devices behind it cover all of them); the row says whether they came back together, and an open one is also shown at the top of Health. 3 or more devices dropped within a minute of the start through 2 or more different parents: "network-wide drop (interference or coordinator)". Otherwise the cause is unknown.

The last 50 incidents are kept, worked out from the activity log. No notifications are sent for incidents.

## Problem history

**Activity** can also show **Problems**: every warning of the last 31 days with when it opened, when it cleared and how long it lasted, the open ones first. **Keep coming back** at the top lists a warning that opened three times or more on the same device, with the total time, so you can see what to fix for good or which limit to change. Press a row to open the device. At most 400 cleared problems are kept. A problem that was open before the app started keeping this list has no start time. Turn the view off with **Settings → History → Problem history** (`problem_history`).

## Ping

Mains devices have a **Ping** button in the **About** card of the device's page. It reads one attribute (the Basic cluster's ZCL version, the same read Zigbee2MQTT's availability check uses) and shows how long the reply took, or "No reply in 10 s". Nothing is written to the device. Battery devices sleep, so they have no Ping button. The button may be in the card's **More** menu.

Every night, the hour after the routing scan (04:00 when `networkmap_hour` is `-1`), the app pings each online router once, one at a time, 2 seconds apart. The **Trends** card on the device's page shows the last 14 nights as a bar chart, and the **Router getting slower** check uses them. 30 nights are kept.

Ping uses Zigbee2MQTT's `bridge/request/action` API, so it needs Zigbee2MQTT 2.7 or newer. The time includes the trip through MQTT and Zigbee2MQTT, a few milliseconds.

## Can I do without this router?

A Zigbee router's page and the network map have a **Can I do without it?** button. Start the test, unplug the router yourself, and Shepherd watches the other devices on that network for 24 hours. It then says whether the network is fine without it, or which devices got worse or were lost, compared with earlier days. Battery devices that weren't heard yet are listed as not known. The router's own offline and silent alerts are off during the test and come back afterwards. Nothing is changed in Zigbee2MQTT or ZHA. The guide has the details under **Network map**.

## Walk test

**Walk test** in the **⋮** menu, or on a device's page, lets you carry one Zigbee2MQTT device round your home with your phone. Tap the room you are in and Shepherd says whether the network hears the device there: good, weak or no answer. At the end you get the rooms from best to worst, and can compare them with an earlier walk (10 are kept). A mains device is asked for five answers per room, at most one every 4 seconds and only while the window is open. A battery device is never asked: you press its button. Locks, covers, alarms and safety devices can't be chosen. The carried device's offline and silent alerts wait until 15 minutes after the walk, unless it is marked critical. The guide has the details under **Network map**.

## Help me fix this

A device that is offline, silent or has a weak signal has a **Help me fix this** button. It shows one thing to try at a time, in the order that fits what Shepherd knows (a router or a room that is down, a low battery, a weak last signal), and checks every few seconds whether it worked. Where the app can't see a step, it asks you. Nothing is sent to a device unless you press the button on a step, and nothing about it is stored.

## Repairs

The integration can mirror warnings and notify-enabled checks into **Settings → Repairs** in Home Assistant. Each one closes itself when the problem is fixed. Three serious problems get their own wording and always make the list, even when many other issues are open:

| Problem | Repairs title | Severity |
|---|---|---|
| A device marked **Critical device** is offline | "Back door is offline (critical device)", with buttons to mute the check | Error |
| A network is offline | "Network offline: Main network" | Error |
| A coordinator backup is missing, old, unreadable or doesn't match the network | "Coordinator backup problem: Main network" | Warning |

Turn Repairs off with **Show problems in HA Repairs** in the app's **Settings → Notifications** (`ha_repairs`), or in the integration's options; either one off keeps Repairs empty. Repairs also stay empty while `alerts_enabled` is off.

## Maintenance tasks

Recurring physical jobs for a device, such as "Test smoke alarm" every month or "Check door sensor magnet" every year. Add them on the device page's **Notes** tab: a title, how often (1 day to 10 years), when it was last done and an optional note. Smoke, leak, door/window, motion and radiator devices offer a few suggestions; any text works. A device can have up to 20 tasks.

The next due date is the last done date plus the interval, or the day the task was added plus the interval if it was never done. **Mark done** sets today and adds a "maintenance done" entry to the device's logbook. **Upkeep → Maintenance** lists overdue tasks and those due in the next 14 days. An overdue task is the **Maintenance overdue** check; it shows in Health but doesn't notify unless you turn that on in Settings → Checks.

**Safety tests** on the same tab checks that the signal of your smoke, gas, CO and water leak sensors gets through to Shepherd. Tick the sensors, choose **Start test** and press the test button on each: one whose signal arrives is ticked off, the others are noted as "No signal" and stay due. It doesn't check that a sensor detects smoke, gas or water. Your automations and sirens react as in a real alarm; Shepherd only listens and never holds an alarm back. An alarm outside a test never counts as one. **Set reminder** adds a recurring task (every 30 days unless you change it). Zigbee2MQTT devices only.

With the integration, `todo.z2m_tracker_maintenance` lists the same tasks (ticking one marks it done) and `calendar.z2m_tracker_maintenance` shows each task's next due date and the day it was last done. Tasks are part of the device's history, so they are in backups.

## Repair log

What was tried on a device when it had a problem, and whether it helped: on the device page's **Notes** tab, and on **Overview** while the device has a warning or has entries. Shepherd adds battery changes, pairing again, **Reconfigure** and firmware updates by itself when the device has a problem at the time; add anything else with **Add a repair**. After 3 days it works out the result from whether the problem stayed away, and your own answer always wins. When the same problem returns, the page says what helped last time, such as "Last time: New battery, worked for 4 months". A device keeps its 30 newest entries. Notes stay in the app and its backups; they are never in a report you share, the metrics or the log.

## Photo of where it is

One photo per device that shows where it is hidden, with an optional caption: **Add a photo of where it is** on the device page's **Notes** tab or in its **More** menu. It shows on the device's page, in **Help me fix this**, in the **Battery replaced** dialog and on a battery day. Photos are kept in `/data/photos` and never leave the app: they are in no report, rating, diagnostics or log. Location and camera data are removed from the file. The limits are 1 MB a photo and 60 MB together. They are not in the file **Settings → Appearance & data → Backup** makes, but Home Assistant's backup of the app has them.

## Warranties

Set **Warranty until** in a device's asset details on its **Notes** tab (next to the purchase date, shop and price). The Notes tab then says how long the warranty has left. **Upkeep → Maintenance** has a **Warranties** list: warranties ending in the next 60 days, soonest first, then those that ended in the last 90 days. **Details** opens the device's Notes tab. A warranty 30 days or less from its end is the **Warranty ending** check; it shows in Health but doesn't notify unless you turn that on in Settings → Checks.

## Detected battery changes

When a device's battery level jumps up by 25 points or more in a day, the tracker records a battery change (source **Detected**) and takes a battery from stock. Three settings change this:

- **Settings → Batteries → Detect battery changes** (`battery_auto_detect`) off: no device gets detected changes. Mark changes with **Battery replaced** instead.

- **Settings → Batteries → Ask before recording** (`battery_confirm_detected`) on: a detected change waits in the **Battery** card on the device's page. **Confirm** records it and takes the battery from stock; **Dismiss** drops it. Marking the battery replaced also answers it.

- **Battery level unreliable** in the **Battery** card on a device's page: for a device whose reported level jumps around (for example from 0 % to 100 % and back), its jumps are never treated as battery changes, and it gets no battery estimate or drain rate. Its level and low-battery check stay as they are.

## Pause alerts

Use **⋮ → Pause alerts** before planned work, such as a Zigbee2MQTT upgrade, re-pairing or a power cut. Pick 30 min, 1 hour, 4 hours, until 08:00 tomorrow (the app's time zone), or until you resume. While alerts are paused:

- Health keeps checking and lists issues as normal. A banner on every tab shows when the pause ends and how many new issues are waiting.
- No issue alerts are sent. When the pause ends, or you press **Resume now**, issues that are still there are sent once. Issues that came and went during the pause are never sent.
- Joined, left and interview failed alerts are not sent, and not sent later either. They still show in Activity.
- Notifications already in Home Assistant stay until their issue clears after the pause.
- The weekly summary and **Send test notification** still go out.

The pause survives an app restart. The integration has the actions `z2m_tracker.pause_alerts` (optional `minutes`, empty pauses until resumed) and `z2m_tracker.resume_alerts`. Changing an alert setting during a pause marks the issues already found as sent, the same as it does outside a pause.

## Running costs

**Upkeep → Costs** adds up what the devices cost and what their batteries cost:

- **Devices bought**: the total of the **Price** in each device's asset details (Notes tab). Prices are free text, so `£14.99`, `14,99 €` and `EUR 20` all work; the currency mark shown is the one most of your prices use. Removed devices count too.
- **Batteries, last 12 months**: battery changes recorded in the last 365 days, times the number of batteries each device takes, times the price per battery type.
- **Batteries, next 12 months (est.)**: for each active battery device, one change when its battery is predicted to run low (if that's within the year), then one per battery life after that. A device without a prediction counts one change per battery life. Battery life is the device's own average time between changes (its install date counts as the first), or the average for its model when it has none. Devices with neither are left out, and the page says how many.
- A table per model and battery type: batteries per year and cost per year for each device.

Set the price of one battery per type in **Settings → Battery brands → Battery prices**. Types without a price are counted but not costed. Battery prices are kept by the app (in its history and backups), not in the app configuration.

## Review of a month, three months or the year

**Upkeep → Review** sums up what Shepherd has on record for **Last month**, **Last 3 months** or **This year**. An earlier year with at least 7 days of history has a button of its own (**2025**):

- **Time online, all devices**: the share of the period your devices were online, with the number of drop-outs.
- **Devices tracked**, with how many were added, removed or replaced, and for this year how many there are now.
- **Batteries changed**, by battery type, with the cost when every type changed has a price in **Settings → Battery brands → Battery prices**.
- **Messages received** and **Problems solved**, over all devices. Shepherd keeps these as monthly totals for 3 years. The counting starts with the version that added it (with up to 14 days of messages and 31 days of problems from before), and the tile says "Counted since" that date when the period began earlier.
- **Network score by month**: the average of the daily network score. Daily scores are kept for 90 days, so a longer period starts later and says so.
- **Most and least reliable**: devices by time online. A device is ranked only if it was tracked for 80 % of the period (never less than 7 days), so a new device with one bad day doesn't top the list.
- **What happened**: the longest outage of one device, the best and worst month by time online, the most and least reliable models, power cuts and the longest one, firmware updates, Zigbee2MQTT and coordinator updates and whether any made the network less reliable, the longest-lasting battery and the device that gets through batteries fastest. A year also has the day the first device was seen. A row with nothing on record is left out.

Every network counts: Zigbee2MQTT, ZHA, Matter and Wi-Fi. A removed device counts until it was removed and a stored device until it was put in storage. The coordinator and forgotten devices are not counted.

If Shepherd's history starts inside the period, the review counts from the first day it has and says "Counted from" that date. It needs 7 days of history in the period. Power cuts and firmware updates come from the event log, which keeps the newest 3,000 events; when it starts later than the period, the review says so.

**Copy as text** puts the review on the clipboard. **Save as image** draws a picture to share and shows it before you download it, or press and hold it on a phone. It is made in your browser and sent nowhere.

**Hide device names** is on until you turn it off. The picture then has models and counts only: no device names, areas, addresses, network names or battery cost. A device whose model isn't known, or whose model is its own name, is "Device 1". The copied text and the PDF have "Device 1", "Device 2" and so on. Turn it off for a copy with the names in it.

### Reliability goals

**Upkeep → Review → Reliability goals** follows a goal such as "99.5 % online" for all devices, your critical devices, an area, a Zigbee group or a storage group. It shows the month so far, whether the goal is on course, how much offline time is left, which devices used most of it, and the past months as met or missed. 10 goals at most.

The figure is the average over all device time in the group. Time a device was off on purpose, and time when Shepherd or the network wasn't running, is left out. A past month is worked out once, when it ends, and kept. See [Reliability goals](https://tempus2016.github.io/z2m-device-tracker/monthly-review.html#reliability-goals) for the details.

## Critical devices

Turn on **Critical device** in a device's **About** card for devices that must never fail quietly: smoke and leak sensors, the freezer plug, the heating. A critical device:

- gets an Offline alert after `critical_offline_minutes` (default 5) instead of `offline_alert_minutes`;
- shows a **Critical** tag on its page and on the Health tab, and has its own filter in the device list;
- sends its alerts with the title starting **Critical:**, and with `critical: true` in the `z2m_tracker_alert` event;
- alerts straight away during quiet hours.

Alerts to `notify_service` for a critical device also carry the Companion app's high-priority data: `priority: high` and `ttl: 0` (Android, delivered straight away), and `push: interruption-level: time-sensitive` (iOS, shown through Focus modes).

## Device labels

Tick devices in the **Devices** list (the checkbox at the start of each row, the one in the header ticks every device shown, and Space ticks the focused row), then **Print labels** in the bar that appears. Each label has the device's name, IEEE address, battery type and count, the date the tracker first saw it, and a QR code that opens the device in this app (Home Assistant's `/app/<slug>/<ieee>` page, so it asks you to log in first). The QR code is made in the browser; nothing is sent anywhere.

Two layouts: **Avery L7651** (65 labels of 38.1 × 21.2 mm on A4; **Start at label** skips labels already used on a sheet) and **29 mm tape**, one 62 × 29 mm label per page for label printers such as a Brother QL with 29 mm tape. Print at 100% scale ("Actual size"), not "Fit to page". Open the app from the Home Assistant sidebar before printing: anywhere else, the QR code can only link to the app's temporary ingress address.

## Buttons on phone alerts

Alerts sent to `notify_service` through the Home Assistant Companion app come with buttons (turn them off with `alert_actions`):

- **Mute 24 h** mutes that check on that device for 24 hours, the same as muting it in Shepherd. On a router outage alert it mutes the router's Offline check, which also quiets the devices behind it.
- **Ping** pings the device and sends the answer time (or that it didn't answer) as a second notification. Only on mains devices that can be pinged (see [Ping](#ping)).
- **Battery replaced** records a battery change today, the same as the button on the device's page (and in Battery Notes, if the device has it). Only on Low battery and Battery running down alerts.

Tapping the alert opens the device in Shepherd. Alerts about a whole network, a group, joins and leaves, the quiet hours digest and the weekly summary have no buttons; tapping them opens Shepherd.

The app hears the button through Home Assistant's `mobile_app_notification_action` event, so it works without the integration. Each alert's buttons carry a one-time code: a button works once, for 7 days, and only for the device and check it was sent for. Anything else is ignored and logged. Alerts carry a `tag`, so a repeat of the same alert replaces the old one on the phone.

If your notify service isn't the Companion app and rejects the extra data, turn `alert_actions` off.

## Device age

**Upkeep → Models → By device age** lists every active device, oldest first: its age, its firmware version and when the firmware last changed. Age counts from the purchase date in the device's asset details (Notes tab), or else the day the tracker first saw the device; the Notes tab shows it too. A firmware change is noticed while the app runs, when Zigbee2MQTT reports a new build for the device or an update finishes; changes from before Shepherd was installed, or while the app was stopped and the log has since rolled over, aren't known. A device at least 2 years old whose firmware hasn't changed for 2 years is marked **Not updated in 2+ years**. Select a row to open the device.

## Quiet hours

With `quiet_hours` on, new issue alerts and Device joined, Device left and Interview failed alerts are held between `quiet_start` and `quiet_end` instead of being sent. Alerts for critical devices still go out straight away.

When quiet hours end, one notification sums up the night, titled "Shepherd overnight: N issues, M resolved". It lists the issues that are still open, the ones that appeared and cleared during the night (with their times), and the held join, leave and interview alerts. Issues listed as still open count as alerted, so they aren't sent again one by one. If nothing happened, no summary is sent. Held alerts are kept in the app's data, so they survive a restart.

## Daily summary

With `daily_summary` on, the app sends one short message a day at `summary_hour`, through the same notification settings as the weekly summary and as a `z2m_tracker_summary` event with `daily: true`. It lists what needs attention now, what is new since the previous day's summary and what cleared since then. Batteries to buy are added when a message goes out anyway.

No message is sent on a day with no open problems and nothing cleared. On the day the weekly summary goes out, the daily one is skipped. **Send today's now** in **Settings → Weekly summary** sends it straight away without changing what the next one compares against.

## Escalation

With `escalate_enabled` on and `escalate_service` set, an issue alert that nobody answers within `escalate_hours` is sent again to that second service, titled "Unanswered: ..." and ending "Nobody muted, pinged or fixed this in 2 h." Set it in **Settings → Notifications**.

An alert counts as answered when the device is pinged (from the app or the **Ping** button on a phone alert), when any button on its phone alert is pressed, or when the problem goes away: fixed, muted or ignored. Each problem escalates once; if it clears and comes back, that is a new problem. With `escalate_critical_only` on (the default) only alerts for critical devices escalate. During quiet hours only critical devices escalate; the rest wait until quiet hours end. Nothing escalates while alerts are paused. Join, leave and interview alerts and the overnight summary never escalate. The `z2m_tracker_alert` event fires again with `escalated: true` and the `service` it went to.

## Alerts without Home Assistant

The app can also post alerts by itself, without Home Assistant: to a webhook, to [ntfy](https://ntfy.sh) and to Telegram. This is how the Docker image tells you about a problem when it has no Home Assistant, and it keeps alerts coming while Home Assistant is down. Set the places up in **Settings → Where alerts go**: fill in a place, press **Save**, press **Send test**, then switch it on.

These places get the same messages as the notify service, after the same rules: only checks set to notify, quiet hours, pause, ignored and snoozed problems and held repeats all apply. The overnight digest, the weekly and daily summaries, escalated alerts and **Send test notification** go to them too. They get no message when a problem clears, and no buttons.

| Place | What you enter | What is sent |
| --- | --- | --- |
| ntfy | The server (`https://ntfy.sh` or your own), a topic, and an access token if the topic is protected | A message with the alert's title and text. Critical devices are sent with the highest priority. |
| Telegram | Your bot's token from BotFather and the chat id | A plain text message from your bot. Send the bot a message first, or Telegram won't let it write to you. |
| Webhook | An `http://` or `https://` address, and optionally a secret | A JSON `POST`. The secret is sent in the `X-Shepherd-Secret` header, so the receiver can check who is calling. |

A webhook gets this body. `event` is `alert`, `summary` (the overnight digest and the weekly and daily summaries) or `test`; `check`, `device`, `ieee`, `network` and `critical` are only there for an alert, and `escalated: true` is added to an escalated one.

```json
{
  "event": "alert",
  "check": "offline",
  "device": "Sim Loft Thermostat",
  "ieee": "0xf00dcafe00000001",
  "network": "zigbee2mqtt",
  "title": "Zigbee: Sim Loft Thermostat - Offline",
  "message": "No message for 2 h.",
  "critical": false,
  "time": "2026-12-03T22:40:00Z"
}
```

Each place shows its last result: when it was last sent and **delivered**, or the error, such as `HTTP 403 Forbidden`. A place that fails or hangs doesn't stop the others. The app gives up on a request after 15 seconds and doesn't follow redirects, so enter the final address.

Tokens, the secret and the webhook address are stored with the app's options (in plain Docker, `/data/options.json`) and are never sent back to the page: it shows **Saved, hidden** and, for the webhook, only the host. They are left out of the log and of bug reports. On a public ntfy server anyone who knows the topic can read it, so pick a topic that is hard to guess.

## Stale retained messages

The MQTT broker keeps the last retained message on a topic until something deletes it. After a device is renamed or removed, its old topics can stay behind: `zigbee2mqtt/Hall Motion/availability` still saying offline while the renamed device is online, the state of a device removed months ago, or Home Assistant discovery configs that bring back ghost entities on every restart. **Network → Broker** lists them under **Stale retained messages**, with filters for **Old name**, **Removed device** and **HA discovery**.

The app scans the broker with a second, short-lived MQTT connection: 30 seconds after it connects, 20 seconds after a device is renamed or removed, and every 6 hours. **Scan again** starts one by hand. A scan reads the retained messages under each tracked base topic and the discovery configs under `homeassistant/`, and keeps at most 20,000 topics with the first 160 characters of each payload, in memory only. A topic is listed when:

- **Old name**: it sits under a name a device used to have, and no current device or group has that name now.
- **Removed device**: it sits under a name or IEEE address of a device that is no longer in Zigbee2MQTT.
- **HA discovery**: it is a discovery config (`homeassistant/<component>/<ieee>/…/config`) for an IEEE address that isn't an active device, and its payload points at a tracked base topic. Configs that point only at networks the app doesn't track are left alone.

Topics of current devices and groups, `bridge/` topics, and names the app has never seen are never listed. MQTT doesn't record when a message was retained, so the age shown is when the device was renamed or removed.

**Clear** publishes an empty retained message to the topic, which deletes it from the broker. Nothing is sent to the device. **Clear all** clears every message in the current filter. Both ask first, and the app checks each topic against the latest scan before clearing it. Turn on `retained_autoclear` (**Settings → Broker**) to clear a device's old-name topics automatically after each scan. When any stale messages exist, Health shows **Stale retained messages** under **Worth a look**.

## Compare two devices

Tick exactly two devices in the **Devices** list (the checkbox at the start of each row; Space ticks the focused row), then **Compare** in the bar that appears. The dialog puts them side by side: model and firmware, average link quality over 7 days, parent router with its hop count from the last routing scan, how long the last battery pack lasted (between the last two recorded battery dates), uptime over 30 days and messages per hour over the last 24 hours. The worse value is in red where the gap matters: 10 or more link quality, a longer route, a battery pack lasting at least 25% less, or half a point of uptime. Select a device's name to open it.

## Leftover devices in Home Assistant

A device removed from Zigbee2MQTT can stay in Home Assistant with all its entities unavailable, for example when Zigbee2MQTT was stopped or its Home Assistant integration was off at the time. **Network → Broker** lists these under **Leftover in Home Assistant**, and Health links to it.

A Home Assistant device is listed when all of these are true:

- It came from Zigbee2MQTT's MQTT discovery (identifier `zigbee2mqtt_<ieee>`). The Zigbee2MQTT bridge device is never listed.
- Its IEEE address is not an active device on any network the app tracks: the app has it as removed, or has never seen it.
- The MQTT integration owns it, and none of its MQTT entities has a live state. A device from a Zigbee2MQTT network the app doesn't track still has live entities, so it isn't listed.

The list is checked once every tracked network has sent its device list, then whenever Home Assistant's device or entity registry changes.

Nothing is removed until you press **Review and remove**, tick the devices and confirm. Devices used by an automation or script start unticked, with a warning. The app checks every ticked device again before removing it, and skips any that is no longer a leftover. Each device is removed from the MQTT integration only (`config/device_registry/remove_config_entry`), which deletes the device and its entities from Home Assistant. Zigbee2MQTT is not changed. If another integration such as Battery Notes is also attached to the device, Home Assistant may keep the device for that integration.

Retained discovery topics: Zigbee2MQTT clears a device's discovery messages when the device is removed, so a leftover normally has none. If one is still retained, Home Assistant's MQTT integration clears it when the device is removed, so the device doesn't come back.

## Remove, interview again and restart

**Next release:** this section describes something that comes in version 4.6.0.

For Zigbee2MQTT devices, the **More** menu on a device's page has **Remove from Zigbee2MQTT**. You choose whether Zigbee2MQTT keeps its settings and whether it may join again. If the device doesn't answer, Shepherd asks before it removes it anyway. Its history stays. **Interview again** asks a device once more what it is and what it can do.

When a Zigbee2MQTT device that left is paired again, Shepherd offers to put back what it had: its name, groups, bindings, options and settings. See [Putting everything back](https://tempus2016.github.io/z2m-device-tracker/pairing-and-moving-devices.html#putting-everything-back-after-pairing-again).

**Restart Zigbee2MQTT** is offered when a changed setting needs it, and under **More details** in **Network → Coordinator**. Nothing of this happens without your click.

**What an update changes**, in the same place, reads Zigbee2MQTT's release notes newer than your version and lists the parts about your devices, your adapter or everyone. It fetches them from GitHub only when you press it, and sends nothing about your home.

While a newer Zigbee2MQTT is waiting, **Health** shows the same as a card by itself. It appears when Home Assistant offers the update, goes when the new version runs, and can be hidden until the next version. If Zigbee2MQTT doesn't run as an app in this Home Assistant, Shepherd looks on GitHub once a day instead. **Settings → Zigbee2MQTT updates** brings a hidden card back and always shows what the last update changed. `z2m_update_card` turns the card off.

When the update changes one of your devices or your adapter, you also get a notification, once for each version, on the channels your alerts use. `z2m_update_notify` turns it off.

**Changes made in Shepherd** and **Setup snapshots**, on **Network → Coordinator**, list what you changed from Shepherd with **Undo**, and keep copies of the whole setup to compare with later. One snapshot a week is saved by itself when something changed. They are stored in `/data/setups.json`, without passwords or keys.

## Zigbee2MQTT's log and adapter

**Next release:** this section describes something that comes in version 4.6.0.

**Network → Coordinator** lists Zigbee2MQTT's warnings and errors since the app started, with a link to the device each is about. **Debug logging** turns on the most detailed log level for 10, 30 or 60 minutes and puts the old level back by itself. The debug lines are in Zigbee2MQTT's own log.

Under **More details** are the converters and extensions you added. With a Texas Instruments adapter there is also a check of which routers the adapter has in its memory. It runs once a week and on request, and only reads.

## When a setting doesn't arrive

**Next release:** this section describes something that comes in version 4.6.0.

From version 2.15, Zigbee2MQTT says what came of a command. Shepherd then names each setting that failed and why, when you put settings back, copy them to other devices, change what happens after a power cut or replace a device. An older Zigbee2MQTT doesn't say; such a setting shows as not confirmed.

## Firmware updates

**Upkeep → Updates** lists every device with a firmware update from Zigbee2MQTT, with the installed and available versions, power and progress. Versions are the numbers Zigbee2MQTT reports; the build name is shown when the device has one.

- **Check now** asks Zigbee2MQTT to check every device that supports updates, one at a time. Sleeping battery devices often don't answer.
- **Update now** and **Update all** add devices to a queue. The queue installs one device at a time.
- With `ota_window` set, updates still waiting are installed inside that window each night, one at a time. A device that fails is tried once more the next night. If that fails too, it stays failed until you press **Retry**. Retry starts the count again.
- **Try one first** shows when two or more devices of one model have the same update waiting. It updates one, watches it for 48 hours against the week before, and then offers **Update the rest**. Until you press that or **Stop**, the others are left out of **Update all** and the `ota_window` run. The rest is never updated without your click.
- Each update is recorded under **Recent updates** (last 200) and in the device's logbook in Home Assistant.

**Next release:** for Zigbee2MQTT devices there are three more buttons. **When it wakes** leaves an update for a battery device to fetch when it next asks for one. **Stop** ends an update that is running. **Go back a version**, on the device's page in Advanced mode, installs an older version if Zigbee2MQTT has one; **Update all** and the overnight run then leave out the version you went back from.

### Firmware notes

**Firmware notes** under **Upkeep → Updates** are your own notes against a device model and firmware version, e.g. "Drops off the mesh every few days. Stay on 2.1.3." Add, edit and delete them there; the app keeps them in its data (up to 200).

- A device of that model whose firmware build (Zigbee2MQTT's `software_build_id`) or installed OTA file version is the noted version shows the note on its page, and gets a **Runs firmware you noted** row in Health under **Worth a look**.
- An update on offer to the noted version is marked "You noted problems with ..." and left out of **Update all** and the overnight `ota_window` run. **Update anyway** on that row installs it. Zigbee2MQTT only knows the OTA file version of an update before it's installed, so a note on a build such as `2.1.4` matches an offered update once a device of the same model runs `2.1.4` and reports its file version; a note on the file version itself matches straight away.
- The models come from Zigbee2MQTT's device definitions, so a note covers every device of that model on every network.

## Community ratings

What other Shepherd users think of each device model, in the spirit of the Battery Notes device library. A device's **Community** tab shows its model's verdict (**Recommended**, **Mixed** or **Avoid**, once at least 5 people have rated it), how many people rated it, the measured numbers they shared (median uptime, drop-outs a month, link quality and battery life) next to your own, the most common tags, the firmware version people rate best, and a few recent comments. **Upkeep → Community** lists every model on your networks first, then every other rated model, with a search box: useful before buying a device.

**Should I buy it?** (**Upkeep → Community → Look up a model**) finds any model by brand, name or model number and shows its rating, reported faults, battery type and life, firmware reports and your own experience, each with its source. The search runs inside the app.

**How did it go?** next to a finished firmware update tells others whether that version worked or what it broke. The report holds the maker, model, firmware version and your choices, and is posted by you on GitHub like a rating. Others see "worked for 12, broke something for 2" before they install the same update.

**Share your experience** on the Community tab rates a model:

1. Pick **Recommend**, **It's OK** or **Avoid**, any tags that fit, and an optional comment.
2. Turn on **Attach my stats** to add the numbers the tracker measured for that model (uptime over 30 days, drop-outs a month, median link quality, battery life between changes). They make the ratings much more useful.
3. The dialog shows exactly what will be posted. **Continue on GitHub** opens a pre-filled GitHub issue in a new tab. You need a GitHub account, and nothing is posted until you press **Create** there.

A report holds the vendor, model, firmware version, Zigbee2MQTT version, adapter type, how many of the model you have and for how many months, your verdict, tags and comment, the stats if you chose to share them, and a reporter code. It never holds device names, areas, IEEE addresses or anything about your Home Assistant. The reporter code is a hash of a random ID kept in the app's data folder and the model, so a newer report from you replaces your older one for the same model; it can't be linked back to you or across models. Reports are public GitHub issues released under CC0.

A bot checks each report and closes the issue. Once a week the reports are rebuilt into `community_ratings.json` (newest report per person per model; a report from a GitHub account less than 30 days old counts once the account is that old), which ships with the app and, unless `community_ratings_fetch` is off, is downloaded from GitHub once a day.

## Settings from a file

To repeat an install, put a settings file at `/config/shepherd/settings.json` (a `shepherd` folder in Home Assistant's config folder). Shepherd reads it each time it starts; the file being there is the switch. It has the format of **Settings → Appearance & data → Settings only → Export**, with any part of the settings:

```json
{
  "format": "shepherd-settings",
  "version": 1,
  "settings": { "offline_alert_minutes": 120, "battery_alert_percent": 20 },
  "routes": { "ntfy_enabled": true, "ntfy_topic": "shepherd-alerts", "ntfy_token": "tk_your_token_here" }
}
```

Settings in the file are locked on the Settings page (**Set in settings.json**) and a change to one is refused. The file is read only at start: restart Shepherd after you change it. Shepherd never writes to it. A value that fails its check is ignored, never the whole app: **Settings → Appearance & data → Settings file** lists what was ignored and why. Secrets (webhook address and secret, ntfy and Telegram tokens) may be in this file; they are used but never shown, logged or copied into the saved options. Remove the file and restart to get the saved settings back. App options in the table above, device details and battery stock are not read from this file.

## Security

- **Who can use the app.** The sidebar is open to Home Assistant administrators only. The integration in Home Assistant Core reaches the app with an API token: the app makes it on first start (kept in its `/data` folder) and hands it to Home Assistant through Supervisor discovery, which only Core can read. Anything else on Supervisor's network gets a 403. Update the app and the integration together: an older integration has no token and shows as unavailable.
- **The MQTT broker.** The app trusts what arrives under each Zigbee2MQTT base topic, so whoever can publish there can feed it made-up devices. With the Mosquitto broker app, every Home Assistant user account can log in to the broker. To limit that, turn on Mosquitto's `customize` option and give only Zigbee2MQTT write access to `zigbee2mqtt/#` with an ACL file. The app checks what it receives (text, numbers and IEEE addresses), ignores malformed messages, and holds a device list that would remove more than half of a network until Zigbee2MQTT sends it again.
- **Device names in notifications.** Names and details from Zigbee2MQTT can't add links, images or HTML to Home Assistant notifications, Repairs or the to-do list.

## Data

History is stored in the app's own data folder and is included in Home Assistant backups. Use **Settings → Appearance & data → Backup** in the app to download or restore it.

Each save keeps the file it replaces as `history.json.bak`. If `history.json` can't be read when the app starts (a disk fault, a file cut short), the app loads that copy, so at most the last few minutes of readings are missing, and tells you with a notification in Home Assistant. The unreadable file is kept as `history.json.corrupt-<time>`.

The app keeps the last 3,000 events. When that is full, room is made first from devices with more than 50 events of one kind (a device that keeps going offline and online), so one noisy device doesn't push out the history of the others.

To spare SD cards, the app does not write on every message. Anything you set, and every event (offline, online, joined, renamed), is written within 30 seconds. What a device last said (last seen, readings, report counts) is written at most every 10 minutes, and the trend data every 15 minutes. Stopping or restarting the app writes everything first, so only a power cut or a crash can lose those last minutes of readings.
