# IBC Boiler & AHU for Home Assistant

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)

Local monitoring of **IBC Technologies G3 boilers** (SL series and similar) and **IBC AHU air handlers** (AHU800 to AHU2000) in Home Assistant, read straight from each device's built-in web interface. No cloud, no account, no extra hardware.

It also estimates **natural gas use in GJ**, in total and **split by heating load** (for example forced air vs. domestic hot water vs. in-floor), ready for the Energy dashboard.

> Unofficial. Not affiliated with or endorsed by IBC Technologies. Boilers are read-only. On AHUs it can change the fan speed settings only (see [AHU fan settings](#ahu-fan-settings)); nothing else is ever written.

![Boiler, AHU and gas dashboard in Home Assistant](docs/dashboard.jpg)

## Features

- Set up from the UI: **Settings → Devices & services → Add integration → IBC Boiler & AHU**
- Boilers and AHUs detected automatically, each as its own device with its model
- Live status every 10 seconds (adjustable)
- AHU fan speeds adjustable from Home Assistant (minimum speed per mode, fan-off delay)
- Gas used in GJ, per load, with a calibration factor to match your gas bill
- Name your loads in the options; per-load "active" sensors and gas totals use those names
- Diagnostics download for bug reports
- Alerts blueprint: errors, warnings, low pressure, boiler offline

## Compatibility

**AHU:** tested on an **IBC AHU-800**. Other AHU models (1200, 1600, 2000) use the same web page and should work.

**Boiler:** tested on an **IBC SL 14-115 G3**. It should work with other IBC G3 boilers whose web page shows the IBC status dashboard (the page calls `/cgi-bin/bc2-cgi`). If yours works, or doesn't, please open an issue and attach the integration's diagnostics.

Each device must be on your LAN. Give it a fixed IP (DHCP reservation on your router). Don't expose it to the internet.

## Installation

### HACS (recommended)

1. Open HACS (**Settings → Marketplace** on Home Assistant 2026.11 and later)
2. Search for **IBC Boiler & AHU** and download it
3. Restart Home Assistant

Or click: [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=CMac783&repository=ha-ibc-boiler&category=integration)

#### If it doesn't show up in the search

Your HACS may not have refreshed its list yet. Add it as a custom repository instead:

1. HACS → ⋮ → **Custom repositories**
2. Add `https://github.com/CMac783/ha-ibc-boiler`, category **Integration**
3. Search for **IBC Boiler & AHU**, download it, then restart Home Assistant

### Manual

Copy `custom_components/ibc_boiler` into your Home Assistant `config/custom_components/` folder and restart.

## Setup

Add each IBC device separately, with its own IP address. The integration works out whether the address is a boiler or an AHU.

### Boiler

1. **Settings → Devices & services → Add integration → IBC Boiler & AHU**
2. Enter the boiler's IP address
3. Open the integration's **Configure** to name your loads (e.g. Load 1 = Forced air, Load 2 = DHW, Load 3 = In-floor). Leave unused loads blank.

To change a device's IP later, use **⋮ → Reconfigure** on it. History is kept.

### AHU

1. **Settings → Devices & services → Add integration → IBC Boiler & AHU**
2. Enter the AHU's IP address. It's added as an **IBC AHU** device.
3. **Configure** sets the polling interval (default 10 seconds).

## AHU entities

| Entity | Notes |
|---|---|
| Cycle | Startup, Initializing, Standby, Heating, Cooling, Fan, Circulate or Fault |
| Water inlet / outlet temperature | Hydronic coil water in and out, °C |
| Return air / supply air temperature | Air into and out of the unit, °C |
| Aux air in, outdoor, cooling air, AC coil temperature | Only created if that sensor is connected |
| Humidity | % |
| Barometric pressure | hPa |
| Fan speed, fan duty | RPM and % |
| Heating, fan, pump (binary) | On while running |
| Freeze guard (binary) | On while freeze protection is active |
| Problem (binary) | On when the AHU reports a fault |
| Dampers, fault code, warning code | Diagnostic: raw values from the AHU |

What the AHU's warning code bits mean isn't documented yet. If you know, please open an issue.

### AHU fan settings

These are the fan settings from the AHU's **Advanced Settings** page, as number entities you can change from Home Assistant, a dashboard or an automation. They're saved in the AHU itself.

| Entity | AHU setting | Range |
|---|---|---|
| Fan only minimum speed | Fan Only Min Speed: the speed when the thermostat's fan is on with no heat or cooling call | 15 % up to the cool stage 1 speed |
| Heat stage 1 / stage 2 minimum fan speed | Heat Fan Min Speed Stage 1 / 2 | 15–100 %, stage 2 at least stage 1 |
| Cool stage 1 / stage 2 minimum fan speed | Cool Fan Min Speed Stage 1 / 2 | 15–100 %, stage 1 at least the fan only speed, stage 2 at least stage 1 |
| Fan off delay | Fan Off Delay | 0–600 s |

The AHU refuses any speed below 15 % (its lowest airflow), and enforces those orderings itself (it refuses a value that breaks them), so each slider's range follows the other settings.

The integration reads them back every 5 minutes, and right after each change, so a change made on the AHU's own page shows up too. Only these six values are ever sent, and a save the AHU doesn't confirm shows as an error.

**The AHU applies a new fan-only speed only when a fan call starts.** If your thermostat keeps the fan on all the time, a change would otherwise wait for the next heating cycle. To apply it straight away, pick that thermostat under **Configure → Thermostat that runs the fan**. After each fan-only speed change, while the AHU is in its fan-only cycle, the integration switches that thermostat's fan to its auto mode until the AHU stops (about 10 seconds), then back to the mode it was in. It only touches the thermostat's fan mode, and it always puts it back. Leave the option empty to turn this off. Heat and cool speed changes apply at the next heat or cool call.

Each change is written to the AHU's memory, so use them for occasional adjustments (say, a higher fan-only speed for a few hours to refresh the air), not for a loop that changes them every few seconds.

## Boiler entities

| Entity | Notes |
|---|---|
| Status | Standby, Heating, Circulating, etc. |
| Firing rate | Burner rate in MBH (thousand BTU/h) |
| Supply / return / target temperature | °C (Home Assistant converts to °F if you use imperial) |
| Stack, outdoor, indoor, air intake, secondary, DHW tank temperature | Only created if that sensor is fitted |
| Inlet / outlet / delta pressure | psi |
| Cycles | |
| Errors, warnings | Text from the boiler, "None" when clear |
| Major / minor / system error code | Diagnostic |
| Servicing | Names of the load(s) being heated, or Idle |
| Burner hours, power-on hours, starts | If your boiler reports them |
| Burner (binary) | On while heating or igniting |
| Problem (binary) | On when the boiler reports any error |
| *{Load}* active (binary) | One per named load |
| Gas rate | Estimated GJ/h right now |
| Gas used | Running total in GJ, reported to the nearest MJ (0.001 GJ) to keep the recorder database small |
| *{Load}* gas used, Other gas used | Per-load running totals in GJ |
| Gas calibration | Multiplier for the gas estimate (config) |

## Gas usage

The boiler reports its firing rate in MBH. The integration treats this as the burner's gas **input** rate (1 MBH = 0.001055 GJ/h) and adds it up every poll. When the boiler services more than one load at once, the gas is split evenly. Burner time with no load flagged, or for a load you haven't named, goes to **Other gas used**.

It's an estimate. To make it match your bill:

1. Note your gas meter reading (or a bill period) and **Gas used** at the same time
2. A week or two later, compare the GJ used on both
3. Set **Gas calibration** to `meter GJ ÷ Home Assistant GJ`

If you have other gas appliances (stove, dryer, fireplace), take them into account when comparing.

**Energy dashboard:** Settings → Dashboards → Energy → *Add gas source* → **IBC Boiler Gas used**. Add your price per GJ. For a breakdown, add the per-load sensors as individual devices or use them in statistics cards.

## Alerts blueprint

[![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FCMac783%2Fha-ibc-boiler%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fibc_boiler%2Fboiler_alerts.yaml)

Sends a Companion app notification when the boiler reports an error (time-sensitive) and when it clears, on new warnings, when pressure stays low, and when the boiler goes offline.

## Troubleshooting

- **Can't connect:** open `http://<boiler-ip>/` in a browser on the same network. You should see the IBC status page.
- **Missing sensors:** temperature inputs with no sensor fitted are skipped. Reload the integration after fitting one.
- **Reporting an issue:** Settings → Devices & services → IBC Boiler → ⋮ → **Download diagnostics**, and attach the file.

## How it works

**AHU:** its web page reads JSON from `/cgi-bin?json={ "object": "StatusFull", "request": "get" }`. Temperatures are plain °C, and anything outside −100 to 100 °C (it sends 199) means that sensor isn't connected. Settings are read with `"object": "Settings", "request": "get"` and saved with `"request": "save"` plus the changed values; the AHU answers with `"Success"` set to the number of values it stored. Its parser is fussy: sent as compact JSON (no spaces) it misreads the first value, so the integration copies the web page's spacing exactly.

**Boiler:** 
The boiler's web page reads JSON from `/cgi-bin/bc2-cgi?json={"object_no":100,"object_request":N,"boiler_no":-1}`. This integration polls request 19 (live status), 11 (model and firmware) and 6 (run-time counters). Temperatures come back as °C × 4, and `-32766` means no sensor.

Thanks to [ericdaugherty/ibc](https://github.com/ericdaugherty/ibc) and the Home Assistant community thread [API for IBC Boilers](https://community.home-assistant.io/t/api-for-ibc-boilers/410326) for documenting the protocol.

## License

MIT
