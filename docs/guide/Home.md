# Z2M Device Tracker

History, health checks and alerts for every device on your Zigbee2MQTT networks.

Ever had a device show up as `0x30eb5affff5cf5ca` and had no idea what it used to be? The tracker records every name, model, area and change, and keeps the record after the device is gone. It also watches each device's signal, battery and readings, and tells you when something needs attention.

> **New in 2.0:** [rate your devices](Community-Ratings.md) and help everyone choose Zigbee devices that work.

It comes in two parts, both in the [same repository](https://github.com/tempus2016/z2m-device-tracker):

| Part | What it does |
| --- | --- |
| **App** | Listens to Zigbee2MQTT over MQTT, keeps the history, runs the health checks and sends alerts. Opens as **Zigbee Tracker** in the sidebar. Required. |
| **Integration** | Optional. Adds summary sensors, battery and maintenance to-do lists and calendars, actions for automations, dashboard cards and Repairs issues you can fix from Home Assistant. |

## Start here

| I want to… | Read |
| --- | --- |
| Install it | [Installation](Installation.md) |
| Change a setting | [Configuration](Configuration.md) |
| Find a device or see what it used to be | [Devices and history](Devices-and-History.md) |
| Understand a health warning | [Health checks](Health-Checks.md) |
| Get alerts on my phone or in automations | [Alerts and notifications](Alerts-and-Notifications.md) |
| Pause alerts while I work on Zigbee, or hold them overnight | [Alerts and notifications](Alerts-and-Notifications.md#pause-alerts) |
| Hear straight away when a smoke or leak sensor drops out | [Critical devices](Alerts-and-Notifications.md#critical-devices) |
| Know when a device that should report often goes quiet | [Expected reporting](Devices-and-History.md#expected-reporting) |
| See which router each device uses | [Network map](Network-Map.md) |
| Update device firmware, or let it happen overnight | [Firmware updates](Firmware-Updates.md) |
| Pair a device, or move it to a closer router | [Pairing and moving devices](Pairing-and-Moving-Devices.md) |
| Swap a dead device for a new one | [Replacing a device](Replacing-a-Device.md) |
| Know which batteries to buy | [Batteries](Batteries.md) |
| Rate my devices, or see which models others recommend | [Community ratings](Community-Ratings.md) |
| See which Zigbee models to buy, or avoid | [Device ratings](https://tempus2016.github.io/z2m-device-tracker/ratings.html) |
| Get reminded to test a smoke alarm | [Maintenance tasks](Devices-and-History.md#maintenance-tasks) |
| Use tracker data in automations | [Home Assistant entities](Home-Assistant-Entities.md) |
| Add a dashboard card, the battery to-do list or actions | [Integration and card](Integration-and-Card.md) |
| Use the sidebar in my language | [Configuration](Configuration.md#language) |
| Back up or export the history | [Backup and data](Backup-and-Data.md) |
| Graph the data in Prometheus or Grafana | [Prometheus metrics](Prometheus-Metrics.md) |
| Fix something that isn't working | [Troubleshooting](Troubleshooting.md) |

## What it needs

- Home Assistant OS or a Supervised install, because the app is a Home Assistant app (add-on). A plain container install of Home Assistant can't run apps.
- Zigbee2MQTT, one or more instances, publishing to the MQTT broker Home Assistant uses (normally the Mosquitto broker app).
- For the optional integration: Home Assistant 2025.1 or newer, and HACS.

## The sidebar at a glance

![The Devices tab in dark mode: every device with its area, model, status, battery and signal](../images/devices-dark.png)

| Tab | What's on it |
| --- | --- |
| **Devices** | Every device, current and removed, with search and filters. Open one for its details, history, long-range trends, battery and notes. |
| **Health** | Everything that needs attention, plus coordinator health, batteries to buy and in stock, leftover devices in Home Assistant, radio channels and Zigbee2MQTT groups. |
| **Updates** | Every device with a firmware update, installed one at a time, with an optional overnight window. See [Firmware updates](Firmware-Updates.md). |
| **Activity** | A day-by-day log of joins, leaves, renames, removals, outages and battery changes. |
| **Map** | Interactive mesh map from the routing scan, or a floor plan grouped by Home Assistant floor and area, with advice and before/after comparison. |
| **Settings** | Notifications and quiet hours, checks, thresholds, routing scan, entities, language, backup, import and export. |

On a phone, the tabs move to a bar at the bottom of the screen, Health lists the problems first, Settings has a row of chips that jump to each section, and the map zooms with two fingers.

![The Health tab on a phone](../images/health-phone.png)

## New in 1.5.0

Update the app and the integration together.

- [What a problem affects](Alerts-and-Notifications.md#what-a-problem-affects): the automations, scripts and scenes that use a device with a problem, on the Health tab and in its alerts.
- [Buttons on phone alerts](Alerts-and-Notifications.md#buttons-on-phone-alerts): Mute 24 h, Ping and Battery replaced, and tapping opens the device.
- [Incidents](Devices-and-History.md#incidents) on the Activity tab group related problems with a likely cause.
- [Commands](Devices-and-History.md#commands) and [Reporting](Devices-and-History.md#reporting) sections on a device's Health tab.
- The [effect of an upgrade](Health-Checks.md#effect-of-an-upgrade) of Zigbee2MQTT or coordinator firmware, and [Zigbee2MQTT settings changes](Health-Checks.md#zigbee2mqtt-settings-changes).
- [What if a router goes](Network-Map.md#what-if-a-router-goes) and [Where to add a router](Network-Map.md#where-to-add-a-router) on the Map tab.
- A [pairing helper](Pairing-and-Moving-Devices.md#pairing-a-new-device) that names new devices from a [naming pattern](Pairing-and-Moving-Devices.md#naming-pattern).
- [Maintenance tasks](Devices-and-History.md#maintenance-tasks), with a to-do list and calendar in the integration.
- [Battery brands](Batteries.md#battery-brands) and how long each lasts.
- [Reliability by model](Devices-and-History.md#reliability-by-model).
- [Prometheus metrics](Prometheus-Metrics.md).
- New [health checks](Health-Checks.md#the-checks): Slow to respond, Misses commands, Reporting settings, Naming, Maintenance overdue and Worse since upgrade. They show on the Health tab and only send alerts once you turn that on.

## New in 1.2.0

- [Expected reporting](Devices-and-History.md#expected-reporting) for devices that should report more often than Zigbee2MQTT's offline timeout, set one at a time or [for many at once](Configuration.md#expected-reporting-for-many-devices).
- [Pause alerts](Alerts-and-Notifications.md#pause-alerts), [quiet hours](Alerts-and-Notifications.md#quiet-hours) with a morning summary, and [critical devices](Alerts-and-Notifications.md#critical-devices).
- [Router outages](Alerts-and-Notifications.md#router-outages) send one alert for the router instead of one for each device behind it.
- New [health checks](Health-Checks.md#the-checks): Stopped reporting, Pairing left open, Changes router often, Router getting slower, Zigbee2MQTT memory, Group members offline and Daily signal dip. Plus the Groups card and [Leftover in Home Assistant](Health-Checks.md#leftover-in-home-assistant).
- [Ping](Devices-and-History.md#ping) for mains devices, and nightly reply times for routers.
- [Battery stock](Batteries.md#battery-stock), per-device [limits](Devices-and-History.md#limits-for-one-device), and values under the pointer on every chart.
- The map's [Names](Network-Map.md#names) option, and a **Links** switch on the floor plan.
- The sidebar, the app's options, the integration and the cards in 11 more [languages](Configuration.md#language).
