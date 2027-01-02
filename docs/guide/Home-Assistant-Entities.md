# Home Assistant entities

The app adds a few entities to each Zigbee2MQTT device Home Assistant already knows, so they appear on that device's page and can be used in automations. They're created through MQTT discovery, so you don't need the integration for them. ZHA devices get the same ones [from the integration](#zha-devices).

Turn them on or off with **Settings → Home Assistant entities → Add entities to Zigbee devices** (`ha_entities`). Turning it off removes them.

## Which devices get them

The entities attach to the device Zigbee2MQTT created in Home Assistant, so only Zigbee2MQTT devices get them this way. These don't:

- **Devices from other sources**, such as ZHA, Matter, Wi-Fi and Z-Wave. They have no Zigbee2MQTT device in Home Assistant to attach to. ZHA devices get theirs [from the integration](#zha-devices); the others have none. The first time the app starts without Zigbee2MQTT, it removes the entities it made while it read Zigbee2MQTT, so they don't stay behind as unavailable. See [ZHA and Matter](ZHA-and-Matter.md).
- **Devices marked Not listened to**, from a network the app no longer reads (a base topic you removed from `base_topics`, or the other Zigbee stack after a switch). Their entities are removed. If the app listens to that network again, they come back.
- **The coordinator and removed devices.**

A stored device keeps its entities. Its checks are off, so **Needs attention** stays off while it's stored.

## Per-device entities

| Entity | Type | Enabled by default | For |
| --- | --- | --- | --- |
| **Needs attention** | Binary sensor (problem) | Yes | All devices. On when the device has a warning. The `issues` attribute lists every current problem, warnings and info. |
| **Reading frozen** | Binary sensor (problem) | Yes | Devices with monitored readings (temperature, humidity and so on). On when a reading is [frozen](Health-Checks.md). |
| **Reconfigure** | Button | Yes | All devices. Same as **Reconfigure** in the tracker. |
| **Battery replaced** | Button | Yes | Battery devices. Records a battery replacement dated today. |
| **Battery last replaced** | Sensor (date) | Yes | Battery devices. |
| **Signal (24 h avg)** | Sensor | No | All devices. Average link quality over the last 24 hours. |
| **Uptime (30 days)** | Sensor (%) | No | All devices. See [Health checks](Health-Checks.md). |
| **Battery days left** | Sensor (days) | No | Battery devices. See [Batteries](Batteries.md). Unknown until there's enough data. |
| **Battery type** | Sensor | No | Battery devices. |
| **Connected via** | Sensor | No | End devices. The router it connected through in the last routing scan. |

Enable the ones that are off by default from the device's page, under the entity's settings. **Settings → Home Assistant entities** shows how many entities are published.

The entities become unavailable when the app stops, and come back when it starts.

## ZHA devices

With the [Shepherd integration](Integration-and-Card.md) installed, every ZHA device the app reads gets the entities in the table above on its own page in Home Assistant, with the same names and the same ones enabled. **Reconfigure** is the exception: use ZHA's own on the device's page.

- **They follow the same setting**, **Add entities to Zigbee devices** (`ha_entities`), which is on by default. A mains device gets one enabled entity, or two when it has monitored readings. A battery device gets up to four. The rest are added disabled.
- **They need Home Assistant 2025.8 or newer.** Older versions can't put an entity on another integration's device without making Shepherd a second owner of it, so there you get none.
- **The device stays ZHA's.** Shepherd doesn't become an owner of it, and removing it works as before.
- They go when the device leaves ZHA, when the app no longer lists or reads it, and when you turn the setting off. A device you pair again gets them back.
- The state is written when it changes. Signal, uptime and battery figures are read every 2 minutes at most, or sooner when something else changed. The `issues` attribute of **Needs attention** isn't kept in the history.
- **Battery replaced** counts once a day per device. Only an administrator, or an automation, can press it.
- Entities you don't want on one device can be disabled on its page and stay disabled.

## Mesh score sensor

Each Zigbee2MQTT network also gets a **Mesh score** sensor (0 to 100), on a device named after its base topic. The first network's is `sensor.zigbee2mqtt_mesh_score`. Its attributes hold the parts of the score: `devices_online`, `devices`, `average_link_quality`, `devices_with_backup_route`, `devices_in_routing_scan`, `open_problems` and `score_a_week_ago`. See [Health checks](Health-Checks.md) for how the score is worked out.

## Sensors with a stand-in

A sensor with a [stand-in](Devices-and-History.md#stand-in) gets one sensor or binary sensor for the two, on a device of its own with the name you gave it. A reading goes straight on when it arrives, so motion lights don't wait. The entity has the right device class and unit, and these attributes:

| Attribute | What it holds |
|---|---|
| `in_use` | The name of the device it shows now, empty when neither works. |
| `stand_in_active` | `true` while the stand-in is in use. |
| `since` | When it last switched. |
| `sensor`, `stand_in` | The names of the two devices. |
| `sensor_problem`, `stand_in_problem` | Why one can't be used: `offline`, `silent`, `stuck`, `impossible`, `removed`, `resting`, `unfollowed`, `no_reading` or `bridge` (its Zigbee2MQTT is offline). |
| `leak_reported_by` | Leak sensors only: the devices that say wet. |

After a restart of Shepherd of more than 15 minutes, the entity is unknown until a sensor sends its next reading.

## Is Shepherd running

The app can't alert you about its own death, so it gives Home Assistant a way to notice. With **Home Assistant entities** on, a device named **Shepherd app** holds one binary sensor, **Running** (`binary_sensor.z2m_device_tracker_app_running`, device class running):

| State | Means |
| --- | --- |
| On | The app is connected to the broker and said so within the last 5 minutes. |
| Off | The app stopped. It says so itself on a clean stop, and the broker says it for the app when the connection drops (MQTT last will). |
| Unavailable | Nothing was heard from the app for 5 minutes: it hangs, or it went down together with the broker. An Off that lasts 5 minutes also turns into this. |

The app says `online` on `z2m_tracker/status` every minute, and the sensor expires after 5 minutes without it. Unlike the per-device entities it is never tied to the app's availability, so it stays in place to show Off.

To be told, import the [Tell me when Shepherd stops](Blueprints.md#tell-me-when-shepherd-stops) blueprint. The integration has a sensor for the same job that needs no MQTT, **Connected** (see [Integration and card](Integration-and-Card.md#sensors)).

## Examples

### Notify when anything needs attention in one room

```yaml
triggers:
  - trigger: state
    entity_id:
      - binary_sensor.kitchen_motion_needs_attention
      - binary_sensor.kitchen_door_needs_attention
    to: "on"
actions:
  - action: notify.mobile_app_your_phone
    data:
      message: >
        {{ state_attr(trigger.entity_id, 'friendly_name') }}:
        {{ state_attr(trigger.entity_id, 'issues') | join(', ') }}
```

### Reconfigure a sensor automatically when its reading freezes

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.bedroom_climate_reading_frozen
    to: "on"
actions:
  - action: button.press
    target:
      entity_id: button.bedroom_climate_reconfigure
```

Entity IDs follow your device names, so check the real ones on the device's page.

## Leftover devices

A device removed from Zigbee2MQTT can stay in Home Assistant with all its entities unavailable. The app lists these under **Leftover in Home Assistant** and can remove them for you. It uses Home Assistant's newer remove command when only the MQTT integration owns the device, and the older one on older Home Assistant versions. See [Health checks](Health-Checks.md).

## How it works

The app publishes discovery messages under `homeassistant/<component>/z2m_tracker/<ieee>_<key>/config`, and each device's state as JSON on `z2m_tracker/<ieee>`. The entities attach to the existing device using Zigbee2MQTT's own identifier (`zigbee2mqtt_<ieee>`). Each network's mesh score is on `z2m_tracker/network/<base topic>`, and each sensor with a stand-in on `z2m_tracker/pair/<id>`. Availability is on `z2m_tracker/status`, where the app repeats `online` every minute; the **Running** sensor's config is on `homeassistant/binary_sensor/z2m_tracker/app_running/config`. The buttons send `PRESS` to `z2m_tracker/<ieee>/reconfigure` and `z2m_tracker/<ieee>/battery_replaced`.

State is refreshed every minute. Nothing is sent while the broker is away; everything is published again when the app reconnects.
