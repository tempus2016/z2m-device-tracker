# Shepherd

> Shepherd used to be called **Z2M Device Tracker**. Only the name changed: your history, settings, entity IDs and automations carry on as before.

History, health checks and alerts for every device on your Zigbee2MQTT networks, and on ZHA, Matter, Z-Wave, Wi-Fi and Bluetooth too.

Ever had a device show up as `0x30eb5affff5cf5ca` and had no idea what it used to be? The tracker records every name, model, area and change, and keeps the record after the device is gone. It also watches each device's signal, battery and readings, learns how often each one normally reports, and tells you when something needs attention.

> **New since 3.1:** [Bluetooth devices](Wi-Fi-and-Bluetooth.md#bluetooth-beta) and their receivers (beta), a day slider that replays the [floor plan](Floor-Plans.md#going-back-in-time) over 30 days, a check for a [Zigbee channel that overlaps your Wi-Fi](Network-Map.md#zigbee-channel-and-wi-fi), and a [settings-only export](Backup-and-Data.md#settings-only).

It comes in two parts, both in the [same repository](https://github.com/tempus2016/z2m-device-tracker):

| Part | What it does |
| --- | --- |
| **App** | Reads Zigbee2MQTT over MQTT, and ZHA, Matter, Z-Wave, Wi-Fi and Bluetooth devices through Home Assistant. Keeps the history, runs the health checks and sends alerts. Opens as **Shepherd** in the sidebar. Required. |
| **Integration** | Optional. Adds summary sensors, battery and maintenance to-do lists and calendars, actions for automations, Assist sentences, dashboard cards and Repairs issues you can fix from Home Assistant. |

## Start here

| I want to… | Read |
| --- | --- |
| Install it | [Installation](Installation.md) |
| Run it with Home Assistant Container (Docker) | [Installation](Installation.md#home-assistant-container-docker) |
| Change a setting | [Configuration](Configuration.md) |
| Track ZHA or Matter devices | [ZHA and Matter](ZHA-and-Matter.md) |
| Check my Thread networks and border routers | [Thread](Thread.md) |
| Track Z-Wave devices | [Z-Wave](Z-Wave.md) |
| Track ESPHome, Shelly, WLED or Bluetooth devices | [Wi-Fi and Bluetooth devices](Wi-Fi-and-Bluetooth.md) |
| Track devices on a Philips Hue bridge or a deCONZ gateway | [Philips Hue and deCONZ](Hue-and-deCONZ.md) |
| Track any other device or entity of Home Assistant | [Picked devices](Picked-Devices.md) |
| Find a device or see what it used to be | [Devices and history](Devices-and-History.md) |
| Understand a health warning | [Health checks](Health-Checks.md) |
| Stop alerts for silences that are normal for a device | [Health checks](Health-Checks.md) |
| Get alerts on my phone or in automations | [Alerts and notifications](Alerts-and-Notifications.md) |
| Pause alerts, hold them overnight, or get a daily summary | [Alerts and notifications](Alerts-and-Notifications.md) |
| Put seasonal devices away without alerts, such as Christmas lights | [Devices and history](Devices-and-History.md) |
| See which router each device uses | [Network map](Network-Map.md) |
| Put my devices on a drawing of my home | [Floor plans](Floor-Plans.md) |
| Update device firmware, or let it happen overnight | [Firmware updates](Firmware-Updates.md) |
| Pair a device, or move it to a closer router | [Pairing and moving devices](Pairing-and-Moving-Devices.md) |
| Swap a device for a new one, or for another model | [Replacing a device](Replacing-a-Device.md) |
| Make a switch control a light even when Home Assistant is down | [Bindings](Bindings.md) |
| Know which batteries to buy, or stop false battery changes | [Batteries](Batteries.md) |
| Rate my devices, or see which models others recommend | [Community ratings](Community-Ratings.md) |
| Keep an eye on Shepherd in a second home | [Other homes](Other-Homes.md) |
| Look up a model before I buy it | [Should I buy it?](Community-Ratings.md#should-i-buy-it) |
| See how last month went | [Monthly review](Monthly-Review.md) |
| See which Zigbee models to buy, or avoid | [Device ratings](https://tempus2016.github.io/z2m-device-tracker/ratings.html) |
| Use tracker data in automations | [Home Assistant entities](Home-Assistant-Entities.md) |
| Add a dashboard card or the battery to-do list | [Integration and card](Integration-and-Card.md) |
| Ask Shepherd through Assist, or use it in automations | [Assist and actions](Assist-and-Actions.md) |
| Use the sidebar in my language | [Configuration](Configuration.md#language) |
| Back up, restore or export the history | [Backup and data](Backup-and-Data.md) |
| Graph the data in Prometheus or Grafana | [Prometheus metrics](Prometheus-Metrics.md) |
| Fix something that isn't working | [Troubleshooting](Troubleshooting.md) |

## What it needs

- Home Assistant OS or a Supervised install, where the app installs from the App store. With Home Assistant Container, run the app as its own [Docker container](Installation.md#home-assistant-container-docker) instead.
- At least one source:
  - Zigbee2MQTT, one or more instances, publishing to an MQTT broker the app can reach (normally the Mosquitto broker app);
  - Home Assistant's ZHA integration (beta);
  - Home Assistant's Matter integration (beta);
  - Home Assistant's Z-Wave JS integration (beta);
  - Wi-Fi devices from integrations such as ESPHome, Shelly and WLED (beta);
  - Home Assistant's Bluetooth devices (beta);
  - devices on a Philips Hue bridge or a deCONZ gateway (beta);
  - any other device or entity you pick from Home Assistant (beta).
- For the optional integration: Home Assistant 2025.1 or newer.

## The sidebar at a glance

![The Devices tab in dark mode: every device with its network, area, status, battery and signal](../images/devices-dark.png)

| Tab | What's on it |
| --- | --- |
| **Health** | One inbox of everything that needs attention, grouped into **New**, **Ongoing** and **Network**, with **This week** and **Recent** beside it. **Activity**, the day-by-day log, opens from here. |
| **Devices** | Every device, current and removed, with search and filters. A device opens as its own page with **Overview**, **Timeline**, **Reports**, **Messages**, **Community** and **Notes** tabs. |
| **Network** | A network picker when you have more than one, then **Map**, **Floor plan**, **Coordinator**, **Broker**, **Radio** and **Groups**, and **Thread** for Matter. Wi-Fi, Z-Wave and Bluetooth networks have **Signal** and **Floor plan**. |
| **Upkeep** | **Batteries**, **Updates** (firmware updates), **Maintenance**, **Models**, **Costs**, **Community** and **Review**. |

**Settings** is behind the gear at the top. The **⋮** menu next to it has **Export CSV**, **Run routing scan**, **Import history**, **Pause alerts** and the theme.

On a phone, the four tabs move to a bar at the bottom of the screen, and the map zooms with two fingers.

![The Health tab on a phone](../images/health-phone.png)

## Recent releases

- **4.5.0:** a history of every problem, sources and networks in **Settings**, a question about devices that stay offline, and fewer false warnings.
- **3.2.0:** Bluetooth devices and their receivers (beta), a battery due date from the model, the **Zigbee channel overlaps Wi-Fi** check, what changed before a bad day, the floor plan over 30 days, and settings-only export and import.
- **3.1.0:** Wi-Fi detail for WLED and any integration with a signal sensor, band and link speed from your router, **Reconnecting a lot**, and a weak signal limit for the network and for one device.
- **3.0.0:** the new name, Shepherd; Wi-Fi, Z-Wave and Thread (beta); floor plans; the review of a month or a year; Assist sentences; and many new checks.
- **2.7.0:** forget removed devices in one go, and forgotten devices stay gone after a history import.
- **2.6.0:** stored devices for seasonal decorations, a spare copy of the history file, hold repeated alerts, and far fewer writes to the SD card.
- **2.5.0:** choose how detected battery changes are recorded, or mark one device's battery level as unreliable.
- **2.4.0:** Zigbee2MQTT and ZHA side by side, and Matter devices (beta).
- **2.3.0:** the four-tab layout with a full page per device, the learned rhythm, a daily summary, expected outages, the **Link quality stuck** check and a Docker image for Home Assistant Container.
- **2.1.0:** **Replace…** works on working devices and on another model.

Every change is in the [release notes](https://github.com/tempus2016/z2m-device-tracker/releases).
