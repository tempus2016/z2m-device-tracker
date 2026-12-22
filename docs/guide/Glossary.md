# Glossary

Short meanings for the technical words Shepherd uses. In the sidebar the same words have a dotted underline where they are used as a label: tap one, or rest the mouse on it, for its meaning. Where Shepherd has the figure, the box also shows this device's own number, and for link quality whether it is under your weak signal limit.

To switch the underlines off, turn off **Settings → Appearance & data → Show help on technical words**. The choice is saved in your browser.

## Signal

**Signal**: How well a device is heard. Zigbee shows link quality (LQI) from 0 to 255. Wi-Fi, Bluetooth and Z-Wave show strength in dBm. Higher is better. See [Weak signal and signal dropping](Health-Checks.md#weak-signal-and-signal-dropping).

**LQI: link quality**: How well a device's last message was received, on a scale from 0 to 255. Higher is better. Each radio maker works it out differently.

**RSSI: signal strength**: Received signal strength in dBm. It is a negative number, and closer to zero is stronger: -50 dBm is better than -80 dBm.

## Zigbee network

**Coordinator**: The radio, often a USB stick, that starts and runs a Zigbee network. Each Zigbee network has exactly one. See [Network map](Network-Map.md).

**Router**: A Zigbee device, usually mains-powered, that passes messages on for other devices and lets them join the network through it.

**End device**: A Zigbee device, usually battery-powered, that does not pass messages on. It talks to the network through one parent.

**Parent**: The router or coordinator that an end device sends and receives its messages through.

**Child devices**: The end devices that use this router or coordinator as their parent.

**Depth: hops to the coordinator**: How many radio links a message crosses to reach the coordinator. 1 means the device talks to the coordinator directly.

**Route**: The chain of routers that a message passes through between a device and the coordinator.

**Mesh**: A network where routers pass messages on for each other, so a device out of the coordinator's reach can still get through.

**Channel**: The part of the 2.4 GHz band a Zigbee network uses, numbered 11 to 26. Wi-Fi shares the band and can interfere. See [Zigbee channel and Wi-Fi](Network-Map.md#zigbee-channel-and-wi-fi).

**PAN ID**: A number that identifies one Zigbee network, so its devices ignore other networks nearby. A network has a short PAN ID and a longer extended one.

**IEEE address**: A device's 64-bit hardware address, set in the factory. It stays the same when the device is renamed or paired again.

## Devices

**Interview**: The questions asked of a device when it joins, to learn what it is and what it can do. Until it succeeds the device may not work properly. See [Pairing and moving devices](Pairing-and-Moving-Devices.md).

**Firmware**: The software that runs inside the device itself. The maker can fix faults or add features with an update.

**OTA: over the air**: A firmware update sent to the device by radio, with no cable. It can take a long time. See [Firmware updates](Firmware-Updates.md).

**Binding**: A direct link that lets one device control another, such as a switch and a bulb. It keeps working when Home Assistant is down. See [Bindings](Bindings.md).

**Reporting**: Rules stored in a Zigbee device for when it sends a value: no more often than, at least as often as, and on how big a change.

**Retained message**: A message the MQTT broker keeps and gives to every new subscriber. An old one can make a removed device look as if it is still there.

## Other networks

**Matter**: A smart home standard that works across makers. Matter devices connect by Wi-Fi, Ethernet or Thread. See [ZHA and Matter](ZHA-and-Matter.md).

**Thread**: A low-power mesh network that many Matter devices use. It shares the 2.4 GHz band with Zigbee and Wi-Fi. See [Thread](Thread.md).

**Border router**: A device, often a smart speaker or hub, that joins a Thread network to your home network.

**Bluetooth proxy**: A device, often an ESPHome board, that listens for Bluetooth devices nearby and passes what it hears to Home Assistant. See [Wi-Fi and Bluetooth devices](Wi-Fi-and-Bluetooth.md).
