# Bindings

A Zigbee binding lets a remote, dimmer, wall switch or motion sensor control a light, plug or group directly, without going through Zigbee2MQTT or Home Assistant. A bound switch keeps working when Home Assistant restarts, Zigbee2MQTT stops or the coordinator is unplugged. The Zigbee mesh itself, the mains-powered routers, still has to be up.

Shepherd shows which of your devices can do this and which they can control, and binds or unbinds them in one tap. It works with Zigbee2MQTT and, with a few limits, with [ZHA](#with-zha). Matter devices have no Zigbee bindings.

## Which devices can bind

Only a device that **sends** commands can control another one. Remotes, dimmers and most wall switches do. Most sensors don't: an Aqara or Tuya motion sensor only reports motion to Zigbee2MQTT, so there's nothing to bind, and Zigbee2MQTT's own Bind tab would still let you set up a binding that never does anything. Shepherd only offers pairings that can work: what one device sends must be something the other accepts.

- **On/off**, **Brightness**, **Colour** and **Cover** are the controls a binding can carry.
- Battery-powered devices are never offered as something to control: they sleep, so a command sent to them is lost.
- A group is offered with only the controls every member accepts. A dimmer bound to a group of bulbs and plugs gets **On/off**, not **Brightness**.
- Some remotes only work when bound to a group, such as older IKEA TRÅDFRI remotes (E1524/E1810, E1743, E1766, E1812). For those Shepherd offers groups only.
- A motion sensor that can bind, such as the IKEA Vallhorn, turns the light on and then off again after its own timeout.

For more than one light, make a group in Zigbee2MQTT and bind the switch to the group. One group command beats several separate bindings, and the lights switch together.

**Next release:** you can also [make the group in Shepherd](Health-Checks.md#change-zigbee2mqtt-groups).

**Smart bulbs behind a wall switch:** if the switch's relay cuts the power, the bulbs drop off the mesh. Put the switch in decoupled mode in its Zigbee2MQTT settings (Aqara, Sonoff and Moes switches have it), so the relay stays on and the button only sends commands to the bound bulbs.

## On a device's page

In Simple mode, which a new install starts in, a device's page leaves this card out. Choose **Show them** on the page, or switch to **Advanced** at the top or in the **⋮** menu.

The **Bindings** card on a device's page lists what the device is bound to, one row per light or group with its controls, and **Unbind** for each. The coordinator's binding has no **Unbind**: it is how Home Assistant hears the device's button presses.

Under **Can control** are the lights, plugs and groups the device can control, with **Bind**. A device that only reports says so, and to use a Home Assistant automation for it instead.

![The Bindings card of a two-gang switch: bound to the hall light with its left button, then the groups, lights and plugs it can control, each with Bind](../images/bindings-device.png)

**Bind** asks what the binding should carry (all of it is ticked), and for a switch with several buttons, which button. For a battery device, press one of its buttons first to wake it, then tap **Bind** within a few seconds. Binding takes a few seconds, and the device moves to the bound list when Zigbee2MQTT confirms it.

![Bind Hall switch to Kitchen spots: choose the button and what it controls](../images/bind-dialog.png)

An unbind done in Shepherd is logged as **unbound** on **Activity** and doesn't raise the **Binding lost** check. See [Health checks](Health-Checks.md).

When a device is removed from Zigbee2MQTT, the bindings to it stay on the devices that controlled it. They are listed in orange with **device removed** and a **Clear** button, which removes them from the device, and raise **Bound to a removed device**. If you pair that device again, they work again by themselves.

### Clear all bindings

**Next release:** this section describes something that is finished but not out yet.

**Clear all bindings** at the bottom of the card makes the device forget everything it is bound to, also old bindings that no longer show. Use it when a second-hand device or one from another network still controls something. Its link to the coordinator goes too, so leave **Reconfigure it afterwards** ticked: without it the device may stop reporting to Home Assistant.

## Network → Bindings

**Network → Bindings**, in Advanced mode, shows the same for the whole network:

- **Can control**: every device that can control something it isn't bound to yet.
- **Bound**: every device with a binding to a light, plug or group, with **Unbind**.
- **Reports only**: the devices that can't control others directly.

Each device's card shows what it is bound to. **Can control N more** opens the device's page at its **Bindings** card, to pick what to bind.

With more than one network, pick the network above the tabs.

![Network → Bindings on Can control: a button, and a two-gang switch bound to the hall light, each with how many more devices it can control](../images/bindings-network.png)

## With ZHA

The same **Bindings** card and **Network → Bindings** page work for ZHA devices. **Bind** and **Unbind** need **Settings → Sources → Allow changes to ZHA**. ZHA gives less back than Zigbee2MQTT, so four things differ:

- **Only bindings asked for in Shepherd are listed.** ZHA can't list the bindings on a device. One made on ZHA's own page in Home Assistant, or set by the maker, doesn't show.
- **Shepherd says "asked", not "bound".** ZHA reports success even when the device never answered. Try the switch after binding. If nothing happens, wake the device and use **Ask again**.
- **Two devices are bound as a whole.** ZHA binds everything that matches, on every button, and unbinds it all again. For a binding to a group you still choose the button and the controls.
- **There is no Binding lost check**, because a lost binding can't be seen.

After **Unbind** the binding leaves the list at once. If the device still controls the light, it was asleep: wake it, bind it again and then unbind it. If the light is no longer in ZHA, ZHA can't remove the binding from the switch, so Shepherd only takes it off the list.

If the binding involves a device you marked critical, a lock or an alarm, Shepherd names it and asks again before anything is sent.
