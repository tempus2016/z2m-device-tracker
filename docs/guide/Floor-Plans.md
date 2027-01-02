# Floor plans

![A floor plan coloured by signal: every device where it sits, the day slider under the plan and the Weak spots card beside it](../images/floor-plan.png)

**Network → Floor plan** shows your devices on an image of your home: a drawing, a photo of a plan or a screenshot. The map's [Rooms layout](Network-Map.md#rooms) groups devices by Home Assistant area; this view shows where each one really sits, so a weak corner is easy to see.

Setting it up is a one-off job:

1. Choose **Add a floor**, give the floor a name and pick its image (PNG, JPEG or WebP, 5 MB at most). You can have up to 10 floors and switch between them with the **Floor** chips.
2. The view opens in **Move devices** mode with every device in the **Not placed** list. Drag a device onto the image, or tap it and then tap its spot. Drag a dot to move it. On a touch screen use tap, then tap, for devices in the list.
3. Choose **Done**.

With the keyboard: **Enter** on a device in the list puts it in the middle of the image, the arrow keys move it (hold **Shift** for bigger steps) and **Delete** takes it off the plan.

Devices from every source can be placed: Zigbee2MQTT, ZHA, Matter, Wi-Fi, Z-Wave, Bluetooth, Philips Hue, deCONZ and picked devices. A device sits on one floor. Positions are stored relative to the image, so they hold on any screen size.

The shape of a dot is its role: a star for the coordinator, a diamond for a router, a circle for an end device. **Colour by** picks what the colour means:

- **Signal**: link quality for Zigbee devices (weak below 50, fair below 100) and signal strength for Wi-Fi devices (weak below -75 dBm, fair below -67 dBm) and Z-Wave devices (weak below -85 dBm, fair below -75 dBm). Bluetooth, Philips Hue, deCONZ and picked devices get no signal colour here: their dots are dark grey. **Next release:** Bluetooth devices are coloured too (weak below -90 dBm, fair below -75 dBm), in **Signal**, **Coverage** and the day slider.
- **Health**: green with no open problem, amber with a warning, red with a serious one.
- **Battery**: red at or below the device's low-battery level, amber up to 20 points above it.

![The same plan coloured by health: most devices green, two amber with a warning, one red with a low battery and one grey because it is offline](../images/floor-plan-health.png)

![The same plan coloured by battery: one device red at 9 %, one amber at 18 %, and mains devices dark grey](../images/floor-plan-battery.png)

An offline device is grey in every mode. Colour is never the only sign: a dot that isn't fine shows its value next to its name, and every dot's tooltip gives the name, role, area and value. Tap a dot to open the device.

### Coverage

**Coverage** shades the whole image instead of only the dots: green where the signal is strong, amber where it is fair and red where a device would struggle. The dots keep their Signal colours on top.

![Coverage: the plan shaded green where the signal is strong and orange to red around the garage](../images/floor-plan-coverage.png)

The shading is an estimate. Shepherd takes the current signal of each placed device and blends between them, giving nearer devices more weight. Link quality, Wi-Fi and Z-Wave readings are put on one scale first, with the same limits as **Signal**. Keep these limits in mind:

- Shepherd does not know your walls, floors or furniture. A red patch means "the devices around here have a weak signal", not a measurement of that exact spot.
- A spot far from every placed device stays unshaded rather than guessed. Place more devices to fill it in.
- It needs at least 3 placed devices with a signal reading. Offline devices, devices with no reading yet and the coordinator are left out.

The line under the plan names the devices nearest the strongest and the weakest area. The day slider works here too: a past day is shaded from that day's readings.

**Weak spots** lists the Home Assistant areas with placed devices on this floor whose average signal is weak or fair, or that have offline devices, worst first. An offline device's last reading doesn't count towards the average. **Next release:** Z-Wave and Bluetooth devices count here too, each judged by its own limits. When [Where to add a router](Network-Map.md#where-to-add-a-router) has advice for one of those areas, it is shown under it.

## Going back in time

The slider under the plan replays the last 30 days, so you can see whether a new router fixed a weak spot. Drag it to a day, or press **Play** to step through the days one by one; it stops at today. **Today** goes back to the live view.

On a past day the dots take that day's colours:

- **Signal**: the day's average link quality (or Wi-Fi and Z-Wave signal in dBm).
- **Battery**: the last battery level that day.
- **Health**: only whether the device was online. A device offline at the end of the day is grey, and one that dropped off for a while is amber. The other health checks keep no day-by-day history.

A device that joined later is grey with "Not on the network yet". Devices found when Shepherd was first installed count as there from the start.

**Weak spots** then shows each area with trouble on that day next to the same area today, for example "Kitchen on 23 Nov: Average LQI 48 · 2 weak" and "Kitchen today: Average LQI 112 · 0 weak (router Sim Plug Kitchen added 25 Nov)". A router placed in the area that joined after the picked day is named there. Days run midnight to midnight UTC, like the device charts' daily values.

Moving devices is off while a past day is shown.

In **Move devices** mode you can also rename the floor, replace its image (the positions stay) or delete it. Deleting a floor deletes its image and the positions on it; the devices and their history stay.

A device you replace with **Replace…** hands its spot to the new one. A device you forget leaves the plan.

The images are kept in the app's data folder and go into the [backup file](Backup-and-Data.md) with the floors and positions, up to about 15 MB of images in total. A floor whose image didn't fit keeps its name and positions and asks for the image again after a restore.

## On a dashboard

With the [integration](Integration-and-Card.md) installed, a floor can go on a Home Assistant dashboard as the **Shepherd floor plan** card. It shows the floor's image with a dot for each placed device: a green filled dot is fine, an amber ring has an open problem and a red dot with a cross is offline. Tapping a dot shows the device's name and what is wrong; a second tap opens it in Shepherd.

![The Shepherd floor plan card on a dashboard: green dots, amber rings and one red dot with a cross, with a count of each below](../images/card-floorplan.png)

```yaml
type: custom:z2m-tracker-floorplan-card
plan: Ground floor
```

Leave `plan` out to show the first floor that has an image. The card only shows the plan: place and move devices here in the app. All its options are under [Floor plan card](Integration-and-Card.md#floor-plan-card).
