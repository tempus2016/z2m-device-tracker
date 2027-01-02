# Changelog

## 4.6.0-beta.1

A test version of 4.6.0. Everything new is for Zigbee2MQTT: Shepherd can now do most of what you open Zigbee2MQTT for. Update the app and the integration together, and make a backup first.

### Added
- **Zigbee2MQTT groups** (**Network → Groups**). Make, rename, switch and delete groups, and change their members, settings and scenes. Make a group from a room, and check that every member follows. ([#517](https://github.com/tempus2016/z2m-device-tracker/pull/517)) ([#525](https://github.com/tempus2016/z2m-device-tracker/pull/525))
- **Remove, block and interview a device**, and restart Zigbee2MQTT, from Shepherd. ([#521](https://github.com/tempus2016/z2m-device-tracker/pull/521))
- **Firmware** can wait until the device wakes up, be stopped, and go back a version. ([#520](https://github.com/tempus2016/z2m-device-tracker/pull/520))
- **Device options, reporting settings and bindings** of Zigbee2MQTT devices can be read and changed. ([#522](https://github.com/tempus2016/z2m-device-tracker/pull/522))
- **Zigbee2MQTT's log**, and debug logging that turns itself off. ([#523](https://github.com/tempus2016/z2m-device-tracker/pull/523))
- **Put everything back** after a device is paired again. ([#526](https://github.com/tempus2016/z2m-device-tracker/pull/526))
- **Changes made in Shepherd** are listed with what was there before, and can be undone. Snapshots of the whole setup can be compared. ([#528](https://github.com/tempus2016/z2m-device-tracker/pull/528))
- **What a Zigbee2MQTT update changes for your home**, on Health and as a dashboard card, and afterwards in Settings. ([#527](https://github.com/tempus2016/z2m-device-tracker/pull/527)) ([#531](https://github.com/tempus2016/z2m-device-tracker/pull/531)) ([#533](https://github.com/tempus2016/z2m-device-tracker/pull/533))

### Changed
- With Zigbee2MQTT 2.15, Shepherd says which device settings failed and why. ([#524](https://github.com/tempus2016/z2m-device-tracker/pull/524))

### Fixed
- **Worse since the upgrade** points to **Network → Coordinator**. ([#516](https://github.com/tempus2016/z2m-device-tracker/pull/516))

## 4.5.0

Fewer false warnings, a history of every problem, and sources you can switch in Shepherd itself. Update the app and the integration together.

### Added
- **Problem history** (**Activity → Problems**). Every warning of the last 31 days with when it opened, when it cleared and how long it lasted, and at the top the ones that keep coming back. ([#507](https://github.com/tempus2016/z2m-device-tracker/pull/507))
- **Choose sources and networks in Settings.** **Settings → Sources** switches each source and adds or removes Zigbee2MQTT networks, with **Save and restart**. Buttons on phone alerts, expected outages, the Z-Wave dropped commands limit and the scan time limit have controls in Settings too. ([#509](https://github.com/tempus2016/z2m-device-tracker/pull/509))
- **What became of it?** When a device has been offline for 14 days, Health offers to put it away, replace it or remove it. Set the number of days in **Settings → Stored devices**. ([#508](https://github.com/tempus2016/z2m-device-tracker/pull/508))
- **Devices that go quiet together** are one problem and one alert: five or more of one network within 11 minutes. ([#503](https://github.com/tempus2016/z2m-device-tracker/pull/503))
- **Dismiss** on **Worse since the upgrade**. It stays away for that upgrade and comes back only if a later one is also worse. ([#512](https://github.com/tempus2016/z2m-device-tracker/pull/512))

### Changed
- **What is plugged in** has one row per outlet, with its name, how it is doing and its power. The settings open under it. ([#514](https://github.com/tempus2016/z2m-device-tracker/pull/514))
- **Stopped reporting** waits as long as a device is normally silent, when it reports only if something happens. Until a new device is learned, others of its model set the limit. ([#503](https://github.com/tempus2016/z2m-device-tracker/pull/503))
- **Battery draining fast** says so when the cold may be the cause. ([#502](https://github.com/tempus2016/z2m-device-tracker/pull/502))
- **History** shares its room between networks, so a restless one can't push the others out, and leaves out incidents that touched nothing. Both are switches in **Settings → History**. ([#505](https://github.com/tempus2016/z2m-device-tracker/pull/505))

### Fixed
- **Link quality stuck** no longer flags a device that reads 255, the top of the scale, or one whose other readings still change. ([#513](https://github.com/tempus2016/z2m-device-tracker/pull/513))
- **Not like itself** no longer flags a small battery drop, or opens and clears all day. The smallest drop is in Settings. ([#502](https://github.com/tempus2016/z2m-device-tracker/pull/502))
- **Measurement stuck** skips the voltage of battery devices, which is normally flat. ([#502](https://github.com/tempus2016/z2m-device-tracker/pull/502))
- **A device paired again** shows as online from its next message. ([#504](https://github.com/tempus2016/z2m-device-tracker/pull/504))
- **Less work for Home Assistant.** Shepherd no longer reads the whole registry again when something it doesn't use changes. ([#506](https://github.com/tempus2016/z2m-device-tracker/pull/506))

## 4.4.0

The largest update so far. Shepherd can now look after ZHA and Z-Wave devices as well as watch them, reads Philips Hue, deCONZ and anything else you pick in Home Assistant, and helps with the big jobs: a move between ZHA and Zigbee2MQTT, a new channel or coordinator, and a battery day. Update the app and the integration together.

### Added
- **Changes to ZHA devices** (beta). With **Allow changes to ZHA** on, Shepherd can install firmware, reconfigure, rename and ping ZHA devices, pair new ones with live progress and install codes, and manage ZHA groups and bindings. Off by default. ([#467](https://github.com/tempus2016/z2m-device-tracker/pull/467), [#468](https://github.com/tempus2016/z2m-device-tracker/pull/468), [#469](https://github.com/tempus2016/z2m-device-tracker/pull/469))
- **Shepherd's sensors on ZHA devices.** The integration adds the same entities Zigbee2MQTT devices have, such as Needs attention and Battery last replaced, to the device's page in Home Assistant. Needs Home Assistant 2025.8 or newer. ([#482](https://github.com/tempus2016/z2m-device-tracker/pull/482))
- **Changes to Z-Wave devices** (beta). With **Allow changes to Z-Wave** on: ping a node, rebuild its routes and install its firmware. Off by default. ([#470](https://github.com/tempus2016/z2m-device-tracker/pull/470))
- **Philips Hue and deCONZ** (beta). Two new sources that show the devices behind your bridge or gateway, read only through Home Assistant. ([#465](https://github.com/tempus2016/z2m-device-tracker/pull/465))
- **Watch anything in Home Assistant** (beta). The new source `picked` follows any device or entity you pick, with an optional limit for how often it should change. ([#466](https://github.com/tempus2016/z2m-device-tracker/pull/466))
- **Move between ZHA and Zigbee2MQTT** (**Upkeep → Maintenance**). An ordered checklist that follows along and carries each device's history over. ([#473](https://github.com/tempus2016/z2m-device-tracker/pull/473))
- **Change the channel or swap the coordinator.** Shepherd checks what to know before, and shows afterwards which devices came back. ([#471](https://github.com/tempus2016/z2m-device-tracker/pull/471))
- **Can I do without this router?** Unplug it for a day and Shepherd says how the rest of the network coped. ([#460](https://github.com/tempus2016/z2m-device-tracker/pull/460))
- **Play back** on the map runs through past routing scans and marks what changed. ([#472](https://github.com/tempus2016/z2m-device-tracker/pull/472))
- **Walk test.** Carry a device round the home and see how well each room is heard. ([#480](https://github.com/tempus2016/z2m-device-tracker/pull/480))
- **Bluetooth coverage per room** (**Network → Signal**), with where another proxy would help. ([#478](https://github.com/tempus2016/z2m-device-tracker/pull/478))
- **Battery day** (**Upkeep → Batteries**). One list of every battery to change, what to take along and what to buy. **Battery life by brand** now also says which brand costs least. ([#459](https://github.com/tempus2016/z2m-device-tracker/pull/459))
- **Rechargeable cells.** Number them, and Shepherd says where each one is, how long it lasts and when it is worn out. ([#474](https://github.com/tempus2016/z2m-device-tracker/pull/474))
- **Stand-in.** Give a sensor a second one, with one Home Assistant entity that always shows the one that works. Zigbee2MQTT only. ([#463](https://github.com/tempus2016/z2m-device-tracker/pull/463))
- **What is plugged in.** Tell Shepherd which appliance a power-measuring plug feeds, and the new check **Appliance not running as usual** says when it stops, never stops or uses more. Zigbee2MQTT only. ([#462](https://github.com/tempus2016/z2m-device-tracker/pull/462))
- **Motion sensor not seeing right.** A new check for a sensor that still reports but no longer sees anybody. Zigbee2MQTT only. ([#461](https://github.com/tempus2016/z2m-device-tracker/pull/461))
- **Reliability goals** (**Upkeep → Review**), such as 99.5 % online for your critical devices, followed month by month. ([#479](https://github.com/tempus2016/z2m-device-tracker/pull/479))
- **A fuller year review**, with earlier years and a picture that leaves out device names. ([#458](https://github.com/tempus2016/z2m-device-tracker/pull/458))
- **A photo per device** that shows where it is. Photos stay in the app, and the location in the picture is removed. ([#477](https://github.com/tempus2016/z2m-device-tracker/pull/477))
- **Look up a model** before you buy it (**Upkeep → Community**), and tell others how a firmware update went. ([#476](https://github.com/tempus2016/z2m-device-tracker/pull/476))
- **Other homes.** A short, read-only summary of Shepherd in a second home on Health. Off by default. ([#481](https://github.com/tempus2016/z2m-device-tracker/pull/481))

### Changed
- The sidebar feels better on a phone: buttons clear of the home bar, no rows that stay grey after a tap, and names cut short show in full when the mouse rests on them. ([#488](https://github.com/tempus2016/z2m-device-tracker/pull/488))
- The device page always has a **Battery replaced** button. ([#474](https://github.com/tempus2016/z2m-device-tracker/pull/474))
- The new checks show on Health but don't notify unless you turn that on.
- The new text is translated into every language. ([#487](https://github.com/tempus2016/z2m-device-tracker/pull/487))

### Fixed
- Parts of a device that Home Assistant 2026.9 and newer files separately, such as one side of a double switch, now count as the device: its last report, Identify button, automations and leftovers. Matter devices are no longer listed once per part. ([#489](https://github.com/tempus2016/z2m-device-tracker/pull/489))
- The text about a new Zigbee channel no longer says every device needs pairing again: most follow, some may not. ([#471](https://github.com/tempus2016/z2m-device-tracker/pull/471))

## 4.3.0

Shepherd now helps you fix a device, step by step, and remembers what worked. It can watch a freezer or fridge, put back settings a device lost, show which automations depend on your weakest devices, and tell you what the microwave really does to your signal. Update the app and the integration together.

### Added
- **Help me fix this**, on Health and on the device page, for a device that is offline, stopped reporting or has a weak signal. One thing to try at a time, in the order your data suggests, and Shepherd checks live whether it helped. Nothing is sent to a device unless you press a button. ([#451](https://github.com/tempus2016/z2m-device-tracker/pull/451))
- **Repair log** on the device page: what you tried and whether it worked. Shepherd adds battery changes, pairing again, reconfigures and firmware updates itself when the device had a problem, and works out the result after 3 days. When the problem returns it says, for example, "Last time: New battery, worked for 4 months". Notes stay in Shepherd and its backups. ([#452](https://github.com/tempus2016/z2m-device-tracker/pull/452))
- **Freezer or fridge.** Mark the sensor in it on its device page, and the new check **Freezer or fridge too warm** speaks up when it is above its limit for 2 hours, well above its own normal for 4 hours, slowly warming over two weeks, or silent for 6 hours. Zigbee2MQTT and ZHA. ([#450](https://github.com/tempus2016/z2m-device-tracker/pull/450))
- **Device settings** on the device page. Pairing again or new firmware can put a device's own settings back to factory values. Shepherd lists what changed, with **Put back** and **Keep the new value**, and the new check **Settings changed by themselves** shows it on Health. Zigbee2MQTT devices only. ([#453](https://github.com/tempus2016/z2m-device-tracker/pull/453))
- **Copy settings to others**: give chosen settings to other devices of the same model, with the old and new values shown first. Zigbee2MQTT devices only, never to locks or critical devices. ([#453](https://github.com/tempus2016/z2m-device-tracker/pull/453))
- **Automations at risk** (**Upkeep → Maintenance**). Ranks the automations, scripts and scenes that depend on a device with a real problem, with the weakest device, why, and what to do. ([#449](https://github.com/tempus2016/z2m-device-tracker/pull/449))
- **Interference log** (**Network → Radio**, Advanced mode). Mark when the microwave runs or when you add an access point, and Shepherd compares link quality with ordinary times. It says "no clear effect" when there is none, and never claims a cause. Zigbee networks only. ([#454](https://github.com/tempus2016/z2m-device-tracker/pull/454))

### Changed
- An offline device on Health now leads with **Help me fix this**. **Replace** moved into its menu.
- The new checks show on Health but don't notify unless you turn that on.
- The new text is translated into every language.

### Fixed
- The list of ignored alerts on a device's page never showed. ([#448](https://github.com/tempus2016/z2m-device-tracker/pull/448))
- **Battery draining fast** could give the usual rate as "-0.00% a day". ([#447](https://github.com/tempus2016/z2m-device-tracker/pull/447))

## 4.2.0

Shepherd now helps before something breaks: check your home before a holiday, test your smoke and leak sensors, try a firmware update on one device first, and see which automations point at something that is gone. ZHA gets routing scans, coordinator backups and the reading checks. Update the app and the integration together.

### Added
- **Holiday check** (**Upkeep → Maintenance**). Pick when you leave and when you are back, and get one list of what may need attention first: safety sensors, then low batteries and batteries that won't last the trip, offline devices, weak signal, routers many devices depend on and maintenance that falls due. Batteries that can't be judged are listed too. Your dates are not saved. ([#442](https://github.com/tempus2016/z2m-device-tracker/pull/442))
- **Safety tests** (**Upkeep → Maintenance**). Start a test, press the button on your smoke, gas, CO and leak sensors, and Shepherd ticks off each signal that arrives and keeps a log. A reminder can bring the test back every 30 days. It shows that the signal gets through, not that the sensor detects smoke, gas or water, and your sirens and automations react as they do to a real alarm. Zigbee2MQTT devices only. ([#440](https://github.com/tempus2016/z2m-device-tracker/pull/440))
- **Broken automations** (**Upkeep → Maintenance**). Lists the automations, scripts and scenes in Home Assistant that name a device or entity that is missing or disabled, with the new name when it was renamed. Shepherd never changes an automation. Templates are not read. ([#435](https://github.com/tempus2016/z2m-device-tracker/pull/435))
- **After a power cut** (**Upkeep → Maintenance**). Shows which lights, plugs and switches come on, stay off or go back to what they were when the power returns, and changes many at once, with Undo. Zigbee2MQTT devices only. ([#437](https://github.com/tempus2016/z2m-device-tracker/pull/437))
- **Try one first** (**Upkeep → Updates**). With the same update waiting for several devices of one model, Shepherd updates one, watches it for 48 hours against its week before, and then offers **Update the rest**. The rest never starts by itself. Zigbee2MQTT devices only. ([#436](https://github.com/tempus2016/z2m-device-tracker/pull/436))
- **Test these settings** (**Settings → Notifications** and **Thresholds**). Try other alert settings and see how many alerts the last 30 days would have given, now and with the new values. Nothing is saved until **Apply**. ([#438](https://github.com/tempus2016/z2m-device-tracker/pull/438))
- **Suggestions for quieter alerts** (**Settings → Notifications**), from problems you ignored and problems that cleared within minutes, each with its numbers. Smoke, gas, CO and leak detectors and critical devices are never made quieter. ([#443](https://github.com/tempus2016/z2m-device-tracker/pull/443))
- **End devices per router** (**Network → Map**) and the check **Router filling up**. Routers don't report how many devices they take, so the limit is a guide; set your own under **Most end devices** on the router's page. ([#441](https://github.com/tempus2016/z2m-device-tracker/pull/441))
- **Open longer than usual.** A check that learns how long each door or window usually stays open at that time of day. Zigbee2MQTT devices only. ([#445](https://github.com/tempus2016/z2m-device-tracker/pull/445))
- **Report for a helper.** A text about a device or a whole network to paste in a forum post or GitHub issue, without names, areas or addresses. Shepherd shows it and sends it nowhere. ([#444](https://github.com/tempus2016/z2m-device-tracker/pull/444))
- **ZHA: reading checks.** **Reading not changing**, **Measurement stuck**, **Impossible reading** and **Sensors that disagree** now work for ZHA devices, and their last readings show on the device page. ([#433](https://github.com/tempus2016/z2m-device-tracker/pull/433))
- **ZHA: routing scan and coordinator backups.** Shepherd keeps the backups ZHA makes, shows what changed between them and warns when there is no recent one. With the new option **Allow changes to ZHA** (off by default) it can also start a routing scan and make a backup. ([#434](https://github.com/tempus2016/z2m-device-tracker/pull/434))

### Changed
- **Reading not changing** and **Measurement stuck** notify by default, so an existing ZHA install can get new alerts.
- The ZHA additions were tested against a simulated ZHA network, not real hardware. Please report what you see.
- The new text, and the Reports tab and Off Duty text from 4.1.0, are translated into every language. ([#421](https://github.com/tempus2016/z2m-device-tracker/pull/421))

### Fixed
- An offline device could gain a message in **Reports per day** and the **Reports** tab each time Home Assistant restarted, because Zigbee2MQTT sends its last known state again. Those are left out now. Needs `last_seen` turned on in Zigbee2MQTT. ([#425](https://github.com/tempus2016/z2m-device-tracker/issues/425))

## 4.1.0

A device's page has a new Reports tab that shows when the device was busy or quiet, hour by hour, and what it was sending. **Group members offline** can now be ignored for one group. Update the app and the integration together.

### Added
- **Reports tab on the device page.** The last 7 days of messages by hour, coloured against the device's own usual hour, with a dot where something happened: it went offline or came back, joined, moved, got new firmware, or a routing scan found it on another router. Choose an hour to see how many messages came in, how many only repeated the same values and which readings changed. The **Reports per day** tile opens it. What changed is recorded for Zigbee2MQTT devices only, from this version on, and kept for 8 days. ([#409](https://github.com/tempus2016/z2m-device-tracker/issues/409))
- **Group members offline: snooze or ignore one group.** The problem has **Snooze 7 days** and **Ignore** in its menu, for that one group. Ignored groups are listed under **Settings → Ignored alerts**. ([#416](https://github.com/tempus2016/z2m-device-tracker/issues/416))

### Fixed
- The **More** menu in the About card was cut off when a device opened as a full page, so its actions could not be reached. On a phone it could also run off the left side of the screen. ([#414](https://github.com/tempus2016/z2m-device-tracker/issues/414))
- **Group members offline** counted members whose Offline check you had ignored. They are now left out, and with no other member offline there is no problem. ([#416](https://github.com/tempus2016/z2m-device-tracker/issues/416))

### Changed
- **PyYAML 6.0.5**, which fixes reading of merge keys after 6.0.4 and limits very long base 60 numbers (CVE-2026-142207).
- The text on the new Reports tab is in English in every language for now.

## 4.0.0

A large release about making Shepherd easier to read and quicker to use. Health now tells you what to do first and groups the rest by cause. A Simple mode hides the expert pages and uses plain words. The Devices tab gains a Rooms mode, the device page a headline strip, and technical words explain themselves. There is a wall view for a tablet and a floor plan card for dashboards. Every language is fully translated. Underneath, the page downloads only what changed and updates rows in place, which matters most on big networks. Update the app and the integration together.

### Added
- **Do these first.** With four or more problems, a card at the top of **Health** names up to three actions that clear the most: power a router back on, change batteries of one type, bring a network back, update a device with a known firmware fault. Each says how many problems it fixes and has one button to the right place.
- **Problems grouped by cause.** Below it, Health lists problems in groups that open and close: Offline, Signal and range, Batteries, Readings, Updates, Settings worth a look, Tidy-up. Every problem keeps its own buttons.
- **Simple and Advanced mode.** One switch in the toolbar (in the menu on a phone) and under Settings. Simple keeps Map and Floor plan under Network, and Batteries, Updates, Maintenance and Review under Upkeep; the expert pages are hidden, the most common problems are worded plainly, and the device page hides Messages, bindings, reporting and traffic until you ask for them. Nothing is removed: links to a hidden page still open it. The choice is stored in the app, so it follows you to every browser. Existing installs stay on Advanced; new installs start on Simple.
- **Rooms mode on the Devices tab.** A **List | Rooms** switch groups devices by Home Assistant area, one card per room, worst first, with up to three problems, how many are fine and updates waiting. A room opens in place. Devices with no area sit in a last card. Search and filters still apply, and saved views remember the mode.
- **Headline strip on the device page.** Battery (90 days), signal (7 days, with the device's weak-signal limit) and reports per day (7 days) as small trend tiles with one plain sentence each, such as "About 5 days left", "Steady" or "As usual". A tile with no data is left out.
- **Help on technical words.** Labels such as Link quality, Router or Interview have a dotted underline and open a short explanation, with this device's own value against your limit where there is one and a link to the new **Glossary** page in the guide. New setting under Appearance & data: **Show help on technical words**, on by default.
- **Wall view.** One read-only status page for a tablet on the wall: a large state line, a clock, the worst problems, one tile per network and the next battery due. Open it at `#wall`, from the menu or from the search box. `#wall?dark` or `#wall?light` forces a theme. It says when the connection is lost and how old the data is.
- **Floor plan card.** New dashboard card `custom:z2m-tracker-floorplan-card` shows a floor plan drawn in the app with a health dot for every placed device: filled for fine, a ring for a problem, a cross for offline, with a legend that counts each. Hover, focus or tap a dot for the device and its issues. It has a visual editor and updates live.
- **Settings: search, changed marks and reset.** Search highlights the matching words and counts "N of M settings". Every setting that differs from its default shows a **Changed** pill and the default value, a **Changed N** chip lists only those, and a reset arrow puts one setting back, with Undo.
- **Every language is complete.** All 13 languages are fully translated in the sidebar, the dashboard cards, the app options and the integration. The newly filled strings are machine translations that were then checked a second time against each language's hand-written strings; they are still counted as awaiting a native speaker's review on the site's Translations page, and Settings says so when your language has them. `scripts/i18n_fill.py` and CONTRIBUTING.md explain how to review a string.
- **Off Duty.** With the [Off Duty](https://github.com/tempus2016/off-duty) integration installed, a device that is off on purpose (its plug is off, out of season, a holiday) is left alone: no check runs on it, it raises no alert and its time offline is not counted as an outage. The device list shows "Off duty" instead of "Offline", and the device's page says since when and why. Devices that follow another device's rule are covered too. Nothing to set up; without Off Duty nothing changes.
- **Ghost router: snooze or ignore one.** A ghost router row has **Snooze 7 days** and **Ignore** in its menu, both with Undo, for that one router. Ignored routers are listed under **Settings → Ignored alerts**.

### Changed
- **The page downloads only what changed.** A refresh used to fetch all page data; it now fetches the devices and sections that differ. On a 300-device network that is about 2 kB instead of 131 kB.
- **Rows update in place.** A background refresh on Devices, Rooms and Health replaces only the rows that changed. Scroll position, keyboard focus, ticked boxes and open menus stay, and a changed row fades briefly (not with reduced motion).
- **Faster first open.** The scripts for Network, Settings, Activity, the setup guide and search load when first needed: a cold open of Health downloads about a quarter less.
- **Faster on big networks.** Health checks and page data are worked out for the devices that changed, not for all of them. With 300 devices a refresh after one change takes about 35 ms of server time instead of more than a second; with 1,000 devices about 130 ms.
- **Phone layout.** Every page, tab, settings section and dialog was checked at 360 and 390 px. Long names no longer push pages sideways, menus and dialogs stay on screen, and tap areas are larger.
- **Accessibility.** The page title follows the open tab or device, Enter on a device row works, Escape closes menus and returns focus, contrast of focus rings, state text and hovered rows meets WCAG AA in both themes, and small targets have a 24 px hit area. The guide has an Accessibility section.
- Older Chinese and German strings that still used the previous product name now say Shepherd.
- The app's two largest source files are split into smaller modules. Nothing changes in use.

### Fixed
- A removed router with no power could be reported as a ghost router for days, because other routers still listed it at LQI 0. An address that every device lists at LQI 0 is now left out, and one already reported clears at the next scan. ([#391](https://github.com/tempus2016/z2m-device-tracker/issues/391))
- The **Muted now** line counted two ignored ghost routers on one network as one.
- **Do these first** could leave out the most serious action, depending on the order of the problems.
- **Expected reporting for many devices** hid every device it could not set, instead of showing it with the reason.
- The app's log no longer gets an `API /api/wait failed` error each time Home Assistant restarts.

## 3.5.2

Shepherd now speaks Turkish, and the fix for ESPHome Bluetooth proxies that showed twice after an update works on a real Home Assistant. Update the app and the integration together.

### Added
- **Turkish.** The sidebar, the dashboard cards, the app options and the integration are translated into Turkish. Pick **Türkçe** under **Settings → Language**. Thanks to @aktastarik for the integration translation.

### Fixed
- An ESPHome Bluetooth proxy could still show twice under **Network → Bluetooth** after an ESPHome update, with a false **Bluetooth receiver offline** alert. The 3.5.1 fix matched the old and new address by name, but Home Assistant puts the address at the end of a proxy's name, so the names never matched. Names are now compared without that address. Rows left over from earlier updates clear by themselves.

### Changed
- The battery library is updated from Battery Notes (2,426 devices).
- The community ratings list is updated (86 models).

## 3.5.1

A fix for ESPHome Bluetooth proxies that still showed twice after an ESPHome update. Update the app; the integration only changes its version number.

### Fixed
- An ESPHome Bluetooth proxy updated with ESPHome could still show twice under **Network → Bluetooth**, the old address offline with a false **Bluetooth receiver offline** alert. After an update a proxy can switch between its Bluetooth address and its Wi-Fi MAC, and Home Assistant keeps only the new one, so the 3.2.2 match never applied. Shepherd now also treats a gone receiver as the same proxy when a live one has the same name and an address from the same ESP32. Rows left over from earlier updates clear by themselves.

## 3.5.0

A large release. Shepherd now watches for more kinds of trouble: a device that stops behaving like itself, two sensors in a room that disagree, a removed router that is still relaying, routers that fail to deliver, a coordinator that runs hot, and battery levels that can't be trusted. It runs a routing scan by itself after the mesh changes, names a likely cause for a daily signal dip, and allows for the cold in battery estimates. Working in it is quicker: one search box for everything, saved views, more bulk actions with Undo, a note on what changed since you last looked, and a setup guide on a new install. Home Assistant gets a sensor that turns off when Shepherd itself stops, four more Assist tools and three more dashboard cards. Update the app and the integration together.

### Added
- **Jump to anything.** Ctrl+K (Cmd+K on a Mac), `/`, or the new search button in the toolbar opens one search box for devices (by name, area or model), every tab and sub-view, Settings sections and the menu's actions. Every word typed must match. `/` used to focus the Devices filter.
- **Your views.** The Devices tab can save the current search, filter, protocol and sort under a name and apply it again with one click. Each view shows how many devices match now. Up to 20, kept with the app's settings (`saved_views`), so they follow you to every browser.
- **What changed since you last looked.** Open Shepherd after six hours or more away and a note at the top of **Health** sums up new and cleared problems, firmware updates, battery changes and devices added, removed or renamed, with **Show** to open Activity for that span.
- **More bulk actions, with Undo.** With devices ticked on the Devices tab, **More** also offers stop ignoring, mark critical or not critical, set a reporting profile and add a maintenance task. Every bulk action ends with **Undo**. Undo now stays for 10 seconds everywhere, and unbinding a device offers it too.
- **Setup guide.** A new install opens a three-step guide once: what Shepherd found, which devices matter most (smoke, gas and leak sensors start ticked as critical) and where alerts go, with a test message. Every step can be skipped. It stays in the menu as **Setup guide**. An existing install never sees it by surprise.
- **Demo mode.** **Settings → Demo mode** shows an invented home of 24 devices with a month of history, so every screen can be explored. Nothing reaches your network: every action is refused except turning it off. Your real devices are still tracked and alerted on, and the integration always gets real data. A restart turns it off.
- **Not like itself.** A new check compares each device with its own last weeks: many more messages than usual, a battery falling several times faster, or link quality that stepped down and stayed down. It needs 7 days of history.
- **Sensors that disagree.** A new check compares temperature and humidity between devices in the same Home Assistant area. A gap that stays steady for a week is an offset: **Set calibration** adds it to the device's Zigbee2MQTT calibration option after a confirm, and **Not a problem** dismisses the pair.
- **Ghost router.** A new check finds a router that is in no device list but shows as a neighbour of your devices in two routing scans in a row, usually a plug removed from Zigbee2MQTT and left powered. It names the device when the history knows the address. Zigbee2MQTT and ZHA.
- **Failed deliveries by router.** **Network → Map** counts the last 7 days of delivery errors from Zigbee2MQTT's log against the router each device was behind in the last routing scan.
- **Scan after a change.** When a device joins, moves to another router or is removed, or a router goes offline or comes back, Shepherd runs one routing scan 30 minutes later and shows what moved on **Network → Map**, with **Before and after**. At most 4 a day per network, never within 20 minutes of another scan or while pairing is open. New setting **Scan after a change** (`scan_after_change`), on by default. Zigbee2MQTT networks.
- **Likely cause for a daily signal dip.** The daily dip row on **Health** now names a router or area that most of the dipping devices share, a Zigbee channel that overlaps Wi-Fi, or says nothing stands out, and lists the devices that dip.
- **Battery levels that can't be trusted.** Models that sit at 100 % for months and then die, or only report a few coarse steps, get a **Level not trusted** pill. Their estimate comes from how long the last battery lasted, and **Low battery** is raised from time instead of level.
- **Cold-weather battery estimate.** When a device's own temperature has averaged under 10 °C over the last 7 days, its days left are shortened, most for lithium coin cells. The Battery card shows the adjusted date, the date without the cold and the temperature used. The factors are rules of thumb.
- **Coordinator temperature.** **Network → Coordinator** shows the adapter's temperature when Home Assistant has it (found by itself for SMLIGHT adapters, or pick any sensor under **More details**). A new check, **Coordinator hot**, raises an issue after 3 hours at or above the limit (`coordinator_hot_celsius`, default 70 °C).
- **ESPHome and WLED detail.** A Wi-Fi device's Connection card shows free memory (with **Falling** when it drops week on week), loop time, the last reset reason and the reset reasons of the last 30 days, when Home Assistant has those sensors. The **Restarts** check says when restarts are brownouts, watchdog resets or crashes.
- **Install codes.** The pairing dialog takes a device's install code, typed or as the whole text of its QR code, checks it, adds it to Zigbee2MQTT and opens pairing. The code is not stored.
- **Touchlink reset.** **Pair a new device** has **Reset a nearby bulb**: search lists Touchlink devices in range, **Blink** shows which one it is, and **Factory reset** frees a bulb still joined to another hub. Zigbee2MQTT networks.
- **Groups out of step.** **Network → Groups** gets an **Out of step** card: a member that is no longer a device (with **Remove**), a binding to a group that no longer exists, an empty group, and a member without scene support in a group with scenes.
- **Spare devices.** **Upkeep → Models** has a **Spares** card for the models you keep on the shelf. **Replace** tells you when you have a spare of the old model and takes one off the shelf when done.
- **Give a problem to someone.** A problem on **Health** can be given to a person, with an optional reminder in 1, 3 or 7 days. The daily summary lists what is waiting on someone.
- **What Shepherd stores.** **Settings** shows the size of device history, trends, routing scans and coordinator backups and how fast each grows. **Trim** says exactly what it will delete before it does. Nothing is trimmed by itself.
- **How alerts work right now.** A read-only card in **Settings** writes your alert settings as sentences, in the order a message meets them, and warns about settings that silence alerts.
- **Settings from a file.** Shepherd reads `/config/shepherd/settings.json` (the settings export format) when it starts. A setting in the file is locked on the page; removing the file restores the saved values.
- **Running cost of metering plugs.** **Upkeep → Costs** has an **Electricity** table: the kWh a year of every Zigbee2MQTT device that reports its own energy total, and the cost once you set `energy_price`.
- **Signal coverage on the floor plan.** **Colour by → Coverage** shades the plan green, amber or red from the signal of the devices you placed. It is an estimate: Shepherd doesn't know your walls.
- **Search the Not placed list.** While placing devices on the floor plan, a search field filters **Not placed** by name, area, network or address.
- **Save the review as a PDF.** **Upkeep → Review → Save PDF** opens a clean A4 version in the print dialog.
- **Opens on the last known data.** While Home Assistant is slow to answer, the sidebar shows what it knew last time, with a banner saying from when. Changes are refused until live data arrives. The copy is kept in the browser for up to 7 days.
- **Device tabs on one row.** Tabs that don't fit move into a **More** menu, and the tab you last used opens first on the next device.
- **Shepherd stopped sensor.** With Home Assistant entities on, `binary_sensor.z2m_device_tracker_app_running` turns off when the app stops. The integration has a **Connected** sensor that turns off when the app hasn't answered for 5 minutes. New blueprint **Tell me when Shepherd stops**.
- **Four more Assist tools.** Ask what went wrong on the network, where to add a router, mute a device for a while, or add batteries to the battery list.
- **Three more cards.** `custom:z2m-tracker-score-card` (mesh score), `custom:z2m-tracker-incidents-card` (last incidents) and `custom:z2m-tracker-due-card` (batteries due soonest), each with an editor.
- **Translation progress.** The guide site has a Translations page showing how much of each language is translated.

### Fixed
- **Thermostats in external-sensor mode no longer show missed commands.** Commands to `external_temperature_input` (for example on the Aqara E1 radiator valve) now count as answered when the device reports the value as its `local_temperature`. Before, these devices showed 70-80 % missed commands and could raise **Misses commands**.
- **A Bluetooth device read by two integrations is tracked once.** Its name and model no longer flip between the two copies every minute with a "renamed" and "model changed" event.
- **Incident causes name the right network.** On ZHA, Matter, Wi-Fi, Z-Wave and Bluetooth an incident that starts with the whole network going down reads "Likely cause: the Wi-Fi network went down" (with that network's name), not "Zigbee2MQTT or coordinator down". Assist says the same.
- **Low battery flag at a high level.** A device that flags low battery while still reporting a high level now reads "Device reports low battery, though its level reads 100%", not "Low battery · Battery at 100%".
- **A 0 W outlet is no longer called stuck.** **Measurement stuck** leaves a load reading at 0 alone while the device's other meter readings still change, such as a night light on a double socket. A meter that stops reporting altogether is still caught.
- **The daily signal dip is worked out again after a restore.** It could show the old data's result for up to an hour.
- **No traceback when Home Assistant shuts down.** The integration no longer polls after Home Assistant closes its HTTP session.

### Changed
- `/` opens **Jump to anything** instead of focusing the Devices filter.
- Undo stays for 10 seconds everywhere.
- Three guide pictures retaken: the device list, a device's page and the Health tab.

## 3.4.0

Shepherd now handles Zigbee bindings: it shows which switches can control which lights, plugs and groups directly, binds them in one tap, and clears bindings left pointing at a device you removed. Devices can be told to identify themselves, Matter devices can be pinged, and the Matter map now catches full Thread routers and a Thread mesh that has fallen into pieces. Update the app and the integration together.

### Added
- **Ping for Matter devices.** A Matter device's page has a Ping button that asks Home Assistant's Matter integration to ping the device and shows the reply time; hover it to see which of the device's addresses replied.
- **Bindings.** Shepherd now shows which Zigbee2MQTT devices can control which lights, plugs and groups directly, so a switch keeps working when Home Assistant or Zigbee2MQTT is down. A device's page has a **Bindings** card with **Can control** (each light, plug or group it can control, with **Bind**) and **Unbind** on what it is bound to now. **Network → Bindings** shows the whole network: which devices can control others, what is bound (with **Unbind**), and which devices only report. Only pairings that can work are offered: a motion sensor that only reports says so, battery devices are never offered as targets, a group is offered only the controls all its members accept, and older IKEA remotes are offered groups only. **Bind** asks what the binding carries and, for a switch with several buttons, which button. The coordinator binding can't be unbound, and an unbind done in Shepherd never raises **Binding lost**.
- **Thread mesh in pieces.** A new check, on **Health** and **Network → Thread**, warns when the Thread links on one network fall into groups with no link between them, and names the devices in a group without a border router, which can't reach Home Assistant. When every group has a border router it is only info. It reads the Matter server's network topology, whose reports can be out of date, so it says so. A Thread router between the groups joins them up.
- **Identify.** A device's page has **Identify** under **More**: the device blinks, beeps or flashes so you can find it. Zigbee2MQTT devices get it when their definition supports identify, and ZHA and Matter devices when Home Assistant has an **Identify** button for them.

### Fixed
- **Removing a device no longer raises Binding lost on the switches bound to it.** Zigbee2MQTT stops listing a binding once its target is removed, though the binding stays on the switch, so Shepherd flagged it as lost and **Restore** then failed. Those bindings now show on the device's **Bindings** card and on **Network → Bindings** as bound to a removed device, with **Clear**, which removes them from the switch itself (a raw ZDO unbind through Zigbee2MQTT 2.7 or newer). They raise a new **Bound to a removed device** check, which can be muted. If the removed device is paired again with the same address, its bindings count as restored.
- **Thread routers that are full.** On the Matter map, end devices now show which Thread router they connect through (Thread's topology names each device's role, so its link to a router is its parent link), and **Advice** flags a Thread router with 10 or more end devices, the most many Thread routers take. Before, Thread end devices had no parent on the map, so a crowded Thread router was never flagged.
- **Icons on Running costs and Print labels.** The **Running costs** card on **Upkeep** and the **Print labels** action for selected devices showed a question mark instead of their icon.

## 3.3.0

Rechargeable devices now have their own place: they stay off **Batteries to buy** and show under **Needs charging** when they run low. The battery stock count can be typed, and its − and + buttons no longer jump backward on a slow connection. The Matter map reads Thread link quality on the right scale, so a healthy Thread mesh no longer looks weak. Update the app and the integration together.

### Added
- **Rechargeable devices stay off Batteries to buy.** A device whose battery type starts with "Rechargeable" (such as **Rechargeable (built-in)**) is no longer on the shopping list. When it is due it shows in a new **Needs charging** card on **Upkeep → Batteries**, with its level and how long it has left. A **Rechargeable** switch in the device's Battery card overrides the type, for a device that runs on rechargeable AA or AAA cells; **Automatic** goes back to deciding from the type. Rechargeable devices are also left out of the weekly summary's battery line, the battery to-do list, and `needed` and `to_buy` in `z2m_tracker.get_batteries_due`, which lists them with `rechargeable: true`.
- **Type the stock count.** Tap the number in **In stock** to type it, then press Enter or tap away to save. Escape cancels.

### Fixed
- **Matter map on Thread.** Thread reports link quality on a 0-3 scale, and Shepherd read it as Zigbee LQI (0-255), so every Thread link showed red, every Thread router got "only has weak links" advice and **Where to add a router** picked rooms for it. Thread quality is now put on the 0-255 scale (3 shows as 255, 1 as 40, which still counts as weak). On the Matter map, room advice counts only end devices with a battery reading and suggests a Matter-over-Thread device, not a Zigbee plug; Wi-Fi, Ethernet and bridged Matter devices are no longer listed as missing from the analysis; and the legend says **End device**. Scans already stored keep their old values.
- **Battery stock buttons no longer jump backward.** Quick taps on − and + each saved and reloaded everything, and on a slow connection the replies could arrive out of order, so the count jumped back and forth. The number now changes as you tap and quick taps are saved together a moment after the last one.
- **Batteries due no longer counts rechargeable devices.** `sensor.z2m_device_tracker_batteries_due`, with its `devices` and `needed` attributes, and the **Batteries due** count and to-buy line on the summary card now leave out rechargeable devices, in line with the shopping list and the battery to-do list. **Next battery due** still names a rechargeable device when it is the next one to run low.

## 3.2.2

The Replace wizard now carries far more across to a new Zigbee2MQTT device: its settings and options, its groups, a check of what a different model does differently, the automations that pick the old device itself, and a live "Is it working?" card after Apply. Shepherd also suggests a new device as the replacement for an offline one of the same model. Fixes cover a Bluetooth proxy that still showed twice after an update, and firmware notes that left the Upkeep badges stuck. Update the app and the integration together.

### Added
- **Replace copies device settings.** The new device gets the old one's config settings from Zigbee2MQTT (such as occupancy timeout or motion sensitivity) and its device options (such as `temperature_calibration`). Only settings the new model accepts are sent; the rest are listed as left out on the result screen. Identity, network and firmware settings are never copied. New **Device settings** row in the wizard.
- **Replace rejoins Zigbee2MQTT groups.** Shepherd remembers each device's groups, with endpoints, and the new device joins the same groups on Apply. A membership lost in the last 30 days still counts, so a device you already removed can pass its groups on. Groups the new device can't join on a matching endpoint are reported. New **Groups** row in the wizard.
- **Check before you replace.** When the new device is a different model, step 2 lists the readings it doesn't send (with the entity that goes unavailable and the automations or scripts that use it), readings whose unit changes, and values it doesn't take. It still works after the old device is removed.
- **Automations that use the old device itself.** Automations and scripts that pick a device, not its entities, keep pointing at the old one after a replace. The wizard lists them, with a link to each editor and whether the device is a trigger, condition or action.
- **Is it working?** After Apply, a card ticks off the new device's readings as they arrive, for up to 10 minutes. A new check, **Not heard from since replacing**, raises an issue if the new device then stays quiet: after 10 minutes for a mains device, 4 hours for a battery one, watched for 2 days. It doesn't notify unless you set it to **Show and notify** in **Settings → Checks**.
- **Suggested replacements.** When a new, unnamed device joins and it is the same model as one that has been offline for more than an hour, or was removed in the last 30 days, Shepherd suggests it as the replacement on the Health tab and the device's page. **Replace…** opens the wizard at step 2; **Not this one** dismisses the pair for good.

### Fixed
- A Bluetooth proxy updated while Shepherd 3.2.0 was running could still show twice under **Network → Bluetooth** after 3.2.1, with a false **Bluetooth receiver offline** alert and Repairs entry. Shepherd now also matches the old and new address on the proxy's Wi-Fi MAC. An offline receiver also gets a **Forget** button in the Receivers card.
- The **Upkeep** tab and **Updates** badges no longer count an update you held back with a firmware note, so they clear once every offered update is noted. The note also shows ahead of an old failure on the Updates row.

## 3.2.1

### Fixed
- The Matter map on **Network → Map** no longer stays empty when every Thread device talks straight to its border router. It now draws each border router with a line to every device that talks to it, coloured by link quality. Click a border router for its model, Thread network and how many devices use it. Border routers show on the live map only, not in older scans, comparisons or the floor plan. A Matter map with no Thread links at all now says why instead of suggesting a routing scan.
- A Bluetooth proxy that reports a new address after an update no longer shows up twice under **Network → Bluetooth**, with its old address raising a false **Bluetooth receiver offline** alert for two weeks. Shepherd now knows both addresses belong to the same proxy and drops the old one.
- Repairs, join and leave alerts and the summaries no longer say Zigbee for Wi-Fi, Bluetooth, Matter and Z-Wave devices. A Repairs entry now names the device's radio ("Bluetooth: Shed proxy - Bluetooth receiver offline"), an offline network is titled **Network offline: Wi-Fi network** instead of "Zigbee2MQTT offline", and a Z-Wave or Matter device that joins sends **Z-Wave device joined** or **Matter device joined**. Zigbee2MQTT and ZHA wording is unchanged. The daily, weekly and overnight summaries now start with "Shepherd" instead of "Zigbee" (for example **Shepherd daily summary: all clear**), so an automation that matched the old summary title needs updating.

### Changed
- The **More filters** menu on the Devices tab is now translated into Russian. Thanks to @pcmaster4u.

## 3.2.0

Bluetooth devices join as a new network (beta, off until you switch it on), with the receivers that hear them. Batteries get a due date from your other devices of the same model before they have one of their own, a new check tells you when a Zigbee channel sits inside your Wi-Fi, and Health lists what changed in the day before a network's score fell. The floor plan replays the last 30 days, and settings can be exported and imported without the history. Fixes cover the Devices table in narrow windows and longer languages, wrong Zigbee wording on Matter, Wi-Fi, Z-Wave and Bluetooth, and a noisy app log. Update the app and the integration together.

### Added
- **Bluetooth devices (beta).** Turn on `bluetooth` to track every device Home Assistant has a Bluetooth address for, such as BTHome, Xiaomi BLE, SwitchBot and Govee sensors, as their own network named Bluetooth. Each device gets its history, last heard time, online and offline, battery, firmware updates and the signal in dBm from the adverts Home Assistant hears. Its page has a **Heard by** card: which receiver heard it best this week, the share of time and the average signal. **Network → Bluetooth** lists the receivers (built-in adapters and ESPHome or Shelly proxies) with their online state, the devices each hears best and free connection slots. Three new checks: **Bluetooth receiver offline** names the devices that went quiet with it, **Receiver out of connections** and **Heard by one receiver only**. The weak signal limit for Bluetooth is -90 dBm. Phones and beacons are never tracked, and a Bluetooth proxy stays a Wi-Fi device. The network card shows Bluetooth's receivers. Off by default.
- **Export and import settings only.** **Settings → Appearance & data → Settings only** downloads a small file with your thresholds and check switches, per-device limits, battery types and stock, device notes and details, and where alerts go, with no history. Import shows what the file holds and lets you tick which groups to bring in; devices are matched by IEEE address and ones not on this network are skipped. Passwords, tokens and webhook addresses are never in the file, and app options such as the MQTT login are only listed, never changed.
- **Floor plan over time.** A day slider under **Network → Floor plan** replays the last 30 days: drag it or press **Play**, and the dots take each day's signal, battery level or online state. **Weak spots** shows that day next to today for each area, and names a router added in between. **Today** goes back to the live view. Moving devices is off while a past day is shown.
- **What changed before a bad day.** When a network's score went down, pressing its ring on **Health** now also lists everything Shepherd recorded on that network in the 24 hours before the drop. It looks at the most recent fall in the last week that has something recorded behind it. **Likely causes** come first: Zigbee2MQTT and coordinator updates, setting changes, restarts, router firmware updates and routers that went offline, each with how many devices dropped out after it. Everything else is under **Also changed**, with route changes, offline devices and power cuts each folded into one row. **Copy as text** copies the list, and **Open Activity for this window** shows only those events on the Activity page.
- **Zigbee channel overlaps Wi-Fi.** A new info check fires when a Zigbee network's channel sits inside one of your 2.4 GHz Wi-Fi channels. It names the network, its Zigbee channel and frequency, and the Wi-Fi channel it falls in, then lists the Zigbee channels that are clear of all your Wi-Fi channels. It works for Zigbee2MQTT and ZHA networks. **How to change** opens the guide, and **Snooze** hides it for 7 days. Enter your Wi-Fi channels under **Your 2.4 GHz Wi-Fi channels**, now also on **Network → Radio**. Shepherd doesn't read them from your router: no router integration reports a reliable channel.
- **Network → Radio** lists each network's channel against your Wi-Fi, the Wi-Fi channels in use and the clear Zigbee channels, and colours the band drawing to match. A Zigbee channel counts as overlapping when its centre falls inside the Wi-Fi channel's 22 MHz, so the "just beside Wi-Fi" note now only shows for a channel whose edge touches a Wi-Fi channel.
- **Battery due date from the model.** A new battery no longer shows only "Learning" for weeks. When a device has no estimate of its own yet, Shepherd uses the typical battery life of your other devices of the same model and battery type, once it has recorded at least 3 full battery lives for them. A device whose level is already under half is left to its own readings. The device's Battery card shows the date and what it's based on ("7 of your SNZB-04P with CR2032 · typical life 10 to 12 months"), and **Upkeep → Batteries** has a new **Next battery per device** list showing where each date comes from. Batteries due, the Next battery due sensor, `get_batteries_due` and the shopping list use it too. The device's own estimate takes over once its readings show a trend.

### Changed
- The guide covers Wi-Fi, Bluetooth, Z-Wave, Thread, floor plans, the review and Assist on pages of their own, with new screenshots of the current sidebar.

### Fixed
- The Devices table's **Last seen** column was still cut off in languages with long status labels, such as Russian in a 1500 px window. After hiding Model, the table now lets the status and the headings wrap, then moves Last seen under the status.
- The Matter card on **Network → Map** asked for a routing scan when it had nothing to draw. A scan only asks Zigbee2MQTT, so the card now says why it is empty: no Thread links yet, a Matter server older than app 9, or devices that are all on Wi-Fi or Ethernet.
- Alerts for Matter, Wi-Fi, Z-Wave and Bluetooth devices started with "Zigbee:". The title now names the device's radio, such as "Bluetooth: Shed temp - Weak signal".
- The app log no longer fills with a `BrokenPipeError` traceback each time Home Assistant restarts or the integration reloads. The integration's held-open live-update request is simply dropped then; it is now logged as one line at `debug` level.
- The **All networks** card said "Waiting for Zigbee2MQTT" under Matter, Wi-Fi, Z-Wave and Bluetooth, and counted them as Zigbee2MQTT networks. Networks read from Home Assistant now say so, and the heading counts networks of any kind.
- The Devices table could still scroll sideways in windows about 870 to 980 px wide, and wider in languages with long status labels such as Russian. As a last step it now drops its minimum width, puts the columns closer together and cuts long names short, so every column stays in view.

## 3.1.0

A release mostly about Wi-Fi devices and the Weak signal warning. WLED joins ESPHome and Shelly with signal, restarts and IP address, and any integration with a dBm signal sensor now gets the signal checks. Devices the router sees are merged with their real integration and show band, link speed and a new **Reconnecting a lot** check. The Weak signal limit can be set for the network and for one device, and a device that answers its commands is no longer flagged. Fixes cover stale cached readings, lost coordinator bindings after a coordinator change, names with spaces and the Devices table on wide windows. Update the app and the integration together.

### Added
- **A weak signal limit for one device.** A Zigbee device can have its own **Weak signal below** link quality, under **Limits for this device** on its Health tab, next to its low battery and frozen reading limits. Use it for a device that always reads low but works, instead of lowering the limit for the whole network. **Use Settings values** clears it.
- **Weak signal limit.** The link quality below which a Zigbee device gets **Weak signal** was fixed at 30. It's now `weak_signal_lqi` (default 30, 1 to 255), under **Settings → Thresholds → Weak signal below**. A dense mesh where every router reads 30 to 40 can set it lower, so a device sitting just under 30 with no missed commands stops raising the warning. The warning now says which limit the device fell below. Wi-Fi and Z-Wave signal limits are unchanged.
- **Wi-Fi signal from any integration.** A Wi-Fi device of any ticked integration (Tasmota, TP-Link, the companion app and others) now shows its signal and gets the weak-signal and signal-drop checks, when it has a signal strength sensor in dBm. Percentage scores such as Tasmota's "RSSI" are not used. A device with several picks the one named for Wi-Fi, and a device only the router sees uses the router's signal sensor for it. Restarts and IP address stay ESPHome, Shelly and WLED only.
- **WLED in Wi-Fi.** WLED joins ESPHome and Shelly as an integration with extra detail: its Wi-Fi signal (dBm), uptime and address now reach Shepherd, so WLED devices get the signal checks, the restart count and an IP link. WLED is not ticked by default. Restarts are also read from Home Assistant 2026.12's uptime sensors, which WLED, Shelly and ESPHome now use.
- **Band, link speed and Reconnecting a lot.** Router integrations' client data now feeds Wi-Fi devices: the band (or wired) and link speed show on the device page, and a device that keeps rejoining the router gets the new **Reconnecting a lot** check.
- **Devices only the router sees follow home and away.** They are read from their device tracker: home is online, away is offline, and away raises no offline problem. Ones with a private, rotating MAC address are hidden unless you named them in Home Assistant.

### Changed
- **No Weak signal warning for a device that clearly works.** A Zigbee device that answered at least 10 commands in the last 24 hours, missed none and has a typical reply of 300 ms or less is no longer flagged for low link quality. Sensors that never get commands, and devices that miss any, are checked as before.
- **One device per piece of Wi-Fi hardware.** Home Assistant can list the same hardware twice, under its own integration and in the router's client list. Those copies now merge into one device owned by the real integration.
- **The Wi-Fi tick list is easier to use.** It sits right under the Wi-Fi source row in **Settings → Sources**, shows each integration's own name, and lists integrations with network devices first, with the rest (cars, accounts, cloud services) folded under **Other integrations**. Account devices, Z-Wave JS nodes and Bluetooth devices that give their Bluetooth address as a MAC are no longer treated as Wi-Fi.
- Shelly channels are named after their device ("Kitchen Relay Channel 1" instead of "Channel 1 (176e)"), and a Shelly EM's channels find their meter. Devices whose entities are all disabled are no longer read.

### Fixed
- Devices whose Zigbee2MQTT name starts or ends with a space now get their updates.
- On a wide window the Devices list no longer cuts off **Last seen** (and sometimes **Signal**) behind a sideways scrollbar. When the table is wider than its card, the Model column steps aside, as it already did on smaller windows.
- **No more "Reading not changing" for a value the device doesn't have.** Zigbee2MQTT keeps old keys in its cache and resends them with every message, so some Aqara door sensors carried a leftover `temperature` next to their real `device_temperature`. Shepherd now only tracks readings a device's Zigbee2MQTT definition exposes, and drops the leftover on the next message.
- **Binding lost warnings clear after the coordinator changes.** When a coordinator firmware update gave it a new address, every device warned about a lost binding to the old one, and Reconfigure never cleared it. A lost coordinator binding now counts as restored once the device has the same binding to the current coordinator, so warnings that are already stuck clear too.
- On a phone, ticking a box in Settings no longer closes the section and drops you back to the list.
- The community ratings list is updated (58 models).

## 3.0.0

Z2M Device Tracker is now **Shepherd**. It watches more than Zigbee2MQTT these days, so the name had to go. Only the name changed: the app slug and integration domain stay `z2m_tracker`, and your history, settings, entity IDs and automations carry on as before. This release also adds Z-Wave and Wi-Fi devices (both beta, off until you switch them on), a Thread view for Matter, floor plans, a monthly review, Assist answers, alerts straight to a webhook, ntfy or Telegram, many new sensors, actions and blueprints, and live updates to Home Assistant within a second. Update the app and the integration together.

### Fixed
- **Small readability and touch fixes in the sidebar.** The counts in the map legend and the **+N more** chip on Health now meet the 4.5:1 contrast level. Bold text is medium weight (500), in line with the headings, where it was the browser's heavy bold. On touch screens the device names on Health, **+N more** and the battery stock steppers get a 44 px tap area. A device that was never identified leads with **Pair again**; Snooze stays in its menu. A device page has one filled button at most: **Battery replaced** and **Save** for limits are outlined. A battery of unknown type says **Set the type** in place of Buy. When the app doesn't answer (502 to 504) the banner says so in words, not "HTTP 502".
- Keyboard focus in the sidebar's dialogs: Tab now stays inside an open dialog instead of moving to Home Assistant behind it, Pair a device starts with focus on its first control, the Replace steps keep focus as they change, and closing a dialog opened from a row's menu returns focus to that menu's button.
- Upkeep > Updates on a phone: each update is now a block with its versions, status and button in view, instead of a wide table that hid Status and Retry off the side. Recent updates no longer wrap device names one word per line.
- Touch screens: dots on the network map, column sort buttons and text fields now have a tap area of about 44 px.
- Tag text is easier to read: grey tags and the green **Enough** tag now meet the 4.5:1 contrast that small text needs, in the light and the dark theme.
- Opening a device at a section from Health (Review settings) no longer jumps back to the top of the page on the next refresh.
- The summary card's four counts can be reached and opened with the keyboard. In the sidebar a dialog keeps its scrolling to itself, number fields open the numeric keypad on a phone, and a dark phone no longer shows a white browser bar while the page loads.
- The floor plan called every Z-Wave node a battery device. A mains node now reads **Mains device**.
- "How is the weather doing?" was answered by Shepherd with "no device called weather". "How is *name* doing" now matches only the names of tracked devices, so other questions go to Home Assistant.

### Added
- **New name: Shepherd**, with its own icon (a crook over a small mesh, in place of the Zigbee "Z") and `mdi:radar` in the sidebar. An integration entry still titled "Z2M Device Tracker" is retitled once; a title you chose is left alone. Summary sensors keep their `sensor.z2m_device_tracker_*` IDs.
- **Z-Wave devices (beta).** Switch on `zwave` and every Z-Wave JS node becomes a device on a Z-Wave network, with its own score and device page. A node is alive, asleep, awake or dead; asleep is normal for a battery node and never counts as offline. **Network → Z-Wave** lists each node's route, signal, dropped commands, reply time and battery. New check **Dropping commands** (`zwave_dropped_percent`, default 5 %). Read-only, and not yet tested on real Z-Wave hardware.
- **Wi-Fi and other Home Assistant devices (beta).** Switch on `wifi` and tick the integrations to watch (`wifi_integrations`, ESPHome and Shelly by default). Shepherd tracks their devices from Home Assistant's registries: online or offline, last report, battery, firmware and updates, plus signal, IP address and restarts for ESPHome and Shelly. New checks for a weak Wi-Fi signal, a signal drop and **Rebooting a lot**. Unticking an integration freezes its devices rather than removing them.
- **A Thread view for Matter.** **Network → Thread** shows the Thread networks with their devices and channel, and the border routers. Two new checks: **Thread network split** (Matter devices spread over more than one Thread network) and **One border router**.
- **Floor plans.** **Network → Floor plan**: upload an image per floor (PNG, JPEG or WebP, up to 10 floors), drag or tap devices onto it, and colour the dots by signal, health or battery. Weak spots lists each area's average signal and offline count. Floors and positions are in the backup.
- **A review of the month, quarter or year.** **Upkeep → Review** sums up time online, drop-outs, devices added and removed, batteries changed and their cost, the network score, the most and least reliable devices, power cuts and updates. **Copy as text** and **Save as image**, with an option to hide device names.
- **Assist.** Ask "Which devices have problems?", "Is anything offline?", "Which batteries are due?", "How is the hall door doing?", "What's my network score?" or say "I changed the battery in the hall door". English sentences work with the built-in agent; AI conversation agents get the same six as tools.
- **Alerts to a webhook, ntfy or Telegram**, from **Settings → Where alerts go**, next to Home Assistant's notify service or in its place on the standalone Docker image. Each has a **Send test** button and shows its last result. Tokens and secrets are never sent back to the page.
- **Matter and Wi-Fi in the cards.** The network card shows online counts for Matter, and weak signal and restarts for Wi-Fi, instead of Zigbee-only rows. Networks are named ZHA, Matter and Wi-Fi. The `mute_device` action accepts **Rebooting a lot**.
- **Russian** covers the whole interface again, thanks to @pcmaster4u.
- The battery library is updated from Battery Notes.
- **Measurement stuck check.** Flags a power, energy, current, voltage or temperature reading that used to change but has held one value for days (`stuck_measurement_days`, default 5) while the device keeps reporting, such as a smart plug whose power reporting has stopped and that shows 0 W even while switched on. Power only counts while the outlet is on, and only on a reading that showed load before, so idle and switched-off sockets stay quiet. The alert names the readings and how long they have been flat, and offers **Reconfigure**. It feeds the device's Needs attention sensor, notifications and events, and is on by default (`stuck_measurement_enabled`). What it learns is saved in `/data`. After an upgrade it reads up to 30 days of Home Assistant's long-term statistics for each reading, so a plug that is already stuck is caught without weeks of learning.
- **A Problem sensor, and battery and network sensors.** `binary_sensor.z2m_device_tracker_problem` is on while any device needs attention, for a dashboard badge or an automation condition. **Next battery due** gives the date and the device, **Batteries due** counts the devices that need a battery within 30 days and how many of each type, and each battery type you keep a stock count for gets its own **Battery stock** sensor. Each network whose state the app knows gets an on/off connectivity sensor, such as **Main network**.
- **Actions that answer.** `z2m_tracker.get_issues`, `z2m_tracker.get_devices` and `z2m_tracker.get_batteries_due` return data to a script or automation (`response_variable`): the devices that need attention, the tracked devices filtered by state, area or network, and the batteries due with what is in stock and what is left to buy. An Assist conversation agent that can run scripts can use them to answer questions such as "which devices are offline?".
- **More actions for automations.** `z2m_tracker.store_device` and `z2m_tracker.resume_device` put a device or a whole storage group away and bring it back, `z2m_tracker.set_critical` marks a device critical or clears the mark, `z2m_tracker.forget_device` deletes the history of a removed device, and `z2m_tracker.adjust_battery_stock` sets or changes the spare count for a battery type.
- **An Activity event entity.** `event.z2m_device_tracker_activity` fires for each thing the app records (joined, left, offline, online, renamed, battery replaced, firmware updated and more), with the device, its area and network, and whether it is critical. It shows in the logbook and gives automations one trigger to pick event types from.
- **A repair when the app and the integration are on different versions**, and a Shepherd block in Home Assistant's System information. The repair appears when the two are a feature release apart (2.8 and 2.7) and says which one to update; it clears once they match. System information shows whether the app can be reached, both versions, whether live updates are running, the devices tracked and the networks.
- **A report on one device.** `z2m_tracker.get_device_report` answers with what Shepherd holds on a single device: model and firmware, signal and battery figures, route, outages, open issues and its latest events. By default the name, addresses, area, network and free text are redacted, so the answer can go straight into a bug report; `redact: false` keeps them. The note and asset details are never included.
- **A card for one device, and cards for one room.** The new device card shows a single device: online or offline, battery and the days it has left, signal, last seen, its open issues, a chart of the battery (or the signal, for a mains device) and its latest events, with a **Battery replaced** button (administrators, two taps) and a link into the sidebar. The battery, health and network cards gain **Floor** and **Area** options (`floor`, `area`), so a room dashboard lists only that room's devices.
- **Blueprints.** Four ready-made automations that import with a click and are set up with a form: critical device offline (with a wait, quiet hours and a message when it comes back), batteries to a shopping list, a digest on the days you pick, and new device joined. They are in `blueprints/automation/shepherd`, with import links in the guide.
- **Undo, and Snooze for ticked devices.** Snoozing or ignoring a problem and storing ticked devices now confirm with a message that has an **Undo** button for 8 seconds. Tick devices on **Devices** and **Snooze 7 days** hides every problem they show now in one go. Error messages stay on screen for 6 seconds, up from 2.6, so they can be read.
- The Devices filter, protocol and search are now part of the page address, so a filtered list can be bookmarked or reloaded, and Back returns to the list as you left it.
- **Undo** after forgetting a device, or all removed devices: the message that confirms it brings them back with their history, notes and replacement links. The app holds a forgotten device for 10 minutes, or until it restarts.
- A search box at the top of Settings. Type a word and only the settings that mention it stay; a word from a section's heading shows that whole section.
- Two more actions for ticked devices: **Set area** moves them all to one Home Assistant area, and **Ignore problems** hides every open problem on them for 1, 7 or 30 days or for good. Both offer Undo.
- A **Skip to content** button for keyboard users, the first Tab stop in the sidebar.

### Changed
- **Home Assistant hears about a change within a second.** The integration used to ask the app every 15 seconds whether anything was new, so a device going offline could take that long to reach the sensors, Repairs and the dashboard cards. The app now holds one request open (`/api/wait`) and answers the moment something changes. Nothing is fetched while nothing changes: the full device list was downloaded every 2 minutes before, and is now downloaded on a change, or every 2 minutes only while readings are coming in. Needs both the app and the integration from this version; with an older app the integration keeps asking every 15 seconds as before.
- **Dashboard cards download far less and need no timer.** The four cards used to fetch every device's whole record, and fetch it again on each change and once a minute. They now get only the fields they draw (about a seventh of the size on a test network), delivered with the live subscription: the first message carries everything, later ones only the devices that changed. The cards fetch on a timer only when live updates can't be had.
- **The Back button works inside Shepherd.** Opening a device or changing tab now adds a step to the browser's history, so Back (and the back gesture in the Home Assistant app on Android) closes the device or returns to the last tab instead of leaving Shepherd. Forward reopens it. Closing a device yourself removes its step, so Back doesn't bring it up again. Keyboard focus moves to the device page's back button when it opens, returns to the row you opened it from when it closes, and no longer drops out of the page when a chart finishes loading.
- **The card editors load only when you edit a card.** The battery, health, network and device cards' editors moved to their own file, fetched the first time one is opened, so a dashboard that is only looked at downloads about 3 KB less.
- **Tags are grey unless they show a fault.** The protocol tag (Zigbee, Matter, Wi-Fi), Critical, On and Off used the red fault colour, so a healthy network looked like it had problems. Red is now kept for an ongoing incident and a changed network key, PAN or channel. Amber marks batteries to buy and firmware that was never updated.
- **Health puts the problems first.** Each network's score is now a small ring in one strip beside the problem count, with the change since last week under it (No change, Up 5, Down 73). Press a ring for the four parts of the score and the 30-day trend. The tall score rows used to push the first problem off a phone's first screen; with four networks it now starts about half way up. A lone Matter or Wi-Fi network is labelled Network score, since it isn't a mesh.
- **A shorter filter row on Devices.** All, Needs attention, Offline and Battery stay as chips. Unidentified, Critical, Stored, Removed and the protocol filter move into a **More filters** menu; a filter picked there shows as a chip at the front of the row, and the button shows the protocol you picked. The filter and protocol are remembered the next time you open Shepherd (a search is not). **Pair device** is now an outlined button, so the list has no filled button competing with it.
- Health shows the first 25 problems of each group, with **Show all** for the rest, so a large network on a bad day stays short enough to scan.
- The bar for ticked devices shows Snooze 7 days, Set area and Store; Compare, Print labels, Add to group and Ignore problems are under **More**.
- More problems lead with a fix instead of Snooze: a chatty device opens its reporting settings, a weak Zigbee2MQTT link opens the map, a device that keeps dropping out or rebooting opens its history, and an update opens Updates. On the device page the fix is the filled button and Snooze and Ignore sit in a menu beside it.
- Devices on a phone: a device with a problem shows its status on a line under its name instead of in a narrow column that wrapped and clipped, and More filters, Group by area and Pair device share one row.
- Each problem has one name everywhere, in the list, on Health, in Settings and in notifications: **Keeps dropping out** (was Flapping), **Reading not changing** (was Frozen reading), **Never identified** (was Unidentified), **Chatty device** (was also Very chatty and Chattier than usual), **Firmware update available**, **Zigbee2MQTT memory climbing**, **Worse since the upgrade**, **Runs firmware you noted** and **Availability and messages disagree**. Check keys, options and entities are unchanged.
- A failed firmware update says what to do next (wake the device, move it closer, no update file) where it showed Zigbee2MQTT's own error text. Errors the app does not know are still shown as sent.
- More problems on Health lead with a fix: a naming problem with **Rename** (the suggested name is filled in), a weak Wi-Fi signal, a daily signal dip and a stuck link quality with **Trends**, a battery running down with **Battery**, and firmware you noted with **Updates**.
- On a phone, Settings opens as a list of its sections. Tap one to see only that section; the arrow at the top or the phone's Back returns to the list. Search still finds settings in every section.
- On a phone, the Devices tick boxes stay hidden until you tap **Select devices** beside the filters, so names get the room. In Select mode a tap on a row ticks it.
- The Map tab's by-area layout is now called **Rooms**, so it isn't confused with the new floor plan.

## 2.7.1

A security release. Nothing changes in how the app looks or works, but it is stricter about what it accepts from the broker, what it writes to disk and what it sends on. The guide has also moved to its own website.

### Fixed
- **Response headers can't be split.** A line break in a value taken from a request is removed before it goes into a response header, in the app, the standalone image's redirect and the coordinator backup download.
- **Broker input is capped and checked.** The app stores at most 5000 devices, 500 groups and 60 new devices an hour per network from join events, and sends at most 20 join or leave notifications in ten minutes. Update versions, network map links, group members and imported or restored records are checked before they are stored.
- **Notifications escape Markdown** for every notify service except the phone app, so a device name can't change how a notification looks.
- **The access token is never sent on to a redirect.**
- **Diagnostics hide more settings**: the escalation service, the broker host and user, and the battery shop link.
- **Bug-report logs leave out IPv4 addresses** and the broker's and Home Assistant's host names.

### Changed
- **The app has its own AppArmor profile**, which allows writes only in its own data folder. Home Assistant loads it when the app is installed or updated.
- **Files are written readable only by the app** (umask 077). Coordinator backup copies are 0600.
- **Python 3.15** in the app and the standalone Docker image. The Python packages are pinned by hash and the standalone base image by digest.
- **PyYAML 6.0.4**, which fixes a slow-down from crafted merge keys.
- **The standalone image has connection limits** and one shared sign-in limit. Behind a reverse proxy, set `TRUSTED_PROXIES` to the proxy's address so wrong-password limits count each visitor separately.
- **Community ratings are stricter.** A model needs 3 Avoid reports before it shows as Avoid, and reports from GitHub accounts younger than 30 days wait.
- **The guide is now a website**: https://tempus2016.github.io/z2m-device-tracker/. The sidebar menu's Guide link goes there, and a ratings page lists every rated model with a link to its Zigbee2MQTT page and a device type filter. The wiki is no longer updated.

## 2.7.0

Removed devices are easy to clear out, and the integration is ready for Home Assistant 2026.12 and the device registry changes that follow it.

### Added
- **Forget removed devices in one go** ([#101](https://github.com/tempus2016/z2m-device-tracker/issues/101)). The **Removed or not listened to** chip has a **Forget all N removed devices** bar. It follows the search, so you can narrow it first, and asks before it deletes anything. It only covers devices that are removed from Zigbee2MQTT, not devices on networks the app doesn't listen to.
- **A Forget button on the "Removed from Zigbee2MQTT" notice** of a device, so you don't have to find it at the bottom of the Notes tab.

### Fixed
- **A forgotten device came back after a history import.** Forgotten devices are now remembered, and an import skips them. A forgotten device that joins the network again is tracked as normal.
- **Reconfigure could fail on Home Assistant 2026.12.** It reloaded the integration twice, which HA 2026.12 turns into an error. It now reloads once.

### Changed
- **Removing a leftover device uses Home Assistant's new remove command** when only the MQTT integration owns it, instead of the one HA deprecated in 2026.8 and drops in 2027.9. Older Home Assistant versions get the old command.
- **Matter devices are matched on their single config entry**, so they keep showing after Home Assistant 2027.8 removes the old list of config entries.
- The integration lists its categories for the Home Assistant Marketplace, and the Marketplace page leaves out the GitHub-only install steps.

## 2.6.0

A code review of the whole app: bugs fixed, far fewer writes to the SD card, a faster app on large networks, and a spare copy of the history file. Also new: stored devices for seasonal decorations.

### Added
- **Stored devices, for things you put away for the season** ([#98](https://github.com/tempus2016/z2m-device-tracker/issues/98)). Mark a device as stored, or gather devices into named storage groups (Christmas lights, garden lights) and store a whole group from **Settings → Stored devices**. A stored device gets no health checks and its time offline doesn't count against its model's reliability or the community stats. When a stored device that went offline is seen online again, monitoring starts by itself (`storage_auto_resume`, default on). Turn that off to bring devices back only by hand.
- **A spare copy of the history file.** Each save keeps the file it replaces as `history.json.bak`. If `history.json` can't be read when the app starts, the app loads that copy, so at most the last few minutes of readings are missing, and tells you with a notification. Before, an unreadable file meant starting with an empty history.
- **Hold repeated alerts** (`alert_repeat_hours`, **Settings → Thresholds**, default 24). How long a low battery, weak signal or signal drop alert that has cleared stays quiet before the same one may be sent again. 0 sends it every time.
- **The integration checks the app's address before saving it.** A wrong address or API token now shows an error on the form, where before it made an integration with unavailable sensors. **Reconfigure** in the integration's menu changes the address and token later.
- **Sensor names can be translated.** The integration's five sensors take their names from the language files. The English names and the entity ids stay as they are.
- **Copy report** in the ratings share panel. The GitHub Android app can open the rating form empty ([#90](https://github.com/tempus2016/z2m-device-tracker/issues/90)); copy the report and paste it in.

### Fixed
- **Dashboard cards in other languages showed half-filled issue text**: seconds where a duration belonged, and `{placeholders}` for most kinds of issue. The cards now fill the text the way the sidebar does, and show the English text when a language file lacks a piece.
- **Restoring a backup kept only part of it.** Firmware notes, your reporting-profile defaults, mesh score history and group history were in the backup file but dropped on restore.
- **Matter filled the routing history in under an hour.** Every one-minute read of a Thread network was stored as a routing scan. Matter now follows the same rule as ZHA: a scan is stored when the links change, or once a day.
- **The integration's diagnostics file could contain the API token** (plain Docker installs). It is now redacted.
- **A full disk lost changes.** A save that failed was not tried again, left a temporary file behind and skipped that round of health checks and alerts.
- **A group with an odd name, or a battery date that doesn't exist** (30 February), stopped the health checks or the whole sidebar.
- **A note typed on a device could vanish** when the page refreshed in the background. A note is now saved when you leave the field, and a background refresh leaves a field you are typing in alone.
- **Low battery and weak signal alerts repeated** when a reading hovered at its limit. Once such an alert has cleared it is not sent again for 24 hours (see **Hold repeated alerts** above). Offline alerts are not held back.
- **One failing alert channel stopped the others.** If Home Assistant dropped the connection while an event was sent, the notification and the phone alert were skipped.
- **Plain Docker ignored `MQTT_SSL_VERIFY`** for a broker given in `MQTT_HOST`.
- **Dashboard cards stopped updating** after the integration's options were changed, until the page was reloaded.
- **Automation actions could be missing just after a restart** while the app was slow to answer. They are now registered at start.
- **The "Stopped reporting" check had no name** in the `mute_device` action.
- **A page that failed to draw said "Unreachable"** and then cleared the message. It now says what failed.
- **A power loss in a room could hold back a critical device's alert** for up to an hour, behind a device with a longer delay. A critical device now leads the alert.
- **A firmware update that took over an hour was recorded as failed**, then a second time as an outside update. The app now keeps waiting, up to 8 hours, while Zigbee2MQTT reports progress.
- **Behind a reverse proxy, five wrong passwords from anyone locked everybody out** (plain Docker). Wrong passwords are now counted for each visitor.
- **One error from the Matter server switched the Thread map off** until the app was restarted. It is now asked again ten minutes later.
- A battery stock count that isn't a number is refused instead of answering with an error page.

### Changed
- **One noisy device no longer pushes out the history of the others.** When the list of 3,000 events is full, room is made first from devices with more than 50 events of one kind, such as a device that keeps going offline and online.
- **Far fewer writes.** What a device last said (last seen, readings) is written at most every 10 minutes instead of every 30 seconds, and trend data every 15 minutes instead of 5. Anything you set and every event is still written within 30 seconds, and stopping the app writes everything.
- **Large networks stay responsive.** The sidebar's data is built in small steps, so incoming messages no longer wait for it (9 ms instead of 88 ms in a 300-device test). It is compressed, and shared between pages that ask at the same moment.
- **Changing many settings at once is quicker.** Muting every check of a device ran the health checks thirty times; now once.
- **Matter reads only its own entities** from Home Assistant each minute, not every state in the house.
- **The sidebar stops polling while its tab is hidden**, and searching no longer redraws the search box or the open device panel.
- Nothing is sent to the broker while it is away, and the queue of waiting messages is capped.

## 2.5.0

A battery level that jumps up no longer has to mean a new battery. You can now turn battery change detection off, have the app ask before it records one, or mark a single device's battery level as unreliable.

### Added
- **Choose how detected battery changes are recorded** ([#88](https://github.com/tempus2016/z2m-device-tracker/issues/88)). The app records a battery change when a device's battery level jumps up by 25 points or more in a day. Some devices report levels that jump around, and every jump was counted as a new battery and took one from stock. Three new settings fix this:
  - **Settings → Batteries → Detect battery changes** (`battery_auto_detect`, on by default). Off records battery changes only when you mark them with **Battery replaced**.
  - **Settings → Batteries → Ask before recording** (`battery_confirm_detected`, off by default). A detected change waits in the **Battery** card on the device's page. **Confirm** records it and takes the battery from stock, **Dismiss** drops it, and marking the battery replaced also answers it.
  - **Battery level unreliable**, a switch in the **Battery** card on each device's page. That device's jumps are never treated as battery changes, and it gets no battery estimate or drain rate. Its level and low-battery check stay as they are.

### Fixed
- **A community rating pasted as plain text is now read.** A report sent without the issue form's headings was rejected with every field marked missing. The whole text is now read as the report. A rating whose `rating` label is added after the issue is opened is now checked too.

## 2.4.1

A fix for devices that stayed offline after being re-paired, a new way to report a bug or ask for a feature straight from the app, and the first community ratings.

### Fixed
- **A re-paired or renamed device no longer stays "Offline" while its messages keep arriving** ([#73](https://github.com/tempus2016/z2m-device-tracker/issues/73)). Zigbee2MQTT sends the device's availability before its new device list, and the app used to drop it. It now keeps that availability until the list arrives, and a device that comes back into the list starts fresh instead of keeping its old offline state.

### Added
- **Settings → Help & feedback.** Fill in a short bug report or feature request and the app opens it on GitHub with your versions, setup and the app's recent warnings already filled in. Device names, IEEE addresses, e-mail addresses, tokens and phone notify services are taken out first, and nothing is sent until you post it on GitHub yourself. You can leave out the setup or the warnings, preview the text, search existing issues, or copy it as Markdown.
- The bug report form on GitHub gains **What did you expect to happen?**, **Steps to reproduce** and **Setup**; the feature request gains an optional **Setup** field.

### Changed
- **The first community ratings are in:** 24 models from 25 reports. A model gets a verdict once it has 5 reports, so one person can't decide it; until then it shows the reports and measured stats so far.
- The battery library from Battery Notes is updated (2,388 devices).

## 2.4.0

The app can now read more than one source at once: Zigbee2MQTT and ZHA side by side, and Matter devices too (beta). Each shows as its own network. The rename promised in 2.3.0 waits, because Matter makes "Zigbee Device Tracker" the wrong name as well; nothing needs setting up again when it happens.

### Added
- **Matter devices (beta).** Turn on the new `matter` option and the app tracks your Matter devices too, over Thread or Wi-Fi, as their own network: history, last report, online and offline alerts, battery and forecasts, the learned rhythm and a page per device. With a recent Matter server it also reads each device's role and the Thread links for the map. Read-only: nothing is sent to your devices. Each Matter device links to its Home Assistant device page, with its area, name, Battery Notes and the automations that use it.
- **Zigbee2MQTT and ZHA side by side.** The single `zigbee_stack` choice is replaced by two switches, `zigbee2mqtt` (on) and `zha` (off), which can both be on. Each ZHA network shows as its own network next to the Zigbee2MQTT ones, and the Zigbee2MQTT-only tools stay available for the Zigbee2MQTT devices. An install set to `zigbee_stack: zha` keeps reading ZHA only until you change a switch.
- The integration's actions (**Battery replaced**, **Mute device**, **Add note**) can now pick ZHA and Matter devices. **Reconfigure** and **Firmware update** still list only Zigbee2MQTT devices, and say so if given another.

### Fixed
- **The ⋮ menu on the last row in Health was cut off.** The card it sits in clipped it, so on the bottom row only part of **Snooze 7 days** and **Ignore** showed. The menu now shows in full over whatever is below the card.

## 2.3.0

A big one: the app learns each device's own rhythm and stops alerting on silences that are normal for it, the whole sidebar has a new, simpler layout with a full-width page per device, and there are three new checks and summaries. Home Assistant Container users can now run the app as a Docker image. This release also follows 2.2.0-beta.1, so everything in that beta is here too; ZHA support keeps its beta label until more ZHA users have tried it.

**Coming later: a new name.** Now that the app works with ZHA as well as Zigbee2MQTT, it will be renamed **Zigbee Device Tracker** in a future release. Nothing changes yet, and nothing will need setting up again when it does.

### Added
- **A Docker image for Home Assistant Container** ([#62](https://github.com/tempus2016/z2m-device-tracker/issues/62)). Without a Supervisor the app runs as its own container, `ghcr.io/tempus2016/z2m-device-tracker` (amd64 and arm64). Give it your Home Assistant address and a long-lived token, set a password for the web UI, and start it from `docker/compose.yaml`. The integration connects with the app's address and API token. The README has the steps.
- **Learned rhythm.** The app now works out, for each device, how often it reports and how long it normally sleeps, by time of week. It flags **Stopped reporting** only when a silence is unusual for that device. A device counts as learned after 7 days and 30 reports. Until then the reporting profiles work as before.
- The **Health** tab shows what was learned for a device (**Reports**, **Sleeps** and **Alert**). **Set my own** lets you set the profile yourself, and **Forget** clears everything learned for the device.
- **Normal for this device** on a Stopped reporting alert accepts the current silence until the device reports again, then learns it for that time of week.
- New reporting profile **Auto (learned)**: the device is flagged only when it is silent longer than it normally is at that time of week. Until it has been learned, it isn't flagged.
- New option `learn_rhythm`, on by default, with a switch in **Settings → Checks**. Gaps keep being recorded while it is off, so turning it back on needs no new learning period.
- It works with Zigbee2MQTT and ZHA. With ZHA the timing is to the nearest minute, because the app polls.
- **Daily summary.** Turn on `daily_summary` (or **Send a daily summary** in **Settings**) for one short message a day at the summary hour: what needs attention, what is new since yesterday and what cleared. Nothing is sent on a day with nothing to report, and the daily one is skipped on the day the weekly summary goes out. Off by default.
- **Link quality stuck** check. Flags a device whose link quality has read the same value on every report for two days when it used to vary. The device has probably stopped measuring it, so its signal checks can't be trusted until the value changes. Shows in Health; it doesn't notify unless you set it to **Show and notify** in **Settings → Checks**. Works with Zigbee2MQTT and ZHA.
- **Expected outages.** A network that goes offline at about the same time on at least 4 of the last 7 days, for under two hours, no longer alerts when it does it again: a nightly Zigbee2MQTT restart, for example. The outage still shows in Health as **Expected outage** with its usual time and length. It alerts as before if it runs on well past its usual window, or happens at another time of day. On by default; set the new `expected_outages` option to `false` to be alerted every time.

### Changed
- **A new layout for the whole sidebar.** Four tabs instead of seven: **Health**, **Devices**, **Network** and **Upkeep**. **Updates** is now a section of Upkeep, **Activity** opens from Health, and **Settings** sits behind the gear at the top. On a phone the bottom bar has the same four.
- **Health is one inbox.** One count that matches the badge, one row per device with its main problem and one main action, and a ⋮ menu with **Snooze 7 days** and **Ignore**. A device's other problems fold under "+1 more". Rows are grouped into **New** (since you last looked), **Ongoing** and **Network**. Beside them, **This week** sums up outages, joins, renames and batteries due, and **Recent** shows the latest events with a flapping network folded into one line.
- **The device page leads with what's wrong.** One status line, the facts with their units ("110 of 255 · good"), and a **What to do** block with the main action, so a low battery shows **Battery replaced** straight away. Under **Overview** the cards are **When it alerts**, **Link quality** (with the route through the mesh), **Battery**, **Readings and reporting**, **About** and **Trends**. **Timeline** starts with the logbook and folds repeats, so eleven scans through the same router are one line.
- A low battery shows in red everywhere, as other faults do.
- **Settings** lists its sections down the left on a wide screen and hides settings that depend on a switch until it is on.
- The map's view options sit behind one **Options** button. Zoom and **Reset layout** stay beside it.
- The Devices table drops the Model column on narrower screens so **Last seen** is never cut off. The "devices need attention" banner above it is gone; the **Needs attention** filter does the same job.
- A device with no reporting profile of its own now gets a learned limit once it is learned, but only if it reports on a steady timer. Devices that report only when something happens, like buttons and remotes, are left alone.
- A profile you set by hand on a device, and a type default you changed by hand, always win over the learned limit.
- Learning never makes a type default that already applied stricter.
- Turn `learn_rhythm` off to keep the old behaviour.
- **A device now opens as its own page.** Instead of a narrow panel or pop-up, a device gets the full width: its status, last seen, battery and signal across the top, and Info, Health, Trends and Battery side by side under **Overview**. History, Messages, Community and Notes are tabs beside it. The back arrow, Esc or any main tab returns to where you were in the list, and the address in the browser links straight to the device. On a phone the sections stack. The side panel and the pop-up are still there: **Settings → Device details**. If you had picked one of them, your choice is kept.

### Fixed
- **Replacing a device keeps its entity IDs.** Renaming the new device made Home Assistant give its entities fresh IDs with the area in front, so automations and dashboards lost them. The replace wizard now gives each new entity the ID the old device's matching entity had. An ID the old device still holds moves to `<id>_old` first.

## 2.2.0-beta.1

A beta of 2.2.0, out so people who run ZHA can test it. The app can now read Home Assistant's ZHA integration instead of Zigbee2MQTT. It was tested on a small ZHA network only, so please report anything that looks wrong. Nothing changes for Zigbee2MQTT unless you switch, apart from the changes and the fix below. The app updates as usual; the integration's beta shows in HACS only when you turn on beta versions for it.

### Added
- **ZHA support (beta)** ([#61](https://github.com/tempus2016/z2m-device-tracker/pull/61)). Set the new `zigbee_stack` option to `zha` and restart the app. It then reads ZHA through Home Assistant and needs no MQTT broker. It only reads: it never sends anything to ZHA or your devices. The default stays `z2m`, so existing installs carry on as before.
- With ZHA you get the device list and its history (added, removed, renamed), last seen, online and offline with offline alerts, link quality with weak and dropping signal, battery level with low-battery alerts and predictions, the mesh map, the radio channel view, and matching to Home Assistant areas and names. ZHA's own timeouts decide when a device is offline; the offline alert delay applies on top.
- A device appearing in ZHA's device list alerts as **Device joined**, and one going from it as **Device left**, because ZHA sends no join and leave events of its own.
- The mesh map comes from ZHA's neighbour scans, which ZHA runs by itself every few hours. A new map is taken when the mesh has changed and settled, or once a day.
- Parts that need Zigbee2MQTT are hidden with ZHA: firmware updates, reporting settings, pairing, bindings, replacing a device, ping, renaming from the app, the Coordinator, Broker and Groups sections, the Messages tab and the MQTT sensors (`ha_entities`). **Settings → Checks** lists only the checks that can fire with ZHA.
- The first time the app starts with ZHA, it removes the sensors it made over MQTT while it read Zigbee2MQTT, so they don't stay in Home Assistant as unavailable. That is the only time it talks to the broker.
- The integration finds ZHA devices in Home Assistant's device list, so its cards, sensors and the services that don't need Zigbee2MQTT work with them.

### Changed
- Devices from a network the app no longer listens to are frozen ([#61](https://github.com/tempus2016/z2m-device-tracker/pull/61)). That covers the other Zigbee stack after a switch, and a base topic you removed from `base_topics`. They keep their history and show under **Removed or not listened to** on **Devices**, marked **Not listened to**. They get no checks, alerts, MQTT sensors or requests, and they're left out of Upkeep, the weekly summary, the Prometheus metrics and the integration's counts and cards. If the app listens to that network again, they pick up where they left off. A device you re-pair onto the other stack moves across and keeps its history.
- On **Devices**, the **Removed** chip is now **Removed or not listened to**.
- Restoring a backup keeps devices of a network the app doesn't listen to as frozen. Before, they came back without a network.

### Fixed
- Devices of a base topic you removed from `base_topics` no longer alert forever ([#61](https://github.com/tempus2016/z2m-device-tracker/pull/61)). They went offline or silent and stayed in Health, with no way to clear them but removing each one.

## 2.1.0

Update the app: the Replace wizard now works on any device, plus four fixes. Everything is in the app. The integration has no changes in this release: its version moves to 2.1.0 only so the two parts keep matching numbers.

### Added
- **Replace…** works on working devices and on another model, not only on dead ones ([#53](https://github.com/tempus2016/z2m-device-tracker/pull/53)). Use it to swap a device for a different brand or model. For the old device you choose between **Remove the old device** and **Rename the old device**. Remove asks a working device to leave the network, then removes it from Zigbee2MQTT. If it doesn't answer, it's force-removed, and you need to factory-reset it or it stays paired. Rename keeps it in Zigbee2MQTT as "<name> (old)", so its name is free for the new device, and it keeps its maintenance tasks. Bindings are fitted to the new model's endpoints, and any that don't fit are listed so you can set them up in Zigbee2MQTT. When the models differ, the wizard warns that some Home Assistant entity names can change. **Remove the old device** starts ticked for an offline device or a working one, because Zigbee2MQTT won't let two devices share a name. For a silent or ghost device it starts unticked, because that device may still work.

### Fixed
- A missing reporting setting is no longer flagged as **May go silent** when the device sends that value anyway ([#53](https://github.com/tempus2016/z2m-device-tracker/pull/53)). Some plugs (Tuya TS011F and similar) only have reporting set for current and voltage, and send power in the same messages. If the value changed in the device's messages in the last 7 days, the Health tab now lists it as coming with the device's other reports instead. A value that never changes doesn't count, because Zigbee2MQTT's `cache_state` repeats the last value in every message.
- On **Devices**, the filter chip counts follow the search ([#53](https://github.com/tempus2016/z2m-device-tracker/pull/53)). Before, a search under Needs attention could show nothing, with no hint that All had matches. An empty result now offers a **Show N matches in All** button. The search also matches the vendor and model as the list shows them (Tuya for `_TZ` manufacturers), the device type and the kind of device (bulb, plug, door…).
- **Upkeep → Costs** no longer counts one battery change twice when it was logged a few days apart ([#54](https://github.com/tempus2016/z2m-device-tracker/pull/54)). A change that was detected and then ticked, or logged twice, two days apart counted as a two-day battery life, so a thermostat with 4 AA batteries showed 730 batteries a year. Changes within 3 days now merge into one, as the brand stats already do, for both battery life and the last-12-months count.
- The app reports its real version ([#54](https://github.com/tempus2016/z2m-device-tracker/pull/54)). Since 2.0.1 the startup log, the web server header, the version endpoint and the MQTT discovery device all said 2.0.0, and the summary card said 2.0.0 too.

## 2.0.2

Update the app: two fixes, both in the app. The integration has no changes in this release: its version moves to 2.0.2 only so the two parts keep matching numbers.

### Fixed
- Ignored alerts are kept when the app restarts or updates ([#48](https://github.com/tempus2016/z2m-device-tracker/issues/48)). Since 1.4.0 the app cleared every ignored alert each time it started, so **Settings → Ignored alerts** came back empty after an update and the alerts returned. Alerts you ignored before this fix are already gone and need ignoring once more; from now on they stay ignored.
- Deleting a device's retained availability message now clears its stale Online/Offline state ([discussion #21](https://github.com/tempus2016/z2m-device-tracker/discussions/21)). If Zigbee2MQTT stops checking a device's availability, the last retained `offline` can stay on the broker and the tracker kept showing the device as offline. Removing `zigbee2mqtt/<device>/availability` (in MQTT Explorer, for example) did nothing until something published `online` again. Now the tracker treats the empty message as "no longer known": the offline alert clears, the open outage is closed, and the device shows no availability until Zigbee2MQTT reports one.

## 2.0.1

Update the integration. The app has no changes in this release: its version moves to 2.0.1 only so the two parts keep matching numbers.

### Added
- The integration's battery and maintenance calendars and to-do lists can be turned off ([#43](https://github.com/tempus2016/z2m-device-tracker/issues/43)). Home Assistant adds **Calendar** and **To-do** to the sidebar while any integration provides them, so the tracker added both even for people who don't use them. Turn off **Battery and maintenance calendars and to-do lists** under Settings → Devices & services → Z2M Device Tracker → ⚙. The four entities (`calendar.z2m_tracker_batteries`, `calendar.z2m_tracker_maintenance`, `todo.z2m_tracker_batteries`, `todo.z2m_tracker_maintenance`) are removed, and after a restart of Home Assistant the sidebar items go too, unless another integration still provides a calendar or to-do list. Turning the option back on brings the entities back with the same IDs. It is on by default, so nothing changes until you turn it off. To keep the lists and only hide the sidebar items, long-press the Home Assistant title at the top of the sidebar.

## 2.0.0

The biggest release yet: a new seven-tab layout, community device ratings and 22 new features. Update the app and the integration together. The integration's Repairs wording, the new check names and the summary card's community section need the 2.0.0 app. New checks show on Health but don't notify until you turn them on under Settings → Checks. No settings or history are lost: 2.0.0 reads your 1.x data as it is.

### Rate your devices (new)
- Community device ratings: a device's **Community** tab shows what other Zigbee Tracker users think of its model (Recommended, Mixed or Avoid once 5 people have rated it), their measured uptime, drop-outs, link quality and battery life next to yours, the firmware they rate best and recent comments. **Upkeep → Community** lists your models, the ones nobody has rated yet, and every other rated model with a search box.
- **Share your experience** on the Community tab fills in a GitHub issue form for you: verdict, tags, an optional comment and, if you choose, the stats the tracker measured. The dialog shows exactly what will be posted, nothing is posted until you press Create on GitHub, and device names, areas, IEEE addresses and anything else about your Home Assistant are never included. Ratings are public under CC0.
- A new **Rated poorly by others** check (low priority, never notifies unless you turn it on), and an optional community section on the summary card (`show_community`). New option `community_ratings_fetch` (on) downloads the newest ratings once a day.

### Changed
- New layout: Health, Devices, Network (Map, Coordinator, Broker, Radio, Groups), Upkeep (Batteries, Maintenance, Models, Costs, Community), Updates, Activity and Settings. Health shows problems first, then one line for each part of the app that lives on another tab. On a phone the bottom bar has Health, Devices, Network, Upkeep and More.
- Expected reporting uses profiles (Reports on change, Regular, Chatty, Custom, Off) with a default per device type, instead of typing a silent interval per device. Intervals you set before keep working as Custom.

### Added
- Mesh score: one 0 to 100 score per network at the top of Health, with a 30-day trend, the change since last week and a `sensor.<base topic>_mesh_score` entity.
- Broker statistics on **Network → Broker** from Mosquitto's `$SYS` topics: clients, retained messages, dropped messages and messages per minute over 24 hours. New option `broker_stats` (on).
- Stale retained messages: topics left under a device's old name, removed devices and orphaned Home Assistant discovery configs, with Clear and Clear all. New option `retained_autoclear` (off).
- Retained command check: a `/set` command retained on the broker, which replays every time the broker or Zigbee2MQTT restarts.
- Availability disagreement check: Zigbee2MQTT says offline while the device keeps talking, or online while it has been silent far too long.
- Live messages: a **Messages** tab on each device with its last 50 messages, commands and how long it took to answer.
- Impossible readings check: temperatures outside a range you set, humidity or battery outside 0 to 100%, humidity stuck at 0 or 100%. New options `impossible_temp_min`, `impossible_temp_max` and `humidity_stuck_hours`.
- Payload changes: the device's History tab logs keys it started or stopped sending, and the **Sends different data** check flags a gone key that an automation or script still uses.
- Settings advice: a Health note when Zigbee2MQTT's `last_seen` is off, with a one-click **Turn on**.
- Power loss in an area: 3 or more mains devices in one area going offline together, while a battery device there stays online, become one "Power loss in Garage?" issue and one notification.
- Home Assistant Repairs: a critical device offline, a Zigbee2MQTT network offline and a coordinator backup problem get their own wording and severity and always make the list. New option `ha_repairs` (on).
- Escalation: an alert nobody answers within `escalate_hours` is sent again to a second notify service. New options `escalate_enabled`, `escalate_hours`, `escalate_service` and `escalate_critical_only`.
- Firmware notes: your own notes against a model and firmware version. A noted version is flagged on the device and held back from Update all and the overnight window.
- Warranties: a Warranty until date in a device's asset details, a Warranties list and a **Warranty ending** check.
- Running costs on **Upkeep → Costs**: devices bought, batteries over the last 12 months and an estimate for the next 12, with battery prices per type.
- Print labels: tick devices and print a sheet of labels with name, IEEE address, battery type and a QR code that opens the device (Avery L7651 or 29 mm tape).
- Device age: **Upkeep → Models → By device age**, oldest first, with when the firmware last changed.
- Compare devices: tick two devices and compare them side by side.
- Coordinator backup copies: the last 10 versions of each network's `coordinator_backup.json`, with what changed between them and a Download button.
- All networks: with more than one Zigbee2MQTT, a network picker and an overview card per network that warns about the same device name on two networks.
- Group history: members added and removed, renames and when each Zigbee group was created.
- Battery shop link: an optional cart button next to each battery to buy (`battery_shop_url`).
- A Support this project link in the menu and Settings.
- New option `networkmap_timeout_minutes` (60): how long to wait for a routing scan.

### Fixed
- Commands with `transition`, `brightness_step`, `effect`, `on_time` and similar options are no longer counted as missed ([#37](https://github.com/tempus2016/z2m-device-tracker/issues/37)).
- Routing scans on large networks no longer time out after 10 minutes while Zigbee2MQTT is still scanning, and a second scan or the nightly router ping no longer starts on top of one ([#38](https://github.com/tempus2016/z2m-device-tracker/issues/38)).
- Network events in Activity read "Main network online" instead of "Network network online".

## 1.5.2

Update the app. The integration only changes how the `run_network_scan` action reads a base topic with a space, so updating it is optional.

### Fixed
- A Zigbee2MQTT base topic that starts or ends with a space, such as `Z2MQTT `, now works ([#33](https://github.com/tempus2016/z2m-device-tracker/issues/33)). The app trimmed the space off and listened on the wrong topic, so it never saw the network. Base topics are now used exactly as written, apart from slashes at either end, and the log warns about any leading or trailing space. In the YAML editor, quote such a topic: `- "Z2MQTT "`.
- The routing scan history and router what-if on the Map tab work for a network whose base topic contains a space.
- `z2m_panels` entries match a base topic with a space as written; trimmed entries still match as before.
- The `run_network_scan` action accepts a base topic with a space.

## 1.5.1

Only the app changed. The integration is unchanged apart from its version number, so updating it is optional.

### Fixed
- Battery devices are no longer reported as having no backup route. Zigbee2MQTT's routing scan only shows a battery device's link to its current parent, never the other routers it can hear. The router what-if took that to mean it had nowhere else to go. Battery devices whose parent goes now appear under "Will look for a new parent" instead of "No other router in range". "Where to add a router" counts only routers as having no backup route, because routers report their neighbours in the scan.

## 1.5.0

Update the app and the integration together: the integration's new maintenance to-do list and calendar, and the brand on the battery replaced action, need the 1.5.0 app. New checks show on the Health tab but don't notify until you turn them on under Settings → Checks.

### Added
- What a problem affects: a device with an issue lists the Home Assistant automations, scripts and scenes that use it, with links to their editors, and its alerts get a "Used by" line. Looked up for devices with issues and critical devices; a failed lookup is retried after 1, 5 and 15 minutes.
- Buttons on phone alerts: alerts sent through `notify_service` get Companion app buttons (Mute 24 h, Ping for mains devices, Battery replaced for battery alerts) and open the device when tapped. Each alert carries a one-use code that expires after 7 days. New option `alert_actions` (on) turns them off for notify services that aren't the Companion app.
- Incidents: the Activity tab has an Incidents view that groups problems on one network (3 or more devices, or Zigbee2MQTT going down, within 10 minutes of each other) with a likely cause: Zigbee2MQTT or the coordinator down, a named router offline, or a network-wide drop.
- Effect of an upgrade: Zigbee2MQTT and coordinator firmware upgrades are recorded, and the Coordinators card compares the week before with the week after: devices going offline per day, average link quality, messages per hour, devices leaving per day and parent changes per routing scan. A clearly worse week adds a Worse since upgrade item.
- Slow or missed commands: every `/set` to a device is timed until its state shows what was asked; commands within 2 s count as one. The device's Health tab shows commands, typical reply time and misses with a 7-day chart. New checks Slow to respond and Misses commands.
- Reporting settings: each device's configured attribute reporting is listed in plain words on its Health tab. Settings that drain a battery, flood the mesh or may never report are flagged, and Use recommended sends the fix to Zigbee2MQTT after a confirm. New check Reporting settings.
- What if a router goes: on the Map tab, pick a router to see which devices would move and to which router, and which have no other router in range, from the latest routing scan.
- Where to add a router: the Map tab ranks Home Assistant areas by devices with no backup route, weak links, router hopping and dropouts, and flags the top 3 on the floor plan.
- Pairing helper: the Pair device dialog follows each joining device through its interview, then offers a name and an area. Names come from a naming pattern (`naming_pattern`, tokens `{area}`, `{type}`, `{model}`, `{n}`), set under Settings → Device names. New check Naming, for devices still named by address or off-pattern, with Rename to pattern on the Health tab.
- Maintenance tasks: recurring jobs per device on its Notes tab (test the smoke alarm monthly), with quick picks by device type and Mark done, which goes in the device's logbook. A Maintenance card lists overdue and due-soon tasks. With the integration, a Zigbee maintenance to-do list (tick to mark done) and calendar. Tasks move to a replacement device with its notes. New check Maintenance overdue.
- Battery brands: a battery change can record a brand, picked from a list you keep under Settings → Battery brands. A Battery life by brand card compares how long each brand lasts per battery type, from finished batteries only. The `battery_replaced` action takes an optional `brand`, and the CSV export has a `battery_brand` column.
- Reliability by model: a Health card groups your devices by vendor and model with uptime, dropouts a month, battery life, failed interviews and re-pairs, worst first. Models with one device are never flagged.
- Zigbee2MQTT settings history: changes to Zigbee2MQTT's own settings are listed on the Coordinators card and logged as events; a device's own options go on its logbook. Passwords, the network key, PAN ID and tokens are never stored or shown.
- Prometheus metrics: an optional `/metrics` endpoint on port 9099 with per-device gauges (online, link quality, battery, last seen, messages, uptime, issues) and network totals. Off until `metrics_token` (16 characters or more) is set and the port is mapped.

### Fixed
- The sidebar no longer receives `mqtt_password`.
- A device Home Assistant learns about from a join event, before Zigbee2MQTT lists it, is named by its address instead of after the MQTT broker.
- Network events on the Activity tab no longer run their detail into the network name.

## 1.4.0

Update the app and the integration together. The app now asks Home Assistant for an API token, and an integration older than 1.4.0 has none, so it shows as unavailable until it is updated too.

### Added
- MQTT broker from the app's options: `mqtt_host`, `mqtt_port`, `mqtt_user`, `mqtt_password`, `mqtt_ssl` and `mqtt_ssl_verify`. A broker set here is used instead of the one Home Assistant offers, so Mosquitto on another machine or in Docker works without the Mosquitto broker app. Its TLS certificate is checked unless `mqtt_ssl_verify` is off. Connection errors point at these options.

### Changed
- The app needs an API token from anything but the sidebar. It makes one on first start and hands it to Home Assistant through Supervisor discovery, which only Home Assistant Core can read. A new install shows the app under Settings → Devices & services → Discovered.
- The integration's actions (OTA update, mute, pause and resume alerts, notes, battery replaced, network scan, reconfigure, import history) and ticking the batteries to-do list are for administrators. Automations and scripts can still call them. Non-administrators get the device list without notes and asset details.
- `notify_service` accepts only notify services. A bare name like `mobile_app_phone` becomes `notify.mobile_app_phone`.
- The MQTT broker app is no longer required to start (`mqtt: want`), because a broker can be set in the options.
- Updated paho-mqtt 2.2.0, PyYAML 6.0.3, websocket-client 1.9.2.

### Fixed
- A device's data could run script in the sidebar. A routing scan with a text link quality was saved as-is and shown as HTML on the floor plan, on Home Assistant's own origin. Every value is now escaped, scans keep only numbers, and the sidebar is served with a Content-Security-Policy that runs only its own script.
- One malformed MQTT message could stop all tracking until the app restarted, and a retained one stopped it on every start. Bad messages are now ignored.
- Text, numbers and addresses from Zigbee2MQTT are checked before they are kept. A device name that isn't text, or a reading of NaN or infinity, could break health checks, alerts and the sidebar for days, even after a restart. Saved data with such values is cleaned on load.
- A device list that would remove more than half of a network is held until it arrives again at least 5 minutes later, so a stray or spoofed message can't mark every device removed and delete their Home Assistant entities.
- Unknown Zigbee2MQTT event types no longer create devices, and the tracker caps names, event text and routing scans, so a flood of messages can't fill the disk.
- Restoring a broken backup no longer wipes the current history: the file is checked before anything is replaced. A backup can't remove other integrations' MQTT entities.
- A corrupt `history.json` is set aside as `history.json.corrupt-<time>` and the app starts empty, instead of failing to start. Saves no longer collide when two run at once.
- Device names can't add links, images or HTML to Home Assistant notifications, Repairs or the batteries to-do list.
- Changes in the sidebar must come from the sidebar: requests that aren't JSON, or that the browser marks as coming from another site, are refused.
- Reconfigure and battery-replaced buttons from Home Assistant run at most once a minute per device.
- CSV export quotes cells a spreadsheet would run as a formula.
- MQTT TLS checks the broker's certificate for brokers outside Home Assistant's own network.
- Repairs mirror at most 50 issues, and the card translations are cached per language the app has.
- The integration's setup rejects an app URL with a user name or password, and fills in the address the app announced.
- The summary card counts offline devices the same way as the Offline devices sensor; it left out unidentified devices.
- A broken link in the sidebar address (`#%E0`) no longer stops the page loading.

## 1.3.0

### Changed
- Health shows one row per device, headed by its worst problem. Other problems sit under it ("Also: Low battery") with their own Ignore; Ignore on the row hides only the headline. Offline rows say the likely cause when the data shows it (a flat battery, or the router it last used) and offer Replace… and Open Zigbee2MQTT. The Health badge, the Needs attention count and the summary count rows.
- The device panel puts the problem first: issue alerts under the status in their severity colour, then one main fix action and a More menu with the rest. Reconfigure is hidden while the device is offline.
- Last seen stays visible: when its column is hidden (side pane open, tablet widths) the time joins the status cell, and every phone row ends with it.
- The map is on the first screen on phones. Its help is a one-line "How the map works", the map options sit behind an Options button, and zoom controls are on the map's corner.
- MQTT discovery includes each device's name, so the tracker's entities stay on properly named devices when Zigbee2MQTT's own Home Assistant discovery is off.

### Fixed
- The app explains MQTT connection problems in plain words (no broker set up, broker not found, nothing listening, no answer, login refused) and says what to do. Each problem is logged once, then at most every 10 minutes. After 2 minutes without a connection Home Assistant gets a notification, which clears when the app connects.
- Stopping the app while it had no MQTT connection crashed before the final save, losing anything recorded since the last 30-second save. It now saves first.
- No more "Service not enabled" errors in the log when the app starts without an MQTT broker.
- With Zigbee2MQTT's Home Assistant discovery off, the tracker's entities were named after the MQTT broker (`binary_sensor.mosquitto_broker_needs_attention_6`).
- The tab bar no longer sits about 34 px high inside the Home Assistant phone app.
- Radio channels shows "not checked yet" instead of a green "No overlap" when no Wi-Fi channels are set.
- Recovery steps at risky moments: a failed settings load offers Retry, the restore confirm offers to download the current data first, Update all lists the devices and the time it will take, and out-of-range settings show a note under the field.
- Devices with no name are labelled "Unnamed device" on the routing map instead of a bare dot.

## 1.2.0

### Added
- Expected reporting: set how often a device should report, from 30 seconds to 7 days, on its Health tab. A device that goes quiet for longer is flagged as Stopped reporting, even while Zigbee2MQTT still shows it online. Settings → Thresholds → Expected reporting → Set for many devices… sets it for mains or battery devices at once, from each device's usual gap times 2, 3, 5 or 10.
- When this device alerts: each device's Health tab shows how long it takes to alert, adding Zigbee2MQTT's availability timeout to `offline_alert_minutes`.
- Router outages: when a router goes offline, the devices behind it are grouped under it as one issue and one notification instead of one each.
- Pause alerts: ⋮ → Pause alerts for 30 min, 1 hour, 4 hours, until 08:00 or until resumed. Issues still open when the pause ends are sent once. The integration has `z2m_tracker.pause_alerts` and `z2m_tracker.resume_alerts`.
- Critical devices: turn on Critical device on a device's Info tab. It alerts after `critical_offline_minutes` (default 5), its titles start with "Critical:", phone notifications are sent high priority / time-sensitive, and it ignores quiet hours.
- Quiet hours: with `quiet_hours` on, alerts between `quiet_start` and `quiet_end` are held and sent as one morning summary.
- Per-device limits: a device's Health tab can override the low battery level and the frozen reading time.
- New checks: Pairing left open (also when something else opened it, with Close now), Changes router often, Router getting slower, Zigbee2MQTT memory, Group members offline, and Daily signal dip. Health has a Groups card listing every Zigbee2MQTT group and its members.
- Ping: mains devices have a Ping button on the Info tab that shows the reply time. Routers are pinged once a night and the Trends tab shows the last 14 nights. Needs Zigbee2MQTT 2.7+.
- Coordinators card: Zigbee2MQTT's own memory, MQTT traffic and leaves this week (Zigbee2MQTT 2.5+), and how it reaches the coordinator (TCP, mDNS or USB) with the adapter, versions and settings under More details.
- Leftover in Home Assistant: Health lists Zigbee2MQTT devices that were removed from Zigbee2MQTT but stayed in Home Assistant with dead entities. Review and remove deletes the ones you tick.
- Battery stock: record the spare batteries you have. The shopping list says how many to buy, and recording a battery change takes from stock.
- Phone layout: a bottom tab bar, problems first on Health, jump chips in Settings and pinch zoom on the map. Taps no longer leave rows highlighted, inputs no longer zoom the page on iOS, and dialogs fit the screen.
- Charts show the date and value under the pointer or finger, on every chart in the sidebar.
- Network map: a Names option (All, Routers only, Off). The floor plan has a Links switch (Off, Problems, All) that defaults to Problems, so big networks stay readable; hovering a room shows its links and fades the rest.
- Translations into German, Dutch, French, Spanish, Italian, Polish, Brazilian Portuguese, Swedish, Czech, Russian and Simplified Chinese. They cover the sidebar, the app's options, and the integration's setup, actions and dashboard cards. Each follows your Home Assistant profile language; the sidebar's Settings can pick another. The translations are machine-made, so corrections from native speakers are welcome. Text added in this release is English only for now.
- The dashboard cards are translated too. They read the app's translation files through the integration, so they need this version of the app as well. With an older app they stay in English. Cards added before this version saved an English title in their settings: clear the Title field to get the translated one.

### Changed
- The replace wizard's Remove the old device option starts ticked only when the old device is offline, and shows in red when it will run.
- The Coordinators card on Health is shorter: five facts per network, the rest under More details. An offline network or one with a memory warning opens expanded.
- Every dropdown in the sidebar draws its own arrow, clear of the border.

### Fixed
- Text and buttons in the sidebar pass WCAG AA contrast in light and dark themes.
- The sidebar works from the keyboard and with screen readers: focus stays put when the view refreshes, the map and signal bars are announced, and titles are real headings. Buttons and chips answer taps across at least 44 × 44 px on touch screens.
- The Health badge matches the Needs attention count. Firmware updates now show on the Updates tab only.
- Settings → Repairs stays empty while Send alerts is off in the app.
- The battery chart no longer reads as 100 % for a device at 0 %, and a replacement logged this morning shows.
- Map names no longer stay open after a tap on a phone.
- A regional language such as Portuguese (Portugal) picks the closest translation (Brazilian Portuguese) instead of falling back to English.

## 1.1.0

### Added
- Updates tab: every device with a Zigbee2MQTT firmware update, with installed and available versions and live progress. Check now, Update now and Update all, installed one device at a time. New options `ota_window` (install overnight) and `ota_min_battery` (skip low batteries). A failed overnight update is retried once, the next night. Results go to Recent updates and to the device's logbook in Home Assistant.
- Trends tab on each device: link quality and battery over 24 hours, 7, 30 or 90 days, with a projection to the 10 % battery date.
- Floor-plan layout for the network map: devices grouped by Home Assistant floor and area, with lines to their routers coloured by link quality and weak areas flagged.
- Network map legend filters: click Coordinator, Router, Battery device or Needs attention to show only that group. Big networks now spread out and the map zooms to fit.
- Device replacement wizard: Replace… on an offline, silent or removed device moves its name, area, bindings, notes, asset details and battery record to a new device, and links the two histories.
- Restore buttons for lost bindings, per binding or all at once, in the device's Bindings list and on the binding-lost health issue.
- Translations: the sidebar follows your Home Assistant profile language, or a language picked in Settings. English ships now; CONTRIBUTING.md explains how to add a language.
- Integration: battery to-do list and replacement calendar. Ticking a battery type records the replacement for each of its devices.
- Integration: actions for automations: `z2m_tracker.battery_replaced`, `mute_device`, `run_network_scan`, `reconfigure`, `ota_update` and `add_note`.
- Integration: three more dashboard cards (batteries, health, network). Tapping a device opens it in the sidebar.
- Integration: Repairs issues for a device can now be fixed from Home Assistant: restore or accept a lost binding, record a battery change, reconfigure, install an update, or mute.
- Integration: Download diagnostics, with addresses, names and notes redacted.

### Fixed
- Devices paired since the app started can have their area set. Before, the area box was greyed out until the next 6-hourly refresh, and the pairing panel dropped the area silently.
- Device links, names and areas follow Home Assistant within seconds of a change, instead of every 6 hours. Area changes made in Home Assistant now show in the app.
- An offline device with no recorded offline time now raises the offline alert.
- Restoring a lost binding to a group works. Zigbee2MQTT only accepts the group's name, not its ID.
- Batteries marked replaced leave the shopping list until the device next reports a level.
- Fonts and translation files are looked up from a fixed list, which clears the CodeQL path-injection alerts.

## 1.0.1

- Links to the wiki, the GitHub page and the releases page, in the ⋮ menu and next to the version in Settings.
- The integration now installs from a `z2m_tracker.zip` file attached to each release, so HACS installs and updates are counted. Nothing changes for you.

## 1.0.0

First public release.

- Device history: every name, rename, model, firmware, area and removal, kept after a device leaves.
- Health checks and alerts: offline, silent, frozen readings, weak or dropping signal, low battery, failed interviews, unidentified devices.
- More checks: flapping devices, chatty devices, fast battery drain, lost bindings, single points of failure (routers), and a missing, stale or mismatched coordinator backup. They show in Health and don't notify until enabled in Settings → Checks.
- Coordinator health: Zigbee2MQTT version, coordinator firmware, restarts and outages, with an alert when a network goes offline. The coordinator card also shows the coordinator backup's age, channel and device count.
- Binding history: added, removed, restored and intentionally unbound bindings are logged per device, and the Info tab lists current and lost bindings.
- Message rates per device (last 6 h, usual, last 24 h), plus Zigbee2MQTT's own message, leave and address-change counters.
- Radio channels: Zigbee channels checked against your 2.4 GHz Wi-Fi channels.
- Interactive network map with advice (including single points of failure), nightly routing scans and before/after comparison between scans.
- Pairing assistant (pair through a chosen router), move a device to another router, reconfigure, rename, set area, OTA updates.
- Battery records, battery type library, shopping list and replacement estimates.
- MQTT discovery sensors attached to each Zigbee2MQTT device, weekly summary, backup and restore, CSV export.
- Optional integration: summary sensors, a dashboard card, and problems mirrored into Settings → Repairs (on by default, cleared automatically when fixed).
- Icons for the app in the app store and for the integration in HACS and on the Devices & services page.
