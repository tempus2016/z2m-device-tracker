# Blueprints

Four ready-made automations. Each one imports with a click and is filled in with a form, so there is no YAML to write. They need the [integration](Integration-and-Card.md), in a version newer than 2.7.1: they use its Activity event entity and its actions that answer.

To add one, press its **Import** link, then **Preview** and **Import blueprint**. Home Assistant then offers **Create automation**. You can make more than one automation from the same blueprint.

| Blueprint | What it does | |
| --- | --- | --- |
| Critical device offline | Tells you when a device you marked critical goes offline and stays offline. | [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Ftempus2016%2Fz2m-device-tracker%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fshepherd%2Fcritical_device_offline.yaml) |
| Batteries to a shopping list | Adds the batteries you will need soon to a to-do list of your choice. | [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Ftempus2016%2Fz2m-device-tracker%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fshepherd%2Fbattery_shopping_list.yaml) |
| Digest | One message on the days you pick: what needs attention, what is offline, which batteries are due. | [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Ftempus2016%2Fz2m-device-tracker%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fshepherd%2Fweekly_digest.yaml) |
| New device joined | Tells you when a device joins a network, so you can name it straight away. | [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Ftempus2016%2Fz2m-device-tracker%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fshepherd%2Fnew_device_joined.yaml) |

The files are in the repository under [`blueprints/automation/shepherd`](https://github.com/tempus2016/z2m-device-tracker/tree/main/blueprints/automation/shepherd). After an update, use **Re-import blueprint** in Home Assistant's blueprint list to get the new version.

## Where the message goes

Three of the blueprints have a **What to do** field. As they come, it shows a notification inside Home Assistant. To get the message on your phone, remove that action and add your phone's notify action, with `{{ title }}` as the title and `{{ message }}` as the message:

```yaml
action: notify.mobile_app_your_phone
data:
  title: "{{ title }}"
  message: "{{ message }}"
```

Any action works there: a voice announcement, a light that turns red, several at once.

## Critical device offline

Marking a device as critical is done on the device's page in the app (see [Critical devices](Devices-and-History.md#critical-devices)).

| Field | Default | What it does |
| --- | --- | --- |
| Only devices marked critical | on | Off alerts for every device that goes offline. |
| Wait before alerting | 5 minutes | The device must still be offline after this long, so a short drop-out stays quiet. |
| What to do | a notification | Can use `title`, `message`, `device`, `area` and `network`. |
| Tell me when it comes back | on | Runs the same actions again when the device is back, if that is within a day. |
| Hold alerts during quiet hours | off | An alert due in quiet hours waits until they end. If the device is back by then, nothing is sent. |

The app's own alerts can also tell you about offline devices (see [Alerts and notifications](Alerts-and-Notifications.md)). Use this blueprint when you want a different wait, quiet hours or your own actions for the critical ones.

## Batteries to a shopping list

Runs once a day. For each battery type you will need within the look-ahead, less the spares you recorded in the app, it adds one item such as `CR2032 × 2`. If the item is already on the list it is left alone, or renamed when the count changed, so the list never gets the same battery twice. A device with no battery type set is left out: set its type on the device's Battery tab.

This is for a list you already shop from. The integration's own [battery to-do list](Integration-and-Card.md#battery-to-do-list) shows the same batteries with their devices and dates, and ticking an item there records the replacement.

## Digest

Sends on the days and at the time you pick: the number of devices that need attention, are worth a look and are offline, then up to eight of each by name, the batteries due within the look-ahead and what is left to buy. **Skip it when there is nothing to report** keeps a clean week silent.

## New device joined

Fires when a device joins a network or first appears in the device list. A new device does both within a few seconds, and you get one message for it. Tick **Rejoins its network** or **Is paired again** to hear about those as well. The actions can use `title`, `message`, `device`, `ieee` and `network`.
