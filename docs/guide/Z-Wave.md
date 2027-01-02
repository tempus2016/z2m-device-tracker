# Z-Wave

![Network → Signal for the Z-Wave network: each node with its route, signal, dropped commands, reply time, battery and status](../images/zwave-nodes.png)

Turn on **Z-Wave** in **Settings → Sources** and press **Save and restart** to track your Z-Wave devices too. The app reads Home Assistant's Z-Wave JS integration and sends nothing to your devices unless you [allow it](#allow-changes-to-z-wave). Z-Wave nodes show as their own network, named Z-Wave. The controller is not listed as a device.

A node's state is Z-Wave's own: alive, asleep, awake, dead or unknown. Only **dead** counts as offline. A sleeping battery node is normal and is never raised as offline, however long it sleeps. If it stops reporting altogether, the learned rhythm says so with "Stopped reporting".

What you get for each node: its history, when it was last seen, online and offline with alerts, battery level, firmware updates, the learned rhythm and its own page. From Z-Wave JS's statistics the app also shows:

- **Signal** in dBm. A 24-hour average below -85 dBm is a weak signal.
- **Reply time** in milliseconds.
- **Dropped commands**: the share of commands to the node that got no acknowledgement since Z-Wave JS last started. At `zwave_dropped_percent` (5%) or more, with at least 20 commands sent, the node gets a "Dropping commands" warning.
- **Route**: the nodes that repeat for it on the way to the controller, or Direct.

**Network → Signal**, with the Z-Wave network picked, lists every node with these, and the controller's name above the list. A sleeping node says that is normal for a battery node. The statistics are read every 5 minutes and need an administrator account, which the app has. With the Docker image and a token of a user who is not an administrator, enable these Z-Wave JS sensors on each node in Home Assistant instead (they are off to start with): Signal strength, Round trip time, Successful commands (TX), Commands dropped (TX) and Last seen. The route is not available that way.

Not in this version: a mesh map for Z-Wave, the controller's background noise and firmware, rebuilding the routes of the whole network, and including or excluding nodes. Zigbee2MQTT's tools aren't available for Z-Wave nodes.

### Allow changes to Z-Wave

**Settings → Sources → Allow changes to Z-Wave** (`zwave_actions`) is off by default. While it is off, Shepherd only reads. With it on you get:

- **Ping** on a node's page, and as a step in [Help me fix this](Health-Checks.md#help-me-fix-this). It presses the node's Ping button in Home Assistant and watches the node's statistics for the answer, so the time is the whole trip through Home Assistant. A node that is asleep can't be pinged: it only answers when it wakes up. If you disabled the node's Ping button entity in Home Assistant, there is no **Ping** here either.
- **Rebuild routes** on a node's page, in the **More** menu, and in **Help me fix this** for a weak signal. Z-Wave JS then asks that one node for its neighbours again and gives it new routes. It can take a few minutes, and the node may answer slowly meanwhile. The result shows on the page and in the node's **Timeline**. Shepherd never rebuilds the whole network; do that in Home Assistant if you need it. Z-Wave Long Range nodes have no routes, so they don't get the button.
- **Firmware updates** under **Upkeep → Updates** and on the node's page, through the node's update entity in Home Assistant. See [Z-Wave nodes](Firmware-Updates.md#z-wave-nodes).

Shepherd asks you to confirm a rebuild or an update first, and says what will happen. A node that sleeps gets either one when it wakes up: wake it after you confirm, usually with a press of its button. Shepherd doesn't wait for it, and stops listening for the result of a rebuild after 15 minutes. Its timeline then says that no result was seen; the rebuild may still happen later.

The ping needs the node's statistics, so it needs an administrator's access to Home Assistant, which the app has.

### Where to find it

The **Network** tab for Z-Wave has **Signal** and [Floor plan](Floor-Plans.md). A node's page has a **Z-Wave** card instead of **Link quality**.
