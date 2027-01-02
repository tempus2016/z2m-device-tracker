# Batteries

Battery devices get a **Battery** card under **Overview** on their device page, and the tracker keeps a daily battery reading for each one for 400 days. If you chose the side panel or pop-up in **Settings → Appearance & data → Device details**, it's the device's **Battery** tab instead.

**Upkeep → Batteries** has the batteries to buy, your spares, when each device needs its next battery, a list for changing them all in one go and how long each brand lasts.

![The Battery card of a motion sensor: due for replacement, the level over time, battery type, and the Battery level unreliable and Rechargeable switches](../images/device-battery.png)

## Battery type

Each battery device can have a battery type and count, for example `CR2032` or `2× AAA`. The tracker takes it from the first of these that has one:

1. **What you entered** under **Battery details** in the device's Battery card (or when pairing it).
2. **[Battery Notes](https://github.com/andrew-codechimp/HA-Battery-Notes)**, if you use that integration and it has a type for the device.
3. **The built-in library**, a copy of the Battery Notes device library, matched on the device's manufacturer and model. Shown as "suggested by the Battery Notes library". The copy is renewed with Shepherd's releases: 4.5.0 knows 2,429 devices.

The Battery card says which one it used. The type also appears as the **Battery type** entity (see [Home Assistant entities](Home-Assistant-Entities.md)) and in the [CSV export](Backup-and-Data.md).

You can also note the date the batteries were **First installed**.

## Replacement records

Each battery device keeps a **Replacement history**, with the date, where the record came from and an optional note. A replacement is recorded when:

- you press **Battery replaced** on the device's page and pick the date (any date). A device with a low battery shows it in its **What to do** block too;
- you press the device's **Battery replaced** button entity in Home Assistant, or **Battery replaced** on a phone alert (today's date);
- you tick its battery type on the [battery to-do list](Integration-and-Card.md), or call the `z2m_tracker.battery_replaced` [action](Assist-and-Actions.md#actions) (needs the integration);
- the tracker sees the battery level jump up by 25 points or more in a day, recorded as "Detected". See [Detected battery changes](#detected-battery-changes).

If the device is also set up in Battery Notes, recording a replacement in the tracker also sets **Battery last replaced** in Battery Notes, so the two stay in step. The newer of the two dates is shown as last replaced.

**Remove entry** deletes a replacement record. It's removed from the tracker only; Battery Notes isn't changed.

## Detected battery changes

Some devices report battery levels that jump around, and every jump would count as a new battery and take one from stock. Three settings decide how a detected change is recorded:

- **Settings → Batteries → Detect battery changes** (`battery_auto_detect`, on by default). Off records battery changes only when you mark them with **Battery replaced**.
- **Settings → Batteries → Ask before recording** (`battery_confirm_detected`, off by default). A detected change waits in the device's Battery card as **New battery?**. **Confirm** records it and takes the batteries from stock. **Dismiss** drops it. Marking the battery replaced also answers it.
- **Battery level unreliable**, a switch in each device's Battery card. That device's jumps are never treated as battery changes, and it gets no battery estimate or drain rate. Its level and the low battery check stay as they are.

## Battery brands

![Battery life by brand: for each battery type, the average life of each brand, how many were used up and the price](../images/battery-brands.png)

A battery change can record the brand of the new batteries, so you can see which ones last.

- Keep your list of brands under **Settings → Battery brands**, or with **Manage brands** next to the brand dropdown. Removing a brand from the list doesn't change changes already recorded. The list holds up to 50 brands.
- When you record a replacement with **Battery replaced**, pick the brand from the **Brand (optional)** dropdown. It starts on the brand you used last for that battery type.
- **Change brand** on a replacement record sets or clears the brand afterwards.
- The `z2m_tracker.battery_replaced` [action](Assist-and-Actions.md#actions) takes an optional `brand`. A brand that isn't on your list yet is added to it.
- The [CSV export](Backup-and-Data.md) has a `battery_brand` column.

The **Battery life by brand** card on **Upkeep → Batteries** compares brands for each battery type: the average time from one battery change to the next on the same device, the shortest and longest, and how many batteries were used up. Only batteries that have run out count. The battery in a device now hasn't run out yet, so it's shown as "in use now" but not in the average. Changes within 3 days of each other count as one.

### Which brand costs least

- **Set price** under a brand holds what one battery of that brand and type costs you. Without it, the brand uses the price for the battery type from **Settings → Battery brands → Battery prices**, and the card says so. Clear the field to go back to that price.
- With a price and at least 3 used-up batteries, the brand shows **about … a month for each battery**: the price divided by the average life. Batteries that lasted under 14 days don't count here.
- Below the brands, one line per pair says which costs less a month, or which lasts longer when a price is missing. Brands are only compared **within the same device model and battery type**, so a device that eats batteries doesn't make its brand look bad. It takes at least 3 used-up batteries of each brand, in models that have used both. Until then the card says there are not enough changes yet.
- **No clear difference** means the gap is under 15 %, or could be chance given how much the battery lives vary.
- Rechargeable devices get no cost and aren't compared. A battery changed early on a [battery day](#battery-day) didn't run out, so its life isn't counted for its brand or its model.
- These figures are only as good as your records: a change you never recorded makes a battery look as if it lasted longer.

## Estimates

Once a battery has at least five daily readings spread over two weeks since its last replacement, the tracker fits a straight line to the last 120 days and estimates the days until it reaches 10%. The estimate:

- shows in the device's Battery card, in the battery figure at the top of its page, and as the **Battery days left** entity;
- raises **Battery running down** on Health when it's 45 days or less;
- drives the shopping list below.

No estimate is made while the level is flat or rising, because many devices report in coarse steps, or when the device's battery level is marked unreliable.

### Estimate from the model

A new battery, or a device with too little history, has no estimate of its own yet. Shepherd then uses your other devices of the same model with the same battery type. It takes every battery life it has recorded for them (one change to the next) and uses the middle value, counted from this device's last battery change. Without a recorded change it counts from the **First installed** date, then from when Shepherd first saw the device.

- It needs at least 3 recorded battery lives for that model and battery type. Lives shorter than 14 days don't count.
- The device's Battery card shows **Next battery: About Oct 2027** and a **Based on** row with how many of your devices it came from and the typical life, for example "10 to 12 months".
- **Upkeep → Batteries → Next battery per device** lists every battery device with its due month and where it comes from: **This device**, **Model (N)** or **No match yet**.
- **Batteries due**, the **Next battery due** sensor, the `get_batteries_due` action and the shopping list use it too. **Battery running down** and the **Battery days left** entity only use the device's own estimate.
- The device's own estimate takes over as soon as it has one (the rule above, usually within a month). A battery level marked unreliable gets neither. A device whose level is already under 50 % gets no estimate from its model either, since the model's life assumes a fresh battery.

![Next battery per device: each battery device with its level, the month it is due and where the estimate comes from](../images/battery-next.png)

### Cold weather

Batteries give less in the cold, coin cells most of all, so a device in a shed, a garage or outdoors runs low sooner in winter than a straight line through its readings says. Shepherd allows for that when it can.

- It uses the device's **own** temperature reading: `temperature`, a thermostat's `local_temperature`, or the chip's `device_temperature` that many contact and motion sensors send. Shepherd keeps one average a day for 30 days. A device that reports no temperature gets no allowance; Shepherd doesn't guess from other devices in the room.
- The allowance applies only when that temperature has averaged **under 10 °C over the last 7 days** (with readings on at least 3 of them). Above that, nothing changes and nothing extra is shown.
- The days left are then multiplied by a factor: 1 at 15 °C or warmer, falling in a straight line to its lowest value at −10 °C or colder. The lowest value is 0.6 for lithium coin cells (CR2032, CR2450, CR2477, CR1632 and the like) and 0.75 for alkaline AA and AAA. A battery type Shepherd doesn't know uses the alkaline value. Lithium AA and AAA (enter the type as "Lithium AA") and rechargeable batteries get no allowance.
- The Battery card then shows three cells, **Runs low** (the estimate with the cold allowed for), **Without the cold** (the estimate before) and **Device temperature** (the 7-day average used), with a line saying why.
- Everything that reads the estimate uses the shorter one: **Battery running down**, the shopping list, **Next battery per device**, the **Battery days left** entity and the integration's lists. The projection drawn on the **Trends** card stays the plain straight line.

These factors are cautious rules of thumb, not measurements. Real loss depends on the brand, the age of the cell and how hard the device works it. When the weather warms up the estimate goes back to the plain one by itself.

The **Trends** card on the device's page draws the battery level over up to 90 days, with each replacement and the projection to 10%. See [Devices and history](Devices-and-History.md).

### Levels you cannot trust

Some models report 100 % for months and then fall straight to 0 %. Others only ever report a few fixed steps. A percentage estimate is wrong for both, so Shepherd spots them from the history it already keeps and marks the device **Level not trusted** (a pill beside the device in **Upkeep → Batteries → Next battery per device** and on the device's Battery card, with one line saying why). A device is marked when:

- over a battery life of at least 30 days its level sat at 95 % or more for at least 80 % of the readings, and the battery then died (the level fell straight to 10 % or less) or was replaced while still reading 50 % or more; or
- its level has only ever taken 2 or 3 different values, at least 30 % apart, across at least 60 days. A fresh battery still at 100 % is not flagged.

When 2 or more of your devices of one model are marked, every device of that model is.

For a marked device:

- The estimate is **how long the last battery lasted**, counted from the last battery change. It comes from the device's own replacement records first, or else the average for your devices of that model. This needs one completed battery life, which is two recorded battery changes. Without one the device shows **No estimate yet** rather than a guess, so record each change.
- The percentage estimate and the fast drain check are off.
- **Low battery** is still raised. When the time-based estimate has under 14 days left, the issue says it is based on time, not on the level. A level at or under your low battery limit raises it as before.
- The shopping list and Batteries due use the time-based estimate.

Nothing needs setting up and nothing extra is stored: the mark is worked out from the battery history and the replacement records each time, and goes away by itself if the device starts reporting a normal decline. Devices you marked **Battery level unreliable** yourself and rechargeable devices are left as they are.

## Shopping list

![Batteries to buy: each type with the devices that need it, the spares in stock, how many are needed and what to buy](../images/batteries.png)

**Batteries to buy** on **Upkeep → Batteries** groups devices whose batteries will need changing soon by battery type, with the total number of cells needed for each. A device counts when:

- its estimate is 60 days or less; or
- it reports low battery; or
- its level is 25% or less and there isn't an estimate yet.

When you record a replacement (in the app, from Home Assistant, or in Battery Notes), the device leaves the list until it next reports a battery level. If that reading is still low, it comes back. Replacements the tracker detected from a jump in the level don't count, because the new reading is already there.

The [weekly summary](Alerts-and-Notifications.md#weekly-summary) and the summary card include the same list. With the integration, it's also a Home Assistant to-do list: tick an item when you've changed those batteries. A calendar shows each device's predicted replacement date. Two of its dashboard cards show batteries: one lists the levels, the other the batteries that are due. See [Integration and card](Integration-and-Card.md).

![The Batteries dashboard card: each device with its battery type, days left and level, lowest first](../images/card-battery.png)

![The Batteries due dashboard card: three devices with their level and days left](../images/card-due.png)

Devices without a battery type are grouped as **Unknown type**, so add types to make the list useful.

Rechargeable devices are kept out of this list: you charge them, you don't buy batteries for them. See [Rechargeable devices](#rechargeable-devices).

## Battery day

![A battery day: what to take with you, the brand you are fitting, and the devices to change by room](../images/battery-day.png)

**Upkeep → Batteries → Plan a battery day** makes one list for changing every battery that needs it in a single walk round the house.

1. Pick the day, and how long you want no more changes for: 1, 3 or 6 months.
2. **Make the list** shows what to take with you (batteries per type against your [stock](#battery-stock), and what to buy) and the devices grouped by area.
3. Pick the brand you are fitting for each battery type, if you keep a list of brands. It starts on the brand you used last.
4. Tap **Battery replaced** on each device as you go. It is recorded with today's date and that brand, and the battery comes out of stock, the same as from the device's page. **Undo** on the row removes the record and puts the battery back in stock. If the device is in Battery Notes too, the date set there stays.

**See where it is** under a device opens its [photo](Devices-and-History.md#photo-of-where-it-is), if it has one.

What is on the list:

- **To change:** the battery is low now, or its estimate ends before your next battery day. Each row says how much life changing it that day throws away.
- **Could wait:** the estimate ends before then, but more than a quarter of the battery's whole life would be thrown away. The whole life is the time since its last recorded change plus the estimate. Without a recorded change the level is used, and without a level anything with more than 60 days left waits. These are not in the totals.
- **Batteries that can't be judged:** no estimate, a level that can't be trusted, or the device is offline, which can mean the battery is empty.
- **Rechargeable devices** say **Charge**. **Charged** only ticks the row off; nothing is recorded, unless you pick [numbered cells](#numbered-rechargeable-cells) that went in.

Batteries expected to last, ones changed since their last reading and devices in storage or off duty are only counted at the bottom.

Shepherd doesn't save the day or the list. Each change is saved as you tick it, so if you close the page, make the list again and it shows what is left.

A battery ticked off with more than 30 days left on its estimate is marked as changed early in Shepherd's records, so it doesn't lower the average life of its brand or model. Changes you record anywhere else are not marked.

## Rechargeable devices

A device counts as rechargeable when its battery type starts with "Rechargeable" (for example **Rechargeable (built-in)**, one of the type suggestions, in any of the app's languages), from what you entered, Battery Notes or the built-in library.

The **Rechargeable** switch in the device's Battery card overrides that. Turn it on for a device that runs on rechargeable AA or AAA cells, or off for one typed rechargeable that you want back on the shopping list. Once you've set it by hand, **Automatic** under the switch goes back to deciding from the battery type.

Rechargeable devices that are due under the same rules as the shopping list appear in a **Needs charging** card on **Upkeep → Batteries**, with their level and how long they have left. The card is hidden when nothing needs charging. They're also left out of the weekly summary's battery line, the battery to-do list, the **Batteries due** sensor and what to buy in `get_batteries_due`. Their battery estimates work as before.

## Numbered rechargeable cells

If you use rechargeable AA, AAA or other loose cells, you can number them and let Shepherd keep track of each one: where it is, whether it is charged, how long it lasts and when it is worn out. Nothing of this shows until you add the first cell with **Settings → Batteries → Add cells**.

1. Write a number on each cell and add it with its size, and if you like its brand, capacity and purchase date. Cells that always go together can be one entry: set **Cells in it** to 2 or more and number the set. **How many to add** adds several at once, counting on from the number you typed.
2. For a cell that is in a device now, open the device's Battery card and choose **Cells at this change** beside its last battery change. No change recorded yet? Record one with **Battery replaced** and the date it went in.
3. From then on, **Battery replaced** asks which cells went in, for devices whose battery type fits one of your cells or isn't set. Picking them is optional. [Battery day](#battery-day) asks too.

The cells that were in the device go to **To charge**. Press **Charged** (or **All charged**) when they come off the charger and they are **Charged and ready**. The **Rechargeable cells** card on **Upkeep → Batteries** lists every cell; choose one for its history, to edit it, or to mark it.

- A battery change recorded without cells (from a phone alert, from Home Assistant, or detected) also takes the old cells out. The device's Battery card then offers **Say which** for the new ones. A second record within 3 days with no cells noted counts as the same change.
- A cell can only be in one device. If you pick one that is noted somewhere else, Shepherd asks before it moves it.
- Removing a battery change undoes it for the cells too: they are back where they were.
- **Take out** is for a cell you removed without putting another one in. A device that left the network keeps its cells until you take them out. If you forget a device, its cells go to **To charge** and keep what they did there.
- **Times charged** counts each time a cell went into a device, plus one while it waits charged. Enter what it had before you started under **Charges before you added it**.
- A device with numbered cells in it counts as [rechargeable](#rechargeable-devices), unless you set its switch yourself. Cells take nothing from the [battery stock](#battery-stock) and cost nothing under **Costs**. The brand of the change is the brand of the cells.
- There can be 200 cells or sets. The last 60 stays in a device are listed for each.

### Worn cells

A cell shows under **Worn out, better retired** when its last 2 times in a device were both under 70 % of what is usual. The card says what it was compared with, for example "Lasted 41 days, usually 90 days in Hall sensor". Usual is the middle value of, in this order:

1. the cell's own earlier times in that same device (at least 3);
2. cells like it in that same device (at least 3 times);
3. cells like it in your other devices of the same model (at least 4 times, in 2 or more devices).

Cells are alike when the size and the number in the set are the same and their capacities are within 10 % of each other. When the capacity isn't known for both, neither may have one and the brand must be the same.

- Only times that ended with a normal battery change count. If the old cells still had charge left, tick that when you record the change.
- When other cells did as badly in that device lately, the device is using more, and no cell is blamed. If no other cell was in it, the card says that it could be the device.
- Cells that aren't alike used together, and sets that are only partly numbered, aren't judged: another cell could have ended it. When the same two cells went in together each time, the card says either could be the weak one.

**Retire** takes a cell out of the lists you pick from. Its history stays, and **Use again** brings it back. **Remove** deletes it with its history.

## Battery stock

The **Batteries to buy** card also keeps count of the spare batteries you have. Each battery type has a row with **In stock**, **Needed** and what to buy: **Buy 3**, or **Enough** when your spares cover it. The card's subtitle sums it up, for example "Buy 2× CR2032, 4× AAA for the next 60 days", or "Your spares cover the next 60 days".

- Use the − and + buttons in **In stock** to change the count by one. The number changes as you tap; quick taps are saved together a moment after the last one.
- Tap the number itself to type the count, then press Enter (or tap away) to save it. Escape cancels.
- To add a type that isn't listed, type it under the table (for example `CR2450`), enter how many, and choose **Add**. Types are matched without regard to case, so `aaa` counts as `AAA`.
- Types you have in stock but don't need yet stay on the list, with nothing needed.
- **Unknown type** has no stock count.

When you record a battery change, the batteries come out of stock: as many as the device takes, never below zero. That happens for a change dated in the last 3 days, recorded in any of the ways [listed above](#replacement-records). A detected change waiting for **Confirm** takes nothing until you confirm it. If the same change is recorded twice within 3 days, for example by hand and then detected from the level jump, stock is only taken once. If you delete the replacement record, its batteries go back into stock.

The stock is kept in the app's data, so it's in the backup. With the integration, each item on the battery to-do list starts with how many are needed and how many are in stock.

Spare devices have their own list on **Upkeep → Models**. See [Spares](Replacing-a-Device.md#spares).

## Battery costs

**Upkeep → Costs** ([Advanced mode](Configuration.md#simple-and-advanced-mode)) counts what your batteries cost over the last 12 months and estimates the next 12, from the price per battery type you set in **Settings → Battery brands → Battery prices**. Battery changes logged within 3 days of each other, such as one detected and then ticked, count as one change, both for battery life and for the last-12-months count. Types without a price are counted but not costed.

### Electricity that devices measure themselves

A metering plug reports how much energy has passed through it (the `energy` value in Zigbee2MQTT, a running total in kWh). Shepherd keeps the last total of each day for 40 days and shows, in **Upkeep → Costs → Electricity**, what each of these devices uses in a year, worked out from the last 30 days.

- A figure shows once a device has 3 days of readings. Until then the row says how many days it has.
- If the total drops (the plug was reset or re-paired), the use across that drop is unknown. Shepherd leaves that stretch out and carries on counting after it.
- Set what one kWh costs you in **Settings → Battery brands → Electricity price** (the `energy_price` option) to see a cost a year. The currency mark is the one most of your device prices use. Shepherd does not read the price from Home Assistant's Energy dashboard.
- Mains devices without a meter get no figure: Shepherd does not guess their use. The card says how many there are.
- Only Zigbee2MQTT devices are measured this way.
