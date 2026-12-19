# Niles ZR-6 MultiZone Receiver — Home Assistant integration

A custom Home Assistant integration for the **Niles ZR-6 MultiZone Receiver**, controlled over its RS-232 port via an **RS232-over-IP bridge** (raw TCP / telnet).

Each zone becomes a `media_player` entity with:

- Power on/off
- Source selection (6 sources)
- **Absolute volume (slider)** — emulated with a closed loop of volume up/down steps and status feedback, since the ZR-6 protocol has no absolute volume command
- Volume up/down and mute
- Bass and treble as **number entities** per zone (-7..+7), plus as state attributes
- State updates by polling the receiver (interval configurable), with immediate per-zone verification after every command

Diagnostic entities: connection `binary_sensor` and last-response `sensor`. A diagnostics download is available on the config entry.

A ready-made **dashboard card** ships with the integration (see *Dashboard card*).

## Dashboard card

The integration includes a card that offers every function in one place: per zone power, source, volume (slider and steps), mute, bass and treble, plus party mode, all zones off, the tuner and the connection status. It is loaded automatically: there is no dashboard resource to add and nothing extra to install.

Add it from the dashboard editor (**Add card → Niles ZR-6**) or in YAML:

```yaml
type: custom:niles-zr6-card
```

The card finds the zones of your receiver by itself. All options are optional and can also be set in the visual editor:

| Option | Default | Description |
|---|---|---|
| `title` | device name | Card title |
| `entities` | all zones | List of zone `media_player` entities to show, in this order |
| `device_id` | first receiver | Which receiver to show when you have more than one |
| `show_tone` | `true` | Bass and treble per zone |
| `show_party` | `true` | Party mode (one source in all party-mode zones) and all zones off |
| `show_tuner` | `true` | Direct tuning of the built-in tuner |
| `show_status` | `true` | Zones on and connection status in the header |

Example with a selection of zones:

```yaml
type: custom:niles-zr6-card
title: Audio downstairs
entities:
  - media_player.niles_zr_6_living_room
  - media_player.niles_zr_6_kitchen
show_tuner: false
```

The card follows your Home Assistant theme and language (English and Dutch). After updating the integration, reload the browser page once if the card does not show the new version.

## Services

| Service | Description |
|---|---|
| `niles_zr6.all_zones_source` | Party mode: select source 1-6 in all party-enabled zones at once (`znt,<code>,h`) |
| `niles_zr6.all_zones_off` | Turn all zones off at once (`znt,10,h`) |
| `niles_zr6.tune` | Direct-tune the tuner (`src,11,<freq>`; FM `102.7`, AM `0560`) |
| `niles_zr6.send_command` | Send a raw protocol command and get the response lines back (diagnostics) |

All actions take an optional `config_entry_id`; it is only required when more than one ZR-6 is configured.

## Hardware setup

Connect the ZR-6's 3.5 mm RS-232 jack (tip = TX, ring = RX, sleeve = GND) to an RS232-to-IP adapter configured as a raw TCP server:

| Setting | Value |
|---|---|
| Baud rate | 38,400 |
| Data bits | 8 |
| Stop bits | 1 |
| Parity | None |
| Flow control | None |

## Sharing the bridge with other controllers (e.g. Node-RED)

Most RS232-over-IP bridges accept **only one TCP client at a time**. This integration therefore deliberately uses a **connect → send → read → disconnect** pattern for every poll and command, instead of keeping a persistent socket open. This lets it coexist with other automation tools (such as a Node-RED flow) talking to the same bridge.

Caveat: if the *other* client holds a persistent connection, this integration cannot get through. Configure your other tools to also use short-lived connections.

### Exclusive mode (persistent connection)

If the integration is the **only** client on the bridge, switch the **connection mode** to `exclusive` in the options flow. The integration then keeps a single TCP connection open (with automatic reconnect when the bridge drops it), eliminating the connect/disconnect overhead of every poll and command — noticeably faster commands and volume slider moves. Use `shared` (the default) whenever another tool talks to the same bridge.

## Requirements

- Home Assistant **2025.8** or newer.
- An RS232-over-IP bridge connected to the ZR-6 (see *Hardware setup*).

## Installation

### HACS / Home Assistant Marketplace (recommended)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=DennisSiersma&repository=ha-niles-zr6&category=integration)

1. Open HACS (or the Marketplace) in Home Assistant and search for **Niles ZR-6 MultiZone Receiver**.
2. Install it and restart Home Assistant.

#### Fallback: custom repository

If the integration does not show up in the search, add it as a custom repository:

1. In HACS, open **⋮ → Custom repositories**.
2. Add `https://github.com/DennisSiersma/ha-niles-zr6` with type **Integration**.
3. Install **Niles ZR-6 MultiZone Receiver** and restart Home Assistant.

### Manual

Copy `custom_components/niles_zr6` into your `config/custom_components/` folder and restart Home Assistant.

## Configuration

1. **Settings → Devices & Services → Add Integration → Niles ZR-6 MultiZone Receiver**.
2. Enter the bridge **host** (e.g. `192.168.1.50`), **port** (e.g. `23`) and the **number of zones** in use (1–18; a single ZR-6 chassis has 6).
3. On the next page, name your zones (e.g. Kitchen, Living room) and the 6 sources.

Afterwards you can change the zone count, **poll interval**, **connection mode** (shared/exclusive), and zone/source names via the entry's **Configure** button, and the bridge host/port via **⋯ → Reconfigure**.

Zone status is polled every 30 seconds by default (configurable 5–600 s), with **adaptive polling**: for one minute after any command the integration polls every 5 seconds. After every command the affected zone(s) are verified over the same connection and updated immediately.

## Zone Linking (amp behavior worth knowing)

The ZR-6 has a **Zone Linking** feature (front-panel configuration, stored in the chassis): linked zones *always play the same source at the same time* — a power or source command on one linked zone switches the whole group, while **volume, bass, treble and mute remain independent** per zone. One linking group per chassis.

This integration handles that transparently: after every power/source command it re-reads the relevant zones in the same TCP session, so Home Assistant immediately shows the state of linked partner zones. Configure your amp's link group via the **Linked zones** option to keep verification minimal (group members verify the group, independent zones only themselves); without configuration all zones are verified. If zones in your setup seem to switch "together", check the Linking setting on the amp (configuration mode: power on while holding Band+Set, then Set until `123456 LINKING`).

## Protocol reference

From the official Niles *"ZR-6 MultiZone Receiver RS-232C Control Protocols"* document. All commands are ASCII, terminated with a carriage return.

| Command | Meaning | Response |
|---|---|---|
| `znc,4,<zone>` | Make `<zone>` the active control zone | `rznc,4,<zone>` |
| `znc,5` | Request status of the active zone | `usc,2,<zone>,<source>,<on/off>,<volume 0-100>,<mute>,<bass -7..7>,<treble -7..7>` |
| `zsc,<zone>,<code>` | Zone-specific command (see codes below) | `rzsc,<zone>,<code>,OK` |
| `znt,<code>,h` | Global (party-mode) command, all party-enabled zones; only source select and off | `rznt,<code>,OK` |
| `src,11,<freq>` | Direct tune the tuner (e.g. `102.7` or `0560`) | `rsrc,11,OK` |
| `usc,1` | Unsolicited: receiver ready after boot | — |
| `r<type>,<code>,FAIL,<fcode>` | Command failure response | — |

Zone-specific command codes used by this integration:

| Code | Action |
|---|---|
| `01`–`06` | Select source 1–6 (also powers the zone on) |
| `10` | Zone off |
| `11` | Mute (toggle) |
| `12` | Volume up |
| `13` | Volume down |
| `128`/`129` | Bass up / down (hex `80`/`81` in the R-6L table) |
| `130`/`131` | Treble up / down (hex `82`/`83` in the R-6L table) |

The full document also defines transport codes (play/pause/etc.), digit keys, and tuner preset/scan codes.

## Development

Protocol tests (no Home Assistant install required — includes a fake ZR-6 TCP server):

```bash
python -m pytest tests/test_protocol.py -v
```

Home Assistant tests (config flow, setup, entities, actions, options reload) against the same fake server:

```bash
pip install pytest-homeassistant-custom-component
python -m pytest tests/ha -v
```

CI runs [hassfest](https://developers.home-assistant.io/blog/2020/04/16/hassfest/), [HACS validation](https://github.com/hacs/action), ruff and both test suites on every push and PR.

## Credits

- Protocol: Niles Audio, *ZR-6 MultiZone Receiver RS-232C Control Protocols* ([PDF](https://nilesaudio.com/sites/nilesaudio.com/files/_/techsupport/pdf/zr6_control_codes.pdf))
- Command behavior verified on real hardware by Dennis Siersma.

## License

[MIT](LICENSE)
