# Community ratings

> **Please rate your devices.** The ratings only exist because people share them. One rating takes about a minute, and every one helps the next person choose a Zigbee device that works.

Community ratings show what other Zigbee Tracker users think of each device model, in the spirit of the Battery Notes device library.

## Rate a device

1. Open **Zigbee Tracker** in the sidebar and go to **Upkeep → Community**. **Rate your devices** lists every model on your network that nobody has rated yet. The **Community** line in the **Elsewhere** card on **Health** takes you there too.
2. Press **Rate** next to a model, or open any device and pick the **Community** tab on its page. Then press **Share your experience**.
3. Pick **Recommend**, **It's OK** or **Avoid**, any tags that fit and an optional comment. The comment is public.
4. Leave **Attach my stats for this model** on to add the numbers the tracker measured for that model: uptime over 30 days, drop-outs a month, median link quality and battery life between changes. They make the ratings much more useful.
5. Press **Continue on GitHub**. A pre-filled GitHub issue opens in a new tab. Press **Create** there.

<p align="center"><img src="https://github.com/tempus2016/z2m-device-tracker/releases/download/v2.0.0/rate-a-device.png" alt="The Share your experience form" width="420"></p>

You need a GitHub account. On a phone, the GitHub Android app can open the rating form empty. Press **Copy report** in the share panel first, then paste the report into the form if it's empty. A report pasted as plain text, without the form's headings, is still read.

No tracker? Use the [device rating form](https://github.com/tempus2016/z2m-device-tracker/issues/new?template=device_rating.yml) directly.

## What is shared

The dialog shows exactly what will be posted before you leave the app, and nothing is posted until you press **Create** on GitHub.

| Included | Never included |
| --- | --- |
| Vendor, model, firmware version | Device names |
| Zigbee2MQTT version and adapter type | Areas and floors |
| How many of the model you have, and for how many months | IEEE addresses |
| Verdict, tags and comment | Anything else about your Home Assistant |
| Your stats, only if you leave **Attach my stats for this model** on | |
| A reporter code | |

The reporter code is a hash of a random ID kept in the app's data folder plus the model. A newer report from you replaces your older one for the same model. The code can't be linked back to you, or across models. Reports are public GitHub issues released under [CC0](https://creativecommons.org/publicdomain/zero/1.0/).

## Browse the ratings online

The [device ratings page](https://tempus2016.github.io/z2m-device-tracker/ratings.html) lists every rated model, no tracker needed: the models people recommend, the ones to avoid, and early reports for models that don't have 5 reports yet. Filter by device type, like motion sensor or plug, and press a model to open its Zigbee2MQTT device page. It's rebuilt each time the ratings file changes on GitHub.

## Reading the ratings

Once a model has at least 5 reports, its device's **Community** tab shows:

- the verdict: **Recommended**, **Mixed** or **Avoid**, with how many people chose each;
- the measured numbers other people shared, with your own next to them;
- the most common tags, the firmware people rate best, and a few recent comments.

**Upkeep → Community** lists **Your rated models**, then **Browse all N rated models** adds every other rated model with a search box, which is useful before you buy.

The **Rated poorly by others** check shows a device whose model is rated **Avoid** under **Worth a look** on Health. It never notifies unless you set it to **Show and notify** in **Settings → Checks** (`community_avoid` in `notify_checks`). The integration's summary card can list models rated Avoid or Mixed with `show_community: true` (see [Integration and card](Integration-and-Card.md)).

The stats only count devices in use. Time a [stored device](Devices-and-History.md) spends offline doesn't count against its model.

## How the ratings are built

A bot checks each report and closes the issue. Once a week the reports are rebuilt into `community_ratings.json`, keeping the newest report per person per model. A report from a GitHub account less than 30 days old counts once the account is that old. The file ships with the app, and the app downloads the newest copy from GitHub once a day unless **Fetch new ratings** in **Settings → Community ratings** is off (`community_ratings_fetch`, see [Configuration](Configuration.md)).
