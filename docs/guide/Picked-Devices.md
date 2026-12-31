# Picked devices

For devices no other source covers: a 433 MHz sensor, a cloud thermostat, a template sensor. You pick them from Home Assistant yourself, and Shepherd keeps their history. This source is in beta.

Turn on **Picked devices** in **Settings → Sources** and press **Save and restart**. Then, in the same place, press **Pick from Home Assistant**, and search by name, entity id, area or maker. The picks show as their own network, named **Picked devices**.

- Pick a **device** to follow all of it. It is offline when all of its own entities are.
- Pick a single **entity** when only that one matters, or when it has no device.

You can pick up to 100. Automations, scripts, scenes, zones and voice assistants aren't offered, nor is anything Shepherd itself made.

For each pick you get:

- online and offline with its history, and offline alerts;
- battery level, low battery alerts and forecasts, when it or its device has a battery entity;
- when a value last changed;
- its area, and the maker and model when it has a device.

## When a pick counts as offline

A pick is offline when Home Assistant says it is unavailable or unknown. A button nobody pressed yet is fine. A connectivity sensor that says disconnected counts as offline too.

Some entities never become unavailable, even when the device is gone: a 433 MHz sensor simply keeps its last value. For those, press the pencil next to the pick, or **Set a change limit** on its page, and say after how many hours without a change it counts as offline (1 to 720). Good to know:

- The same value sent again is no change. For a sensor in a room with a steady temperature, take a long limit.
- A changed attribute counts as a change, such as the measured temperature of a thermostat that stays on "heat".
- The usual wait before an offline alert comes on top.
- A restart of Home Assistant is no change. If Shepherd couldn't read Home Assistant for more than ten minutes, the limit counts from when it could again.

## Devices another source tracks

What a switched-on source already tracks isn't offered; the search says how many matches that was and which source has them. When a pick gets a second source later (you switch on Hue, say), the pick says so in **Settings → Sources** and on its page. It is then watched twice until you remove the pick.

## Renamed, removed or switched off

- **Renamed:** a pick follows the entity or device, not its name or entity id. Only an entity without a unique ID (some YAML ones) is followed by its entity id.
- **Removed from Home Assistant:** the pick says so in **Settings → Sources**, and its device moves to the removed ones with its history. It picks up again if it comes back.
- **Switched off in Home Assistant:** kept as **Not listened to**, without checks, until you turn it on there.

To stop watching a pick, press the bin next to it. Its history stays under the removed devices until you forget it.

The picks are in Shepherd's backup and in the settings file. An import adds the picks in the file to the ones you have. On another Home Assistant they can't be found and say so.

## What it doesn't do

This source is read-only: it reads Home Assistant once a minute and never changes anything there. Home Assistant gives no signal, routes or map for these devices, so there are none. Checks that need readings, signal, firmware updates, bindings or a learned rhythm don't run.
