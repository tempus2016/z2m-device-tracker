# Backup and data

## Where the history is kept

Everything is in the app's own data folder, which Home Assistant includes in its backups. With the Docker image it is the folder you mount at `/data`.

| File | What's in it |
| --- | --- |
| `history.json` | Devices, names, events, notes, battery records, stored devices, coordinator health and the rest of what you set. |
| `history.json.bak` | The previous `history.json`, kept as a spare copy on each save. |
| `metrics.json` | Hourly signal and message counts (14 days), daily link quality (90 days) and daily battery readings (400 days). |
| `scans.json` | The last 40 routing scans of each network. |
| `coordinator_backups/` | Copies of each Zigbee2MQTT and ZHA network's coordinator backup. They hold the network key, so only the app can read them. |
| `photos/` | The [photos of where devices are](Devices-and-History.md#photo-of-where-it-is), without location or camera data. Only the app can read them. |
| `api_token` | The token the integration uses to talk to the app. |
| `storage_sizes.json` | The size of each kind of data, noted once a day for 90 days. See [What Shepherd stores](#what-shepherd-stores). |

With the Docker image, `options.json` in the same folder holds the settings.

Uninstalling the app deletes this folder.

### When it's written

To spare SD cards, the app doesn't write on every message:

- anything you set, and every event (offline, online, joined, renamed), is written within 30 seconds;
- what a device last said (last seen, readings, report counts) is written at most every 10 minutes;
- the trend data in `metrics.json` is written every 15 minutes.

Stopping or restarting the app writes everything first, so only a power cut or a crash can lose those last minutes of readings.

The app keeps the last 3,000 events. When that is full, room is made first from devices with more than 50 events of one kind, such as a device that keeps going offline and online, so one noisy device doesn't push out the history of the others.

### If the history file is damaged

If `history.json` can't be read when the app starts, after a disk fault or a file cut short, the app loads `history.json.bak` instead. At most the last few minutes of readings are missing. The app tells you with a notification in Home Assistant, and keeps the unreadable file as `history.json.corrupt-<time>`.

## What Shepherd stores

**Settings → What Shepherd stores** shows how much room the data folder takes, by kind, and how fast each kind grows.

![Settings → What Shepherd stores: the size and growth of each kind of data, with a Trim button on four of them](../images/settings-storage.png)

| Row | Files | What Trim deletes |
| --- | --- | --- |
| Device history | `history.json` and its `.bak` | Old events from the activity log. Devices, settings and battery records stay. |
| Signal and battery trends | `metrics.json` | Old signal, message, battery, ping and command readings. The learned rhythm stays. |
| Routing scans | `scans.json` | Old routing scans. |
| Coordinator backups | `coordinator_backups/` | Old kept copies. The newest copy of each network always stays. |
| Other | Everything else: settings, tokens, floor plan images, device photos | No Trim. |

**Size** is what the files take on disk now. Links in the folder are not followed, so nothing outside the data folder is counted.

**Growth** is worked out from the sizes the app notes once a day (kept for 90 days): the change from the oldest to the newest, scaled to 30 days. It says **not enough data yet** until those are 3 days apart.

**Trim…** opens a dialog. Pick an age (7, 30, 90, 180 or 365 days) and it says exactly what will go, such as "Delete routing scans older than 30 days: 41 scans, about 1.2 MB". **Delete** removes it.

- A trim can't be undone. For Device history and Signal and battery trends, the dialog offers **Download current data** first; a backup downloaded then still holds what you delete. Routing scans and coordinator backup copies are in no backup.
- Shepherd never trims by itself. The limits it has always had still apply: 3,000 events, 14 days of hourly readings, 90 days of daily link quality, 400 days of battery readings, 40 scans and 10 backup copies a network.
- After a Device history trim, `history.json.bak` still holds the deleted events until the next save replaces it, at most 10 minutes later.
- After a trim, that row's growth starts again from today, so the drop isn't shown as shrinking every month.

## The copy kept in your browser

The sidebar keeps a copy of the last device list it showed, in the browser's own storage on that phone, tablet or computer. When Home Assistant is slow to answer, the page opens with that copy at once and says so: **Showing what Shepherd knew at 09:14**. The banner goes the moment live data arrives. Until then nothing can be changed from the page; buttons that change something say so and do nothing.

The same banner appears when the page was live and requests have failed for more than about 20 seconds.

- The copy holds what the sidebar shows: device names, areas, notes, readings and problems. Anyone who can open that browser's storage can read it, so think about that on a shared computer.
- It is used only when it is under 7 days old and was made by the same Shepherd version. A copy over about 8 MB is not kept.
- It is replaced as new data arrives, and removed when you forget a device or restore a backup. Clearing the site data for your Home Assistant address in the browser removes it too.
- It never leaves the device, and it is not in any backup.
- Where the browser blocks storage (some private windows), no copy is kept and the page opens as before.

The page itself still comes from Home Assistant: if Home Assistant can't be reached at all, the page can't open.

## Backup and restore

**Settings → Appearance & data → Backup**:

- **Download** saves the full history and the signal and battery readings as one JSON file, named `zigbee-tracker-backup-<date>.json`. Routing scan history isn't included.
- **Restore** replaces the tracker's history with a backup file. Anything recorded since the backup is lost. The dialog offers **Download current data** first, so you can keep what's there now.

A restore brings back everything in the file, including firmware notes, your reporting-profile defaults, mesh score history, group history, battery stock, numbered rechargeable cells, spare devices, stand-ins, storage groups and a running [move between ZHA and Zigbee2MQTT](ZHA-and-Matter.md#moving-between-zha-and-zigbee2mqtt). A pause, held quiet-hours alerts and running escalations are about now, so they stay as they were before the restore.

Devices of a network the app doesn't listen to at the moment are restored as frozen, marked **Not listened to**. See [ZHA and Matter](ZHA-and-Matter.md#networks-the-app-no-longer-listens-to).

This is separate from Home Assistant's own backups, so you can move the history to a new install, or between the app and the Docker image, or keep a copy before trying something risky.

### Photos of devices

The [photos of where devices are](Devices-and-History.md#photo-of-where-it-is) are **not** in the file **Download** makes, nor in the settings file: they show the inside of your home, and would make the file large. Home Assistant's own backup of the app has the whole data folder, so it has the photos. With the Docker image, copy the `photos/` folder together with `history.json`.

A restore leaves the photos you have now on their devices. A device that isn't in the backup file loses its photo with the rest of its history.

## Settings only

**Settings → Appearance & data → Settings only** moves your settings without the history: to new hardware, or to set up a second Shepherd.

- **Export** downloads a small JSON file named `shepherd-settings-<date>.json`.
- **Import** reads such a file, shows what is in it, and lets you pick what to bring in.

The file holds seven groups:

- **Thresholds and check switches**: every setting on the Settings page that isn't about where alerts go.
- **Per-device limits**: each device's own low battery, frozen reading and weak signal limits, and the most end devices a router takes.
- **Battery types and stock**: each device's battery type, count and fit date, your spare stock, brand list and prices, and your numbered rechargeable cells without their history. Cells are matched by name; new ones start as "To charge", and retired ones are left out.
- **Notes, warranty, price and purchase date**: each device's note, the other device details (shop, location, serial), the critical mark, the freezer or fridge mark and [what is plugged in](Devices-and-History.md#what-is-plugged-in) (without the normal learned for it).
- **Reliability goals**: the group of devices and the percentage of each goal, not its past months. Importing adds goals and updates those you have; it removes none. A goal for a storage group needs a storage group of the same name.
- **Devices picked from Home Assistant**: the devices and entities you [picked](Picked-Devices.md), with their limits. They are added to the ones already here; none is removed.
- **Where alerts go**: the notify service, Home Assistant notifications, events and repairs, and the webhook, ntfy and Telegram switches, ntfy server and topic and Telegram chat.

There is no history, no readings, no floor plan images and no device photos. Secrets are never written: no MQTT password, no metrics token, no webhook address or secret, no ntfy or Telegram token. [Other homes](Other-Homes.md#tokens-and-backups) and their tokens are left out too, here and in the backup. After an import, enter them again in **Settings → Where alerts go**.

The import dialog ticks every group except **Where alerts go**. Untick a group to leave it as it is. For a ticked group, each device in the file gets the file's values, and a value the file doesn't have is cleared. Devices are matched by IEEE address. Devices in the file that aren't on this network are skipped, and the dialog says how many. Devices on this network that aren't in the file are left alone. Battery stock counts and prices in the file replace the ones for the same battery types; brands are added to your list.

Every value is checked the same way as when you change it on the Settings page or a device's limits. A group with a bad value can't be ticked, and the dialog says what is wrong. Files over 1 MB, other kinds of file and files from a newer Shepherd are refused with a message.

App options (MQTT login, sources, base topics) are listed in the file for reference but never changed by an import. Set them in the app's **Configuration** tab.

The same file can also be loaded every time Shepherd starts, for installs you want to repeat. See [Settings from a file](Configuration.md#settings-from-a-file). A setting that such a file decides is left as it is by an import.

## Setup snapshots

**Next release:** this section describes something that is finished but not out yet.

A snapshot keeps what your Zigbee2MQTT setup looks like on a day: names, groups, bindings, options and the devices' own settings. Save one under **Network → Coordinator → Setup snapshots** and compare it later. It is not a backup of Shepherd's history, and it isn't in the file **Download** makes. See [Setup snapshots](Health-Checks.md#setup-snapshots).

![The Setup snapshots card: one snapshot of 34 devices with Compare, a delete button and Save a snapshot](../images/snapshot.png)

## Demo mode

**Settings → Appearance & data → Demo mode** makes the sidebar show an invented home instead of your own devices: 24 made-up Zigbee2MQTT devices in seven rooms, with a month of history, a device that is offline, a low battery, a weak link, two battery changes and routing scans for the map. Use it to try every screen, or to take screenshots without showing your own home.

- A banner on every tab says you are looking at demo data, and the status at the top says **Demo**. **Turn off** in the banner, or the switch in Settings, brings your own devices back.
- Your own data is not touched. The invented home is kept apart in a temporary folder that is deleted when you turn the demo off. Shepherd keeps tracking your real devices underneath, and their alerts are sent as normal.
- Nothing is sent to your network: the demo has no connection to the broker, Zigbee2MQTT or Home Assistant.
- Nothing can be changed while it is on. Every button that would change something answers "Not available in demo mode", and backup and settings downloads are switched off so a demo file can't be mistaken for your own.
- The summary sensors, the cards and the integration's actions in Home Assistant keep using your real devices.
- Demo mode is not saved: after the app restarts, the sidebar shows your own devices again. Turning it on takes a few seconds while the home is built.

## CSV export

**Export CSV**, in the **⋮** menu or in **Settings → Appearance & data → Export**, downloads every device (except the coordinator) as a spreadsheet, one row per device:

IEEE address, name, former names, status, network, vendor, model, model ID, manufacturer, radio maker, description, type, power source, firmware, first seen, last seen, removed date, 24-hour signal, battery level, battery type and count, battery installed and last replaced dates, number of replacements, battery brand, 30-day uptime, commands in the last 24 hours with their typical answer time and how many were missed, area, Home Assistant name, purchase date, shop, price, warranty end, location, serial number, critical mark and note.

## Importing older history

The tracker starts recording when the app is installed, but Zigbee2MQTT and Home Assistant already know a lot about devices you've had before. On first start, and whenever you choose **Import history** (in the **⋮** menu or **Settings → Appearance & data**), the app reads:

| Source | What it gives |
| --- | --- |
| Zigbee2MQTT `configuration*.yaml` (including backups) | Friendly names and descriptions |
| Zigbee2MQTT `database.db` (including backups) | Model, manufacturer, last seen |
| Zigbee2MQTT `state.json` | Last seen |
| Zigbee2MQTT logs | Joins, leaves, interviews and renames, with their times |
| Home Assistant device registry | Names you gave devices in Home Assistant, areas, and deleted devices |
| Home Assistant entity registry | Former names from deleted entities |

It looks in `<config>/<base topic>/` for each network, which is where the Zigbee2MQTT app keeps its files. With the Docker image, it needs Home Assistant's config folder mounted at `/homeassistant`. Importing reads Zigbee2MQTT's files, so it isn't available when the app doesn't read Zigbee2MQTT.

Importing only adds: it fills in fields that are empty and adds names and events that aren't there yet. Devices found only in the files are added as **removed**. Devices you have forgotten are skipped. It's safe to run again.

The integration's `z2m_tracker.import_history` action does the same thing. See [Assist and actions](Assist-and-Actions.md#actions).

## Forgetting a device

**Forget** on a device deletes it, its events and its readings. **Undo** in the message that follows brings it back; after that it is gone for good. **Forget** is on the device's **Notes** tab, and on the **Removed from Zigbee2MQTT** notice of a removed device.

To clear out many removed devices at once, pick the **Removed or not listened to** chip on **Devices** and use the **Forget all N removed devices** bar. It follows the search, so you can narrow it first, and asks before it deletes anything. It only covers devices removed from their network, not devices on a network the app doesn't listen to.

The app remembers which devices you forgot, so a history import doesn't bring them back. If a forgotten device is still on a network, or joins again later, it's tracked as a new device with an empty history.
