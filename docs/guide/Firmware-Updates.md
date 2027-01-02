# Firmware updates

**Upkeep → Updates** lists every device that Zigbee2MQTT says has a firmware (OTA) update. From there you can check for updates, install them one device at a time, and let the tracker install them overnight.

ZHA devices are listed too, and [Z-Wave nodes](#z-wave-nodes) with **Allow changes to Z-Wave** on. Installing on ZHA devices needs a setting: see [ZHA devices](#zha-devices). Matter devices don't show here.

![Upkeep → Updates: seven devices with an update, their versions, power and status, and the Try one first card](../images/updates.png)

**Next release:** the **When it wakes** buttons in this picture. See [Battery devices that sleep](#battery-devices-that-sleep).

## The list

The top of the section says how many updates are available, when the tracker last checked, and when the next overnight run is. Each device shows:

| Column | What it shows |
| --- | --- |
| **Device** | Its name and model. Click it to open the device. |
| **Installed** | The firmware version on the device now, and its build if Zigbee2MQTT knows it. |
| **Available** | The version Zigbee2MQTT can install. |
| **Power** | The battery level, or a plug for mains-powered devices. |
| **Status** | Where the update is up to, with a button for the next step. |

The status is one of these:

| Status | What it means |
| --- | --- |
| **Ready** | Nothing is scheduled. **Update now** installs it. |
| **Queued for tonight** | The overnight run will install it. **Update now** installs it straight away instead. |
| **Next in tonight's run** | The overnight run is going and will reach it soon. |
| **Waits: another device goes first** | You are [trying this update on one device first](#try-one-first). **Update now** installs it on this one anyway. |
| **Queued** | Waiting for the update in front of it to finish. **Cancel** takes it out of the queue. |
| **Updating** | Installing, with the progress and time left when Zigbee2MQTT reports them. |
| **Waits for the device** | **Next release:** The update starts when the device next asks for one. **Cancel** stops the waiting. See [Battery devices](#battery-devices-that-sleep). |
| **Skipped** | It wasn't started, with the reason, for example **Battery below 30%** or **Device is offline**. See [Low batteries](#low-batteries). |
| **Failed** | The update failed, and overnight updates are off. **Retry** tries again. |
| **Failed: tries again tonight** | The update failed. The overnight run tries it once more. |
| **Failed twice: retry by hand** | It failed again, so the overnight run leaves it alone. **Retry** tries again. |

When other Shepherd users reported on the version on offer, the row, the device's page and the question before an update say how it went for them: **worked for 12, broke something for 2**, and what broke. No line means nobody has reported on it. See [Firmware reports](Community-Ratings.md#firmware-reports).

Updates you start from Zigbee2MQTT's own interface show here too, and are recorded the same way.

## ZHA devices

Shepherd reads the updates of ZHA devices from their firmware entities in Home Assistant. They are always listed. While [Allow changes to ZHA](ZHA-and-Matter.md#allow-changes-to-zha) is off they show **Listed only**. With it on, **Check now**, **Update now**, **Update all** and [Try one first](#try-one-first) work for them, through the same queue, and the results are in **Recent updates**. What differs:

- **Check now** has ZHA tell all its devices at once to look for updates. A device that is awake answers within minutes. A sleeping one may not.
- **The overnight run leaves ZHA devices out.** They are updated only when you press a button.
- **Locks, alarms and devices marked critical** are left out of **Update all**. Update them one at a time: Shepherd first says what can go wrong and asks you to confirm. Alarms are sirens, alarm panels and smoke, gas and CO detectors.
- After Home Assistant restarts, ZHA doesn't know which updates exist until a device asks again. Shepherd keeps showing the update it knew about. Installing it may fail until then: press **Check now** and try again.
- If the connection to Home Assistant is lost during an update, Shepherd can't tell how it ended and records it as failed, with that reason. Check the version on the device's page.

## Checking for updates

Zigbee2MQTT checks for updates on its own when a device asks. **Check now** asks every device that supports updates, one at a time. Offline devices are skipped. Sleeping battery devices often don't answer, so a few of them may still show no update until they next wake.

To check one device, choose **Check for firmware update** on its **Info** tab. That tab is there when you open devices in the side panel or pop-up (**Settings → Appearance & data → Device details**).

**Next release:** **Check for firmware update** is also in the **About** card on the full-width device page, in Advanced mode.

## Installing updates

- **Update now** on a row installs that device's update.
- **Update all** installs every update on the list. It asks you first, and says which battery devices it will skip and how many wait for a device you are [trying first](#try-one-first).
- **Update** on a device's page installs that device's update, even if its battery is below the minimum. It's in the **About** card, next to **Firmware update** and the two versions.

All of them go through one queue. The tracker installs one device at a time, and waits 20 seconds between updates. If any device is already updating, including one you started in Zigbee2MQTT, the queue waits for it.

An update usually takes 10 to 60 minutes. The device may not respond while it updates. Keep it powered and in range of its router. Battery devices need to stay awake, so press a button on one if its update doesn't start.

A slow update, such as a battery device on a weak link, can take longer. After an hour the tracker keeps waiting as long as Zigbee2MQTT still reports progress, up to 8 hours in all. Only then is it recorded as failed.

### Battery devices that sleep

**Next release:** this section describes something that is finished but not out yet.

A sleeping device often misses **Update now**. **When it wakes** hands the update to Zigbee2MQTT, which installs it the next time the device asks for one. That can take a day or longer, and it can start at any time. The row shows **Waits for the device** until then. If it fails, Zigbee2MQTT tries again the next time the device asks.

### Stop an update

**Next release:** this section describes something that is finished but not out yet.

**Stop** on a running update ends it. The device keeps its old firmware. A stopped update doesn't count as failed, so the overnight run may start it again the next night.

### Go back a version

**Next release:** this section describes something that is finished but not out yet.

**Go back a version**, in Advanced mode next to **Check for firmware update**, asks Zigbee2MQTT for an older version than the one installed. If there is one, Shepherd shows both versions and asks before it installs it.

- Zigbee2MQTT usually keeps only the version before the newest, so there may be none.
- Some devices refuse older firmware.
- Afterwards **Update all** and the overnight run leave out the version you went back from. **Update anyway** still installs it, and a newer version is offered as usual.

**When it wakes**, **Stop** and **Go back a version** work for Zigbee2MQTT devices only. An older Zigbee2MQTT may not know them, and then answers with an error.

## Try one first

When two or more devices of the same model have the same update waiting, the **Try one first** card offers to update one of them and watch it before you update the others.

![The question before a try-out: which device to update first, with the suggested one picked, and how many others wait](../images/try-one-first.png)

1. Press **Try one first**. The tracker suggests a device: one that is online, runs on mains or has a good battery, has a strong signal, isn't marked critical and has no other devices behind it. You can pick another.
2. The device is updated through the normal queue. The others wait.
3. The tracker watches it for 48 hours and compares it with the 7 days before.
4. If nothing got worse, **Update the rest** appears. The others are never updated until you press it.

While it watches, the tracker looks for these, leaving out the first hour because the device restarts:

- it went offline, dropped out more often than before, or left the network;
- its link quality fell by a quarter or more;
- its battery fell much faster than before;
- it stopped reporting;
- it missed commands;
- a new **Not like itself** problem on Health.

An outage of the whole network doesn't count, and neither does a problem the device already had before the update.

| What it says | What to do |
| --- | --- |
| **Needs a look** | The update failed or something got worse. The reason is listed. Check the device, then press **Update the rest anyway** or **Stop**. |
| **Not enough to tell** | The device reported too little to compare, or the app was off for more than a quarter of the 48 hours. This doesn't mean the update is bad. Decide for yourself. |
| **Nothing got worse** | Press **Update the rest**. |

Until you press **Update the rest** or **Stop**, the other devices are left out of **Update all** and the overnight run, on every network. **Update now** on a single device still works.

**Stop** ends it, and the others are included again. It takes a queued update out of the queue, but can't stop one that is already running. If Zigbee2MQTT starts to offer another version for these devices, the try-out ends by itself and you can start again with the new version.

There is no notification when the 48 hours are over: look at **Upkeep → Updates**.

## Overnight updates

Under **Schedule** in the Updates section, turn on **Overnight updates** and choose a start and end time. Inside that window each night, the tracker installs the updates on the list, one device at a time. The window can cross midnight, for example 23:00 to 05:00.

This is the `ota_window` option, set from the sidebar. It's off by default. See [Configuration](Configuration.md).

The overnight run:

- tries each device at most once a night;
- skips devices that are offline, and battery devices below the minimum battery level;
- skips updates to a version you've written a [firmware note](#firmware-notes) against;
- skips devices that wait while you [try the update on one device first](#try-one-first);
- installs every other update on the list, including any whose **Firmware update** problem you've [ignored](Health-Checks.md) on Health. Turn the overnight run off if you'd rather choose each one.

### When an update fails

A failed update is tried once more by the next night's run. If that fails too, the device shows **Failed twice: retry by hand** and the overnight run stops trying. Press **Retry** to try again. Retry starts the count again, so a later failure gets one more overnight try.

When Zigbee2MQTT offers a newer version, the count starts again too.

## Low batteries

An update that stops halfway, because the battery ran out, can leave the device needing to be paired again. So battery devices are skipped when:

- their battery is below **Minimum battery** (`ota_min_battery`, default 30%); or
- they report a low battery.

The skip applies to **Update now**, **Update all** and the overnight run. Skipped devices show **Skipped: Battery below 30%** (or the level you set) with an **Update anyway** button. Update anyway installs it for that one device, after a warning.

## Z-Wave nodes

With [Allow changes to Z-Wave](Z-Wave.md#allow-changes-to-z-wave) on, Z-Wave nodes with an update in Home Assistant are on the list too. Home Assistant installs the update; Shepherd puts it in the same queue and records how it ended. What is different:

- Home Assistant looks for updates once a day by itself. **Check now** doesn't ask Z-Wave nodes.
- Locks, alarms, devices you marked critical and nodes that sleep show **Update it on its own**. **Update all** and **Update the rest** leave them out, and so does an automation. **Update now** asks first and says what to expect.
- A node that sleeps starts its update when it wakes up. Wake it after you press **Update now**, usually with a press of its button. If it doesn't start within 2 minutes, Shepherd goes on with the next device, and the row says **Waiting for the node to wake up**. The result is recorded when it comes.
- No Z-Wave node is ever updated in the overnight run.
- The controller's own firmware is not offered here.

## Firmware notes

**Firmware notes** in the Updates section are your own notes against a device model and firmware version, for example "Drops off the mesh every few days. Stay on 2.1.3." Use **Add note**, **Edit** and **Delete** there. The app keeps up to 200.

![Add a firmware note: the model, the firmware version and the note itself](../images/firmware-note.png)

- A device of that model running the noted version shows the note on its page, and gets a **Runs firmware you noted** row on Health under **Worth a look**.
- An update on offer to the noted version is marked "You noted problems with …" and left out of **Update all** and the overnight run. **Update anyway** on that row installs it. It isn't counted in the **Upkeep** and **Updates** badges (unless it is updating or queued), and the note shows on the row even if an earlier update to that version failed.
- A note covers every device of that model, on every network.

## Recent updates

**Recent updates** lists finished updates, newest first: the device, the old and new versions, when it started and how long it took. A failed update shows the error from Zigbee2MQTT, and **Retry** while the update is still available. The tracker keeps the last 200. **How did it go?** next to a finished update [tells other users](Community-Ratings.md#firmware-reports) whether it worked.

Each result is also written to Home Assistant's logbook for the device, so it shows on the device's page in Home Assistant. For example: "firmware updated from 100 to 120 in 25 min", or "firmware update failed: …". This needs the device to be linked to a Home Assistant device. The device's **Timeline** in the tracker logs when each update started and any failure.

## From automations

With the integration, the `z2m_tracker.ota_update` [action](Assist-and-Actions.md#actions) installs one device's update, or every available update when you leave the device out. It goes through the same queue. Like the **Update** button on a device, it doesn't skip low batteries. It updates Zigbee2MQTT devices and Z-Wave nodes Shepherd may update; locks, alarms, critical devices and sleeping nodes on Z-Wave are refused, because nobody is there to confirm. Without a device it leaves ZHA devices alone. Name one ZHA device and it is updated too, if [Allow changes to ZHA](ZHA-and-Matter.md#allow-changes-to-zha) is on and it is not a lock, an alarm or marked critical.
