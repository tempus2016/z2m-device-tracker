# Monthly review

![Upkeep → Review for last month: the reliability goals at the top, then time online, devices tracked, batteries changed, the network score and the most and least reliable devices](../images/review.png)

**Upkeep → Review** sums up what Shepherd has on record for **Last month**, **Last 3 months** or **This year**. An earlier year with at least 7 days of history has a button of its own (such as **2026**):

- **Time online, all devices**: the share of the period your devices were online, with the number of drop-outs.
- **Devices tracked**, with how many were added, removed or replaced, and for this year how many there are now.
- **Batteries changed**, by battery type, with the cost when every type changed has a price in **Settings → Battery brands → Battery prices**.
- **Messages received** and **Problems solved**, over all devices. Shepherd keeps these as monthly totals for 3 years. The counting starts with the version that added it (with up to 14 days of messages and 31 days of problems from before), and the tile says "Counted since" that date when the period began earlier.
- **Network score by month**: the average of the daily network score. A single month shows the daily scores instead, as **Network score**. Daily scores are kept for 90 days, so a longer period starts later and says so.
- **Most and least reliable**: devices by time online. A device is ranked only if it was tracked for 80 % of the period (never less than 7 days), so a new device with one bad day doesn't top the list.
- **What happened**: the longest outage of one device, the best and worst month by time online, the most and least reliable models, power cuts and the longest one, firmware updates, Zigbee2MQTT and coordinator updates and whether any made the network less reliable, the longest-lasting battery and the device that gets through batteries fastest. A year also has the day the first device was seen. A row with nothing on record is left out.

Every network counts: Zigbee2MQTT, ZHA, Matter, Wi-Fi, Z-Wave and Bluetooth. A removed device counts until it was removed and a stored device until it was put in storage. The coordinator and forgotten devices are not counted.

If Shepherd's history starts inside the period, the review counts from the first day it has and says "Counted from" that date. It needs 7 days of history in the period. Power cuts and firmware updates come from the event log, which keeps the newest 3,000 events; when it starts later than the period, the review says so.

**Copy as text** puts the review on the clipboard. **Save as image** draws a picture to share and shows it before you download it, or press and hold it on a phone. It is made in your browser and sent nowhere.

**Hide device names** is on until you turn it off. The picture then has models and counts only: no device names, areas, addresses, network names or battery cost. A device whose model isn't known, or whose model is its own name, is "Device 1". The copied text and the PDF have "Device 1", "Device 2" and so on. Turn it off for a copy with the names in it.

## Reliability goals

![The Reliability goals card: a 99.5 % goal for all devices that is behind, with the offline time left and the device that used most of it](../images/goals.png)

**Upkeep → Review → Reliability goals** follows a goal such as "99.5 % online" for a group of devices, month by month. Press **Add a goal**, pick the devices and type the percentage (90 to 99.99). The dialog says what it means in time: 99.5 % leaves each device 3 h 36 min of offline time in a 30-day month.

A goal can be for all devices, your [critical devices](Devices-and-History.md#critical-devices), a Home Assistant area, a Zigbee group or a storage group. One goal per group, 10 goals at most.

Each goal shows:

- the time online this month so far, and whether it is **On course**, **Behind** (at this pace it will be missed), **Nearly missed** (behind, with at most a fifth of the offline time left), **Missed** or **Too early to say**;
- how much offline time is left before the goal is missed, such as "2 h 10 min of offline time left this month";
- the devices that used most of it;
- the past months as met or missed, up to 36 of them.

### How it is counted

- **A group** is the average over all its device time, not its worst device. Ten devices with one offline all month are 90 % online. The offline time that is allowed is also for all devices added together: at 99.5 %, ten devices share 36 hours in a 30-day month.
- **The month** runs from midnight on the 1st in your own time zone. A month in which the clocks change is an hour shorter or longer.
- **A new goal** counts the whole month it is set in, because the outages are on record already. It can be missed from the start. Months before it are not filled in.
- **Devices added** count from when they were first seen or joined the group, and add their share of allowed offline time. **Devices removed**, or taken out of the group, count until then, and so does what they used. A device you forget leaves no record, so its time this month is gone from the figure.
- **Time off on purpose** is left out: in storage, off duty, during a [router test](Network-Map.md#can-i-do-without-this-router), or in a Wi-Fi integration Shepherd no longer reads. Storage time that ended before the goal was set is not known and counts like any other time.
- **Time nobody was listening** is unknown, not offline: Shepherd stopped for more than 5 minutes, no MQTT connection, or the network itself down (Zigbee2MQTT, or Home Assistant for devices read through it). It is left out both ways, and the card says how much it was. Shepherd keeps track of its own stops from the version that added goals.
- **Ignored checks, paused alerts and holidays** change nothing: they silence messages, but the device is still offline. So is a sensor whose [stand-in](Devices-and-History.md#stand-in) has taken over.
- **Too little data**: no percentage until a device has a full day this month. A past month needs 7 days, or it is listed as not judged.
- **A past month** is worked out once, when it ends, and kept. Changing the group or the goal later doesn't change it. A month in which Shepherd never ran is not listed.

The figure is the same as **Time online** in the review for the same devices and month, except for the time that is left out above, which the review counts. The percentage on a device's own page covers the last 30 days and leaves nothing out either, so it can differ too.

### Being told

A goal that is nearly missed, or missed, shows on **Health** as [Reliability goal at risk](Health-Checks.md) until the month ends. It sends no notification unless you turn that check on under **Settings → Notifications**. Then it follows your usual alert settings, and tells you once a month per goal. The weekly summary has a line for goals that are behind or missed.

Goals and their past months are in the backup. The [Settings only](Backup-and-Data.md#settings-only) file has the goals without past months.

## Save PDF

**Save PDF** makes a one-page A4 version of the review: the period and the networks counted, the headline numbers, the network score by month, devices added, removed and replaced, batteries changed, the most and least reliable devices, what happened, and the date it was made. It opens your browser's print dialog; pick **Save as PDF** as the printer there. Shepherd does not make the file itself, so the name and the folder are whatever the browser offers.

The page is black on white whatever theme you use, and has the same rows as the review on screen. A long list of battery types runs on to a second page. **Hide device names** applies to the PDF too, and is on until you turn it off.

The Home Assistant mobile app cannot print. Shepherd says so when you press the button there: open Shepherd in a browser to save the PDF.
