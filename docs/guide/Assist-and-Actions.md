# Assist and actions

The optional [integration](Integration-and-Card.md) lets you ask Shepherd questions through Assist, and adds actions for automations and scripts.

## Assist

With the integration installed you can ask Shepherd through [Assist](https://www.home-assistant.io/voice_control/), typed or spoken. There is nothing to set up. The answers are short sentences made for a voice: a count first, then the worst few devices by name.

| Say | Shepherd answers with |
| --- | --- |
| "Which devices have problems?" | How many devices have an open warning, then up to four of them with the reason, critical devices first. |
| "Is anything offline?" | The devices that are offline now. |
| "Which batteries are due?" or "What batteries do I need to buy?" | The devices that need a battery in the next 30 days, how many of each type that takes, your spares and what is left to buy (see [Batteries](Batteries.md)). |
| "How is the hall door doing?" | One device: online or offline and for how long, signal, drop-outs in the last 7 days, battery and open problems. |
| "What is my network score?" | Each network's score out of 100, the change over a week and the main thing pulling it down. |
| "I changed the battery in the hall door" | Records a battery change dated today, the same as the `z2m_tracker.battery_replaced` action, and confirms it. |
| "What went wrong on the network last night?" | The incidents of the last 24 hours: how long ago, how many devices and which, the likely cause (a router that went offline, a power cut, the whole network) and whether they are back. |
| "Shepherd map advice", "Where should I add a router?" or "Which router should the hall sensor use?" | The [network map](Network-Map.md)'s advice from the last routing scan: devices on a weak link and the router that hears each better, single points of failure, and the rooms where a router would help most. With a device name, only what concerns that device. |
| "Shepherd mute the garage plug until tomorrow" | Mutes every check on that device for a day, through the `z2m_tracker.mute_device` action, and confirms it. |
| "Add CR2032 batteries to the battery list" | Adds one of that type to the battery to-do list (see below). |

The battery change, the mute and the battery list change something. Like the actions, they are for administrators; a voice satellite, which has no user, is allowed.

**Muting through Assist always ends.** The sentence mutes for a day. An AI agent can give 1 hour to 30 days ("mute the garage plug for a week") and is told to say which device and for how long, and to wait for your yes, before it does it. When a name fits several devices Shepherd names them and mutes nothing. To mute until you say otherwise, use **Ignore** in the app or the action.

**Batteries you add to the list** show on the **Zigbee batteries** to-do list as "CR2032 × 2 to buy", next to the ones Shepherd works out from your devices. Tick one when you have bought them and it goes. Adding the same type again adds to its count. An AI agent can give a count from 1 to 99 ("add four AAA to the battery shopping list") and asks before it adds. Home Assistant keeps these, not the app, so they are not in the app's backup. The to-do list has to be on (see [Integration and Card](Integration-and-Card.md)).

**Device names.** "How is the *name* doing" needs the device's whole name, as Shepherd or Home Assistant shows it, so that a question about anything else ("How is the weather doing?") is left to Home Assistant. Capitals and punctuation don't matter: "hall door" finds "Hall_Door". "Shepherd status of *part of the name*" and the battery sentence take part of a name when only one device has it: "Shepherd status of landing" finds "Motion Landing". When several devices fit, or none, Shepherd says so and offers up to three names.

**The built-in agent** understands these English sentences, with or without the question mark:

- which devices have problems · do any of my devices have issues · are there any problems with my devices · what does Shepherd say
- is anything offline · are any devices offline · which devices are offline · what is offline
- which batteries are due · which batteries need changing · what batteries do I need to buy · do I need new batteries
- how is the *name* doing (the whole name) · Shepherd status of the *name* · Shepherd report on the *name* (part of the name will do)
- what is my network score · what is the mesh score · how healthy is my network
- I changed the battery in the *name* · I have replaced the batteries in the *name* · I put a new battery in the *name*
- what went wrong on the network · what went wrong with my network last night · were there any incidents today · Shepherd incidents
- Shepherd map advice · Shepherd router advice · where should I add a router · which router should the *name* use
- Shepherd mute the *name* until tomorrow · Shepherd ignore the *name* for a day ("Shepherd" and the time are needed, so that "mute the TV" stays with Home Assistant)
- add CR2032 batteries to the battery list · add an AAA battery to my battery shopping list · Shepherd add CR2032 to the shopping list ("add milk to my shopping list" stays with Home Assistant)

They need Home Assistant 2025.10 or later, and are English only for now.

**AI agents** (a conversation agent that is allowed to control Home Assistant through **Assist**) get the same ten as tools and can be asked in your own words, in any language the agent speaks: `ShepherdProblems`, `ShepherdOffline`, `ShepherdBatteriesDue`, `ShepherdDeviceStatus`, `ShepherdNetworkScore`, `ShepherdBatteryReplaced`, `ShepherdIncidents`, `ShepherdMapAdvice`, `ShepherdMuteDevice` and `ShepherdAddBatteryToShoppingList`. The same names work as intents in your own [custom sentences](https://www.home-assistant.io/voice_control/custom_sentences/), with these slots:

| Intent | Slots |
| --- | --- |
| `ShepherdDeviceStatus`, `ShepherdBatteryReplaced` | `device` |
| `ShepherdIncidents` | `hours`: how far back to look, 1 to 720 (default 24) |
| `ShepherdMapAdvice` | `device` (optional) |
| `ShepherdMuteDevice` | `device`; `hours`, 1 to 720. Without `hours` Shepherd asks for how long and mutes nothing |
| `ShepherdAddBatteryToShoppingList` | `battery_type`, such as `CR2032`; `count`, 1 to 99 (default 1) |

Things to ask an AI agent:

- "What went wrong on the network last night?" · "Any incidents this week, and what caused them?"
- "Which router should the hall sensor use?" · "Do I have any single points of failure?" · "Where should I add a router?"
- "Mute the garage plug until tomorrow." · "Stop the alerts for the shed sensor for three days."
- "Add two CR2032 to the battery shopping list."

The answers name devices, never addresses. The map advice needs a [routing scan](Network-Map.md), and says so when there is none. Where to add a router needs areas on your devices.

The network score needs a version of the app that sends it; until then Shepherd says it has no score yet.

## Actions

The integration adds these actions for automations and scripts. Pick the device by name with `device_id`. In YAML, `ieee` takes an IEEE address instead.

**Battery replaced**, **Mute device** and **Add note** take Zigbee2MQTT, ZHA and Matter devices. The device list of **Reconfigure** and **Firmware update** shows only Zigbee2MQTT devices. In YAML both take a ZHA device too, with [Allow changes to ZHA](ZHA-and-Matter.md#allow-changes-to-zha) on, unless it is a lock, an alarm or marked critical. See [ZHA and Matter](ZHA-and-Matter.md).

| Action | What it does | Fields |
| --- | --- | --- |
| `z2m_tracker.battery_replaced` | Records a battery change. Also updates Battery Notes when it tracks the device. | `device_id`; `date` (default today); `battery_type`, to save the type at the same time; `brand`, the brand of the new batteries (see [Batteries](Batteries.md)) |
| `z2m_tracker.mute_device` | Stops the tracker flagging problems with a device, the same as **Ignore** in the app. | `device_id`; `checks` (default all; any device check, such as `late`, `lqi_stuck` or `router_hopping`); `duration` (default until you unmute it in the app) |
| `z2m_tracker.run_network_scan` | Starts a [routing scan](Network-Map.md) on a Zigbee2MQTT network. | `base_topic` (default every network) |
| `z2m_tracker.reconfigure` | Reconfigures a Zigbee2MQTT device. Wake a battery device first. | `device_id` |
| `z2m_tracker.ota_update` | Installs a [firmware update](Firmware-Updates.md). Leave out the device to install every available update. Returns which devices were queued and which failed. | `device_id` |
| `z2m_tracker.add_note` | Adds a line to the end of a device's note. | `device_id`; `text` |
| `z2m_tracker.pause_alerts` | [Pauses alerts](Alerts-and-Notifications.md), the same as **⋮ → Pause alerts** in the app. Health still lists problems; those still there when the pause ends are sent once. | `minutes` (1–43200; leave empty to pause until you resume) |
| `z2m_tracker.resume_alerts` | Ends a pause now. Problems found during the pause that are still there are sent. | none |
| `z2m_tracker.import_history` | Scans Zigbee2MQTT's files and Home Assistant's registries again for older devices and names. The same as **⋮ → Import history** in the app. See [Backup and data](Backup-and-Data.md). Returns `devices_found`, `new_devices` and `new_events`. | none |
| `z2m_tracker.store_device` | Marks a device, or every device in a [storage group](Devices-and-History.md), as stored: no health checks, and time offline doesn't count against it. | `device_id` or `group` (the group's name) |
| `z2m_tracker.resume_device` | Starts monitoring a stored device or storage group again. | `device_id` or `group` |
| `z2m_tracker.set_critical` | Marks a device as critical, or clears the mark. | `device_id`; `critical` (default on) |
| `z2m_tracker.forget_device` | Deletes the history of a device that has been removed from its network. It can't be undone, and a device still on a network is refused. | `ieee` (or `device_id` while Home Assistant still has the device) |
| `z2m_tracker.adjust_battery_stock` | Sets how many spare batteries of a type you have, or adds to or takes from the count. Returns the new count. | `battery_type`; `count` or `change` |
| `z2m_tracker.get_issues` | Answers with the devices that need attention: `device`, `area`, `network`, `issue`, `check`, `detail`, `severity`, `critical`. | `severity`: `warning` (default), `info` or `all` |
| `z2m_tracker.get_devices` | Answers with the tracked devices: name, area, network, vendor and model, `availability` and since when, `last_seen`, `battery` and how many issues each has. | `state`: `all` (default), `online`, `offline` or `removed`; `area`; `network` (its name in the app, such as `Main`, or its base topic) |
| `z2m_tracker.get_batteries_due` | Answers with the devices that need a battery soon, how many of each type that takes (`needed`), the spares you have (`stock`) and what is left to buy (`to_buy`). Rechargeable devices are listed with `rechargeable: true` and left out of `needed` and `to_buy`. | `days` (default 30) |
| `z2m_tracker.get_device_report` | Answers with everything Shepherd holds on one device: model and firmware, signal and battery figures, route, outages, open issues and its latest events. For a bug report or a closer look. The note and asset details are never included. | `device_id` or `ieee`; `redact` (default on) hides the name, addresses, area, network and the free text of issues and events |

Wrong input, such as a device the tracker doesn't know, stops the action with a message that says what was wrong. The actions are ready as soon as the integration starts, even while the app is slow to answer.

These actions, and ticking items on the battery to-do list, are for administrators. Automations and scripts can still call them. A user who isn't an administrator gets **Unauthorized**, and the cards show them the devices without notes or asset details.

### Example: a morning message listing what is offline

The four `get_` actions return data, so call them with `response_variable`. They also let an Assist conversation agent that can run scripts answer "which Zigbee devices are offline?".

```yaml
triggers:
  - trigger: time
    at: "07:30:00"
actions:
  - action: z2m_tracker.get_devices
    data:
      state: offline
    response_variable: offline
  - condition: template
    value_template: "{{ offline.count > 0 }}"
  - action: notify.notify
    data:
      title: "{{ offline.count }} Zigbee devices offline"
      message: "{{ offline.devices | map(attribute='device') | join(', ') }}"
```

### Example: bring the Christmas lights back on 1 December

```yaml
triggers:
  - trigger: time
    at: "08:00:00"
conditions:
  - condition: template
    value_template: "{{ now().month == 12 and now().day == 1 }}"
actions:
  - action: z2m_tracker.resume_device
    data:
      group: Christmas lights
```

### Example: record a battery change by scanning a tag

Stick an NFC tag on the device, and scan it after changing the battery:

```yaml
triggers:
  - trigger: tag
    tag_id: hall-motion
actions:
  - action: z2m_tracker.battery_replaced
    data:
      device_id: 4f1c9e0a7b2d4c6e8f01a2b3c4d5e6f7
      brand: Panasonic
```

`brand` is optional, and needs app 1.5.0 or newer. A brand that isn't on your list in the app yet is added to it.

### Example: mute a device while it's unplugged

```yaml
actions:
  - action: z2m_tracker.mute_device
    data:
      device_id: 4f1c9e0a7b2d4c6e8f01a2b3c4d5e6f7
      checks:
        - offline
      duration:
        days: 2
```

### Example: pause alerts during Zigbee work

Turn a helper on before you work on Zigbee2MQTT, and off when you're done:

```yaml
triggers:
  - trigger: state
    entity_id: input_boolean.zigbee_maintenance
    to: "on"
    id: start
  - trigger: state
    entity_id: input_boolean.zigbee_maintenance
    to: "off"
    id: stop
actions:
  - choose:
      - conditions:
          - condition: trigger
            id: start
        sequence:
          - action: z2m_tracker.pause_alerts
            data:
              minutes: 240
      - conditions:
          - condition: trigger
            id: stop
        sequence:
          - action: z2m_tracker.resume_alerts
```

The 4-hour limit means alerts come back even if you forget to turn the helper off.
