# Monthly review

![Upkeep → Review for last month: time online, devices tracked, batteries changed, the network score and the most and least reliable devices](../images/review.png)

**Upkeep → Review** sums up what Shepherd has on record for **Last month**, **Last 3 months** or **This year**:

- **Time online, all devices**: the share of the period your devices were online, with the number of drop-outs.
- **Devices tracked**, with how many were added, removed or replaced.
- **Batteries changed**, by battery type, with the cost when every type changed has a price in **Settings → Battery brands → Battery prices**.
- **Network score by month**: the average of the daily network score. Daily scores are kept for 90 days, so a longer period starts later and says so.
- **Most and least reliable**: devices by time online. A device is ranked only if it was tracked for 80 % of the period (never less than 7 days), so a new device with one bad day doesn't top the list.
- **What happened**: power cuts and the longest one, firmware updates, Zigbee2MQTT and coordinator updates and whether any made the network less reliable, the longest-lasting battery and the device that gets through batteries fastest. A row with nothing on record is left out.

Every network counts: Zigbee2MQTT, ZHA, Matter, Wi-Fi, Z-Wave and Bluetooth. A removed device counts until it was removed and a stored device until it was put in storage. The coordinator and forgotten devices are not counted.

If Shepherd's history starts inside the period, the review counts from the first day it has and says "Counted from" that date. It needs 7 days of history in the period. Power cuts and firmware updates come from the event log, which keeps the newest 3,000 events; when it starts later than the period, the review says so.

**Copy as text** puts the review on the clipboard. **Save as image** draws a picture of the tiles and the ranked devices to download, or to press and hold on a phone. Tick **Hide device names** first to write "Device 1", "Device 2" and so on in both, which makes them safe to post on a forum.

There is no message count in the review: message counts are kept for 14 days, which is less than any of the periods.
