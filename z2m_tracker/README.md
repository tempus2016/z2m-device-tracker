# Shepherd

> Shepherd used to be called **Z2M Device Tracker**. Only the name changed: your history, settings, entity IDs and automations carry on as before.

History, health checks and alerts for every device on your Zigbee2MQTT, ZHA, Matter, Z-Wave, Wi-Fi and Bluetooth networks.

This app is the main part of Shepherd and does all the tracking. There is also an optional integration, installed separately from the Marketplace. See [Optional integration](#optional-integration).

Ever had a device show up as `0x30eb5affff5cf5ca` and had no idea what it used to be? This app records every name, model, area and change, keeps the record after the device is gone, and tells you when something needs attention.

![The Shepherd sidebar: every device with its area, model, status, battery and signal](https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/devices.png)

## What you get

- **Device history**: every name, rename, model, firmware, area, join, leave and removal, with notes and asset details. Kept after a device leaves.
- **Health checks and alerts**: offline, silent, frozen readings, weak or dropping signal, low battery, lost bindings, failed interviews, flapping and chatty devices, fast battery drain, single points of failure and coordinator backups. Also pairing left open, routers getting slower, group members offline and daily signal dips. Alerts go to Home Assistant notifications, events or any notify service, with critical devices, quiet hours with a morning summary, and a pause for planned work.
- **Off on purpose**: with the [Off Duty](https://github.com/tempus2016/off-duty) integration installed, a device that is meant to be off gets no checks and no alerts, and its time offline is not an outage. Nothing to set up.
- **Firmware updates**: every device with an update in one list, installed one at a time, with an optional overnight window that skips low batteries.
- **Network map**: which router each device uses and how strong the link is, as a graph or grouped by Home Assistant floor and area, with advice on better routers and nightly routing scans.
- **Trends**: each device's link quality and battery over up to 90 days, with a projection of when the battery runs low.
- **Device actions**: pair through a chosen router, move a device to a closer router, rename, set area, reconfigure, restore lost bindings, and replace a dead or working device with a new one, even another brand or model.
- **Batteries**: battery types from a built-in library, replacement records, estimates and a shopping list that counts your spares.
- **Coordinator and radio**: Zigbee2MQTT and coordinator versions, uptime, outages, backups and memory use, and your Zigbee channels checked against your Wi-Fi.
- **Help with the big jobs**: step-by-step fixing, a battery day, a holiday check, safety tests, a new channel or coordinator, and a move between ZHA and Zigbee2MQTT.
- **Simple or Advanced**: new installs start in Simple mode, which hides the expert pages. Switch at the top of the page.
- **Home Assistant entities**: tracker sensors added to each Zigbee2MQTT device, for automations.
- **On your phone**: a bottom tab bar, problems first and pinch zoom on the map.
- Names and areas stay in step with Home Assistant. The sidebar follows your profile language, in 14 languages.

| Health | Network map |
| --- | --- |
| ![Health: problems grouped by cause](https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/health-issues.png) | ![The network map with every device and its router](https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/map.png) |
| **A page per device** | **Floor plan** |
| ![A motion sensor's page with status, battery, signal and reports](https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/device-page.png) | ![Devices on a drawing of the home, coloured by signal](https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/floor-plan.png) |
| **Firmware updates** | **Batteries** |
| ![Every firmware update in one list](https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/updates.png) | ![A battery day: what to change and what to buy](https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/battery-day.png) |

More are on the [screenshots page](https://tempus2016.github.io/z2m-device-tracker/screenshots.html). To try every screen with an invented home, turn on **Demo mode** in **Settings → Appearance & data**.

## Before you start

- For Zigbee2MQTT (one or more instances): it has to publish to the MQTT broker Home Assistant uses, normally the **Mosquitto broker** app.
- ZHA, Matter, Z-Wave, Wi-Fi, Bluetooth, Philips Hue, deCONZ and picked devices need no broker. They are off at first: switch them on in Shepherd under **Settings → Sources**.
- If your Zigbee2MQTT doesn't use the `zigbee2mqtt` base topic, or you run more than one, set `base_topics` on the **Configuration** tab.

## Getting started

1. Start the app. It connects to MQTT and reads your Zigbee2MQTT devices straight away.
2. Open **Shepherd** in the sidebar.
3. Once it has your device lists, the first start also imports what it can find in Zigbee2MQTT's and Home Assistant's files, so older names and removed devices show up too.

Every option is on the **Documentation** tab. Most can also be changed on the sidebar's **Settings** tab.

## Optional integration

The second, optional part is the Shepherd integration. It installs from **Settings → Marketplace** (HACS before Home Assistant 2026.11), not from the App store. It adds summary sensors, battery and maintenance to-do lists and calendars, nine dashboard cards, actions for automations and fixable Repairs issues, all from the data this app collects. See the [README](https://github.com/tempus2016/z2m-device-tracker#step-2-install-the-integration-optional).

## Help

- [Guide](https://tempus2016.github.io/z2m-device-tracker/): every tab, check and setting explained.
- [Device ratings](https://tempus2016.github.io/z2m-device-tracker/ratings.html): Zigbee models other users recommend, and ones to avoid.
- [Issues](https://github.com/tempus2016/z2m-device-tracker/issues): bugs and ideas.

The screenshots use made-up demo devices.
