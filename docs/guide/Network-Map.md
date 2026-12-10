# Network map

**Network → Map** draws each network from its latest routing scan: which router every battery device connects through, which routers can hear each other, and how strong each link is.

The **Network** tab also has **Coordinator**, **Broker**, **Radio** and **Groups**. See [Health checks](Health-Checks.md) for those, and [Radio channels](#radio-channels) below.

## One map per network

Each network gets its own map: every Zigbee2MQTT base topic, a ZHA network and, with Matter on, the Matter network. With more than one network, the **Network** tab starts with a picker. **All networks** shows a card for each network and every map one under the other. Pick one network to see only its map. Your browser remembers the choice.

## Routing scans

A routing scan is what the map is drawn from. Where it comes from depends on the network.

**Zigbee2MQTT.** The app asks Zigbee2MQTT for its network map. That adds radio traffic for a few minutes, and can take several minutes on a large network, so by default it runs once a night at 03:00. Change the time, or turn the nightly scan off, in **Settings → Routing scan** (`networkmap_hour`). You can also start one with **Run routing scan** on the map, in the menu, or in Health's **Elsewhere** card. Only one scan runs at a time.

**ZHA.** The map comes from ZHA's own neighbour scans, which ZHA runs by itself every few hours. The app has no scan button for ZHA. Until ZHA has scanned, the map says it's waiting for one.

**Matter.** With a recent Matter server (Home Assistant's Matter Server app 9 or newer), the app reads each device's role and, for Thread, the links between devices. Devices whose role is router, leader, routing end device or bridge are drawn as routers; the others as end devices. Matter devices on Wi-Fi have no mesh links, so they don't show lines. With an older Matter server there's no Thread map.

ZHA and Matter are read every minute, but a new scan is only stored when the links have changed and settled (two reads in a row show the same links), or once a day so link quality stays current.

Sleepy battery devices often miss a scan. That's normal; the advice lists them so you can spot one that keeps missing.

The last 40 scans of each network are kept.

## The map's controls

Above each map:

- **Graph** and **Rooms** switch the layout. Your browser remembers the one you used last.
- On the graph, the zoom buttons (+ and −) and **Reset layout** sit beside **Options**. On a phone they sit on the map itself.
- **Options** opens the less-used settings: **Showing** and **Compare with** (see [Comparing scans](#comparing-scans)), [**Names**](#names), and **All router links** on the graph or [**Links**](#rooms) on the Rooms layout. It opens by itself while an older scan or a comparison is shown.

The colour key is under the controls. On a phone, **How the map works** opens a short help text.

### Names

**Names** under **Options** sets which device names are drawn, on both layouts:

- **All**: every device.
- **Routers only**: names on routers. Battery devices show as a dot.
- **Off**: no names, just the dots.

A device you select still shows its name, and so do the devices it links to (on the graph) or the devices on its route (on the Rooms layout). With a mouse, pointing at a device shows its name too. Your browser remembers the choice.

## Graph

![The network map with routers, battery devices, link quality and advice](../images/map.png)

- **Dots**: the coordinator, routers, battery devices, and devices that need attention, each in its own colour (see the legend).
- **Solid lines**: which router each battery device uses.
- **Dashed lines**: links between routers. By default only the strongest are drawn; **All router links** under **Options** shows every one.
- **Line colour**: link quality (LQI): **Strong**, **Fair** or **Weak**. Higher is better; up to 255.

Drag dots to rearrange them, drag the background to pan, and scroll to zoom. On a phone, pinch with two fingers to zoom. **Reset layout** puts everything back. Click a dot to see that device's links, or **Open details** to open the device.

The map spreads big networks out to fit the space, and zooms to fit the whole network when it first opens.

### Showing one group

![The graph with the Needs attention legend group selected: those devices stand out and the rest of the mesh is faded](../images/map-filter.png)

The legend groups are buttons: **Coordinator**, **Router**, **Battery device** and **Needs attention**. Each shows how many devices it has. Click one to show only that group. The devices they connect to stay on the map, faded, so you can still see where each one fits. The rest are hidden.

Click more groups to add them, or click a selected group again to drop it. **Show all** goes back to the whole map. Your browser remembers the groups you chose.

Each device is in exactly one group, matching its dot colour. A router or battery device that is offline, unidentified or has a warning counts as **Needs attention**.

The filter only applies to the graph.

## Rooms

![The Rooms layout: devices grouped by floor and area, with lines to their routers and a weak area flagged](../images/floor-plan.png)

Devices are grouped by Home Assistant floor, top floor first, then by area. Areas without a floor are under **Other areas**, and devices without an area are under **Devices without an area**. If you don't use floors in Home Assistant, all the areas are listed together.

- **Solid lines** run from each battery device to the router it uses in the scan.
- **Dashed lines** run from each router to its strongest link towards the coordinator. The legend calls this **Likely route**: the scan doesn't give a router's route, so the tracker works it out.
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
| **Room without a router** | An area has two or more battery devices and no router. A smart plug in that room gives them a closer connection. |
| **Single point of failure** | A router is the only path to the coordinator for other routers. If it loses power, they have to find another way in. A router placed between them and the rest of the mesh gives a second path. Also a [health check](Health-Checks.md#single-point-of-failure). |
| **Missing from the scan** | Active devices that weren't in the scan. |

When nothing needs fixing, it says so. Advice that mentions a room uses the device's area in Home Assistant, so set areas on your devices to get the most out of it.

## What if a router goes

![What if it goes: the router taken away, the devices that would move and their likely new routers](../images/router-what-if.png)

Select a router on the map, or open the router itself, and choose **What if it goes?**. The tracker works out from the latest routing scan what would happen if that router lost power:

- **Likely move**: each device that connects through it, or whose own router would be cut off too, with the router it would most likely move to and that link's LQI.
- **No other router in range**: devices that have no other router they can hear. These would drop off until the router comes back.
- **Will look for a new parent**: battery devices that connect through it. They don't answer the routing scan, so it can't show which other routers they hear. They pick the strongest one in range.

The map marks the router taken away, the devices that move, their likely new routers and the devices with no other router. **Clear** goes back to the normal map.

The mesh picks its own routes, so this is the likely outcome, not a promise. Sleepy battery devices that weren't in the scan aren't counted. What if only works on the latest scan, not one picked in **Showing**.

## Where to add a router

Under the advice, **Where to add a router** ranks your Home Assistant areas by how much an extra router would help, and flags the top 3 on the Rooms layout. Each line names the area, what counts against it and what to do, for example "Hallway: 2 with no backup route, 1 weak device → add a plug-in router here". An area that has routers already gets "move one closer to them, or add another" instead.

An area scores on:

- devices with no backup route (these count most);
- devices with a weak link;
- devices that keep changing router over the last 7 days;
- devices dropping out in the last 24 hours.

Devices with problems but no area in Home Assistant aren't counted; the list says how many. If no area stands out, it says so.

## Your own floor image

**Network → Floor plan** shows your devices on an image of your home: a drawing, a photo of a plan or a screenshot. The map's Rooms layout above groups devices by Home Assistant area; this view shows where each one really sits, so a weak corner is easy to see.

Setting it up is a one-off job:

1. Choose **Add a floor**, give the floor a name and pick its image (PNG, JPEG or WebP, 5 MB at most). You can have up to 10 floors and switch between them with the **Floor** chips.
2. The view opens in **Move devices** mode with every device in the **Not placed** list. Drag a device onto the image, or tap it and then tap its spot. Drag a dot to move it. On a touch screen use tap, then tap, for devices in the list.
3. Choose **Done**.

With the keyboard: **Enter** on a device in the list puts it in the middle of the image, the arrow keys move it (hold **Shift** for bigger steps) and **Delete** takes it off the plan.

Devices from every source can be placed: Zigbee2MQTT, ZHA, Matter and Wi-Fi. A device sits on one floor. Positions are stored relative to the image, so they hold on any screen size.

The shape of a dot is its role: a star for the coordinator, a diamond for a router, a circle for an end device. **Colour by** picks what the colour means:

- **Signal**: link quality for Zigbee devices (weak below 50, fair below 100) and signal strength for Wi-Fi devices (weak below -75 dBm, fair below -67 dBm).
- **Health**: green with no open problem, amber with a warning, red with a serious one.
- **Battery**: red at or below the device's low-battery level, amber up to 20 points above it.

An offline device is grey in every mode. Colour is never the only sign: a dot that isn't fine shows its value next to its name, and every dot's tooltip gives the name, role, area and value. Tap a dot to open the device.

**Weak spots** lists the Home Assistant areas with placed devices on this floor whose average signal is weak or fair, or that have offline devices, worst first. An offline device's last reading doesn't count towards the average. When [Where to add a router](#where-to-add-a-router) has advice for one of those areas, it is shown under it.

### Going back in time

The slider under the plan replays the last 30 days, so you can see whether a new router fixed a weak spot. Drag it to a day, or press **Play** to step through the days one by one; it stops at today. **Today** goes back to the live view.

On a past day the dots take that day's colours:

- **Signal**: the day's average link quality (or Wi-Fi and Z-Wave signal in dBm).
- **Battery**: the last battery level that day.
- **Health**: only whether the device was online. A device offline at the end of the day is grey, and one that dropped off for a while is amber. The other health checks keep no day-by-day history.

A device that joined later is grey with "Not on the network yet". Devices found when Shepherd was first installed count as there from the start.

**Weak spots** then shows each area with trouble on that day next to the same area today, for example "Kitchen on 23 Nov: Average LQI 48 · 2 weak" and "Kitchen today: Average LQI 112 · 0 weak (router Sim Plug Kitchen added 25 Nov)". A router placed in the area that joined after the picked day is named there. Days run midnight to midnight UTC, like the device charts' daily values.

Moving devices is off while a past day is shown.

In **Move devices** mode you can also rename the floor, replace its image (the positions stay) or delete it. Deleting a floor deletes its image and the positions on it; the devices and their history stay.

A device you replace with **Replace device** hands its spot to the new one. A device you forget leaves the plan.

The images are kept in the app's data folder and go into the [backup file](Backup-and-Data.md) with the floors and positions, up to about 15 MB of images in total. A floor whose image didn't fit keeps its name and positions and asks for the image again after a restore.

## Comparing scans

Once there's more than one scan, **Options** has **Showing** and **Compare with**:

- **Showing** picks which scan to draw. Advice is always for the latest scan.
- **Compare with** lists what changed since an earlier scan: devices that moved to a different router, and links whose LQI went up or down by 25 or more. The map marks them as **Changed router**, **Stronger** or **Weaker**.

Use it to check a change worked. For example: add a smart plug, wait for the next nightly scan (or run one), then compare with the scan before.

## Radio channels

![Zigbee channels drawn against Wi-Fi channels 1 and 6, with a warning for the channel beside Wi-Fi](../images/radio.png)

**Network → Radio** shows each network's Zigbee channel against the 2.4 GHz Wi-Fi channels you've entered under **Your 2.4 GHz Wi-Fi channels**, on the same card or in **Settings → Routing scan**. Your router's Wi-Fi settings show which channel it uses. Below the drawing it lists each network's channel, the Wi-Fi channels in use and the Zigbee channels that are clear of them.

It warns when:

- a Zigbee channel overlaps a Wi-Fi channel. The easiest fix is usually moving the Wi-Fi to the channel it suggests (1, 6 or 11), because changing the Zigbee channel means re-pairing every device. This also shows on the Health tab as [Zigbee channel overlaps Wi-Fi](Health-Checks.md#zigbee-channel-overlaps-wi-fi);
- a Zigbee channel's edge touches a Wi-Fi channel. Usually fine, but busy Wi-Fi can cause the odd drop;
- two of your Zigbee networks share a channel. That only matters if they're in range of each other and one has dropouts. It suggests a clearer channel.

Without Wi-Fi channels entered, only the last check runs.

Once a network has a week of link quality from at least 3 devices, the page also shows its average link quality by hour over the last 7 days. That's where a [daily signal dip](Health-Checks.md#daily-signal-dip) shows up.

The radio view works for ZHA networks too. See [ZHA and Matter](ZHA-and-Matter.md).

## Zigbee channel and Wi-Fi

Zigbee channels 11 to 26 and Wi-Fi channels 1 to 13 share the 2.4 GHz band.

- A Zigbee channel is about 2 MHz wide. Channel 11 sits at 2405 MHz and each channel after it is 5 MHz higher, up to 2480 MHz for channel 26.
- A Wi-Fi channel is 22 MHz wide. Channel 1 is centred on 2412 MHz, so it covers 2401 to 2423 MHz. Each channel after it is 5 MHz higher.

Shepherd counts a Zigbee channel as overlapping when its centre falls inside a Wi-Fi channel's 22 MHz. With Wi-Fi on 1, 6 and 11, Zigbee 15, 20, 25 and 26 are clear. 15 and 20 sit right at the edge of Wi-Fi 6 and 11, so 25 and 26 are the safest. Some older Zigbee devices don't support channel 26.

Shepherd doesn't read your Wi-Fi channels from your router. Enter them under **Your 2.4 GHz Wi-Fi channels** on **Network → Radio** or in **Settings → Routing scan**. Your router's wireless settings show them. With mesh Wi-Fi, enter the channel of every access point.

### Before you change anything

An overlap is common and often harmless. Only change a channel if devices drop out or the [daily signal dip](Health-Checks.md#daily-signal-dip) check fires.

Moving your Wi-Fi is usually easier: pick 1, 6 or 11 in the router's settings, away from your Zigbee channel. Nothing on Zigbee needs to change.

Moving Zigbee affects every device on the network, and some or all of them may need re-pairing. Do it when you have time to walk round the house.

### Changing the channel in Zigbee2MQTT

1. Take a backup of the Zigbee2MQTT data folder.
2. Check the Zigbee2MQTT documentation for your version and adapter. Often a new channel means re-pairing every device.
3. In Zigbee2MQTT, open **Settings → Advanced** and set **ZigBee channel** to the new channel, or set `advanced.channel` in `configuration.yaml`.
4. Restart Zigbee2MQTT, then re-pair or wake the devices that don't come back. **Devices** shows which are offline.

### Changing the channel in ZHA

1. In Home Assistant, go to **Settings → Devices & services → Zigbee Home Automation → Configure**.
2. Under **Network settings**, pick **Change channel** and choose the new channel. ZHA tells the devices to move.
3. Wait an hour, then check for devices that stopped reporting. Re-pair any that didn't follow.

After the change, **Network → Radio** shows the new channel once Zigbee2MQTT or ZHA reports it, and the check clears by itself.
