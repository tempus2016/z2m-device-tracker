# Pairing and moving devices

This page describes Zigbee2MQTT devices. With **Allow changes to ZHA** on, pairing, reconfiguring, renaming and firmware updates also work for ZHA devices: see [Allow changes to ZHA](ZHA-and-Matter.md#allow-changes-to-zha) for what differs. Moving a device to another router is for Zigbee2MQTT only. [Z-Wave nodes](Z-Wave.md#allow-changes-to-z-wave) can get firmware updates. Matter devices don't get these buttons.

## Pairing a new device

![Pair a new device: pairing is open on the network, with the time left, Stop pairing and the list of devices that joined](../images/pairing.png)

**Pair device** at the top of the **Devices** tab opens **Pair a new device**. Pick the network and how long to keep pairing open (2, 3 or 4 minutes), then **Start pairing**. Each device that joins is listed with its progress: **Joined**, **Interviewing**, then **Identified** or **Interview failed**. Keep a battery device awake and close by while it's interviewing.

Under **Pair through** you can open pairing on the whole network (**Any device (whole network)**), or through one router only. Pairing through the router nearest the new device gives it a strong first connection, instead of whatever router happens to answer first. Routers in the list are grouped by area.

Once a device has been identified, set its name, its area and (for a battery device) its battery type right there, and choose **Apply**. With a [naming pattern](#naming-pattern) set, the name is filled in for you, and it updates as you pick an area. **Apply** renames the device in Zigbee2MQTT and Home Assistant and sets its area. You don't have to wait to set the area: the tracker asks Home Assistant for the new device directly. If Home Assistant hasn't added the device yet, you get an error saying so; try again a moment later. **Stop pairing** closes pairing early.

If the interview fails, the dialog says so: reset the device and pair it again while pairing is still open, close to the router or coordinator.

Pairing a device to take over from another one? Pair it here without naming it, then use [Replacing a device](Replacing-a-Device.md) on the old one.

### Devices that need an install code

Some locks, meters and thermostats only join with the install code printed on them, on the box or in a QR code. In **Pair a new device**, open **This device needs an install code** and type the code, or paste the text a QR scanner app reads from the device's QR code. Spaces, dashes and colons don't matter.

Shepherd checks the code as you type. A typed code has 12, 16, 20, 24, 28, 32 or 36 characters, only the digits 0-9 and the letters A-F. For a full code Shepherd also checks the checksum in its last four characters and tells you when it doesn't match, which nearly always means one character was misread. The text of a QR code goes to Zigbee2MQTT as it is, since Zigbee2MQTT reads the code out of it.

**Add code and open pairing** gives the code to Zigbee2MQTT and then opens pairing with the network, time and **Pair through** choice from the top of the dialog. If Zigbee2MQTT refuses the code, its reason is shown under the field and pairing stays closed.

The code is a secret, so Shepherd doesn't keep it. **Activity** only records that a code was added and its last 4 characters. The section is shown for Zigbee2MQTT and [ZHA](ZHA-and-Matter.md#pairing-with-zha) networks. Shepherd can't scan the QR code with your camera: use your phone's camera or a scanner app and paste the text.

### Resetting a bulb that is stuck on an old network

A bulb that still belongs to another network (a hub you no longer use, the previous owner's) will not join yours until it is reset. Touchlink can reset it without the old hub. In **Pair a new device**, open **Reset a nearby bulb**:

1. Switch the bulb on and hold it within about 30 cm of the coordinator.
2. Press **Search**. It goes through every channel and can take up to a minute.
3. Each device found is listed with its address and channel. One that is already yours on this network shows its name and **Already on this network**; anything else is an **Unknown device**.
4. **Blink** makes that device flash, so you know which one it is.
5. **Factory reset** asks first, naming the device, then resets it. After that, **Start pairing** opens pairing as usual.

A factory reset takes the device off whatever network it is on. For a device that is already on your network, that means it drops off and stops working in Home Assistant until you pair it again; the question says so before anything is sent.

Shepherd only blinks or resets a device that your latest search found in the last 10 minutes, and always by its address: it never sends the "reset whichever device is closest" request. Search again if the list is older than that. Each reset is recorded in **Activity**.

Not every coordinator supports Touchlink, and not every device answers it (mostly bulbs and some remotes do). If Zigbee2MQTT refuses, its reason is shown in the section. The section is shown for Zigbee2MQTT networks only.

## Device actions

A device's actions are on its page. The one that fixes its current problem is in the coloured block at the top. The rest are at the bottom of the **About** card under **Overview**. The main ones are buttons, such as **Rename or set area**, and **Replace…** for a device that's offline or silent. The others, such as **Reconfigure**, **Change router** and **Replace…** for a working device, are in the **More** menu next to them.

If you chose the side panel or pop-up in **Settings → Device details**, the same actions are at the top of the device's **Info** tab.

## Moving a device to another router

Battery devices pick their own router, so they can't be told to switch. Moving re-pairs the device with pairing open **only through the router you choose**. It keeps its name, history and Home Assistant entities, because its IEEE address doesn't change.

1. Open the device and choose **Change router** from its actions, or choose **Move** on a map advice line under **Network → Map**. See [Network map](Network-Map.md).
2. Under **Move to**, pick the router. Routers in the same room are marked, and the tracker preselects the strongest one in the device's area.
3. Choose how long to keep pairing open, then **Start**.
4. Put the device into pairing mode. Usually that's holding its button for about 5 seconds until the light flashes; the dialog links to the device's page on zigbee2mqtt.io for the exact steps. Keep it close to the router.
5. The dialog shows **Rejoined** when the device comes back through the chosen router.

Run a routing scan a few minutes later to see the new connection on the map.

**Change router** is only offered for end devices (most battery devices), not for routers.

To move devices between ZHA and Zigbee2MQTT, see [ZHA and Matter](ZHA-and-Matter.md#moving-between-zha-and-zigbee2mqtt).

## Reconfiguring

**Reconfigure** asks Zigbee2MQTT to set up the device's reporting again. It's the first thing to try for a frozen reading or a device that has gone quiet (see [Health checks](Health-Checks.md)). Battery devices are asleep most of the time, so press a button on one just before you reconfigure it. It isn't offered while the device is offline.

Reconfigure is also available as a button entity on each Zigbee2MQTT device in Home Assistant. See [Home Assistant entities](Home-Assistant-Entities.md).

## Interviewing again

**Next release:** this section describes something that is finished but not out yet.

**Interview again** asks a Zigbee2MQTT device once more what it is and what it can do. Use it on a device that was never identified, or after a firmware update that added something. The name, settings and history stay. It can take two minutes, and a battery device has to stay awake for it: press a button on it every few seconds.

The button is on the **Never identified** problem under **Health**, and in Advanced mode in the **More** menu of every Zigbee2MQTT device.

## Putting everything back after pairing again

**Next release:** this section describes something that is finished but not out yet.

A device that leaves the network forgets its groups and bindings, and Zigbee2MQTT takes it out of its groups. Removing it there also drops its name and options. Shepherd keeps what the device had at the moment it left: its name, groups, bindings and Zigbee2MQTT options. When the same device is paired again, its page and the pairing window say what it misses. **Put back…** shows the list, with settings of the device that changed during pairing. Untick what it no longer needs, then press **Put back**.

- Nothing is sent before you press it, and **No, thanks** removes the offer. It ends by itself after 30 days.
- Anything you set again yourself is left as it is.
- A group that no longer exists is left out. A name that another device took, or a binding to a device that is gone, is shown but can't be ticked.
- Bindings to the coordinator, which carry the device's own reports, are made by Zigbee2MQTT itself.
- A battery device has to be awake: press one of its buttons, and again while it runs. After two failures in a row the rest isn't tried. What failed stays on the offer.

Pairing a *different* device in its place is [replacing a device](Replacing-a-Device.md).

**Set up again**, in the **More** menu on a device's page in Advanced mode, sends everything once more to a device that lost its memory without leaving the network: its groups, its bindings and the settings Shepherd remembers.

## Removing a device

**Next release:** this section describes something that is finished but not out yet.

**Remove from Zigbee2MQTT**, in the **More** menu on a device's page, takes the device off the network and its entities out of Home Assistant. Its history stays in Shepherd until you choose **Forget**. Three choices go with it:

- **Keep its settings in Zigbee2MQTT**: its name and options are used again when you pair it later.
- **Don't let it join again**: Zigbee2MQTT sends the device away whenever it tries. To undo this, open the removed device in Shepherd and choose **Allow it again**.
- **Clear what Zigbee2MQTT learned about it** (Advanced mode): the next time it joins, it is interviewed from scratch.

If other devices reach the coordinator through this one, the dialog says how many. If the device doesn't answer, nothing is removed and Shepherd asks whether to remove it anyway. That only takes it off Zigbee2MQTT's list: the device still holds the network's key until you reset it.

## Firmware updates

When Zigbee2MQTT knows of a firmware update for a device, the device shows a **Firmware update** item on Health and in the **About** card on its page, and is listed under **Upkeep → Updates**.

- **Update** in the About card installs it. Updates go through one queue, one device at a time. They can take an hour or more on battery devices.
- **Check now** under **Upkeep → Updates** asks every device to check for an update.

[Firmware updates](Firmware-Updates.md) covers the Updates section, updating everything at once, and the overnight window.

## Renaming and areas

**Rename or set area** renames the device in Zigbee2MQTT, with Zigbee2MQTT's Home Assistant rename on so its entities follow, and sets its area in Home Assistant. The old name is kept in the device's history.

## Naming pattern

A naming pattern gives your devices names that follow one style. Set it in **Settings → Device names** (option `naming_pattern`), for example `{area} {type} {n}`. The setting shows an example name as you type. Empty turns it off.

| Token | Becomes |
| --- | --- |
| `{area}` | The device's Home Assistant area. |
| `{type}` | A short kind worked out from what the device exposes, or else its description: Motion, Presence, Door, Leak, Smoke, Gas, CO, Vibration, Thermostat, Blind, Lock, Fan, Bulb, Button, Plug, Switch, Air, Temp, Light sensor, Repeater. |
| `{model}` | The Zigbee2MQTT model, for example `RTCGQ11LM`. |
| `{n}` | The lowest number from 1 that makes the name unique. Without `{n}`, a name that's taken gets ` 2`, ` 3` and so on added. |

- A token with no value (no area yet, or a kind that can't be worked out) is left out, along with the space or dash next to it.
- `/`, `+` and `#` in an area or model are replaced or dropped, because Zigbee2MQTT treats them as part of the MQTT topic.
- Names are kept unique across all your networks.

The pattern fills in the name in **Pair a new device**, and drives the **Naming** check (see [Health checks](Health-Checks.md)).

### Rename to pattern

The **Naming** check lists devices still named by their IEEE address (`0x…`) and, when a pattern is set, active devices whose name doesn't follow it. A device is only checked against the pattern when every token it uses has a value.

**Rename to pattern** in the **Elsewhere** card on Health lists each of those devices with its suggested name. Untick any you want to keep, then confirm. They're renamed one at a time, in Zigbee2MQTT and Home Assistant. The old names are kept in each device's history.
