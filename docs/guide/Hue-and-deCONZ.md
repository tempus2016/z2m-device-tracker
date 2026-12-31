# Philips Hue and deCONZ

This source is in beta. Turn on **Philips Hue** or **deCONZ** in **Settings → Sources** and press **Save and restart** to watch the Zigbee devices behind a Philips Hue bridge or a deCONZ gateway. Each shows as its own network. When Home Assistant has such devices and the switch is off, **Settings → Sources** and the setup guide say so; without them, neither is mentioned.

Shepherd reads Home Assistant's own Philips Hue and deCONZ integrations, once a minute. It never contacts the bridge or gateway and changes nothing on it.

For each device you get:

- online and offline with its history, and offline alerts;
- battery level, low battery alerts and forecasts;
- when one of its values last changed;
- model, firmware version, area, and its real Zigbee address.

What Home Assistant doesn't have, Shepherd doesn't show:

- **No signal, routes or map.** The integrations give none. On a Hue bridge with the newer API (v2), turn on a device's **Zigbee connectivity** sensor in Home Assistant to see the state of its link on its page.
- **No firmware updates.** The installed version is shown, but neither integration has update entities.
- **"Last changed" is not "last heard".** A lamp nobody switches keeps an old time and is fine. So there is no **Stopped reporting** or **Not heard from** check here, and no learned rhythm: offline comes from the hub.
- Checks that need readings, signal, bindings or Zigbee2MQTT don't run for these devices.

Good to know:

- A lamp switched off at the wall is offline. If that is normal, mute the check on its page.
- An integration set to treat unreachable devices as available (a Hue option) hides their offline times from Shepherd too.
- When the integration isn't loaded, or five or more devices are all unavailable at once, Shepherd reports the hub as offline instead of every device.
- Hue rooms and zones, deCONZ groups and the bridge itself are not listed, nor is a device with all of its entities switched off.
- A device that was moved from Hue to Zigbee2MQTT has the same Zigbee address in both. Shepherd keeps the two apart, each with its own history.
- With `hue` or `deconz` on, that integration is no longer offered under **Wi-Fi and other devices**. If you had ticked it there, those entries are kept as **Not listened to**.
