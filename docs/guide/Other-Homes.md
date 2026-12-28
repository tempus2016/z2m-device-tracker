# Other homes

If you have Shepherd in two places, such as your own home and a holiday home or a parent's house, one can show a short summary of the other. It appears on **Health** as a card named **Other homes**: whether the other home answers, how many devices are offline or low on battery, its open problems and the devices they belong to, and a button to open it there.

It is off until you set it up, and it only reads. Nothing at the other home can be changed from here.

## What is shared

Only this:

- how many devices are in use, offline and low on battery
- the open problems (up to 50), each with the name of its check and of its device

Device addresses, areas, network names, notes, photos, settings and logs are never sent. Nor is anything about a trip, paused alerts, or devices that are stored or off on purpose. A device that has no name of its own is listed without one.

The problems can still say something about the house, for example that a door was left open. Give the token only to someone who may know that.

## At the home you want to look at

1. In **Settings → Other homes**, turn on **Share this home's summary**.
2. Press **Make a token** and copy it. It is shown this once. If you lose it, make a new one: the old one stops working.
3. Open the port. On the app's **Configuration** tab, under **Network**, give `9098/tcp` a host port, for example `9098`, and restart the app. With the Docker image, publish it in your compose file (`"9098:9098"` under `ports`).

The app doesn't listen on the port until sharing is on and there is a token.

**Don't forward the port on your router.** The port speaks plain http, so use a VPN between the homes, or a reverse proxy with https in front of it.

## At the home you look from

In **Settings → Other homes**, press **Add a home** and enter:

| Field | What to enter |
| --- | --- |
| Name | What you call the other home. |
| Address | Where it shares its summary, with the port, for example `http://192.0.2.10:9098`. |
| Token | The one made there. |
| Link to open it | Optional. Where the **Open** button goes, such as the other Home Assistant's address. Shepherd itself never visits it. |

You can add up to five homes. Each is asked every 15 minutes, and at once when you save it or press **Check now**.

When a home stops answering, its last numbers stay on the card, marked **Old**, with their age and the reason. They are kept in memory, so after a restart of the app there are none until the home answers again.

## If there is no summary

| The card says | What to do |
| --- | --- |
| Doesn't answer | Check the VPN, the port's host port at the other home, and that sharing is on there. |
| The token was refused | Make a new token there and enter it here with **Edit**. |
| Too many wrong tokens | The other home refuses this address for 15 minutes after five wrong tokens. |
| The token would go over plain http | The address is on the internet and has no https. Nothing was sent. Use https or a VPN, or press **Send it anyway** if you accept that others on the way can read the token. |
| Leads to this machine or Home Assistant's own network | The address, or what its name stands for, is this machine or a Home Assistant app. Enter the other home's own address. |
| Can't be trusted: check the certificate | The https certificate is self-signed or has expired. |

## Alert when a home doesn't answer

**Alert when another home doesn't answer** is off by default. With it on, you get one alert after a home hasn't answered for an hour, and no more until it has been back. It waits for quiet hours and an alert pause to end. The problems at the other home never send alerts here: Shepherd there does that.

## Tokens and backups

The sharing home keeps only a fingerprint of its token, which can't be turned back into it. The home that reads has to keep the token itself, in a file of its own that only the app can read. Neither is in Shepherd's own **Backup** or in a **Settings only** file, so set this up again after a move. Home Assistant's own backups contain the whole data folder of the app, the reading home's token included.
