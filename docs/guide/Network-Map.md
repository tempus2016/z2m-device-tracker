# Network map

**Network → Map** draws each network from its latest routing scan: which router every battery device connects through, which routers can hear each other, and how strong each link is.

The **Network** tab also has [**Floor plan**](Floor-Plans.md), **Coordinator**, **Broker**, [**Radio**](#radio-channels), **Groups** and [**Bindings**](Bindings.md), and **Thread** when the [Matter network](Thread.md) is picked. See [Network tab sections](Health-Checks.md#network-tab-sections) for the coordinator, the broker and the groups.

Simple mode, which a new install starts in, shows only **Map** and **Floor plan** (and **Thread**). Choose **Advanced** at the top of the page, or **Switch to Advanced mode** in the **⋮** menu, to see the rest. Z-Wave, Wi-Fi, Bluetooth, Hue, deCONZ and picked devices have no map: their network has **Signal** and **Floor plan** instead.

## One map per network

Each network gets its own map: every Zigbee2MQTT base topic, a ZHA network and, with Matter on, the Matter network. With more than one network, the **Network** tab starts with a picker. **All networks** shows a card for each network with its devices, how many are online, its score and its problems. Pick one network to see its map. Your browser remembers the choice.

## Routing scans

A routing scan is what the map is drawn from. Where it comes from depends on the network.

**Zigbee2MQTT.** The app asks Zigbee2MQTT for its network map. That adds radio traffic for a few minutes, and can take several minutes on a large network, so by default it runs once a night at 03:00. Change the time, or turn the nightly scan off, in **Settings → Routing scan** (`networkmap_hour`). You can also start one with **Run routing scan** on the map, in the menu, or in Health's **Elsewhere** card. Only one scan runs at a time.

**ZHA.** The map comes from ZHA's own neighbour scans, which ZHA runs by itself every few hours. To start one yourself, turn on **Allow changes to ZHA** in **Settings → Sources**: the map then has **Run routing scan** for ZHA too. ZHA doesn't say when a scan is done, so the app waits until the link tables have stayed the same for a minute, and at least as long as your number of routers needs. A scan that hasn't settled within `networkmap_timeout_minutes` ends as failed and the last map stays. Until ZHA has scanned, the map says it's waiting for one.

**Matter.** With a recent Matter server (Home Assistant's Matter Server app 9 or newer), the app reads each device's role and, for Thread, the links between devices. Devices whose role is router, leader, routing end device or bridge are drawn as routers; the others as end devices. Border routers are drawn too, in the coordinator's colour, with a line to each Thread device that talks to them, so a network where every device connects straight to its border router still has a map. They show on the live map only, not in older scans or on the floor plan, because Shepherd doesn't track a border router as a device. Matter devices on Wi-Fi have no mesh links, so they don't show lines. Thread reports link quality from 0 to 3; the map shows it on the same 0-255 scale as Zigbee, so 3 shows as 255. With an older Matter server there's no Thread map. The routing scan doesn't apply to Matter: the Matter map comes from the Matter server by itself.

![The Matter map: two border routers in the middle, each with lines to the Thread devices that talk to it, coloured by link quality](../images/matter-map-border-routers.png)

ZHA and Matter are read every minute, but a new scan is only stored when the links have changed and settled (two reads in a row show the same links), or once a day so link quality stays current. A ZHA scan started from the app is always stored.

Sleepy battery devices often miss a scan. That's normal; the advice lists them so you can spot one that keeps missing.

The last 40 scans of each network are kept.

### Scan after a change

For Zigbee2MQTT, and for ZHA with **Allow changes to ZHA** on. The nightly scan can be most of a day behind the mesh. With **Scan after a change** on (**Settings → Routing scan**, on by default), the app also runs one scan by itself after:

- a device joins (with Zigbee2MQTT, when its interview is finished),
- a device is moved to another router with the **Move** action (Zigbee2MQTT only),
- a router goes offline or comes back,
- a device is removed.

The scan runs 30 minutes after the last of these, so the devices have time to settle and several changes close together cost one scan. It never waits longer than 60 minutes after the first change.

A scan adds radio traffic and wakes nothing up for free, so the app skips it when:

- a scan finished in the last 20 minutes, or one is running,
- pairing is open,
- 4 scans after a change already ran on that network in the last 24 hours,
- the nightly scan is off (**Schedule** set to **Off (manual only)**). With ZHA only there is no schedule, so this doesn't apply.

A skipped scan is not run later; the next change starts a new wait.

When the scan is done, the network's card on the map starts with a row such as **Scanned after Sim Plug Hall went offline**: *4 devices moved to another router, 1 has no route: Sim Motion Porch.* **Before and after** opens the [comparison](#comparing-scans) between that scan and the one before it. The row stays for three days, and the same line is in **Activity**. "Has no route" means the device had a parent in the scan before and has none now.

## The map's controls

Above each map:

- **Graph** and **Rooms** switch the layout. Your browser remembers the one you used last.
- On the graph, the zoom buttons (+ and −) and **Reset layout** sit beside **Options**. On a phone they sit on the map itself.
- **Play back** runs the map through past scans. See [Playing back past scans](#playing-back-past-scans).
- **Options** opens the less-used settings: **Showing** and **Compare with** (see [Comparing scans](#comparing-scans)), [**Names**](#names), and **All router links** on the graph or [**Links**](#rooms) on the Rooms layout. It opens by itself while an older scan or a comparison is shown.

The colour key is under the controls. On a phone, **How the map works** opens a short help text.

![The network map on a phone: the controls and legend above the graph, with the zoom buttons on the map itself](../images/map-phone.png)

### Names

**Names** under **Options** sets which device names are drawn, on both layouts:

- **All**: every device.
- **Routers only**: names on routers. Battery devices show as a dot.
- **Off**: no names, just the dots.

A device you select still shows its name, and so do the devices it links to (on the graph) or the devices on its route (on the Rooms layout). With a mouse, pointing at a device shows its name too. Your browser remembers the choice.

## Graph

![The network map as a graph: the coordinator, routers and battery devices, with lines coloured by link quality and advice below](../images/map.png)

- **Dots**: the coordinator, routers, battery devices, and devices that need attention, each in its own colour (see the legend).
- **Solid lines**: which router each battery device uses.
- **Dashed lines**: links between routers. By default only the strongest are drawn; **All router links** under **Options** shows every one.
- **Line colour**: link quality (LQI): **Strong**, **Fair** or **Weak**. Higher is better; up to 255.

Drag dots to rearrange them, drag the background to pan, and scroll to zoom. On a phone, pinch with two fingers to zoom. **Reset layout** puts everything back. Click a dot to see that device's links, or **Open details** to open the device.

The map spreads big networks out to fit the space, and zooms to fit the whole network when it first opens.

### Showing one group

![The graph with the Needs attention legend group selected: those devices stand out and the rest of the mesh is faded](../images/map-filter.png)

The legend groups are buttons: **Coordinator**, **Router**, **Battery device** and **Needs attention**. Each shows how many devices it has. Click one to show only that group. The devices they connect to stay on the map, faded, so you can still see where each one fits. The rest nearly disappear.

Click more groups to add them, or click a selected group again to drop it. **Show all** goes back to the whole map. Your browser remembers the groups you chose.

Each device is in exactly one group, matching its dot colour. A router or battery device that is offline, unidentified or has a warning counts as **Needs attention**.

The filter only applies to the graph.

## Rooms

![The Rooms layout: devices grouped by area, the weak link in the garage drawn, and the three best places to add a router marked](../images/map-rooms.png)

Devices are grouped by Home Assistant floor, top floor first, then by area. Areas without a floor are under **Other areas**, and devices without an area are under **Devices without an area**. If you don't use floors in Home Assistant, all the areas are listed together.

- **Solid lines** run from each battery device to the router it uses in the scan.
- **Dashed lines** run from each router to its strongest link towards the coordinator. With **Links** on **All**, the legend calls this **Likely route**: the scan doesn't give a router's route, so the tracker works it out.
- **Line colour** is link quality, as on the graph. Each dot is also coloured by its own link quality, and routers have bigger dots.
- An area where every link is weak (LQI below 50) is flagged, with the router they all go through when there's only one.

**Links** under **Options** sets which lines are drawn:

- **Problems** (the default): only weak links and links to a router on another floor. This keeps a big network readable.
- **All**: every line.
- **Off**: no lines.

Point at a room to see the links leaving it; the rest of the plan fades. Select a device to highlight its route to the coordinator and see the same details as on the graph. Devices that weren't in the scan show without a line. Your browser remembers the **Links** choice.

Set areas on your devices, and floors on your areas, in Home Assistant to get the most out of it. A device's new area shows within a few seconds of changing it in Home Assistant. A change to an area's floor shows after you reload the Shepherd page.

## Advice

Under each map, the tracker suggests fixes based on the latest scan. Problems come first:

| Advice | What it means |
| --- | --- |
| **Weak link, better router nearby** | A battery device connects with LQI below 60, but another router hears it much better. Power-cycle the device, or press its button a few times near the stronger router. |
| **Weak link, router in the same room** | A battery device has a weak link and there's a router in its area. **Move** opens the [move assistant](Pairing-and-Moving-Devices.md) with that router chosen. |
| **Weak link, no router in the room** | Add a mains-powered Zigbee plug or switch nearby, then move the device to it. |
| **Router with only weak links** | A router's best link to the rest of the mesh is below 50. Everything that routes through it suffers too. Move it closer, or add a router in between. |
| **Overloaded router** | A router carries more than 10 battery devices directly (12 for the coordinator). A router or two nearby spreads the load. |
| **Thread router full** | On the Matter map, a Thread router has 10 or more end devices connected to it, the most many Thread routers take, so a new or moving device nearby may find no room. Another Thread router nearby gives them somewhere else to connect. |
| **Room without a router** | An area has two or more battery devices and no router. A smart plug in that room gives them a closer connection. |
| **Single point of failure** | A router is the only path to the coordinator for other routers. If it loses power, they have to find another way in. A router placed between them and the rest of the mesh gives a second path. Also a [health check](Health-Checks.md#single-point-of-failure). |
| **Missing from the scan** | Active devices that weren't in the scan. |

When nothing needs fixing, it says so. Advice that mentions a room uses the device's area in Home Assistant, so set areas on your devices to get the most out of it.

## End devices per router

A router keeps the end devices (mostly battery devices) that connect through it in a list of a fixed size. When the list is full, it turns new devices away, and pairing near it fails or lands on a router further off. **End devices per router**, under the advice, lists the six fullest routers of a network with how many end devices each one carries.

- The count is the middle value of the last 3 routing scans, so one odd scan doesn't change it. It counts the devices Shepherd knows. The router's own list can also hold old entries that no scan shows.
- **The limit is a guide, not a measurement.** No network reports how many devices a router takes, and it differs per model. Shepherd starts from 20 for a Zigbee router, 32 for a Zigbee coordinator and 10 on Thread (OpenThread's default). If you know the real number, open the router and set **Most end devices** under **Limits for this device**.
- A router that already holds more than the guide clearly takes more, so it isn't marked as full. Set your own limit to have it watched.
- **Nearly full** starts at 90 % of the limit, **Full** at the limit.
- **Filling up** is a forecast: the count has grown by at least 3, was still growing in the newer half of the scans, is at least half of the limit, and reaches the limit within 30 days at the same pace. It needs scans on 5 different days, spread over at least a week. The nightly scan gives you that.
- A scan that saw far fewer end devices than usual is left out: some routers didn't answer.

These raise the info check **Router filling up**. It doesn't notify unless you choose that in **Settings → Checks**. The cure is another router nearby; see [Where to add a router](#where-to-add-a-router). End devices choose their own router, so new ones move there by themselves or when you pair them again.

## Failed deliveries by router

Under the advice of a Zigbee2MQTT network, **Failed deliveries by router** lists the routers that lost the most messages in the last 7 days, worst first. Each line gives the router, how many deliveries failed and how many devices are behind it in the latest routing scan. The top router gets **Worst** once it has 10 or more failures; a router with fewer than 5 gets **Fine**. Select a name to open that device.

Where the numbers come from:

- Shepherd reads Zigbee2MQTT's own log, which Zigbee2MQTT publishes on the MQTT topic `<base topic>/bridge/logging`. It counts the error and warning lines that say a message could not be delivered: no reply from the next radio (`MAC no ack`, `Delivery failed`), no route (`No network route`) or a busy channel.
- The log names the device a message was for, not the router that lost it. Shepherd puts each failure on the router that device was behind in the latest routing scan. If the device has changed router since that scan, the failure lands on the old one, so a fresh scan keeps the list honest.
- When no route is known (no scan yet, or the device is a router talking to the mesh directly), the failure is listed against the device itself and the line says **Route not known**.
- Plain timeouts are left out, because a sleeping battery device times out with no router at fault. So are failures for a device that Zigbee2MQTT already reports as offline.

If the list says no log lines have reached Shepherd, set `advanced.log_level` to `info` or `warning` in Zigbee2MQTT's settings and restart Zigbee2MQTT. With the level at `error` the list still works, but leaves out failures Zigbee2MQTT only logs as warnings, and it tells you so.

A router with many failures and several devices behind it is worth a look: move it, give it a neighbour, or check what sits next to it (a Wi-Fi access point or a USB 3 device are common causes). The counts are kept per day for 7 days. They are also in the app's data (`router_failures`), per network. ZHA, Matter and the other networks have no such log, so they have no list.

## What if a router goes

![What if it goes: the router taken away in grey, two routers with no other path, and the battery devices that will look for a new parent](../images/router-what-if.png)

Select a router on the map, or open the router itself, and choose **What if it goes?**. The tracker works out from the latest routing scan what would happen if that router lost power:

- **Likely move**: each device that connects through it, or whose own router would be cut off too, with the router it would most likely move to and that link's LQI.
- **No other router in range**: devices that have no other router they can hear. These would drop off until the router comes back.
- **Will look for a new parent**: battery devices that connect through it. They don't answer the routing scan, so it can't show which other routers they hear. They pick the strongest one in range.

The map marks the router taken away, the devices that move, their likely new routers and the devices with no other router. **Clear** goes back to the normal map.

The mesh picks its own routes, so this is the likely outcome, not a promise. Sleepy battery devices that weren't in the scan aren't counted. What if only works on the latest scan, not one picked in **Showing**.

## Can I do without this router

**What if it goes?** works from one scan. To know for sure, unplug the router for a day and let Shepherd watch the rest. Open the router (or select it on the map) and choose **Can I do without it?**. It works with Zigbee2MQTT and ZHA, for one router per network at a time.

![Can I do without this router: the steps of the test, what to expect from the last scan and how the network is now, with Start test](../images/do-without.png)

1. **Start test.** Shepherd shows what the last scan expects and notes how every other device is doing.
2. **Unplug the router yourself.** Shepherd notices when it goes offline. That can take 10 to 15 minutes, so you can also choose **I've unplugged it**. If availability isn't tracked for the router, you have to. A test that isn't started this way within 24 hours is dropped.
3. **Leave it for 24 hours.** The window shows what was seen so far. You can close it, and a restart of the app doesn't end the test.

The result is one of these:

| Result | What it means |
|---|---|
| Fine without it | Every device was heard from, and none did clearly worse than on ordinary days. |
| Fine so far, some not heard yet | The devices that were heard from are fine. Battery devices can sleep for hours, so the ones listed aren't known yet. |
| Devices got worse | They dropped out more often than on any day of the week before, or their signal is clearly lower than in the same hours of earlier days. |
| Devices were lost | They are offline, or silent for longer than they normally are. |
| Too short for an answer | Nothing went wrong, but Shepherd listened for less than about a full day. |

A few devices have a poor signal on any day. Lower signals only count when there are more of them than on the worst of the days before. Even then, something else that changed on the same day can be the cause.

During the test the router's own alerts for being offline or silent are off. They come back when the test ends, also after you stop it, and mutes you set yourself stay as they are. Alerts for all other devices stay on. If the router comes back online, the test ends and says so.

Shepherd never removes the router or changes anything in Zigbee2MQTT or ZHA. If the router is still unplugged when the test ends, its Offline alert returns: plug it back in, or remove it from the network yourself.

## Walk test

Carry one device round your home with your phone and see where the network hears it well. Open **Walk test** in the **⋮** menu, or on the page of the device you want to carry. It works with Zigbee2MQTT devices.

1. **Choose a device.** A plug on an extension lead is best. A battery sensor or a button works too. Locks, covers, alarms, and smoke, gas, CO and leak detectors aren't offered, and neither is a device Zigbee2MQTT has no definition for.
2. **Go to a room and tap it.** The rooms are your Home Assistant areas. You can also type a name. Only readings from after the tap count, so the last one from the room before can't end up in this one.
3. **Wait for the result, then go on.** Tapping a room again measures it again and replaces its result.
4. **Finish** shows the rooms from best to worst. The last 10 walks are kept. Open one and choose **Compare with** to put two side by side, for example before and after you added a router.

| Result | What it means |
|---|---|
| Good | The device answered, or was heard, and its signal isn't under your weak signal limit. |
| Weak | Two or more answers went missing, or the signal is under the limit. |
| No answer | Nothing was heard from the device in that room. |

**Where the readings come from**

- **A mains device is asked.** Shepherd sends it the same harmless read as [Ping](Devices-and-History.md#ping), one at a time with at least 4 seconds between them, and stops after five. It only asks while a room is being measured and the window is open. Ping needs Zigbee2MQTT 2.7 or newer. The answer brings a new signal reading unless `last_seen` is off in Zigbee2MQTT. A device with a long `debounce` or `throttle` in Zigbee2MQTT shows its reading late.
- **A battery device is never asked.** It sleeps, and is only heard when it sends something. Press its button, or make the sensor react, until three readings have arrived. If nothing arrives, choose **I pressed it and nothing arrives**.

**What a result can't tell you**

- The signal is that of the last hop into the coordinator. When the device goes through a router, the number is that router's signal, not the device's own. Whether the device answers says more.
- A Zigbee device often keeps the router it had while you carry it. A poor result can mean that it hasn't switched yet, and a good one that it still has a good router from before. Restart the device in the room and tap the room again before you decide. The window shows the route from the last [routing scan](#routing-scans) and says when it changed. Without a new scan it can't notice a change.
- A device you plug in again needs a moment to rejoin. Silence before its first answer isn't held against the room, and "No answer" takes at least 75 seconds.

**While you walk**

- The device's own offline and silent alerts wait while you carry it and for 15 minutes after the walk, and its dropouts and readings stay out of its history. Mutes you set yourself aren't touched. A device marked [critical](Alerts-and-Notifications.md) keeps its alerts.
- The screen stays on if your browser allows it, which needs Home Assistant to be opened over `https`. If the phone locks, the questions stop. Open it again and the walk goes on. After more than 45 seconds away, tap the room again, as you may have moved.
- A walk ends by itself after 2 hours, or 30 minutes after the window was last open. What was measured is kept.

## Where to add a router

Under the advice, **Where to add a router** ranks your Home Assistant areas by how much an extra router would help, and flags the top 3 on the Rooms layout. Each line names the area, what counts against it and what to do, for example "Hallway: 2 with no backup route, 1 weak device → add a plug-in router here". An area that has routers already gets "move one closer to them, or add another" instead.

An area scores on:

- devices with no backup route (these count most);
- devices with a weak link;
- devices that keep changing router over the last 7 days;
- devices dropping out in the last 24 hours.

Devices with problems but no area in Home Assistant aren't counted; the list says how many. If no area stands out, it says so.

## Your own floor image

**Network → Floor plan** shows your devices on an image of your home, coloured by signal, health or battery, with a slider that replays the last 30 days. See [Floor plans](Floor-Plans.md).

## Comparing scans

Once there's more than one scan, **Options** has **Showing** and **Compare with**:

- **Showing** picks which scan to draw. Advice is always for the latest scan.
- **Compare with** lists what changed since an earlier scan: devices that moved to a different router, and links whose LQI went up or down by 25 or more. The map marks them as **Changed router**, **Stronger** or **Weaker**.

Use it to check a change worked. For example: add a smart plug, wait for the next nightly scan (or run one), then compare with the scan before.

## Playing back past scans

**Play back**, above the map, plays the map through every scan Shepherd still has, oldest to newest. It works for each network with a map and needs at least 2 scans.

![Play back on the graph: a colour key for new, old and lost routes, and a dashed red ring round a device that was not found in this scan](../images/playback.png)

- **Play** runs through the scans, and starts again from the oldest when you are at the latest. Pick the pace under **Speed**. It pauses when you move to another tab or hide the page.
- The arrows go one scan back or forward. The slider jumps to any scan. All of them work from the keyboard.
- The dots stay where they are while the lines change, so you can follow one device. You can still drag a dot, zoom, or select a device to see which router it used in the scan on screen.

Below the slider is what changed since the scan before, also marked on the map:

| Change | On the map |
|---|---|
| A device moved to another router | Thick blue line to the new router, dotted blue line to the old one |
| New or clearly stronger link between two routers | Thick green line |
| Link between two routers gone or clearly weaker | Dashed red line |
| Device new in the scans, or found again | Green ring |
| Device not found in this scan | Dashed red ring, for that one scan |

Good to know:

- **Not found in this scan** doesn't mean the device left. Sleepy battery devices often miss a scan.
- A scan keeps only the strongest few links of each router. A link that made way for one about as strong isn't listed as lost.
- Advice under the map is always for the latest scan.
- Playback has the graph to itself: it closes an older scan, a comparison or a what-if, and switches from **Rooms** to **Graph**.
- Devices are drawn only while Shepherd still knows them. One you have forgotten shows in the list by its address, without a dot. Border routers that aren't tracked devices aren't part of the scans.
- The last 40 scans are kept: about 40 days of nightly scans, less with scans after a change.

## Radio channels

![Network → Radio: the Zigbee channel on the 2.4 GHz band, the Wi-Fi channels box, link quality by hour with an evening dip, and Plan a channel change](../images/radio.png)

**Network → Radio** shows each network's Zigbee channel against the 2.4 GHz Wi-Fi channels you've entered under **Your 2.4 GHz Wi-Fi channels**, on the same card or in **Settings → Routing scan**. It is there in Advanced mode. Your router's Wi-Fi settings show which channel it uses. Below the drawing it lists each network's channel, the Wi-Fi channels in use and the Zigbee channels that are clear of them.

It warns when:

- a Zigbee channel overlaps a Wi-Fi channel. The easiest fix is usually moving the Wi-Fi to the channel it suggests (1, 6 or 11), because changing the Zigbee channel can mean pairing some devices again. This also shows on the Health tab as [Zigbee channel overlaps Wi-Fi](Health-Checks.md#zigbee-channel-overlaps-wi-fi);
- a Zigbee channel's edge touches a Wi-Fi channel. Usually fine, but busy Wi-Fi can cause the odd drop;
- two of your Zigbee networks share a channel. That only matters if they're in range of each other and one has dropouts. It suggests a clearer channel.

Without Wi-Fi channels entered, only the last check runs.

Once a network has a week of link quality from at least 3 devices, the page also shows its average link quality by hour over the last 7 days. That's where a [daily signal dip](Health-Checks.md#daily-signal-dip) shows up.

The radio view works for ZHA networks too. See [ZHA and Matter](ZHA-and-Matter.md).

## Interference log

**Network → Radio → Interference log** answers "did that do anything to my Zigbee signal?". Choose **Mark something**, give it a name such as *Microwave on* or *New access point*, and say which kind it is:

- **It lasts a while**: something that starts and stops. Leave **End** empty while it is going, and choose **It has ended** later. You can also enter a start and an end in the past.
- **A change that stays**: something new from then on. The first result comes after one whole day, the final one after a week.

The Radio page is part of Advanced mode. The log works for Zigbee2MQTT and ZHA networks, and each network gets its own result.

Each device is compared with itself, and the result is the typical (median) change over the network. **Details** shows it with the number of devices at least 10 points lower or higher, the drop-outs and the most affected devices. What a mark is compared with depends on its length:

| Mark | Compared with | Needs |
|---|---|---|
| Up to 3 hours | The time just before it, by the minute | Readings from the last 12 hours, since Shepherd last started. Minute readings are not saved. |
| Up to 48 hours, or a short one without minute readings | The same hours on earlier days | At least one whole clock hour, in the last 14 days |
| Longer, or a change that stays | The week before, by whole days (UTC) | At least one whole day after it. It can start up to 60 days ago. |

So mark something short, like a microwave, on the day itself. A battery sensor that reports once an hour says nothing about ten minutes: with fewer than 3 devices heard in that time, the log says it can't be judged.

**Clear or not.** Signal always moves a little. Shepherd makes the same comparison at 4 to 12 ordinary moments, leaving out the other periods you marked. A result is only called clear when the change is at least 5 points and more than 1.5 times the largest ordinary one. Otherwise it says **No clear effect**. That can still happen by chance, and a clear result shows that the signal changed at that time, not what caused it. Mark the same thing again under the same name: **Marked more than once** then says how often the signal was clearly lower, such as 4 of 5 times. If you never mark something that happens at the same time every day, it is part of the ordinary signal and can't be seen.

A finished mark keeps its result after the readings behind it are gone. Marks are shaded in the link quality chart on a device's **Trends**. The log holds 60 marks, is included in backups, and each mark can be deleted.

## Zigbee channel and Wi-Fi

Zigbee channels 11 to 26 and Wi-Fi channels 1 to 13 share the 2.4 GHz band.

- A Zigbee channel is about 2 MHz wide. Channel 11 sits at 2405 MHz and each channel after it is 5 MHz higher, up to 2480 MHz for channel 26.
- A Wi-Fi channel is 22 MHz wide. Channel 1 is centred on 2412 MHz, so it covers 2401 to 2423 MHz. Each channel after it is 5 MHz higher.

Shepherd counts a Zigbee channel as overlapping when its centre falls inside a Wi-Fi channel's 22 MHz. With Wi-Fi on 1, 6 and 11, Zigbee 15, 20, 25 and 26 are clear. 15 and 20 sit right at the edge of Wi-Fi 6 and 11, so 25 and 26 are the safest. Some older Zigbee devices don't support channel 26.

Shepherd doesn't read your Wi-Fi channels from your router. Enter them under **Your 2.4 GHz Wi-Fi channels** on **Network → Radio** or in **Settings → Routing scan**. Your router's wireless settings show them. With mesh Wi-Fi, enter the channel of every access point.

### Before you change anything

An overlap is common and often harmless. Only change a channel if devices drop out or the [daily signal dip](Health-Checks.md#daily-signal-dip) check fires.

Moving your Wi-Fi is usually easier: pick 1, 6 or 11 in the router's settings, away from your Zigbee channel. Nothing on Zigbee needs to change.

Moving Zigbee affects every device on the network, and some may need pairing again. Do it when you have time to walk round the house. **Plan a channel change** on **Network → Radio** helps with that: see [Changing the channel or the coordinator](#changing-the-channel-or-the-coordinator).

### Changing the channel in Zigbee2MQTT

1. Take a backup of the Zigbee2MQTT data folder.
2. Check your adapter. [Zigbee2MQTT's documentation](https://www.zigbee2mqtt.io/guide/configuration/zigbee-network.html#changing-the-zigbee-channel) says a channel change is only supported with `zstack` and `ember` adapters, and that some devices can't follow one.
3. In Zigbee2MQTT, open **Settings → Advanced** and set **ZigBee channel** to the new channel, or set `advanced.channel` in `configuration.yaml`.
4. Restart Zigbee2MQTT. It tells the devices about the new channel while it starts. Battery devices that are asleep follow the next time they wake, so press a button on them or trigger them. Pair a device again when it still doesn't respond some minutes after that.

### Changing the channel in ZHA

1. In Home Assistant, go to **Settings → Connectivity → Zigbee** and select **Network information**.
2. Select the pencil next to the channel, choose the new one and confirm. ZHA tells the devices to move.
3. Give it time: it can take up to an hour. Turning a device's power off and on speeds it up. Pair any that didn't follow again.

After the change, **Network → Radio** shows the new channel once Zigbee2MQTT or ZHA reports it, and the check clears by itself.

## Changing the channel or the coordinator

Shepherd can follow your devices through both, on Zigbee2MQTT and ZHA. It changes nothing itself: you make the change.

- A new channel: **Network → Radio → Plan a channel change**.
- A new adapter: **Network → Coordinator → Swap the coordinator**.

Both pages are part of Advanced mode.

![Change the Zigbee channel: the clear channels, the state of the coordinator backup, devices to keep an eye on and devices that follow when they wake up](../images/channel-change.png)

**Before.** The window shows what to check first:

- the coordinator backup, judged like the [Coordinator backup](Health-Checks.md#coordinator-backup) check;
- for a channel: whether your adapter supports the change, and which of the recommended channels (11, 15, 20 and 25) are clear of your Wi-Fi and your other Zigbee networks;
- for a new adapter: pick its kind to see whether your devices can stay paired;
- **Devices to keep an eye on**, each with the reason: offline or silent already, a weak signal, dropping out often this week, or trouble after an earlier change you followed here (that device, or another of the same model). Shepherd only names what it has seen on your network, so a device that isn't listed can still stay behind;
- **Devices that follow when they wake up**: battery devices, with the longest silence they are known for.

| From → to, in Zigbee2MQTT | Devices stay paired? |
|---|---|
| `zstack` → `zstack`, `ember` → `ember` | Yes |
| CC2531 or CC2530 with Z-Stack 1.2 → newer `zstack` | No |
| `zstack` ↔ `ember` | Perhaps. Zigbee2MQTT doesn't officially support it |
| Anything else | No |

This table follows [Zigbee2MQTT's documentation](https://www.zigbee2mqtt.io/guide/faq/#what-does-and-does-not-require-re-pairing-of-all-devices). ZHA can move a network between Silicon Labs, Texas Instruments and ConBee or RaspBee adapters.

![Swap the coordinator: a list to pick the new adapter from, the backup check and the devices to keep an eye on](../images/swap-coordinator.png)

**The change.** Choose **I'm ready to change it**. Shepherd notes how every device is and shows the steps. It notices a new channel, or a coordinator with another type, address or port, by itself. If your new adapter looks the same as the old one, choose **The new one is running**. If nothing changes within 24 hours, it is dropped.

**After.** Each device is one of these:

| | What it means |
|---|---|
| Back | A message from it since the change, or Zigbee2MQTT still reaches it. |
| Not heard yet | Its time isn't over. A battery device gets the longest silence Shepherd has learned for it, and at least an hour. One without a regular rhythm, such as a button, has no limit: trigger it to know. |
| Probably need pairing again | It left the network, is gone from the device list, or was silent for longer than its time. Wake it or restart it first, wait a few minutes, then pair it again. |
| Offline or silent before the change already | The change isn't the cause. |

It stops by itself when every device is back, and after 7 days at the latest. A restart of the app doesn't end it, and time in which Shepherd or the network was down is added for every device. The last 10 results per network are kept.

For the first 70 minutes after the change, alerts about devices being offline or silent stay off. Critical devices, and devices that were off before, keep theirs. Mutes you set yourself stay as they are.

With Zigbee2MQTT's `last_seen` setting off, a message it repeats from its memory can look new, so a device may be counted as back too early. The window says so.

An [unplug test](#can-i-do-without-this-router) and a change can't run on the same network at the same time.
