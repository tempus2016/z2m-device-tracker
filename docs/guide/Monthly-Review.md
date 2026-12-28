# Monthly review

![Upkeep → Review for last month: time online, devices tracked, batteries changed, the network score and the most and least reliable devices](../images/review.png)

**Upkeep → Review** sums up what Shepherd has on record for **Last month**, **Last 3 months** or **This year**. An earlier year with at least 7 days of history has a button of its own (**2025**):

- **Time online, all devices**: the share of the period your devices were online, with the number of drop-outs.
- **Devices tracked**, with how many were added, removed or replaced, and for this year how many there are now.
- **Batteries changed**, by battery type, with the cost when every type changed has a price in **Settings → Battery brands → Battery prices**.
- **Messages received** and **Problems solved**, over all devices. Shepherd keeps these as monthly totals for 3 years. The counting starts with the version that added it (with up to 14 days of messages and 31 days of problems from before), and the tile says "Counted since" that date when the period began earlier.
- **Network score by month**: the average of the daily network score. Daily scores are kept for 90 days, so a longer period starts later and says so.
- **Most and least reliable**: devices by time online. A device is ranked only if it was tracked for 80 % of the period (never less than 7 days), so a new device with one bad day doesn't top the list.
- **What happened**: the longest outage of one device, the best and worst month by time online, the most and least reliable models, power cuts and the longest one, firmware updates, Zigbee2MQTT and coordinator updates and whether any made the network less reliable, the longest-lasting battery and the device that gets through batteries fastest. A year also has the day the first device was seen. A row with nothing on record is left out.

Every network counts: Zigbee2MQTT, ZHA, Matter, Wi-Fi, Z-Wave and Bluetooth. A removed device counts until it was removed and a stored device until it was put in storage. The coordinator and forgotten devices are not counted.

If Shepherd's history starts inside the period, the review counts from the first day it has and says "Counted from" that date. It needs 7 days of history in the period. Power cuts and firmware updates come from the event log, which keeps the newest 3,000 events; when it starts later than the period, the review says so.

**Copy as text** puts the review on the clipboard. **Save as image** draws a picture to share and shows it before you download it, or press and hold it on a phone. It is made in your browser and sent nowhere.

**Hide device names** is on until you turn it off. The picture then has models and counts only: no device names, areas, addresses, network names or battery cost. A device whose model isn't known, or whose model is its own name, is "Device 1". The copied text and the PDF have "Device 1", "Device 2" and so on. Turn it off for a copy with the names in it.

## Save PDF

**Save PDF** makes a one-page A4 version of the review: the period and the networks counted, the headline numbers, the network score by month, devices added, removed and replaced, batteries changed, the most and least reliable devices, what happened, and the date it was made. It opens your browser's print dialog; pick **Save as PDF** as the printer there. Shepherd does not make the file itself, so the name and the folder are whatever the browser offers.

The page is black on white whatever theme you use, and has the same rows as the review on screen. A long list of battery types runs on to a second page. **Hide device names** applies to the PDF too, and is on until you turn it off.

The Home Assistant mobile app cannot print. Shepherd says so when you press the button there: open Shepherd in a browser to save the PDF.
