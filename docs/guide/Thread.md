# Thread (Matter)

Thread is the mesh many Matter devices use. Shepherd reads it through Home Assistant's Matter integration: turn on `matter` first. See [ZHA and Matter](ZHA-and-Matter.md#matter-beta).

![Network → Thread with no Thread integration set up: the note at the top, the Thread networks, Border routers and No link data cards](../images/thread.png)

With the Matter network picked, **Network → Thread** shows the Thread side of Matter:

- **Thread networks**: each Thread network your Matter devices are on, with its devices. The channel shows when Home Assistant's Thread integration knows the network.
- **Border routers**: the devices that join Thread to your home network, with their maker, model and Thread network, and whether Home Assistant sees them now. A speaker or hub that is a border router but not a Matter device shows here only. It is not tracked as a device.
- **No link data**: Matter devices that report no Thread network. They are on Wi-Fi or Ethernet, or they send no Thread diagnostics. The app doesn't guess where they are.

Two checks use this, both one per Matter network:

- **Thread network split**: your Matter devices are on more than one Thread network. Devices on different Thread networks can't route for each other.
- **One border router**: a Thread network with devices has a single border router. If it loses power, its devices can't be reached.

The networks come from the Matter server's topology, so they need the same recent Matter server as the map. The border router list and the channels come from Home Assistant's Thread integration, asked every 5 minutes. Without that integration the Thread view says so in one line, the networks still show, and the One border router check stays quiet. A border router that stops answering can take a while, up to an hour or so, to show as **Not seen**: Home Assistant remembers what it found on the network for some time.

The Thread links between devices also draw the Matter [network map](Network-Map.md), with a recent Matter server. Only links between two Matter devices are drawn, not links to a border router, so a network where every device connects straight to its border router has an empty map; the Thread tab shows those networks.

Both checks can be set to **Off**, **Show in Health** or **Show and notify** on **Settings → Checks**, like any other. See [Thread network split](Health-Checks.md#thread-network-split) and [One border router](Health-Checks.md#one-border-router).
