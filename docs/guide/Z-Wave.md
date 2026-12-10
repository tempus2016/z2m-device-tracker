# Z-Wave

![Network → Signal for the Z-Wave network: each node with its route, signal, reply time and dropped commands](../images/zwave-nodes.png)

Turn on `zwave` and restart the app to track your Z-Wave devices too. The app reads Home Assistant's Z-Wave JS integration and never sends anything to your devices. Z-Wave nodes show as their own network, named Z-Wave. The controller is not listed as a device.

A node's state is Z-Wave's own: alive, asleep, awake, dead or unknown. Only **dead** counts as offline. A sleeping battery node is normal and is never raised as offline, however long it sleeps. If it stops reporting altogether, the learned rhythm says so with "Stopped reporting".

What you get for each node: its history, when it was last seen, online and offline with alerts, battery level, firmware updates, the learned rhythm and its own page. From Z-Wave JS's statistics the app also shows:

- **Signal** in dBm. A 24-hour average below -85 dBm is a weak signal.
- **Reply time** in milliseconds.
- **Dropped commands**: the share of commands to the node that got no acknowledgement since Z-Wave JS last started. At `zwave_dropped_percent` (5%) or more, with at least 20 commands sent, the node gets a "Dropping commands" warning.
- **Route**: the nodes that repeat for it on the way to the controller, or Direct.

**Network → Signal**, with the Z-Wave network picked, lists every node with these, and the controller's name above the list. A sleeping node says that is normal for a battery node. The statistics are read every 5 minutes and need an administrator account, which the app has. With the Docker image and a token of a user who is not an administrator, enable these Z-Wave JS sensors on each node in Home Assistant instead (they are off to start with): Signal strength, Round trip time, Successful commands (TX), Commands dropped (TX) and Last seen. The route is not available that way.

Not in this version: a mesh map for Z-Wave, the controller's background noise, and anything that changes the network (rebuilding routes, including, excluding). Zigbee2MQTT's tools aren't available for Z-Wave nodes.

The **Network** tab for Z-Wave has **Signal** and [Floor plan](Floor-Plans.md). A node's page has a **Z-Wave** card instead of **Link quality**.
