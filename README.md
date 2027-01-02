<h1 align="center">Shepherd</h1>

<p align="center">
  <strong>History, health and alerts for every Zigbee2MQTT, ZHA, Matter, Z-Wave, Wi-Fi and Bluetooth device.</strong>
</p>

<p align="center"><em>Formerly Z2M Device Tracker.</em></p>

<p align="center">
  <a href="https://github.com/tempus2016/z2m-device-tracker/releases"><img src="https://img.shields.io/github/v/release/tempus2016/z2m-device-tracker" alt="Latest Release"></a>
  <a href="https://github.com/tempus2016/z2m-device-tracker/releases"><img src="https://img.shields.io/github/downloads/tempus2016/z2m-device-tracker/total" alt="Downloads"></a>
  <!-- ha-marketplace:exclude-start -->
  <a href="https://my.home-assistant.io/redirect/marketplace_repository/?owner=tempus2016&repository=z2m-device-tracker&category=integration"><img src="https://img.shields.io/badge/Marketplace-Default-41BDF5.svg" alt="Home Assistant Marketplace"></a>
  <!-- ha-marketplace:exclude-end -->
  <a href="https://community.home-assistant.io/t/z2m-device-tracker-history-and-health-for-every-zigbee2mqtt-device"><img src="https://img.shields.io/badge/Community-Forum-41BDF5?logo=discourse&logoColor=white" alt="Home Assistant Community Forum"></a>
  <a href="https://github.com/tempus2016/z2m-device-tracker/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2025.1+-blue" alt="HA Version">
  <img src="https://img.shields.io/badge/arch-amd64%20%7C%20aarch64-blue" alt="Supported architectures">
</p>

<p align="center">
  <a href="https://github.com/tempus2016/z2m-device-tracker/actions/workflows/lint.yml"><img src="https://github.com/tempus2016/z2m-device-tracker/actions/workflows/lint.yml/badge.svg" alt="Lint"></a>
  <a href="https://github.com/tempus2016/z2m-device-tracker/actions/workflows/app.yml"><img src="https://github.com/tempus2016/z2m-device-tracker/actions/workflows/app.yml/badge.svg" alt="App"></a>
  <a href="https://github.com/tempus2016/z2m-device-tracker/actions/workflows/hassfest.yml"><img src="https://github.com/tempus2016/z2m-device-tracker/actions/workflows/hassfest.yml/badge.svg" alt="hassfest"></a>
  <a href="https://github.com/tempus2016/z2m-device-tracker/actions/workflows/hacs.yml"><img src="https://github.com/tempus2016/z2m-device-tracker/actions/workflows/hacs.yml/badge.svg" alt="Marketplace validation"></a>
  <a href="https://github.com/tempus2016/z2m-device-tracker/actions/workflows/codeql.yml"><img src="https://github.com/tempus2016/z2m-device-tracker/actions/workflows/codeql.yml/badge.svg" alt="CodeQL"></a>
  <a href="https://github.com/tempus2016/z2m-device-tracker/commits/main"><img src="https://img.shields.io/github/commit-activity/y/tempus2016/z2m-device-tracker" alt="Commit activity"></a>
</p>

A Home Assistant app and integration that keeps a full history of every device on your Zigbee2MQTT networks (and ZHA, Matter, Z-Wave, Wi-Fi and Bluetooth), watches their health, and tells you when something needs attention.

Ever had a device show up as `0x30eb5affff5cf5ca` and had no idea what it used to be? This records every name, model, area and change, and keeps it after the device is gone.

<p align="center"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/devices.png" alt="The Shepherd sidebar: every device with its area, model, status, battery and signal" width="900"></p>

**See it before you install:** every main screen is on the [screenshots page](https://tempus2016.github.io/z2m-device-tracker/screenshots.html). Once it's installed, **Settings → Appearance & data → Demo mode** shows an invented home, so you can try the screens before your own history builds up.

## Two parts, installed in two places

Shepherd comes in two parts, and they install from different places in Home Assistant. Both live in this repository.

| Part | Needed? | What it does | Where to get it |
| --- | --- | --- | --- |
| **1. App** (`z2m_tracker/`) | **Yes** | Does the actual tracking. It reads Zigbee2MQTT and your other sources, keeps the history and gives you the **Shepherd** page in the sidebar. | **Settings → Apps → App store**, after adding this repository. It isn't in the Marketplace. |
| **2. Integration** (`custom_components/z2m_tracker/`) | Optional | Brings the app's data into Home Assistant: summary sensors, battery and maintenance to-do lists and calendars, nine dashboard cards, actions, Assist sentences and Repairs issues. | **Settings → Marketplace** (HACS before Home Assistant 2026.11) |

> [!IMPORTANT]
> Start with the app. The integration only shows what the app has collected, so on its own it does nothing. If you found this page in the Marketplace, install the app first ([step 1](#step-1-install-the-app)), then come back for the integration ([step 2](#step-2-install-the-integration-optional)).

## Features

New installs start in **Simple** mode, which hides the expert pages and uses plain words. Switch to **Advanced** at the top of the page to see everything below.

- **More than Zigbee** (beta): ZHA, Matter with a Thread view of networks and border routers, Z-Wave with route, signal and dropped commands, Wi-Fi devices from ESPHome, Shelly, WLED and any integration you tick (signal, restarts, IP address), and Bluetooth devices with the receivers that hear them. Philips Hue and deCONZ devices, and any Home Assistant device or entity you pick. Each is its own network with its own checks.
- **Floor plans**: your devices on an image of each floor, coloured by signal, health or battery, with weak spots and a day slider that replays the last 30 days.
- **Review**: a month, three months or the year summed up: time online, devices added and removed, batteries changed, the network score and the most and least reliable devices, to copy or save as an image.
- **Assist**: ask "which devices have problems?", "which batteries are due?" or "how is the hall door doing?" by voice or text (integration).
- **Device history**: names, renames, model, firmware, area, joins, leaves and removals, with notes and asset details.
- **Health checks and alerts**: offline, silent, frozen readings, weak or dropping signal, low battery, failed interviews, unidentified devices. Alerts go to HA notifications, events or a notify service. Set how often each device should report, mark smoke and leak sensors as critical so they alert within minutes, hold alerts overnight for one morning summary, and pause them all during planned work. Devices behind a router that goes offline arrive as one alert, not dozens. Phone alerts get buttons to mute for 24 hours, ping or record a battery change, and each problem shows which Home Assistant automations, scripts and scenes use the device.
- **More checks**: flapping devices, chatty devices, fast battery drain, lost bindings, single points of failure (routers), end devices that keep changing router, routers getting slower, Zigbee group members offline, a daily network-wide signal dip, pairing left open, Zigbee2MQTT memory growth, and a missing, stale or mismatched coordinator backup, commands a device answers slowly or misses, reporting settings that drain a battery or flood the mesh, names that don't follow your naming pattern, overdue maintenance, and a network that got worse after an upgrade. They show in Health, and most only notify once you turn that on.
- **Bindings and traffic**: each device's current and lost bindings with a history of changes and a Restore button for each lost one, its message rates, and Zigbee2MQTT's own message, leave and address-change counters.
- **Coordinator health**: Zigbee2MQTT version, coordinator firmware, uptime, restarts, outages and coordinator backup, how Zigbee2MQTT reaches the coordinator, Zigbee2MQTT's own memory and MQTT traffic, and an alert when a network goes offline, a history of changes to Zigbee2MQTT's own settings, and the week before each Zigbee2MQTT or firmware upgrade compared with the week after.
- **Radio channels**: shows your Zigbee channels against your 2.4 GHz Wi-Fi channels and warns about overlap.
- **Network map**: interactive map with advice on which router a device should use and which routers are a single point of failure, nightly routing scans, a before/after comparison between scans, and a Rooms layout that groups devices by Home Assistant floor and area. Pick a router and ask "What if it goes?" to see which devices would move, to which router, and which have no other router in range. The map also names the top three areas where an extra plug-in router would help most. Click a group in the legend (routers, battery devices, needs attention) to show only those devices, hide names you don't need, and show only the problem links on the floor plan.
- **Device actions**: pair through a chosen router with each new device followed through its interview and named from your pattern, move a device to another router, ping a mains device, reconfigure, rename, set area, OTA updates. Find and remove Zigbee2MQTT devices left behind in Home Assistant. Names and areas stay in step with Home Assistant: a change made there shows in the app within seconds.
- **Off on purpose**: with the [Off Duty](https://github.com/tempus2016/off-duty) integration installed, a device that is meant to be off (its plug is switched off, it is out of season, the house is on holiday) gets no checks and no alerts, and its time offline is not counted as an outage. The list shows "Off duty" instead of "Offline". Nothing to set up.
- **Incidents**: related problems on a network grouped into one entry with a likely cause, such as a router going offline and the devices behind it following.
- **Firmware updates**: one list of every device with an update, installed and available versions, update all one device at a time, an optional overnight window that skips low batteries, and a log of past updates.
- **Replace a device**: swap a dead device, or a working one you want to change (another brand or model), for a new one in three steps. The new device takes over its name, area, bindings, notes and, if you want, battery record, the old one is removed from Zigbee2MQTT, and both histories are linked.
- **Batteries**: battery type and count (built-in library from Battery Notes), replacement records with an optional brand (and a comparison of how long each brand lasts), estimates and a shopping list that counts the spares you have in stock. With the integration, the shopping list is a Home Assistant to-do list (tick an item to mark those batteries replaced) and a calendar shows each predicted replacement date. A battery day lists everything to change in one go, and numbered rechargeable cells show which ones are worn out.
- **Maintenance tasks**: recurring jobs per device, such as testing a smoke alarm monthly or cleaning a leak sensor every 6 months, with suggestions by device type. **Upkeep → Maintenance** lists what is overdue or due soon, and an overdue task shows on Health. With the integration, they are a second to-do list (tick to mark done) and calendar.
- **Before you go away**: a holiday check that lists what may fail while you are out, safety tests for smoke, gas, CO and leak sensors with a log, and what your lights and switches do after a power cut.
- **Broken automations, and automations at risk**: Home Assistant automations, scripts and scenes that name a device or entity that is gone, or that depend on a device with a real problem.
- **Help me fix this**: one step at a time for a device that is offline or has a weak signal, checked live, and a repair log that remembers what worked last time.
- **Freezer and fridge watch**: says when it gets too warm, slowly warms up, or when its sensor goes quiet.
- **Appliances and motion sensors**: says when a fridge, pump or washing machine doesn't run as usual, and when a motion sensor no longer sees anybody.
- **Stand-in**: a second sensor that fills in when the first one fails, with one Home Assistant entity for the two.
- **Big changes, step by step**: a move between ZHA and Zigbee2MQTT that keeps each device's history, a new Zigbee channel or coordinator, and a day without a router to see if you need it.
- **Walk test**: carry a device round the home and see how well each room is heard.
- **Device settings**: shows settings a device lost after pairing again or an update and puts them back, and copies settings to others of the same model.
- **Interference log**: mark when the microwave runs or a new access point goes in, and see what it did to the signal.
- **Alert settings you can test**: see how many alerts the last 30 days would have given with other values before you save them.
- **Reliability goals**: such as 99.5 % online for your critical devices, followed month by month.
- **Problem history**: every warning of the last 31 days with when it opened, when it cleared, and which ones keep coming back.
- **Simple or Advanced**: Simple hides the expert pages and uses plain words. Advanced shows everything.
- **Wall view and search**: a full-screen status page for a tablet, and one search box that jumps to any device, page or setting.
- **Community ratings**: what other Shepherd users think of each device model (Recommended, Mixed or Avoid, from at least 5 reports), with their measured uptime, drop-outs, link quality and battery life next to yours. **Share your own from a device's Community tab**: it opens a pre-filled GitHub issue, with your stats only if you choose, and nothing is posted until you press **Create** there. No names, areas or addresses are included. Every rating so far is on the [device ratings page](https://tempus2016.github.io/z2m-device-tracker/ratings.html). The ratings are public under CC0 and also feed a "Rated poorly by others" health check and an optional section on the summary card.
- **Reliability by model**: your own devices grouped by model, with uptime, dropouts, battery life and failed pairings, worst first.
- **Mesh score**: one 0 to 100 score per network at the top of Health, from devices online, link quality, backup routes and open problems, with a 30-day trend and a Home Assistant sensor.
- **MQTT broker**: Mosquitto statistics (clients, retained messages, dropped messages, messages per minute), stale retained messages left under old or removed device names with Clear, retained `/set` commands that replay on every restart, and Zigbee2MQTT availability that disagrees with what a device is actually sending.
- **Data quality**: a live Messages tab on each device, impossible readings (a 300 °C sensor, humidity stuck at 100%), devices that start sending different data after a firmware or converter change, and advice when Zigbee2MQTT's `last_seen` is off.
- **Alerts that get answered**: power loss in an area spotted as one incident, serious problems in Home Assistant Repairs, and escalation to a second phone when nobody answers an alert in time.
- **Assets and costs**: warranty end dates, running costs from device and battery prices, device age with when its firmware last changed, printable QR labels (Avery L7651 sheets or 29 mm tape), and two devices compared side by side.
- **More than one network**: a network picker with an All networks overview, mesh score per network, versioned coordinator backup copies with what changed between them, Zigbee group history, reporting profiles instead of typing an interval per device, and your own firmware notes that hold back a bad update.
- **Long-range trends**: each device's link quality and battery over 24 hours, 7, 30 or 90 days, with a daily min–max band, battery changes and a projection to when the battery runs low.
- **Home Assistant entities**: MQTT discovery sensors attached to each Zigbee2MQTT device for use in automations.
- **Other homes**: a short, read-only summary of Shepherd in a second home on the Health page. Off until you set it up.
- **Prometheus metrics**: an optional token-protected `/metrics` endpoint for Grafana and similar tools.
- **Actions for automations** (integration): record a battery change, mute a device, run a network scan, reconfigure, start a firmware update, store a device, mark it critical, change the battery stock, add to a device's note, pause and resume alerts, and read problems, devices or due batteries into a script. Pick devices by name.
- **Your language**: the sidebar, the dashboard cards and the setup screens follow the language in your Home Assistant profile, or one you pick in Settings. Available in English, German, Dutch, French, Spanish, Italian, Polish, Brazilian Portuguese, Swedish, Czech, Hungarian, Russian, Turkish and Simplified Chinese. [CONTRIBUTING.md](CONTRIBUTING.md) explains how to add or fix a translation.
- **Works on a phone**: a bottom tab bar with Health, Devices, Network and Upkeep, problems first, pinch zoom on the map, and keyboard and screen reader support on every screen.
- Weekly and daily summary, snooze and ignore, backup and restore, CSV export.

### Finished, coming in the next release

These are on `main` and not in 4.5.0 yet. The guide marks them with **Next release**.

- **Zigbee2MQTT groups**: make, edit and delete groups and scenes, ask the devices which groups they remember, and make groups from your rooms.
- **Zigbee2MQTT updates**: a card on Health, and one for your dashboard, that says what a waiting update changes for the devices you own.
- **More from the device page**: Zigbee2MQTT options, reading the reporting settings from the device, interview again, remove, and putting a device back as it was after pairing again.
- **Firmware**: install an update when a battery device wakes, stop one that is running, or go back to the version before.
- **Setup snapshots and a list of changes**: see what was changed in Zigbee2MQTT, undo it where that is possible, and compare two saved setups.

## Screenshots

<table>
  <tr>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/health-issues.png" alt="Health: four problems, grouped by cause, with this week and recent events beside them"><br><b>Health</b>: what needs attention, grouped by cause</td>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/device-page.png" alt="A motion sensor's page: status, battery, signal and reports, then when it alerts"><br><b>A page per device</b>: status, battery, signal and when it alerts</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/map.png" alt="The network map: every device, its router, and advice on weak spots"><br><b>Network map</b>: routing, link quality and advice on better routers</td>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/floor-plan-coverage.png" alt="A floor plan shaded by signal, with the garage marked as a weak spot"><br><b>Floor plan</b>: your devices on your own plan, here shaded by signal</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/device-timeline.png" alt="A door sensor's timeline: its earlier name, its rename and its routers"><br><b>Device history</b>: names, renames and routers, kept after a device leaves</td>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/help-me-fix.png" alt="Help me fix this, step 1 of 4, for an offline light"><br><b>Help me fix this</b>: one step at a time, checked live</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/updates.png" alt="Seven firmware updates in one list, with Try one first below"><br><b>Firmware updates</b>: every update in one list, one device at a time</td>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/battery-day.png" alt="A battery day: what to take, what to buy and which devices to do"><br><b>Battery day</b>: what to change in one go, and what to buy</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/trends.png" alt="A sensor's link quality and battery over 30 days, with a battery change marked"><br><b>Trends</b>: link quality and battery over up to 90 days</td>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/replace-wizard.png" alt="Choosing what a new bulb takes over from the one it replaces"><br><b>Replace a device</b>: the new one takes over name, area and setup</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/radio.png" alt="Zigbee channel 15 against Wi-Fi 1 and 6, with a daily signal dip"><br><b>Radio channels</b>: Zigbee against your Wi-Fi, and when the signal dips</td>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/review.png" alt="The review of a month: time online, batteries changed, problems solved"><br><b>Review</b>: a month, a quarter or a year summed up</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/cards.png" alt="Seven of the dashboard cards side by side"><br><b>Dashboard cards</b>: nine of them, with visual editors</td>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/wall-dark.png" alt="The wall view in dark mode: four things that need you"><br><b>Wall view</b>: a status page for a wall tablet</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/health-phone.png" alt="Health on a phone, problems first"><br><b>On a phone</b>: problems first, tabs at the bottom</td>
    <td width="50%" valign="top"><img src="https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/devices-phone.png" alt="The device list on a phone"><br><b>Devices on a phone</b>: search, filters and rooms</td>
  </tr>
</table>

The home in these pictures is invented. There are about a hundred more on the [screenshots page](https://tempus2016.github.io/z2m-device-tracker/screenshots.html) and through the [guide](https://tempus2016.github.io/z2m-device-tracker/).

## Step 1: install the app

The app is what you need. It comes from the App store, not the Marketplace.

[![Add repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Ftempus2016%2Fz2m-device-tracker)

1. Settings → Apps → App store → ⋮ → Repositories, add `https://github.com/tempus2016/z2m-device-tracker`.
2. Install **Shepherd** and start it. It needs the Mosquitto broker (or another MQTT broker set up in HA) for Zigbee2MQTT.
3. Open **Shepherd** from the sidebar.

If your Zigbee2MQTT uses a different base topic, or you run more than one instance, set `base_topics` in the app's configuration. You can also add networks and switch sources later in Shepherd, under **Settings → Sources**. See the app's Documentation tab for every option.

### ZHA, Matter and the other sources (beta)

The app reads Zigbee2MQTT by default. Switches in **Settings → Sources**, or in the app's configuration, choose what it reads, and any mix can be on: `zigbee2mqtt` (on), `zha`, `matter`, `wifi`, `zwave`, `bluetooth`, `hue`, `deconz` and `picked` (all off). Turn one on and press **Save and restart**. All but Zigbee2MQTT come through Home Assistant and need no MQTT broker; each shows as its own network next to the others. Wi-Fi reads the devices of the integrations you tick, ESPHome and Shelly to start with.

- **ZHA**: device history, last seen, readings and their checks, offline and battery alerts, signal, the mesh map, the radio channel view and coordinator backups. With **Allow changes to ZHA** on (off by default), the app can also start a routing scan, make a backup, install firmware updates, pair devices, change groups and bindings, and reconfigure, rename and ping devices.
- **Matter**, over Thread or Wi-Fi: device history, last seen, offline and battery alerts, the learned rhythm and a page per device. With Home Assistant's Matter Server app 9 or newer it also reads each device's role and the Thread links for the map. The only things Shepherd sends a Matter device are a ping and **Identify**, when you press them.

Parts that need Zigbee2MQTT stay with the Zigbee2MQTT devices: reporting settings, device settings and the broker pages. All of them are beta, so please report anything that looks wrong. The app's Documentation tab has the details.

### Home Assistant Container (Docker)

Home Assistant Container has no App store, so the app runs as its own Docker container instead: `ghcr.io/tempus2016/z2m-device-tracker` (amd64 and arm64). Without a Supervisor it needs a few settings the App store would fill in for you:

| Variable | What it is |
| --- | --- |
| `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASS` | The broker Zigbee2MQTT uses. `MQTT_SSL=true` for TLS. |
| `HA_URL` | Home Assistant's address, like `http://192.168.1.10:8123`. |
| `HA_TOKEN` | A long-lived access token: your HA profile → Security → Long-lived access tokens. |
| `UI_PASSWORD` | Password for the web UI, 8 characters or more. The UI stays locked until it's set. |
| `TZ` | Your time zone, like `Europe/London`. |
| `TRUSTED_PROXIES` | Optional. Your reverse proxy's address or network, like `192.168.1.5` or `172.18.0.0/16` (comma separated for more). Wrong-password limits are then counted per visitor behind that proxy only. |

Start from [`docker/compose.yaml`](docker/compose.yaml):

```yaml
services:
  z2m-tracker:
    image: ghcr.io/tempus2016/z2m-device-tracker:latest
    restart: unless-stopped
    ports:
      - "8099:8099"
    environment:
      TZ: Europe/London
      MQTT_HOST: 192.168.1.10
      HA_URL: http://192.168.1.10:8123
      HA_TOKEN: "<long-lived access token>"
      UI_PASSWORD: "<a password>"
    volumes:
      - ./data:/data
      - /path/to/homeassistant/config:/homeassistant:ro
```

- **The web UI** is at `http://<docker host>:8099`. Sign in with `UI_PASSWORD`. To show it inside Home Assistant, add a **Webpage** dashboard pointing at that address (it signs in once per browser, and needs the same host as Home Assistant or its own tab).
- **Keep it on your home network.** The container speaks plain HTTP, so the password, the sign-in cookie and the integration's API token cross the network unencrypted. To reach it from outside, put a reverse proxy with HTTPS in front, publish the port to that proxy only (`"127.0.0.1:8099:8099"` when the proxy is on the same host) and set `TRUSTED_PROXIES`.
- **Settings** you change in the UI are saved to `/data/options.json`. You can also edit that file and restart; it takes the same options as the app's Documentation tab ([DOCS.md](z2m_tracker/DOCS.md)).
- **Home Assistant's config folder** (read-only) is optional. It lets the first start import device history from Zigbee2MQTT's files and HA's registries.
- **The integration** (step 2) works the same, but it can't find the app by itself. Enter the app URL, like `http://192.168.1.10:8099`, and the **API token**: run `docker exec z2m-tracker cat /data/api_token` and paste the result. The dashboard cards open the app at `/app/...`, which only exists with the App store: set the card's `panel` option to your Webpage dashboard's path, like `/z2m-tracker`.

To build the image yourself: `docker build -f docker/Dockerfile -t z2m-tracker .` from the repository root.

## Step 2: install the integration (optional)

Do this once the app from step 1 is installed and running. The integration is in the Home Assistant Marketplace:

<!-- ha-marketplace:exclude-start -->

This button opens it on your Home Assistant:

[![Open your Home Assistant instance and show Shepherd in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=tempus2016&repository=z2m-device-tracker&category=integration)

<!-- ha-marketplace:exclude-end -->

1. Go to **Settings → Marketplace**, search for **Shepherd**, install it and restart Home Assistant.
2. Settings → Devices & services → Add integration → **Shepherd**. The app's address is filled in for you.

<!-- ha-marketplace:exclude-start -->

On Home Assistant older than 2026.11, the Marketplace is still HACS: open HACS, search for **Shepherd** and choose **Download**.

If it doesn't show up in the search, the Marketplace may not have refreshed its list yet. Add it by hand: Marketplace (or HACS) → ⋮ → Custom repositories, add `https://github.com/tempus2016/z2m-device-tracker` as **Integration**, then carry on from step 1.

<!-- ha-marketplace:exclude-end -->

The integration also lists the app's problems in **Settings → Repairs**, and clears each one when it's fixed. Device problems have a **Fix** button with the actions that suit them: restore or accept a lost binding, record a battery change, reconfigure, install a firmware update, or mute the check for 24 hours or until you unmute it. Critical devices offline, offline Zigbee2MQTT networks and coordinator backup problems get their own wording and always make the list. Turn Repairs off with **Show problems in HA Repairs** in the app's settings or in the integration's options. They also stay empty while **Send alerts** is off in the app.

The battery and maintenance calendars and to-do lists make Home Assistant add **Calendar** and **To-do** to the sidebar. If you don't want them, turn off **Battery and maintenance calendars and to-do lists** in the integration's options (Settings → Devices & services → Shepherd → ⚙), then restart Home Assistant. To keep the lists and only hide the sidebar items, long-press the Home Assistant title at the top of the sidebar.

It also adds actions you can use in automations and scripts: `z2m_tracker.battery_replaced`, `z2m_tracker.mute_device`, `z2m_tracker.run_network_scan`, `z2m_tracker.reconfigure`, `z2m_tracker.ota_update`, `z2m_tracker.add_note`, `z2m_tracker.pause_alerts`, `z2m_tracker.resume_alerts` and more. All of them are in [Assist and actions](https://tempus2016.github.io/z2m-device-tracker/assist-and-actions.html). For example, record a battery change when you scan an NFC tag stuck on the device:

```yaml
triggers:
  - trigger: tag
    tag_id: hall-motion
actions:
  - action: z2m_tracker.battery_replaced
    data:
      device_id: 4f1c9e0a7b2d4c6e8f01a2b3c4d5e6f7
```

Nine dashboard cards come with it, each with a visual editor. Tapping a device in one opens it in the Shepherd sidebar.

![Dashboard cards: batteries, health, network, one device, mesh score, incidents and batteries due](https://raw.githubusercontent.com/tempus2016/z2m-device-tracker/main/docs/images/cards.png)

The main card sums it all up:

```yaml
type: custom:z2m-tracker-card
title: Zigbee devices
max_items: 5
```

Battery devices, lowest first. Bars turn red at the app's low-battery threshold (`battery_alert_percent`, or the device's own limit). `show_all: true` ignores `max_items`.

```yaml
type: custom:z2m-tracker-battery-card
title: Batteries
max_items: 8
show_all: false
```

How many devices need attention, are worth a look or are fine, then the top issues. `show_info: false` lists only the ones that need attention.

```yaml
type: custom:z2m-tracker-health-card
title: Zigbee health
max_items: 5
show_info: true
```

Devices, routers, offline devices and single-point-of-failure routers, plus each network's channel (and whether it overlaps your Wi-Fi), coordinator backup age and last scan.

```yaml
type: custom:z2m-tracker-network-card
title: Zigbee network
show_weak_spots: true
```

One device, for a room dashboard: online or offline, battery, signal, last seen, open issues, a battery or signal chart and its latest events. The battery, health and network cards also take `area` or `floor` to show one room or one floor.

```yaml
type: custom:z2m-tracker-device-card
device: "0x00158d0001a2b3c4"
```

The other four:

| Card | What it shows |
| --- | --- |
| `custom:z2m-tracker-score-card` | The mesh score of a network and how it moved this week |
| `custom:z2m-tracker-incidents-card` | The latest incidents and how long they lasted |
| `custom:z2m-tracker-due-card` | The batteries that are due, as chips |
| `custom:z2m-tracker-floorplan-card` | A floor plan with each device's state |

Every option is in [Integration and card](https://tempus2016.github.io/z2m-device-tracker/integration-and-card.html).

## Contributing

Bug reports and ideas go in the [issues](https://github.com/tempus2016/z2m-device-tracker/issues). If you use the integration, attach its diagnostics: Settings → Devices & services → Shepherd → ⋮ → Download diagnostics. Device addresses, names, notes, your notify services and the broker address and user are removed from the file. For code, see [CONTRIBUTING.md](CONTRIBUTING.md), and report security problems privately as described in [SECURITY.md](SECURITY.md).

## Credits

The battery library is from [Battery Notes](https://github.com/andrew-codechimp/HA-Battery-Notes) by Andrew Jackson (MIT licence, see `z2m_tracker/app/battery_library.LICENSE`).

## Licence

MIT
