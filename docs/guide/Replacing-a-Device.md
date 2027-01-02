# Replacing a device

The **Replace…** wizard moves a device's setup to another one: name, area, bindings, groups, device settings, Home Assistant entity IDs, notes and, if you want, its battery record. It then removes or renames the old device and links the two histories.

Use it when a device dies, or to swap a working device for another one, including a different brand or model.

Replacing needs Zigbee2MQTT: both devices must be Zigbee2MQTT devices. It isn't offered for ZHA or Matter devices. See [ZHA and Matter](ZHA-and-Matter.md). To take the same device from ZHA to Zigbee2MQTT or back, use [the move checklist](ZHA-and-Matter.md#moving-between-zha-and-zigbee2mqtt).

## When you can use it

**Replace…** is on the page of any device except the coordinator, or a device that has already been replaced. For a device that is offline, **Not heard from** (silent), unidentified (its interview never finished) or removed, it's a button in the **About** card, and often the main action under **What to do**. For a working device, it's in the **More** menu.

Pair the new device first. See [Pairing a new device](Pairing-and-Moving-Devices.md#pairing-a-new-device). You don't need to name it: the wizard does that.

### Suggested replacements

When a new device joins that is the same model as one that has been offline for more than an hour, or was removed in the last 30 days, the tracker suggests it as the replacement. The new device must have joined in the last 7 days and still have its `0x…` address as its name. The suggestion shows on both devices' pages and on the Health tab as **Possible replacement** (an info check, see [Health checks](Health-Checks.md)):

- **Replace…** opens the wizard with both devices chosen, at step 2.
- **Not this one** stops suggesting that pair.

This works for Zigbee2MQTT devices only.

## Step 1: Pick new device

The wizard lists devices that joined in the last 7 days and still have their `0x…` address as their name. Devices of the same model as the old one come first, marked **Same model**, then devices on the same network.

Turn on **Show all devices** to pick any other device. If nothing new has joined, **Pair a device** opens the pairing dialog.

If you keep a spare of the old device's model, the wizard says so above the list, for example "You have 2 spare Sim SW-PLUG-01 on the shelf." See [Spares](#spares).

## Step 2: What carries over

![The second step of the wizard: the old and the new device, then name, area, bindings, groups, device settings, notes, battery record and removing or renaming the old device, each with a tick box](../images/replace-wizard.png)

Tick what the new device takes over. Anything the old device doesn't have is greyed out.

| Item | What happens |
| --- | --- |
| **Name** | The new device is renamed to the old name in Zigbee2MQTT. Each of its Home Assistant entities then gets the entity ID the old device's matching entity had, so automations and dashboards keep working. |
| **Area** | The new device gets the old device's area in Home Assistant. |
| **Bindings** | The old device's bindings to other devices and groups are re-created on the new one. Bindings to the coordinator are left out, because Zigbee2MQTT sets those up itself. For another model, each binding is fitted to the new device's endpoints. Only possible when both devices are on the same network. |
| **Groups** | The new device joins the Zigbee2MQTT groups the old device was in, on the same endpoint. For another model with one endpoint, that endpoint is used; with several and none matching, the group is left out and the result says so. A removed device counts the groups it was in when it was removed. Only possible when both devices are on the same network. |
| **Device settings** | The old device's own settings, such as motion sensitivity, occupancy timeout, LED indicator or power-on behaviour, and its Zigbee2MQTT options, such as `temperature_calibration`. The tracker records each setting as the device reports it, so it works for a dead device too. A setting the new device doesn't have, or a value it doesn't take, is left out, and the result says which. Reset, identify and firmware settings are never copied. |
| **Notes, asset details and maintenance tasks** | The note, the [repair log](Devices-and-History.md#repair-log) and the asset fields are copied. The serial number isn't. The [photo of where it is](Devices-and-History.md#photo-of-where-it-is) goes along, unless the new device has its own. If the new device already has a note, the old one is added below it. Asset fields the new device already has are kept. [Maintenance tasks](Devices-and-History.md) move to the new device, or are copied when you keep the old one. |
| **Battery record** | The battery type, count and replacement dates. Off by default, because a new device comes with a fresh battery. [Numbered cells](Batteries.md#numbered-rechargeable-cells) in the old device move along, unless the old one stays in use. |
| **Remove the old device** | Removes the old device from Zigbee2MQTT. Its history in the tracker is kept. See below. |
| **Rename the old device** | Keeps the old device in Zigbee2MQTT as "<name> (old)", so its name is free for the new one. See below. |

When the new device is a different model, the wizard warns you that bindings may not fit it and some Home Assistant entity names can change, so check the automations that use the old device.

### Check before you replace

Step 2 also shows **Check before you replace** when there's something to check:

- **The new device doesn't send**: readings and settings the old model had and the new one hasn't, such as `device_temperature`. When Home Assistant answers, each line says which automations and scripts use the old device's entity for it, or that none do.
- **Different values**: a setting or state with values the new model doesn't take, such as a motion sensitivity of `medium`, or `ON`/`OFF` where the old one sent `true`/`false`. Automations that test for the old value stop matching.
- **Different units**: a reading in another unit, such as illuminance in lx before and without a unit now.

- **Automations that use the old device itself**: automations and scripts with a device trigger, condition or action that picks the old device. Keeping entity IDs doesn't help these, because they name the device, and the new device has another device ID in Home Assistant. Each one links to its editor: after replacing, open it and choose the new device. This part is shown for any new device, same model or not, and again on the result screen. It needs the old device to still be in Home Assistant.

The tracker keeps what each model sends, so the check also works when the old device is already gone. It isn't shown for two devices of the same model, or a model the tracker has never seen.

The two histories are linked whatever you choose. If the old device was a [critical device](Alerts-and-Notifications.md#critical-devices), the new one is marked critical too. A sensor in a [freezer or fridge](Devices-and-History.md#freezer-or-fridge) hands that over as well. So does a plug that knows [what is plugged in](Devices-and-History.md#what-is-plugged-in), with the normal it learned. If it had a [stand-in](Devices-and-History.md#stand-in), or was one, the new device takes its place unless you keep the old one.

### Remove or rename the old device

Zigbee2MQTT won't allow two devices with the same name, so the old device either goes or is renamed. You can tick one of the two, not both.

- **Remove the old device** on a dead device force-removes it. On a working device it first asks the device to leave the network, then removes it. If the device doesn't answer, it's force-removed, and stays paired until you factory-reset it. The item shows in red while it's ticked. A removed device is already gone, so neither option is offered.
- **Rename the old device** keeps it working under its new name, and it keeps its maintenance tasks. Its Home Assistant entity IDs change with the name.

**Remove the old device** starts ticked for an offline device or a working one. For a silent or unidentified device, **Rename the old device** starts ticked instead, because that device may still work.

If you keep **Name** ticked but untick both while the old one is still in Zigbee2MQTT, the wizard warns you that the rename will fail.

## Step 3: Apply

The last step lists what will happen. The button is **Apply**, or **Apply and remove** when the old device is removed too. If the new device runs on battery, press its button just before you choose it, or the bindings and settings may not reach it.

![The last step of the wizard: everything the new light takes over, the old device to be removed, and the Apply and remove button](../images/replace-apply.png)

Applying can take up to a minute. The wizard then shows a result for each item: **Replaced** when everything worked, or **Partly done** with the reason for each item that didn't. The rest is applied either way. **Open new device** takes you to it.

- **Entity IDs** says how many IDs the new device kept. If the old device still holds an ID, for example a disabled entity or a device you renamed and kept, that entity moves to `<id>_old` first.
- **Bindings** lists any that don't fit the new model's endpoints. Set those up in Zigbee2MQTT.
- Setting the area needs the new device to be in Home Assistant already. If it isn't yet, set the area later with **Rename or set area**.
- **Spares** appears when the new device's model is on your spares list with one or more on the shelf. Shepherd takes one off and says how many are left.

### Is it working?

Under the results, **Is it working?** lists the new device's readings, such as occupancy, temperature or battery, and ticks each one as it comes in, with its value. Walk past a sensor, press a button or switch a plug to see them arrive. The list keeps updating for 10 minutes while the wizard is open. Settings and housekeeping values, such as link quality, aren't listed.

If the new device sends nothing at all after replacing, the Health tab shows **Not heard from since replacing**: after 10 minutes for a mains device, or 4 hours for a battery one, which may sleep until its next check-in. It clears with the device's first message, and isn't raised more than 2 days after replacing. It doesn't send a notification unless you set it to **Show and notify** in **Settings → Checks**.

## Spares

**Upkeep → Models** ([Advanced mode](Configuration.md#simple-and-advanced-mode)) has a **Spares** card for the devices you keep on the shelf, counted by model.

![The Spares card: a bulb model used by seven devices with none on the shelf, and the fields to add a spare](../images/spares.png)

- **Add a spare**: pick one of the models you own from the list, or type another, set how many you have and choose **Add a spare**.
- Use the − and + buttons under **On the shelf** to change the count by one, or tap the number to type it. A model can have 0 to 99, and the list holds up to 100 models.
- A model at 0 stays on the list, with its count in red, until you remove it with the bin button.
- **Used by** is how many of your devices are that model. Tap it to see them in the device list.

The wizard uses the list twice. Step 1 tells you when you have a spare of the old device's model. When a replacement finishes and the new device's model has a spare on the shelf, one is taken off. The count is taken by the new device's model, so a replacement with a different model leaves the old model's spares alone.

A model shows **None on the shelf** when 5 or more of your devices use it, no spare is listed (or its count is 0) and at least one of those devices is offline now. This is a hint in the card only: it sends no notification and adds nothing to the Health tab.

The list is kept in the app's data, so it's in the [backup](Backup-and-Data.md#backup-and-restore).

## Afterwards

- The new device's **Timeline** has a "replaced" entry that links to the old device. The old device's has a "replaced by" entry that links back.
- The entries also list what carried over.
- The old device keeps all its history in the tracker, and shows as removed once it's gone from Zigbee2MQTT. See [Devices and history](Devices-and-History.md).

## Linking without the wizard

If you replaced a device yourself and gave the new one the same name, the tracker offers **Possibly replaces …** with a **Link** button instead. Linking joins the histories and copies the note and asset details, but doesn't rename, set the area, keep entity IDs or re-create bindings. See [Devices and history](Devices-and-History.md).
