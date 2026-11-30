# Network map

The **Map** tab draws each Zigbee network from its latest routing scan: which router every battery device connects through, which routers can hear each other, and how strong each link is.

## Routing scans

A routing scan asks Zigbee2MQTT for its network map. It adds radio traffic for a few minutes, and can take several minutes on a large network, so by default it runs once a night at 03:00. Change the time, or turn the nightly scan off, in **Settings → Routing scan**. You can also start one with **Run routing scan** on the Map or Health tab. Only one scan runs at a time.

Sleepy battery devices often miss a scan. That's normal; the advice lists them so you can spot one that keeps missing.

The last 40 scans of each network are kept.

## Graph or floor plan

Each map has two layouts. Switch between them with **Graph** and **Floor plan** above the map. Your browser remembers the one you used last.

- **Graph** draws the mesh as dots and lines, placed by how the devices connect.
- **Floor plan** groups the devices by Home Assistant floor and area, so you can see which rooms have a weak connection.

### Names

**Names** above the map sets which device names are drawn, on both layouts:

- **All**: every device.
- **Routers only**: names on routers. Battery devices show as a dot.
- **Off**: no names, just the dots.

A device you select still shows its name, and so do the devices it links to (on the graph) or the devices on its route (on the floor plan). With a mouse, pointing at a device shows its name too. Your browser remembers the choice.

### Graph

![The network map with routers, battery devices, link quality and advice](../images/map.png)

- **Dots**: the coordinator, routers, battery devices, and devices that need attention, each in its own colour (see the legend).
- **Solid lines**: which router each battery device uses.
- **Dashed lines**: links between routers. By default only the strongest are drawn; **All router links** shows every one.
- **Line colour**: link quality (LQI). Higher is better; up to 255.

Drag dots to rearrange them, drag the background to pan, and scroll to zoom. On a phone, pinch with two fingers to zoom. **Reset layout** puts everything back. Click a dot to see that device's links, or open the device.

The map spreads big networks out to fit the space, and zooms to fit the whole network when it first opens.

#### Showing one group

![The graph with the Needs attention legend group selected: those devices stand out and the rest of the mesh is faded](../images/map-filter.png)

The legend groups are buttons: **Coordinator**, **Router**, **Battery device** and **Needs attention**. Each shows how many devices it has. Click one to show only that group. The devices they connect to stay on the map, faded, so you can still see where each one fits. The rest are hidden.

Click more groups to add them, or click a selected group again to drop it. **Show all** goes back to the whole map. Your browser remembers the groups you chose.

Each device is in exactly one group, matching its dot colour. A router or battery device that is offline, unidentified or has a warning counts as **Needs attention**.

The filter only applies to the graph.

### Floor plan

![The floor-plan layout: devices grouped by floor and area, with lines to their routers and a weak area flagged](../images/floor-plan.png)

Devices are grouped by Home Assistant floor, top floor first, then by area. Areas without a floor are under **Other areas**, and devices without an area are under **Devices without an area**. If you don't use floors in Home Assistant, all the areas are listed together.

- **Solid lines** run from each battery device to the router it uses in the scan.
- **Dashed lines** run from each router to its strongest link towards the coordinator. The legend calls this **Likely route**: Zigbee2MQTT doesn't report a router's route, so the tracker works it out from the scan.
- **Line colour** is link quality, as on the graph. Each dot is also coloured by its own link quality, and routers have bigger dots.
- An area where every link is weak (LQI below 50) is flagged, with the router they all go through when there's only one.

**Links** above the floor plan sets which lines are drawn:

- **Problems** (the default): only weak links and links to a router on another floor. This keeps a big network readable.
- **All**: every line.
- **Off**: no lines.

Point at a room to see the links leaving it; the rest of the plan fades. Select a device to highlight its route to the coordinator and see the same details as on the graph. Devices that weren't in the scan show without a line. Your browser remembers the **Links** choice.

Set areas on your devices, and floors on your areas, in Home Assistant to get the most out of it. A device's new area shows within a few seconds of changing it in Home Assistant. A change to an area's floor shows after you reload the Zigbee Tracker page.

## Advice

Under each map, the tracker suggests fixes based on the latest scan. Problems come first:

| Advice | What it means |
| --- | --- |
| **Weak link, better router nearby** | A battery device connects with LQI below 60, but another router hears it much better. Power-cycle the device, or press its button a few times near the stronger router. |
| **Weak link, router in the same room** | A battery device has a weak link and there's a router in its area. **Move** opens the [move assistant](Pairing-and-Moving-Devices.md#moving-a-device-to-another-router) with that router chosen. |
| **Weak link, no router in the room** | Add a mains-powered Zigbee plug or switch nearby, then move the device to it. |
| **Router with only weak links** | A router's best link to the rest of the mesh is below 50. Everything that routes through it suffers too. Move it closer, or add a router in between. |
| **Overloaded router** | A router carries more than 10 battery devices directly (12 for the coordinator). A router or two nearby spreads the load. |
| **Room without a router** | An area has two or more battery devices and no router. A smart plug in that room gives them a closer connection. |
| **Single point of failure** | A router is the only path to the coordinator for other routers. If it loses power, they have to find another way in. A router placed between them and the rest of the mesh gives a second path. Also a [health check](Health-Checks.md#single-point-of-failure). |
| **Missing from the scan** | Active devices that weren't in the scan. |

Advice that mentions a room uses the device's area in Home Assistant, so set areas on your devices to get the most out of it.

## What if a router goes

![What if it goes: the router taken away, the devices that would move and their likely new routers](../images/router-what-if.png)

Select a router on the map, or open the router itself, and choose **What if it goes?**. The tracker works out from the latest routing scan what would happen if that router lost power:

- **Likely move**: each device that connects through it, or whose own router would be cut off too, with the router it would most likely move to and that link's LQI.
- **No other router in range**: devices that have no other router they can hear. These would drop off until the router comes back.

The map marks the router taken away, the devices that move, their likely new routers and the devices with no other router. **Clear** goes back to the normal map.

The mesh picks its own routes, so this is the likely outcome, not a promise. Sleepy battery devices that weren't in the scan aren't counted. What if only works on the latest scan, not one picked in **Showing**.

## Where to add a router

Under the advice, **Where to add a router** ranks your Home Assistant areas by how much an extra router would help, and flags the top 3 on the floor plan. Each line names the area, what counts against it and what to do, for example "Hallway: 2 with no backup route, 1 weak device → add a plug-in router here". An area that has routers already gets "move one closer to them, or add another" instead.

An area scores on:

- devices with no backup route (these count most);
- devices with a weak link;
- devices that keep changing router over the last 7 days;
- devices dropping out in the last 24 hours.

Devices with problems but no area in Home Assistant aren't counted; the list says how many. If no area stands out, it says so.

## Comparing scans

Once there's more than one scan, each map has **Showing** and **Compare with**:

- **Showing** picks which scan to draw. Advice is always for the latest scan.
- **Compare with** lists what changed since an earlier scan: devices that moved to a different router, and links whose LQI went up or down by 25 or more.

Use it to check a change worked. For example: add a smart plug, wait for the next nightly scan (or run one), then compare with the scan before.

## Radio channels

![Zigbee channels drawn against Wi-Fi channels 1 and 6, with a warning for the channel beside Wi-Fi](../images/radio.png)

The Health tab's **Radio channels** card shows each network's Zigbee channel against the 2.4 GHz Wi-Fi channels you've entered in **Settings → Routing scan → Wi-Fi channels**. Your router's Wi-Fi settings show which channel it uses.

It warns when:

- a Zigbee channel overlaps a Wi-Fi channel. The easiest fix is usually moving the Wi-Fi to the channel it suggests (1, 6 or 11), because changing the Zigbee channel means re-pairing every device;
- a Zigbee channel sits just beside a Wi-Fi channel. Usually fine, but busy Wi-Fi can cause the odd drop;
- two of your Zigbee networks share a channel. That only matters if they're in range of each other and one has dropouts. It suggests a clearer channel.

Without Wi-Fi channels entered, only the last check runs.
