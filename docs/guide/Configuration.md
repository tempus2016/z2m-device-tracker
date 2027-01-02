# Configuration

Most settings live in the app's **Settings**, behind the gear at the top of the sidebar. The firmware update options are under **Upkeep → Updates**. Changes there take effect straight away and are saved back to the app's configuration, so the two always match.

![Settings on a wide screen: the sections down the left, the search box and the Changed chip at the top, and the Sources section open](../images/settings.png)

On a wide screen, Settings lists its sections down the left. On a phone it opens as a list of its sections: tap one to open it, and the arrow at the top (or the phone's Back) returns to the list. Settings that depend on a switch stay hidden until it is on.

![Settings on a phone: a list of sections, each with a line on what is in it](../images/settings-phone.png)

The [sources](#sources) and the Zigbee2MQTT [networks](#networks) are the exception: Shepherd reads them when it starts, so **Settings → Sources** saves them with **Save and restart**.

The [MQTT broker](#mqtt-broker) options and `metrics_token` can only be set on the app's **Configuration** tab (**Settings → Apps → Shepherd → Configuration**). Restart the app after changing them. Every other option is there too, if you prefer it; restart the app after a change there.

With the Docker image, the options live in `/data/options.json` instead. Edit the file and restart the container. See [Installation](Installation.md#home-assistant-container-docker).

## Finding, checking and resetting a setting

The search box at the top of **Settings** filters as you type, by a setting's name and description; a word from a section's heading shows that whole section. The words it found are highlighted, sections with no match are hidden, and a count such as "3 of 138 settings" shows how much is left. **Esc** empties the box. When nothing matches, **Clear search** brings everything back.

A setting that differs from its default carries a **Changed** mark with the default under it, for example "Default: 24 h". The **Changed** chip beside the search box shows how many there are and, when selected, lists only those.

Each setting has a reset arrow at the end of its row. It is grey while the setting is at its default. Select it to put that one setting back; **Undo** in the message that follows restores what you had. A row with two fields, such as the quiet hours times or the temperature range, resets both. A setting that a [settings file](#settings-from-a-file) decides can't be reset here.

Things you fill in yourself have no default to go back to, so they get no mark and no reset: the notify services, Wi-Fi channels, the energy price, the ntfy topic, the Telegram chat ID, the webhook address and the secrets, and the lists you build (ignored problems, storage groups, battery brands and prices). The same goes for the [settings that stay in your browser](#settings-that-stay-in-your-browser).

## Sources

![Settings → Sources: Zigbee2MQTT on with its base topic and Add network, and switches for ZHA, Matter, Bluetooth, Wi-Fi, Z-Wave and picked devices](../images/settings-sources.png)

| Option | Default | What it does |
| --- | --- | --- |
| `zigbee2mqtt` | `true` | Read your Zigbee2MQTT networks (the `base_topics`) over MQTT. |
| `zha` | `false` | Read Home Assistant's ZHA integration (beta). Can be on together with `zigbee2mqtt`. |
| `matter` | `false` | Read Home Assistant's Matter integration (beta). |
| `wifi` | `false` | Read the devices of chosen Home Assistant integrations, such as ESPHome and Shelly (beta). See [Wi-Fi and Bluetooth devices](Wi-Fi-and-Bluetooth.md). |
| `wifi_integrations` | `esphome`, `shelly` | The integrations read when `wifi` is on. Also in Settings → Sources, where a change needs no restart. |
| `zwave` | `false` | Read Home Assistant's Z-Wave JS integration (beta). See [Z-Wave](Z-Wave.md). |
| `zwave_dropped_percent` | `5` | Warn when a Z-Wave node drops this share of its commands or more (1 to 100). Needs at least 20 commands. |
| `bluetooth` | `false` | Read the Bluetooth devices Home Assistant has and the receivers that hear them (beta). See [Wi-Fi and Bluetooth devices](Wi-Fi-and-Bluetooth.md#bluetooth-beta). |
| `hue` | `false` | Read the devices of a Philips Hue bridge from Home Assistant (beta). See [Philips Hue and deCONZ](Hue-and-deCONZ.md). |
| `deconz` | `false` | Read the devices of a deCONZ gateway from Home Assistant (beta). See [Philips Hue and deCONZ](Hue-and-deCONZ.md). |
| `picked` | `false` | Watch devices and entities you pick from Home Assistant yourself (beta). See [Picked devices](Picked-Devices.md). |

Switch them in **Settings → Sources**. A bar lists what you changed: **Save and restart** saves it and restarts Shepherd, which loads the page again when it is back, and **Discard** drops it. At least one source has to stay on. With the Docker image the button is **Save**, and you restart the container yourself. `zwave_dropped_percent` is **Settings → Thresholds → Z-Wave dropped commands**, shown while Z-Wave is read.

Any mix can be on. See [ZHA and Matter](ZHA-and-Matter.md).

`zigbee_stack` is the older single choice, replaced by these switches. An install still set to `zigbee_stack: zha` keeps reading ZHA only until you change one of the switches.

## Networks

| Option | Default | What it does |
| --- | --- | --- |
| `base_topics` | `zigbee2mqtt` | The MQTT base topic of each Zigbee2MQTT instance to track. Add one line per instance. Spaces are kept, so a base topic that ends in a space works; in the YAML editor, quote it: `- "Z2MQTT "`. |
| `z2m_panels` | empty | Links to each Zigbee2MQTT app's web interface, one per network, as `base_topic=app_slug`. |

Both are under Zigbee2MQTT in **Settings → Sources**, one line per network. Only a new, changed or removed base topic needs a restart; the link to the Zigbee2MQTT app doesn't.

A network's name in the tracker comes from its base topic. `zigbee2mqtt` shows as **Main**. Others drop the `zigbee2mqtt_` prefix, so `zigbee2mqtt_garage` shows as **Garage**. ZHA and Matter show as **ZHA** and **Matter**.

The app slug for `z2m_panels` is in the Zigbee2MQTT app's address bar, after `/app/`. For example:

```yaml
base_topics:
  - zigbee2mqtt
  - zigbee2mqtt_garage
z2m_panels:
  - zigbee2mqtt=45df7312_zigbee2mqtt
  - zigbee2mqtt_garage=45df7312_zigbee2mqtt_garage
```

With panels set, the **Networks** row in **Settings → Appearance & data** shows a button that opens each Zigbee2MQTT interface.

If you remove a base topic, or turn a source off, its devices are kept but frozen. See [Networks the app no longer listens to](ZHA-and-Matter.md#networks-the-app-no-longer-listens-to).

## Notifications

![Settings → Notifications: Send alerts, Home Assistant notifications, Automation event, Show problems in HA Repairs, Mobile notifications, Quiet hours and Escalate unanswered alerts](../images/settings-alerts.png)

| Option | Default | Settings | What it does |
| --- | --- | --- | --- |
| `alerts_enabled` | `true` | Send alerts | Master switch. Off sends nothing, including the summaries, but keeps your other choices. With the integration, Settings → Repairs stays empty while it's off. |
| `persistent_notifications` | `true` | Home Assistant notifications | Shows alerts in Home Assistant's notification panel. They clear themselves when the problem is fixed. |
| `fire_events` | `true` | Automation event | Fires a `z2m_tracker_alert` event for each alert. |
| `ha_repairs` | `true` | Show problems in HA Repairs | With the integration installed, lists problems in Home Assistant's **Settings → Repairs**. Turning it off here or in the integration's options keeps Repairs empty. |
| `notify_service` | empty | Mobile notifications | Also sends alerts to a notify action, for example `notify.mobile_app_your_phone`. Only `notify.` actions are accepted; a bare name like `mobile_app_your_phone` gets `notify.` added. |
| `alert_actions` | `true` | Buttons on phone alerts | Adds **Mute 24 h**, **Ping** and **Battery replaced** buttons to alerts sent to the notify action, and opens the device when the alert is tapped. Turn it off if your notify action isn't the Companion app and rejects the extra data. |
| `alert_on_join` | `true` | (Device joined check) | Alerts when a new device joins. Same as setting **Device joined** to **Notify**. |
| `quiet_hours` | `false` | Quiet hours | Holds alerts during quiet hours and sends one summary when they end. Critical devices still alert straight away. |
| `quiet_start` / `quiet_end` | `23:00` / `07:00` | From … to | Quiet hours as `HH:MM`, in the app's time zone. The window can cross midnight. |
| `escalate_enabled` | `false` | Escalate unanswered alerts | Sends an alert again to a second notify action when nobody mutes, pings or fixes the problem in time. Each problem escalates once. |
| `escalate_hours` | `2` | Escalate after | How long an alert can go unanswered before it escalates, 1–168 hours. |
| `escalate_service` | empty | Send to | The second notify action, for example `notify.mobile_app_partner_phone`. Escalation needs one. |
| `escalate_critical_only` | `true` | Only for critical devices | Only escalate alerts for devices marked **Critical device**. |

All of these are in **Settings → Notifications**, apart from `alert_on_join`, which is the **Device joined** row in **Settings → Checks**. **Buttons on phone alerts** shows once a notify action is set. See [Alerts and notifications](Alerts-and-Notifications.md) for what each alert contains, quiet hours and escalation.

To pause alerts for a while, for example during Zigbee2MQTT work, use **⋮ → Pause alerts**. It isn't an option; see [Alerts and notifications](Alerts-and-Notifications.md).

## Summaries

| Option | Default | Settings | What it does |
| --- | --- | --- | --- |
| `weekly_summary` | `true` | Send a weekly summary | Sends one message a week: what needs attention, batteries to buy, new and removed devices. |
| `summary_day` | `0` | Summary day | Day to send it, `0` = Monday to `6` = Sunday. |
| `summary_hour` | `9` | Summary hour | Hour to send it, 0–23, local time. The daily summary uses the same hour. |
| `daily_summary` | `false` | Send a daily summary | One short message a day: what needs attention, what's new and what cleared since yesterday. Skipped on days with nothing to report, and on the day the weekly summary goes out. |

These are in **Settings → Weekly summary**. **Send one now** and **Send today's now** send a summary straight away. See [Alerts and notifications](Alerts-and-Notifications.md).

## Checks

![Settings → Checks: the learning switches, the default reporting profile, then a dropdown with Off, Show in Health or Show and notify for each check](../images/checks.png)

| Option | Default | What it does |
| --- | --- | --- |
| `disabled_checks` | empty | Checks to turn off completely. |
| `notify_checks` | see below | Checks that send an alert. Checks not listed here (and not disabled) still show on **Health**. |
| `learn_rhythm` | `true` | **Learn each device's rhythm**: works out how often each device reports and how long it normally sleeps, and flags **Stopped reporting** only when a silence is unusual for it. |
| `late_from_history` | `true` | **Wait as long as a device is normally silent**: a device that reports only when something happens is flagged as **Stopped reporting** only after a silence longer than its longest normal one. `false` uses the default for its type. Needs `learn_rhythm`. |
| `learn_from_model` | `true` | **Learn from the same model**: until a new device has been learned (7 days and 30 reports), how long others of its model are normally silent sets its limit. Needs `learn_rhythm`. |
| `group_silences` | `true` | **Group devices that go quiet together**: when five or more devices of one network stop reporting at the same moment, one problem is shown and sent instead of one for each. |
| `expected_outages` | `true` | **Checks → Expected outages.** Don't alert when a network goes offline at the time it does most days, such as a nightly Zigbee2MQTT restart. `false` alerts every time. |

In **Settings → Checks** each check has one dropdown: **Off**, **Show in Health** or **Show and notify**. Event checks (joined, left, interview failed) only have **Off** and **Notify**. When the app reads only ZHA, the list shows only the checks that can fire with ZHA.

The default `notify_checks` are `battery_low`, `frozen`, `interview_failed`, `joined`, `late`, `left`, `network_offline`, `offline`, `pairing_open`, `silent`, `stuck_measurement`, `unidentified` and `weak_signal`. Every other check shows on Health only, and sends alerts once you set it to **Show and notify**. The check keys are listed on [Health checks](Health-Checks.md).

The same section holds the **Default reporting profile by device type**, for devices without a profile of their own.

With `learn_rhythm` off, learned limits stop flagging anything. Gaps keep being recorded, so turning it back on needs no new learning period. See [Health checks](Health-Checks.md) for how a device's rhythm is learned and how expected outages are spotted.

## Thresholds

![Settings → Thresholds: a number for each limit, a reset arrow at the end of each row, Set for many devices and Test these settings](../images/settings-thresholds.png)

| Option | Default | Range | Settings | What it does |
| --- | --- | --- | --- | --- |
| `offline_alert_minutes` | `60` | 0–10080 | Offline alert delay | Extra wait after Zigbee2MQTT (or ZHA) marks a device offline, before it's flagged. Zigbee2MQTT only marks it offline after its own timeout (10 min for mains devices, 25 h for battery devices by default), so with `60` a mains device alerts about 70 min after its last message. |
| `critical_offline_minutes` | `5` | 0–1440 | Critical device offline for | The same, for devices marked **Critical device**. |
| `alert_repeat_hours` | `24` | 0–168 | Hold repeated alerts for | After a low battery, weak signal, signal drop or stuck measurement alert has cleared, how long before the same alert may be sent again for that device. `0` sends it every time. Offline alerts are never held back. |
| `frozen_alert_hours` | `24` | 0–720 | Reading unchanged for | How long a reading can stay identical, while the device keeps reporting, before it counts as frozen. `0` turns the check off, and can only be set on the app's **Configuration** tab; in Settings, set **Reading not changing** to **Off** under **Checks** instead. |
| `stuck_measurement_enabled` | `true` | | Check for stuck measurements | Runs the [Measurement stuck](Health-Checks.md#measurement-stuck) check. |
| `stuck_measurement_days` | `5` | 1–60 | Measurement stuck for | How many days a power, energy, current, voltage or temperature reading that used to change must hold one value before it's flagged. |
| `stuck_battery_voltage` | `false` | | Check battery voltage for being stuck | Lets the [Measurement stuck](Health-Checks.md#measurement-stuck) check judge the voltage of battery devices too. A healthy battery holds the same voltage for weeks, so it's off by default. |
| `battery_alert_percent` | `15` | 0–100 | Low battery at | Battery level at or below which a device is flagged. |
| `odd_battery_drop` | `8` | 0–50 | Battery falling fast: smallest drop | How many percent a battery must lose in a week before [Not like itself](Health-Checks.md#not-like-itself) mentions it. `0` turns the battery part of that check off. |
| `chatty_per_hour` | `1200` | 60–36000 | Chatty above | Messages an hour, averaged over 6 hours, above which a device is flagged as chatty. |
| `weak_signal_lqi` | `30` | 1–255 | Weak signal below | Average link quality over 24 hours below which a Zigbee device is flagged as having a weak signal. |

A device can have its own low battery level, frozen reading time and weak signal limit, under **Limits for this device** on its page. See [Devices and history](Devices-and-History.md).

### Expected reporting for many devices

Expected reporting is set per device, on its page. To set it for many devices at once, go to **Settings → Thresholds → Expected reporting** and select **Set for many devices…**.

1. Pick **Mains devices**, **Battery devices** or both. **Only devices with no setting** lists only devices that don't have one yet.
2. Pick a multiplier: 2×, 3×, 5× or 10×. Each device gets its **Usual gap** between messages times the multiplier, rounded up to a tidy value such as 3 min, 30 min or 6 h. The usual gap comes from the last week's message counts, or the last 6 hours for a device with less history.
3. Untick any device you want to leave alone, then select **Apply**. **Turn off** clears the setting on the ticked devices instead.

Some devices start unticked:

- **reports on change**: devices that only send when something happens, such as door sensors, buttons and plain switches. A device counts as this when it has no regular reading (temperature, humidity, pressure, power, energy, air quality, light level or soil moisture).
- **not enough data**: devices with too few messages to tell how often they report.

## Limits

These set what the **Impossible reading** and **Coordinator running hot** checks accept. They are in **Settings → Limits**.

| Option | Default | Range | What it does |
| --- | --- | --- | --- |
| `impossible_temp_min` / `impossible_temp_max` | `-30` / `60` | -100–100 | **Believable temperature**, in °C. |
| `humidity_stuck_hours` | `6` | 1–168 | **Humidity stuck at 0 or 100% for**: how long humidity must stay at exactly 0 or 100% before it's flagged. |
| `coordinator_hot_celsius` | `70` | 40–100 | **Coordinator hot at**: temperature in °C at which a coordinator counts as hot. The check fires after 3 hours at or above it. |

## Batteries

| Option | Default | Settings | What it does |
| --- | --- | --- | --- |
| `battery_auto_detect` | `true` | Batteries → Detect battery changes | Records a battery change when a device's battery level jumps up by 25 points or more in a day. Off records changes only when you mark them with **Battery replaced**. |
| `battery_confirm_detected` | `false` | Batteries → Ask before recording | A detected change waits in the **Battery** card on the device's page until you **Confirm** or **Dismiss** it. |
| `battery_cold_cause` | `true` | Batteries → Name the cold as a cause | When a battery drops fast and the device's own temperature averaged under 10 °C over the last week, the problem says that the cold may be why. |
| `battery_shop_url` | empty | Battery brands → Shop link | Store search address for the cart buttons in **Batteries to buy**, with `{type}` where the battery type goes, for example `https://www.amazon.co.uk/s?k={type}`. Any shop works. Empty hides the buttons. No affiliate tags are added. |
| `energy_price` | `0` | Battery brands → Electricity price | What one kWh costs you, from 0 to 100 in your own currency, for example `0.29`. Prices the measured use of metering plugs in **Upkeep → Costs**. `0` shows kWh only. |

See [Batteries](Batteries.md).

## Stored devices

| Option | Default | Settings | What it does |
| --- | --- | --- | --- |
| `storage_auto_resume` | `true` | Stored devices → Come back by themselves | A stored device is checked again once it's back online after being away. Off keeps it stored until you bring it back. |
| `long_offline_days` | `14` | Stored devices → Ask after days offline | When a device has been offline or silent for this many days, Health asks what became of it and offers to store, replace or remove it. 0 never asks. |
| `problem_history` | `true` | History → Problem history | Lists past problems in **Activity → Problems**: when each one opened, when it cleared and how long it lasted, for the last 31 days. |
| `history_fair_share` | `true` | History → Share the history between networks | The app keeps the last 3,000 events. When that is full, room is made from the networks that hold more than an equal share, so a restless one can't push the others out. Off drops the oldest events of all. |
| `hide_empty_incidents` | `true` | History → Hide incidents that touched nothing | Leaves out incidents that affected no device and were over at once, such as a quick Zigbee2MQTT restart. The restart itself stays in **Activity**. |

Stored devices are for things you put away for part of the year, such as Christmas lights. See [Devices and history](Devices-and-History.md).

## Routing scan and radio

| Option | Default | What it does |
| --- | --- | --- |
| `networkmap_hour` | `3` | Hour (0–23, local time) of the nightly routing scan. `-1` turns the nightly scan off; you can still run one by hand. |
| `scan_after_change` | `true` | Run one routing scan 30 minutes after the mesh changes. See [Scan after a change](Network-Map.md#scan-after-a-change). |
| `zha_actions` | `false` | **Allow changes to ZHA**, in **Settings → Sources**. Lets Shepherd ask ZHA for a routing scan and a coordinator backup, open pairing, change ZHA groups and bindings, and update, reconfigure, rename and ping ZHA devices when you press the button. See [ZHA and Matter](ZHA-and-Matter.md#allow-changes-to-zha). |
| `zwave_actions` | `false` | **Allow changes to Z-Wave**, in **Settings → Sources**. Lets Shepherd ping a Z-Wave node, rebuild the routes of one node and install its firmware update, each when you ask. See [Z-Wave](Z-Wave.md#allow-changes-to-z-wave). |
| `networkmap_timeout_minutes` | `60` | **Routing scan → Give up after.** How long to wait for Zigbee2MQTT to finish a routing scan, 5–240 minutes. A network with 100 devices can take over 20 minutes. An answer that comes later is still saved. |
| `wifi_channels` | empty | Your 2.4 GHz Wi-Fi channels, for example `1, 6`. Up to six channels from 1 to 14. Used to check your Zigbee channels for overlap. Also editable on **Network → Radio**. See [Zigbee channel and Wi-Fi](Network-Map.md#zigbee-channel-and-wi-fi). |

Apart from the two marked **Settings → Sources**, these are in **Settings → Routing scan**. The nightly schedule is for Zigbee2MQTT; ZHA scans its neighbours by itself every few hours. See [Network map](Network-Map.md).

## Firmware updates

Set these under **Schedule** in **Upkeep → Updates**. They are for Zigbee2MQTT devices only.

| Option | Default | Updates | What it does |
| --- | --- | --- | --- |
| `ota_window` | empty | Overnight updates | Time window for installing firmware updates automatically, as `HH:MM-HH:MM` in local time, for example `02:00-05:00`. It can cross midnight. Empty turns automatic updates off. A failed update is tried once more the next night. |
| `ota_min_battery` | `30` | Minimum battery | Battery level (0–100) below which battery devices are skipped by **Update now**, **Update all** and the overnight run. **Update anyway** overrides it for one device. |

A start and end time that are the same aren't a valid window. See [Firmware updates](Firmware-Updates.md).

## Broker

| Option | Default | Settings | What it does |
| --- | --- | --- | --- |
| `broker_stats` | `true` | Broker → Read broker statistics | Reads Mosquitto's `$SYS/broker/#` statistics for **Network → Broker**. Mosquitto only. |
| `retained_autoclear` | `false` | Broker → Clear a device's old retained topics after a rename | Clears the retained messages the broker still keeps under a device's old name. Off lists them on **Network → Broker** for you to clear. |

## MQTT broker

By default the app uses the broker Home Assistant offers to apps, the Mosquitto broker app. To use another broker, set `mqtt_host` and restart the app. These options are on the app's **Configuration** tab only. With the Docker image, use the `MQTT_*` variables instead; see [Installation](Installation.md#home-assistant-container-docker).

| Option | Default | What it does |
| --- | --- | --- |
| `mqtt_host` | empty | Address of your broker. Empty uses the one Home Assistant offers. |
| `mqtt_port` | `1883` | Its port. Usually `1883`, or `8883` with TLS. |
| `mqtt_user` / `mqtt_password` | empty | Login for that broker. Leave empty if it allows anonymous connections. |
| `mqtt_ssl` | `false` | Connect over TLS. |
| `mqtt_ssl_verify` | `true` | Check the broker's TLS certificate. Turn off only for a self-signed certificate on a network you trust. |

```yaml
mqtt_host: 192.0.2.10
mqtt_port: 8883
mqtt_user: z2m_tracker
mqtt_password: your-password
mqtt_ssl: true
```

Use the same broker as Zigbee2MQTT. The app's Home Assistant entities use MQTT discovery, so they appear only if Home Assistant's MQTT integration is connected to that broker too. Without `mqtt_ssl`, the login and all Zigbee messages cross your network unencrypted.

If the connection fails, the app's log says why and which option to check. The app doesn't use the broker for ZHA or Matter.

## Device names

| Option | Default | Settings | What it does |
| --- | --- | --- | --- |
| `naming_pattern` | empty | Device names → Naming pattern | Pattern for device names, for example `{area} {type} {n}`. Fills in the name of each device that joins while you pair, and drives the **Naming** check. Empty turns it off. |

The tokens are `{area}`, `{type}`, `{model}` and `{n}`. See [Pairing and moving devices](Pairing-and-Moving-Devices.md).

## Webhook, ntfy and Telegram

| Option | Default | What it does |
| --- | --- | --- |
| `webhook_enabled` | `false` | Post every alert as JSON to `webhook_url`. Set these in **Settings → Where alerts go**. See [Alerts without Home Assistant](Alerts-and-Notifications.md#alerts-without-home-assistant). |
| `webhook_url` | empty | The `http://` or `https://` address alerts are posted to. No user name or password in the address. |
| `webhook_secret` | empty | Optional. Sent with each post in the `X-Shepherd-Secret` header. |
| `ntfy_enabled` | `false` | Publish every alert to an ntfy topic. |
| `ntfy_url` | `https://ntfy.sh` | The ntfy server. |
| `ntfy_topic` | empty | The topic: up to 64 letters, digits, `-` and `_`. |
| `ntfy_token` | empty | Optional access token for a protected topic. |
| `telegram_enabled` | `false` | Send every alert as a Telegram message from your bot. |
| `telegram_chat_id` | empty | The chat the bot writes to: a number (negative for a group) or `@channelname`. |
| `telegram_token` | empty | The bot token from BotFather. |

These are easier to set in **Settings → Where alerts go**, where a change needs no restart and each place has a **Send test** button.

## Prometheus metrics

| Option | Default | What it does |
| --- | --- | --- |
| `metrics_token` | empty | Token for the Prometheus endpoint, 16 characters or more. Empty keeps the endpoint off. |

The endpoint also needs port `9099/tcp` mapped under **Network** on the app's **Configuration** tab. See [Prometheus metrics](Prometheus-Metrics.md).

## Other homes

| Option | Default | What it does |
| --- | --- | --- |
| `share_summary` | `false` | Share this home's summary with another Shepherd, on port `9098/tcp`. Needs a token made in **Settings → Other homes** too. See [Other homes](Other-Homes.md). |
| `other_home_alert` | `false` | One alert when a home added in **Settings → Other homes** hasn't answered for an hour. |

The homes themselves and the tokens are not options: they are set in **Settings → Other homes** and kept apart.

## Home Assistant entities

| Option | Default | Settings | What it does |
| --- | --- | --- | --- |
| `ha_entities` | `true` | Home Assistant entities → Add entities to Zigbee devices | Adds tracker entities to each Zigbee2MQTT device through MQTT discovery, and to each ZHA device [through the integration](Home-Assistant-Entities.md#zha-devices). Turning it off removes them. Not used for Matter devices. |

See [Home Assistant entities](Home-Assistant-Entities.md).

## Community ratings

| Option | Default | Settings | What it does |
| --- | --- | --- | --- |
| `community_ratings_fetch` | `true` | Community ratings → Fetch new ratings | Downloads the newest ratings from GitHub once a day. Off uses the copy that comes with the app, updated with each release. |

See [Community ratings](Community-Ratings.md).

## Zigbee2MQTT updates

**Next release:** this section describes something that comes in version 4.6.0.

| Option | Default | Settings | What it does |
| --- | --- | --- | --- |
| `z2m_update_card` | `true` | Zigbee2MQTT updates → Show what an update changes | Shows a card on Health while a newer Zigbee2MQTT is waiting. See [What an update changes](Health-Checks.md#what-an-update-changes). |
| `z2m_update_notify` | `true` | Zigbee2MQTT updates → Notify me about it | Sends a notification, once for each version, when the update changes one of your devices or your adapter. |

## Settings from a file

For installs you want to repeat, Shepherd can take settings from a file each time it starts. There is no switch: the file being there turns it on.

| Install | Where the file goes |
|---|---|
| Home Assistant app | `/config/shepherd/settings.json`: make a `shepherd` folder in Home Assistant's config folder (File editor, Samba or Studio Code Server). Shepherd only reads that folder. |
| Docker image | `settings.json` in the data folder (`/data/settings.json`), or the path in the `SHEPHERD_SETTINGS_FILE` variable. |

The file has the same format as [Settings only](Backup-and-Data.md#settings-only) exports, so an export is a good start. Keep the `format` and `version` lines and only the settings you want fixed:

```json
{
  "format": "shepherd-settings",
  "version": 1,
  "settings": {
    "offline_alert_minutes": 120,
    "battery_alert_percent": 20,
    "quiet_hours": true,
    "quiet_start": "22:30",
    "quiet_end": "07:00"
  },
  "routes": {
    "ntfy_enabled": true,
    "ntfy_url": "https://ntfy.example.org",
    "ntfy_topic": "shepherd-alerts",
    "ntfy_token": "tk_your_token_here"
  }
}
```

- **Settings in the file are locked.** The Settings page shows them switched off with the note **Set in settings.json**, and a change is refused with a message that names the file. Settings that are not in the file work as before.
- **The file is read only when Shepherd starts.** Change the file, then restart Shepherd. Shepherd never writes to it.
- **A mistake never stops Shepherd.** Each value is checked the same way as on the Settings page. A value that fails, or a name Shepherd doesn't know, is left out and the rest is used. **Settings → Appearance & data → Settings file** says how many settings came from the file and lists each one that was ignored, with the reason. The log has the same lines.
- **Secrets are allowed here.** Unlike an export, this file may hold the webhook address and secret and the ntfy and Telegram tokens. They are used, but never shown on the page, written to the log or copied into the saved options. Keep the file as private as the rest of your config folder.
- **Removing the file unlocks the settings.** After the next restart they go back to what was saved before the file was there.
- Device details and battery stock in the file are not loaded at start. Use **Import** for those. App options (MQTT login, sources) can't be set here either: they stay in the app's **Configuration** tab.

## Simple and Advanced mode

Shepherd has two modes. **Simple** shows the main pages and describes problems in plain words, with what to do about each one. **Advanced** shows every page. Nothing is removed in either mode: Simple only shows less.

Switch with **Simple | Advanced** in the toolbar, with **Switch to Simple mode** in the **More options** menu (on a phone the toolbar has no room for the switch), or under **Settings → Appearance & data → Mode**. The app keeps the choice, so it is the same in every browser. A new install starts in Simple. An install that was already in use stays in Advanced.

![The More options menu: Export CSV, Run routing scan, Import history, Pause alerts, Switch to Simple mode, Setup guide, Wall view, Walk test, theme and links](../images/menu.png)

The Simple and Advanced switch is at the top of this picture. The Zigbee2MQTT card behind the menu is part of the next release.

In Simple mode:

- **Network** shows **Map** and **Floor plan** (and **Thread**, or the signal list, for the networks that have them). Coordinator, Broker, Radio, Groups and Bindings are hidden.
- **Upkeep** shows **Batteries**, **Updates**, **Maintenance** and **Review**. Models, Costs and Community are hidden.
- The most common problems (a device that has stopped responding or gone quiet, a weak or worsening connection, a low battery, a waiting update, a device that others depend on) get a plain title and one line of advice. The other checks keep their usual text.
- A device's page leaves out the Messages tab, bindings, reporting settings and message traffic. **Show them** at the bottom of the page brings them back for that device.
- **Jump to anything** does not list the hidden pages. It offers **Switch to Advanced mode** instead.

A link or a button that points at a hidden page still opens it, so nothing breaks: the page shows until you leave it.

## Settings that stay in your browser

These are in **Settings → Appearance & data** but are stored per browser, not in the app:

- **Theme**.
- **Language**: see below.
- **Device details**: open a device as a **Full page** (the default), in a **Side panel** next to the list, or in a **Pop-up dialog**.
- **Show help on technical words** (on by default): words such as LQI, router and binding get a dotted underline where they are used as a label. Tap one, or rest the mouse on it, for a one-line meaning. The [Glossary](Glossary.md) lists them all.

The Map also remembers, per browser, whether you last used the Graph or the Rooms layout, and your view options.

## Language

![Settings → Appearance & data: Language set to Automatic at the top, then Theme, Demo mode, Import history, Backup, Settings only, Export, Mode, Device details and Version](../images/settings-appearance.png)

The sidebar uses the language in your Home Assistant profile. To use a different one, pick it in **Settings → Appearance & data → Language**. **Automatic** goes back to following your profile. The choice is saved in your browser, so each browser can have its own.

Dates, times and "2 days ago" follow the same language.

Some text in a language may have been translated by machine and not yet checked by someone who speaks it. While the language in use has any, a line under the picker says so and links to the [Translations](https://tempus2016.github.io/z2m-device-tracker/translations.html) page, which shows how much waits for a check and how to help.

The sidebar comes in English, Čeština (Czech), Deutsch (German), Español (Spanish), Français (French), Italiano (Italian), Magyar (Hungarian), Nederlands (Dutch), Polski (Polish), Português (Brasil) (Brazilian Portuguese), Русский (Russian), Svenska (Swedish), Türkçe (Turkish) and 简体中文 (Simplified Chinese). The picker shows each language by its own name. A regional language picks the closest one: Portuguese (Portugal), for example, uses Brazilian Portuguese. If your language isn't there, the sidebar stays in English.

The translations are machine-made, so corrections from native speakers are welcome. New text shows in English until a translation adds it.

The same languages cover the app's options on its **Configuration** tab, and the integration's setup, options, actions, sensor names and [dashboard cards](Integration-and-Card.md). Those follow your Home Assistant profile language.

Some text always stays in English: Home Assistant notifications, the summaries, alert events, the names of the sensors the app adds to each device, and names and data that come from Zigbee2MQTT, such as models.

### Adding a language

A language is three files, each copied from the English one next to it:

| What | English source |
| --- | --- |
| The sidebar and the dashboard cards | `z2m_tracker/app/www/i18n/en.json` |
| The app's options in Home Assistant | `z2m_tracker/translations/en.yaml` |
| The integration: setup, options, actions, entities | `custom_components/z2m_tracker/translations/en.json` |

Name each copy after Home Assistant's language code (for example `de` or `pt-BR`), translate the values, and open a pull request. To fix a translation, edit the existing file. [CONTRIBUTING.md](https://github.com/tempus2016/z2m-device-tracker/blob/main/CONTRIBUTING.md#translations) has the details, including plurals and placeholders.

### Translation progress

[Translations](https://tempus2016.github.io/z2m-device-tracker/translations.html) shows how much of Shepherd is translated into each language: a bar for the sidebar and cards, the app's options and the integration, and one for all three together. Open the list under a language to see which keys are still missing. A key counts as translated when the language file has it, even when the text is the same as the English.
