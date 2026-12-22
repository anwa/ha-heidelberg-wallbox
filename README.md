# Heidelberg Wallbox for Home Assistant

**English** | [Deutsch](https://github.com/anwa/ha-heidelberg-wallbox/blob/main/README.de.md)

Reads and controls a Heidelberg Energy Control wallbox through a Modbus TCP gateway.
Everything is set up in the UI. If your YAML configuration already has a Modbus
hub for the same gateway, the integration uses its connection, so both can run
side by side.

**Control is off by default.** Until you turn it on in the options, the
integration only reads. Control has been tested on a real wallbox with
register layout 1.0.8.

This is an unofficial project, not affiliated with Heidelberg or Amperfied.

## Requirements

- Home Assistant 2026.12 or newer
- A Heidelberg Energy Control with its own Modbus address. Tested with register
  layout 1.0.8. Older layouts should work without the control values, but have
  not been tried on a real wallbox. The Connect series is not supported.
- A gateway from RS485 to Modbus TCP (e.g. Waveshare). Baud rate and parity are
  set on the gateway and must match the wallbox.

## Installation

**Marketplace:** Open *Settings → Marketplace*, select *Add from link* and
enter `https://github.com/anwa/ha-heidelberg-wallbox`. Then open the repository
in the list and install it.

**Manually:** Copy the folder `custom_components/heidelberg_wallbox` to
`<config>/custom_components/` and restart Home Assistant.

## Setup

*Settings → Devices & services → Add integration → Heidelberg Wallbox*

Enter a name, the host and port of the gateway, and the Modbus address.

- **Reconfigure** changes the host, port or Modbus address.
- **Configure** changes the reading interval (10 s, from 5 to 300 s) and turns
  on control.

## Running next to a YAML configuration

Some gateways mix up the answers when two connections ask at the same time. The
integration therefore looks for a Modbus hub with the same host and port in the
YAML configuration:

- **There is one:** All requests go through this hub, one after the other. No
  second connection is opened. Enter the host exactly as in the YAML file; an IP
  address in one place and a host name in the other are not recognized as the
  same gateway.
- **There is none:** The integration uses Home Assistant's shared Modbus
  connections.

After the hub was removed from the YAML file and Home Assistant was restarted,
the integration switches over by itself. Home Assistant will drop access to YAML
hubs with version 2027.10. Running side by side is meant for the time of moving
over.

## Entities

| Entity | Enabled by default |
|---|---|
| Charging state, vehicle connected, charging | yes |
| Apparent power, energy total | yes |
| Energy since power on | no |
| Current and voltage of L1, L2 and L3, active phases | yes |
| Current session: energy, start, charging time, peak power | yes |
| Last session: energy, start, end, charging time, peak power | yes |
| Event: plugged in, charging started, charging stopped, unplugged, error | yes |
| Current limit, failsafe current, watchdog timeout | yes |
| Lowest and highest current set inside the wallbox | yes |
| External lock, remote lock, standby allowed, temperature | yes |

The wallbox measures apparent power and energy (VA and VAh). Home Assistant has
no such unit for energy, so it is shown as kWh. The real energy can be slightly
lower.

With control turned on, there are also:

| Entity | Purpose |
|---|---|
| Switch *Charge* | Starts and stops charging. Off after every restart |
| Select *Charging current* | 6, 10, 12 or 16 A per phase, the steps the wallbox knows. Kept over restarts |
| Switch *Limit energy* | Ends charging after the chosen amount, then switches itself off |
| Number *Energy amount* | The amount for it in kWh. Kept over restarts |
| Sensor *Remaining energy* | What is still charged, unknown without a limit |
| Sensor *Charging control* | Why the vehicle is charging or not |

## Control

There is one rule: the wallbox gets the chosen current if the switch is on
**and** charging is released. In every other case it gets 0 A.

- **Release** (optional): a `binary_sensor` or `input_boolean` with your own
  conditions, for example the state of charge of a home battery. Only `on` is a
  release. Off, unknown, unavailable or a missing entity mean 0 A. The switch
  cannot get around it. Without a release entity, the switch alone decides.
- **Release expires after** (optional): protects against a release that is stuck
  at `on`. The entity then has to be written regularly, the same state is enough.
  A template sensor that is triggered every minute does that.
- If the switch is on and the release comes back, charging goes on by itself.
- The energy limit counts from the moment *Limit energy* is switched on, pauses
  included. It switches itself off when the amount is charged, when the vehicle is
  unplugged and when Home Assistant restarts. After that, charging is not limited,
  also if an automation starts it. The amount is checked with every poll, so
  slightly more may be charged.
- Every command is read back and repeated until the wallbox has taken it.
- When Home Assistant stops or the entry is reloaded, the limit is set to 0 A and
  the switch is off.
- The wallbox is read at least every 30 s, so that its watchdog does not run out.

Only the current limit (register 261) is ever written. **Nothing else may set it
at the same time**, for example an automation: the integration corrects foreign
values with the next poll.

If Home Assistant fails completely, only the wallbox itself can stop charging.
For this, its failsafe current must be 0 A and its watchdog must be on. If not, a
message appears under *Settings → Repairs*.

## Charging sessions

A session lasts from plugging in to unplugging. Pauses belong to it, but do not
count as charging time. The energy comes from the total counter of the wallbox,
so it stays right when Home Assistant restarts in between. If a vehicle is
already plugged in when the integration is added, the session starts at that
moment. Plugging in without charging does not replace the last session.

The event entity can trigger automations. "Charging stopped" and "unplugged"
carry the energy of the session in the attribute `energy`. For "charging
stopped" the attribute `reason` tells who ended it:

- `vehicle`: The vehicle no longer asks for power, for example because it is
  full. Some vehicles top up now and then, so this can happen more than once.
- `wallbox`: Charging is no longer allowed, for example because the current was
  set to 0 A.
- `other`: Anything else, for example an error.

## When something goes wrong

- If polls fail, the last values are kept for up to two polls. From the third
  one on, the entities are unavailable.
- **Watchdog:** The wallbox falls back to its failsafe current when nobody talks
  to it over Modbus. Reading counts as talking. While this integration is
  polling, the wallbox does not notice if an automation that sets the current
  has stopped working. For control by this integration, *Release expires after*
  covers this case.

- For a bug report, please attach the file from *Download diagnostics* in the menu
  of the wallbox. It does not contain the host.

## Development

The tests run a real Home Assistant core against a fake Modbus gateway and need
Python 3.14:

```
pip install -r requirements-test.txt
pytest
```

## License

[MIT](https://github.com/anwa/ha-heidelberg-wallbox/blob/main/LICENSE)
