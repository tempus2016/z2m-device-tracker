# Alerts and notifications

When a check finds a new problem, or a device joins or leaves, the app sends an alert. Each alert goes to every channel you've turned on in **Settings → Notifications** (the gear at the top of the sidebar):

| Channel | Setting | Notes |
| --- | --- | --- |
| Home Assistant notification | **Home Assistant notifications** | Clears itself when the problem goes away. |
| Automation event | **Automation event** | Fires `z2m_tracker_alert`. On by default. |
| Notify action | **Mobile notifications** | Any notify action, for example `notify.mobile_app_your_phone`. |

![Settings → Notifications: Send alerts, the channels, Mobile notifications, Quiet hours and Escalate unanswered alerts](../images/settings-alerts.png)

The app can also post alerts to a webhook, ntfy or Telegram by itself: see [Alerts without Home Assistant](#alerts-without-home-assistant).

With the integration, warnings are also listed under Settings → Repairs in Home Assistant. **Show problems in HA Repairs** turns that off. See [Repairs](Integration-and-Card.md#repairs).

Each channel is sent on its own, so one that fails doesn't stop the others. **Send test notification** sends one alert through every channel that's on, so you can check they work.

Which problems send alerts is set per check in **Settings → Checks**: **Off**, **Show in Health**, or **Show and notify**. See [Health checks](Health-Checks.md).

## How alerts work right now

Alert settings sit in several places: Notifications, Where alerts go, Checks, Thresholds, each device's page and the ⋮ menu. The **How alerts work right now** card at the top of **Settings** reads them all and says what happens, as a few sentences in the order a message meets them:

- critical devices, when you have any: their delay, where the message goes, and who it goes to next if nobody answers;
- every other device: the offline delay, whether quiet hours hold the message, and where it goes;
- low batteries: the level, and how long a repeat is held;
- how many other checks send a message, how many only show in Shepherd and how many are off. **Show the checks** lists them;
- the weekly and daily summaries;
- what is muted now, and whether alerts are paused.

The card changes nothing. The links under each sentence (**Delay**, **Where it goes**, **Quiet hours** and so on) take you to the setting behind it.

Above the sentences, the card warns when two settings work against each other, each with a **Fix** button that goes to the setting. It warns when:

- checks are set to notify, but **Send alerts** is off;
- alerts are on, but there is no notify action and no other place to send them, so they only show inside Home Assistant, only fire the automation event, or go nowhere;
- a place in **Where alerts go** is switched on but not set up;
- quiet hours start and end at the same time (nothing is held), or cover 18 hours or more of the day;
- escalation is on with no **Send to**, sends to the same notify action as the first alert, or is only for critical devices when no device is critical;
- devices are marked critical, but the Offline check doesn't notify, or their delay isn't shorter than the normal one.

Tokens, the webhook's secret and its full address never show in the card: a webhook is named by its host only.

## Test settings before you save them

**Test these settings** in **Settings → Notifications** and **Settings → Thresholds** opens a window where you can try other values and see how many alerts the last 30 days would have given. You can change the offline delays, how long repeated alerts are held, the low battery and weak signal limits, quiet hours and which checks notify.

Choose the values and press **Test on history**. You get:

- the number of alerts with your settings now and with the new values;
- a chart with both numbers for each day, and a table with both for each check;
- the differences by name, such as a device you would no longer have been told about;
- what the test can't show.

![Test alert settings: the number of alerts now and with the new values, a chart by day and a table by check](../images/replay.png)

Nothing is saved until you press **Apply**. **Cancel** leaves everything as it was. A setting that comes from your settings file can't be changed here either.

The test runs the real alert rules on what Shepherd has stored, with quiet hours, router outages and power cuts included. Not everything is stored for 30 days, so the result says how many days it covers, and names the checks that cover fewer:

| Check | Worked out from | Reaches back |
| --- | --- | --- |
| Offline | Each device's list of outages | 30 days, or since Shepherd was installed |
| Weak signal (Zigbee and Matter) | Hourly link quality | 13 days |
| Low battery | The battery level of each day | 30 days, to the day |
| Every other check | The record of past problems | 31 days, or since that record began |

- For the checks in the last row only **notify or not** can be tested, not their own limits. A check that was off left no record, so the test says it can't count it.
- The test uses today's devices. Devices that are removed, stored or off on purpose now are left out, and so are problems you ignore for good.
- Times you paused alerts aren't kept, so both numbers include alerts you didn't get then.
- On a very large or unstable network the test may cover fewer days to stay quick. It says so.

## Suggestions for quieter alerts

When your own habits show that an alert is more noise than help, **Settings → Notifications** lists up to five suggestions at the top, each with the numbers behind it:

| Suggestion | Shown when |
| --- | --- |
| Stop notifications for a check | You ignored it at least 5 times, on 3 or more devices and on different days, in the last 90 days. Or at least 10 of its problems on 3 or more devices cleared within 15 minutes in the last 30 days, and most of them did. |
| A longer offline delay | At least 10 times in the last 30 days, on 3 or more devices, a device came back within 15 minutes of passing the delay, and most did. |
| Ignore a check on one device for 30 days | You ignored it there on 3 different days, or it cleared within 15 minutes at least 5 times. |

Nothing changes until you press the button, and the message that follows has **Undo**. **Test these settings** opens the [test window](#test-settings-before-you-save-them) with the change filled in. **Not now** hides a suggestion for 90 days. A check that no longer notifies still shows on the Health tab.

- Shepherd keeps a list of the problems you ignore since version 4.2.0, so suggestions based on that take a while to appear.
- It can't see whether you read a notification, or whether you fixed a problem yourself. It only counts what you ignored and how fast problems cleared.
- Smoke, gas, CO and leak detectors and [critical devices](#critical-devices) are protected. Shepherd never suggests ignoring anything on them. If you have one, it only suggests stopping checks that say nothing about whether a device works, such as firmware updates. A detector that isn't marked critical also rules out a longer offline delay.
- Problems with a network or the coordinator are never in the suggestions.

## When alerts are sent

- A problem alerts **once**, when it first appears. It doesn't repeat while the problem lasts.
- When the problem clears, its Home Assistant notification is dismissed. If it comes back later, it alerts again, but see [Hold repeated alerts](#hold-repeated-alerts).
- Problems that already exist when the app first starts don't alert. The same goes for existing problems when you turn a check's alerts on: you're only told about new ones.
- [Ignored](Health-Checks.md) problems don't alert. Nor do problems you snooze with **Snooze 7 days** in a Health row's ⋮ menu, while the snooze lasts.
- [Stored devices](Devices-and-History.md) get no checks, so they never alert.
- Devices that are [off on purpose](Devices-and-History.md#devices-off-on-purpose), as the Off Duty integration says, get no checks either while they are off.
- **Send alerts** off stops everything, including the weekly and daily summaries. Your other choices are kept. With the integration, Settings → Repairs in Home Assistant stays empty too.
- While alerts are [paused](#pause-alerts), or during [quiet hours](#quiet-hours), alerts are held and sent later, or not at all.
- When a router goes offline, or a room loses power, the devices affected don't alert on their own. See [Router outages and power cuts](#router-outages-and-power-cuts).
- A network that goes offline at its usual time doesn't alert. See [Expected outages](#expected-outages).

## Hold repeated alerts

![Settings → Thresholds: offline delays, Hold repeated alerts for, and the limits for readings, batteries and signal](../images/settings-thresholds.png)

A reading that hovers at its limit (15 %, 16 %, 15 %) would alert each time it crosses. So once a **Low battery**, weak signal or signal drop alert has cleared, the same alert for that device isn't sent again for 24 hours. The problem still shows on Health the whole time.

Set the time in **Settings → Thresholds → Hold repeated alerts for** (`alert_repeat_hours`, 0 to 168). `0` sends it every time. Offline alerts are never held.

## What a problem affects

A device with a problem lists the Home Assistant automations, scripts and scenes that use it. On Health, open **Used by …** under the problem's row (for example "Used by 2 automations, 1 script") to see them, each with a link to its editor. The same list shows in the device page's **What to do** block. Its alerts get a line such as "Used by: Hall lights at night, Leak shut-off (+2 more)", so you know what has stopped working before you open anything.

- The list is looked up for devices with problems and for [critical devices](#critical-devices). If a lookup fails, it's tried again after 1, 5 and 15 minutes.
- Device joined and Interview failed alerts have no Used by line, because nothing uses a device that has only just joined.
- An item that Home Assistant's editor can't open, such as one written in YAML without an ID, is listed without a link.

## When a device alerts

`offline_alert_minutes` counts from the moment Zigbee2MQTT marks the device offline, not from its last message. Zigbee2MQTT only does that after its own availability timeout: by default 10 minutes for mains devices and 25 hours for battery devices, or a timeout set for the device in Zigbee2MQTT's `configuration.yaml`. So with the defaults, a mains device alerts about 70 minutes after it goes quiet (10 + 60), and a battery device about 26 hours later (25 h + 60 min).

The **When it alerts** card on each device's page shows its own steps: its last message, when Zigbee2MQTT marks it offline (its own timeout or the mains or battery default), the offline alert delay, and [Expected reporting](Devices-and-History.md) if you've set it. If Zigbee2MQTT availability is off for the device, only **Not heard from** applies, after 2 days.

To change the Zigbee2MQTT timeout, go to Zigbee2MQTT's **Settings → Availability** for all devices, or set `availability` → `timeout` under one device in its `configuration.yaml`. For a device that should report more often than that, set [Expected reporting](Devices-and-History.md) instead.

With ZHA, ZHA's own availability timeouts decide when a device is offline, and the offline alert delay applies on top. See [ZHA and Matter](ZHA-and-Matter.md).

### Stopped reporting and the learned rhythm

The app learns how often each device reports, and how long it normally sleeps, by time of week. Once a device is learned (after 7 days and 30 reports), **Stopped reporting** only alerts when a silence is unusual for that device at that time. A device that reports only when something happens, like a button, isn't flagged for silence. This is on by default (`learn_rhythm`, **Settings → Checks**).

**Normal for this device** on a Stopped reporting alert accepts the current silence until the device reports again, then learns it for that time of week. See [Health checks](Health-Checks.md).

## Router outages and power cuts

When a router goes offline, the devices that route through it often follow. The Offline check groups them. A device whose router in the last routing scan that saw it is offline (or that router's router, and so on) shows under that router on Health. The router gets one problem and one notification, for example "Router offline: Landing plug - 6 devices that route through it are offline too".

- The devices behind it don't alert on their own while the router is down.
- When the router comes back, devices still offline 5 minutes later become normal problems and alert as usual.
- Devices that were never in a routing scan, and routers whose Offline check is ignored, aren't grouped.
- Repairs in Home Assistant follow the same grouping. Each device's own entities still show it offline.

A power cut looks different: several mains devices in one room drop together, while the battery devices there carry on. When 3 or more mains devices in the same Home Assistant area go offline within 11 minutes of each other, and at least one battery device in that area is still online, they become one problem and one notification, for example "Power loss in Garage? - 4 mains devices in Garage went offline within 6 s of each other". If one of them is a [critical device](#critical-devices), it leads the alert, so the alert goes out on the critical device's shorter delay.

Devices already grouped under an offline router aren't counted again. Devices without an area, and devices whose Offline check is ignored, aren't grouped.

## Expected outages

Some setups take the network down on a schedule: a nightly Zigbee2MQTT restart, a backup that stops it, a router that reboots at 03:00. When a network has gone offline for under two hours, starting within the same 90 minutes of the day, on at least 4 of the last 7 days, an outage that starts in that window is expected.

- An expected outage still shows on Health, as **Expected outage** with its usual time and length, but sends no alert.
- If it runs on more than 30 minutes past the end of that window, it becomes a normal **Network offline** alert. An outage at another time of day alerts as usual.
- Nothing is set by hand. It stops applying within a week of the schedule stopping.

It's on by default. Turn off **Settings → Checks → Expected outages** (`expected_outages`) to be alerted every time. See [Configuration](Configuration.md).

## Pause alerts

![The Pause alerts window: 30 min, 1 hour, 4 hours, until tomorrow 08:00 or until you resume](../images/pause-alerts.png)

Use **⋮ → Pause alerts** before planned work, such as a Zigbee2MQTT upgrade, re-pairing or a power cut. Pick **30 min**, **1 hour**, **4 hours**, until 08:00 (the app's time zone), or **Until I resume**. While alerts are paused:

- Health keeps checking and lists problems as normal. A banner on every tab shows when the pause ends and how many new problems are waiting.
- No problem alerts are sent. When the pause ends, or you press **Resume now**, problems that are still there are sent once. Problems that came and went during the pause are never sent.
- Device joined, Device left and Interview failed alerts are not sent, and not sent later either. They still show in **Activity**, which opens from Health.
- Notifications already in Home Assistant stay until their problem clears after the pause.
- Nothing [escalates](#escalation).
- The weekly and daily summaries and **Send test notification** still go out.

The pause survives an app restart. **⋮ → Resume alerts** ends it early. Changing an alert setting during a pause marks the problems already found as sent, the same as it does outside a pause.

With the integration, the actions `z2m_tracker.pause_alerts` and `z2m_tracker.resume_alerts` do the same from automations. See [Assist and actions](Assist-and-Actions.md#actions).

## Critical devices

Turn on **Critical device** in the **About** card on a device's page for devices that must never fail quietly: smoke and leak sensors, the freezer plug, the heating. A critical device:

- gets an Offline alert after `critical_offline_minutes` (default 5) instead of `offline_alert_minutes`. Set it in **Settings → Thresholds → Critical device offline for**;
- shows a **Critical** tag on its page, in the device list and on Health, and has its own **Critical** filter in the device list;
- sends its alerts with the title starting **Critical:**, and with `critical: true` in the [`z2m_tracker_alert` event](#the-z2m_tracker_alert-event);
- alerts straight away during [quiet hours](#quiet-hours);
- leads a [power loss](#router-outages-and-power-cuts) alert for its room.

Alerts to the notify action (**Mobile notifications**) for a critical device also carry the Companion app's high-priority data: `priority: high` and `ttl: 0` (Android, delivered straight away), and `push: interruption-level: time-sensitive` (iOS, shown through Focus modes).

When you [replace](Replacing-a-Device.md) a critical device, the new one is critical too.

## Buttons on phone alerts

Alerts sent to the notify action through the Home Assistant Companion app come with buttons:

| Button | What it does | On |
| --- | --- | --- |
| **Mute 24 h** | Mutes that check on that device for 24 hours, the same as muting it on the device page. On a router outage alert it mutes the router's Offline check, which also quiets the devices behind it. | Device alerts |
| **Ping** | [Pings](Devices-and-History.md) the device and sends the reply time, or that it didn't answer, as a second notification. | Mains devices that can be pinged |
| **Battery replaced** | Records a battery change today, the same as **Battery replaced** on the device page (and in Battery Notes, if the device has it). | Low battery and Battery running down alerts |

Tapping the alert opens the device in Shepherd. Alerts about a whole network, a group, joins and leaves, the quiet hours summary and the weekly summary have no buttons; tapping them opens Shepherd.

Each alert's buttons carry a one-use code. A button works once, for 7 days, and only for the device and check the alert was sent for. Anything else is ignored and written to the app's log. The app hears the buttons through Home Assistant's `mobile_app_notification_action` event, so they work without the integration.

Alerts also carry a `tag`, so a repeat of the same alert replaces the old one on the phone.

The buttons are on by default. If your notify action isn't the Companion app and rejects the extra data, turn off **Settings → Notifications → Buttons on phone alerts** (`alert_actions`). See [Configuration](Configuration.md).

## Quiet hours

Turn on **Quiet hours** in **Settings → Notifications** and set **From** and **to**. Between those times, new problem alerts and Device joined, Device left and Interview failed alerts are held instead of being sent. The times are in the app's time zone and can cross midnight. Alerts for [critical devices](#critical-devices) still go out straight away.

When quiet hours end, one notification sums up the night, titled "Shepherd overnight: N issues, M resolved". It lists:

- the problems that are still open;
- the ones that appeared and cleared during the night, with their times;
- the held join, leave and interview alerts.

Problems listed as still open count as alerted, so they aren't sent again one by one. If nothing happened, no summary is sent. Held alerts are kept in the app's data, so they survive a restart.

The options are `quiet_hours`, `quiet_start` and `quiet_end`. See [Configuration](Configuration.md).

## Escalation

Turn on **Escalate unanswered alerts** in **Settings → Notifications** to send an alert again to a second person when nobody acts on it. Set **Escalate after** and **Send to** (a notify action). The repeat is titled "Unanswered: …".

- An alert counts as answered when the device is pinged, when any button on its phone alert is pressed, or when the problem goes away: fixed, muted or ignored.
- Each problem escalates once. If it clears and comes back, that's a new problem.
- With **Only for critical devices** on (the default), only alerts for [critical devices](#critical-devices) escalate.
- During quiet hours only critical devices escalate; the rest wait until quiet hours end. Nothing escalates while alerts are paused.
- Join, leave and interview alerts and the overnight summary never escalate.

The options are `escalate_enabled`, `escalate_hours`, `escalate_service` and `escalate_critical_only`. See [Configuration](Configuration.md).

## Alerts without Home Assistant

The app can also post alerts by itself, without Home Assistant: to a webhook, to [ntfy](https://ntfy.sh) and to Telegram. This is how the Docker image tells you about a problem when it has no Home Assistant, and it keeps alerts coming while Home Assistant is down. Set the places up in **Settings → Where alerts go**: fill in a place, press **Save**, press **Send test**, then switch it on.

These places get the same messages as the notify service, after the same rules: only checks set to notify, [quiet hours](#quiet-hours), pause, ignored and snoozed problems and held repeats all apply. The overnight digest, the weekly and daily summaries, escalated alerts and **Send test notification** go to them too. They get no message when a problem clears, and no buttons.

| Place | What you enter | What is sent |
| --- | --- | --- |
| ntfy | The server (`https://ntfy.sh` or your own), a topic, and an access token if the topic is protected | A message with the alert's title and text. Critical devices are sent with the highest priority. |
| Telegram | Your bot's token from BotFather and the chat id | A plain text message from your bot. Send the bot a message first, or Telegram won't let it write to you. |
| Webhook | An `http://` or `https://` address, and optionally a secret | A JSON `POST`. The secret is sent in the `X-Shepherd-Secret` header, so the receiver can check who is calling. |

A webhook gets this body. `event` is `alert`, `summary` (the overnight digest and the weekly and daily summaries) or `test`; `check`, `device`, `ieee`, `network` and `critical` are only there for an alert, and `escalated: true` is added to an escalated one.

```json
{
  "event": "alert",
  "check": "offline",
  "device": "Sim Loft Thermostat",
  "ieee": "0xf00dcafe00000001",
  "network": "zigbee2mqtt",
  "title": "Zigbee: Sim Loft Thermostat - Offline",
  "message": "No message for 2 h.",
  "critical": false,
  "time": "2026-12-03T22:40:00Z"
}
```

Each place shows its last result: when it was last sent and **delivered**, or the error, such as `HTTP 403 Forbidden`. A place that fails or hangs doesn't stop the others. The app gives up on a request after 15 seconds and doesn't follow redirects, so enter the final address.

Tokens, the secret and the webhook address are stored with the app's options (with the Docker image, `/data/options.json`) and are never sent back to the page: it shows **Saved, hidden** and, for the webhook, only the host. They are left out of the log and of bug reports. On a public ntfy server anyone who knows the topic can read it, so pick a topic that is hard to guess.

## Joins and leaves

**Device joined**, **Device left** and **Interview failed** alerts come from Zigbee2MQTT's own events. ZHA sends no join or leave events, so with ZHA a device appearing in ZHA's device list alerts as **Device joined**, and one going from it as **Device left**.

## The `z2m_tracker_alert` event

Every alert fires this event (unless **Automation event** is off), with this data:

| Field | Example | What it is |
| --- | --- | --- |
| `kind` | `battery_low` | The check key, or `joined`, `left`, `interview failed`, `test`, `digest` for the [quiet hours](#quiet-hours) summary, or (**Next release**) `z2m_update` for a [Zigbee2MQTT update](Health-Checks.md#what-an-update-changes) that changes something of yours. |
| `ieee` | `0x00158d0001a2b3c4` | The device's IEEE address. For a network problem, `network:<base topic>`. |
| `name` | `Hall motion` | The device's name. |
| `title` | `Zigbee: Hall motion - Low battery` | The notification title. |
| `message` | `Battery at 12%.` | The notification text. |
| `network` | `zigbee2mqtt` | The base topic of the device's network. |
| `key` | `battery_low:0x00158d0001a2b3c4` | A unique key for this problem. |
| `critical` | `true` | Only there for a [critical device](#critical-devices). The title then starts with `Critical:`. |
| `escalated` | `true` | Only there when the alert is sent again by [escalation](#escalation), with `service` set to where it went. |

### Example: flash a light when a device goes offline

```yaml
triggers:
  - trigger: event
    event_type: z2m_tracker_alert
    event_data:
      kind: offline
actions:
  - action: light.turn_on
    target:
      entity_id: light.hall
    data:
      flash: short
```

### Example: sound the siren for a critical device

```yaml
triggers:
  - trigger: event
    event_type: z2m_tracker_alert
    event_data:
      critical: true
actions:
  - action: siren.turn_on
    target:
      entity_id: siren.hall
```

### Example: send only some alerts to your phone

Leave **Mobile notifications** empty and pick the alerts in an automation instead:

```yaml
triggers:
  - trigger: event
    event_type: z2m_tracker_alert
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.kind in ['offline', 'network_offline', 'joined'] }}"
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "{{ trigger.event.data.title }}"
      message: "{{ trigger.event.data.message }}"
```

## Weekly summary

![Settings → Weekly summary: the weekly summary with its day and hour, and the daily summary](../images/settings-summary.png)

Once a week the app sends a short summary:

- how many devices are active;
- what needs attention (up to eight, by name);
- batteries to buy for the next 60 days;
- devices that joined or were removed this week;
- how many times each network went offline this week;
- the [reliability goals](Monthly-Review.md#reliability-goals) that are behind or missed this month.

Turn it on or off with **Send a weekly summary** in **Settings → Weekly summary**, set the day and hour under **When**, or **Send one now** to see it. It goes to the same notification channels as alerts, and also fires a `z2m_tracker_summary` event with `title` and `message`, so you can send it anywhere:

```yaml
triggers:
  - trigger: event
    event_type: z2m_tracker_summary
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "{{ trigger.event.data.title }}"
      message: "{{ trigger.event.data.message }}"
```

The options are `weekly_summary`, `summary_day` (0 is Monday) and `summary_hour`.

## Daily summary

Turn on **Send a daily summary** in **Settings → Weekly summary** (`daily_summary`, off by default) for one short message a day at the same hour as the weekly one. It lists:

- what needs attention now;
- what's new since the previous day's summary;
- what cleared since then.

Batteries to buy are added when a message goes out anyway. So is **Waiting on someone**: problems [given to a person](Health-Checks.md#who-is-dealing-with-it) whose reminder day has come, each listed once.

- No message is sent on a day with no open problems and nothing cleared.
- On the day the weekly summary goes out, the daily one is skipped.
- **Send today's now** sends it straight away, without changing what the next one compares against.

It goes to the same channels as the weekly summary, and fires the `z2m_tracker_summary` event with `daily: true`.
